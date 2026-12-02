package main

import (
	"fmt"
	"path/filepath"
	"testing"
	"time"
)

func TestLastCallRecordedByAcquire(t *testing.T) {
	r := NewRouter(RouterConfig{Fair: true}, NewRegistry(time.Second))
	now := time.Unix(1_800_000_000, 0)
	r.now = func() time.Time { return now }
	cancel := make(chan struct{})
	close(cancel)
	// A pinned agent that does not exist is rejected at once; the call still happened.
	_, _ = r.Acquire(Req{Tenant: "t_a", Agent: "missing"}, cancel)
	if got := r.LastCallByTenant()["t_a"]; got != now.Unix() {
		t.Fatalf("t_a last call = %d, want %d", got, now.Unix())
	}
	// A retry (Skip set) belongs to the same request and must not move the time.
	first := now
	now = now.Add(time.Minute)
	_, _ = r.Acquire(Req{Tenant: "t_a", Agent: "missing", Skip: "w1"}, cancel)
	if got := r.LastCallByTenant()["t_a"]; got != first.Unix() {
		t.Fatalf("retry moved the last call to %d", got)
	}
	if _, ok := r.LastCallByTenant()["t_never"]; ok {
		t.Fatal("a tenant that never called has an entry")
	}
}

// Tenants are recorded under their own id even when fair queuing is off (the queue key is then empty).
func TestLastCallWithoutFairQueuing(t *testing.T) {
	r := NewRouter(RouterConfig{}, NewRegistry(time.Second))
	cancel := make(chan struct{})
	close(cancel)
	_, _ = r.Acquire(Req{Tenant: "t_a", Agent: "missing"}, cancel)
	if r.LastCallByTenant()["t_a"] == 0 {
		t.Fatal("no entry for t_a")
	}
}

func TestLastCallSurvivesRestart(t *testing.T) {
	path := filepath.Join(t.TempDir(), "tenants.json.lastcall")
	a := NewRouter(RouterConfig{}, NewRegistry(time.Second))
	if err := a.LoadLastCalls(path); err != nil {
		t.Fatalf("missing file: %v", err)
	}
	a.mu.Lock()
	a.noteLastCallLocked("t_a", time.Unix(100, 0))
	a.mu.Unlock()
	if err := a.SaveLastCalls(path); err != nil {
		t.Fatal(err)
	}
	b := NewRouter(RouterConfig{}, NewRegistry(time.Second))
	if err := b.LoadLastCalls(path); err != nil {
		t.Fatal(err)
	}
	if got := b.LastCallByTenant()["t_a"]; got != 100 {
		t.Fatalf("after restart = %d, want 100", got)
	}
}

func TestLastCallBounded(t *testing.T) {
	r := NewRouter(RouterConfig{}, NewRegistry(time.Second))
	r.mu.Lock()
	for i := 0; i < maxLastCallTenants+10; i++ {
		r.noteLastCallLocked(fmt.Sprint(i), time.Unix(1, 0))
	}
	r.noteLastCallLocked("0", time.Unix(2, 0))
	r.mu.Unlock()
	got := r.LastCallByTenant()
	if len(got) != maxLastCallTenants || got["0"] != 2 {
		t.Fatalf("len=%d, known tenant=%d", len(got), got["0"])
	}
}
