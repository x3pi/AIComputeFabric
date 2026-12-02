package main

import (
	"encoding/json"
	"errors"
	"log"
	"os"
	"time"
)

// Last inference call per tenant, shown on the Tenants page. Kept in memory and saved to a small file so that a gateway
// restart does not forget it.

const maxLastCallTenants = 1000 // same bound as Router.served

func (r *Router) noteLastCallLocked(tenant string, at time.Time) {
	if _, known := r.lastCall[tenant]; !known && len(r.lastCall) >= maxLastCallTenants {
		return
	}
	r.lastCall[tenant] = at.Unix()
	r.lastCallDirty = true
}

// LastCallByTenant returns the Unix time (seconds) of each tenant's most recent inference request.
func (r *Router) LastCallByTenant() map[string]int64 {
	r.mu.Lock()
	defer r.mu.Unlock()
	out := make(map[string]int64, len(r.lastCall))
	for k, v := range r.lastCall {
		out[k] = v
	}
	return out
}

// LoadLastCalls merges the saved times into memory; a missing file is not an error.
func (r *Router) LoadLastCalls(path string) error {
	b, err := os.ReadFile(path)
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	if err != nil {
		return err
	}
	var saved map[string]int64
	if err := json.Unmarshal(b, &saved); err != nil {
		return err
	}
	r.mu.Lock()
	defer r.mu.Unlock()
	for k, v := range saved {
		if v > r.lastCall[k] && (r.lastCall[k] > 0 || len(r.lastCall) < maxLastCallTenants) {
			r.lastCall[k] = v
		}
	}
	return nil
}

// SaveLastCalls writes the times atomically; it does nothing when nothing changed since the previous save.
func (r *Router) SaveLastCalls(path string) error {
	r.mu.Lock()
	if !r.lastCallDirty {
		r.mu.Unlock()
		return nil
	}
	b, err := json.Marshal(r.lastCall)
	r.lastCallDirty = false
	r.mu.Unlock()
	if err == nil {
		err = writeFileAtomic(path, b, 0o600)
	}
	if err != nil {
		r.mu.Lock()
		r.lastCallDirty = true // try again at the next tick
		r.mu.Unlock()
	}
	return err
}

// RunLastCallSaver saves every interval; a crash or restart loses at most that much history.
func (r *Router) RunLastCallSaver(path string, every time.Duration, stop <-chan struct{}) {
	t := time.NewTicker(every)
	defer t.Stop()
	for {
		select {
		case <-stop:
			return
		case <-t.C:
			if err := r.SaveLastCalls(path); err != nil {
				log.Printf("last-call file %s: %v", path, err)
			}
		}
	}
}
