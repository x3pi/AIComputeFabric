package main

import (
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

// A long generation must be allowed to finish; when the limit is reached the caller is told so, and the work is not
// started a second time.
func TestUpstreamHeaderTimeout(t *testing.T) {
	var hits atomic.Int32
	slow := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		hits.Add(1)
		io.ReadAll(r.Body)
		select {
		case <-time.After(300 * time.Millisecond):
		case <-r.Context().Done():
			return
		}
		w.Header().Set("Content-Type", "text/plain")
		io.WriteString(w, "done")
	}))
	defer slow.Close()
	reg := NewRegistry(time.Hour)
	rt := NewRouter(RouterConfig{MaxWait: time.Second, Cooldown: time.Millisecond}, reg)
	in := NewInference(rt, NewLimiter(0, 0))
	if got := in.Client.Transport.(*http.Transport).ResponseHeaderTimeout; got != 900*time.Second {
		t.Fatalf("default limit = %s, want 15 minutes", got)
	}
	addWorker(reg, "w1", slow.URL, "m", 2)
	addWorker(reg, "w2", slow.URL, "m", 2)
	rt.Refresh()
	srv := httptest.NewServer(in)
	defer srv.Close()

	ask := func(limit time.Duration) (int, string) {
		in.SetUpstreamHeaderTimeout(limit)
		resp, err := post(srv.URL, "m", "")
		if err != nil {
			t.Fatal(err)
		}
		defer resp.Body.Close()
		b, _ := io.ReadAll(resp.Body)
		return resp.StatusCode, string(b)
	}
	if code, body := ask(5 * time.Second); code != 200 || body != "done" || hits.Load() != 1 {
		t.Fatalf("within the limit: %d %q, %d attempts", code, body, hits.Load())
	}
	hits.Store(0)
	if code, body := ask(50 * time.Millisecond); code != 504 || !strings.Contains(body, "did not start answering in time") || hits.Load() != 1 {
		t.Fatalf("past the limit: %d %q, %d attempts (want 504 after one attempt)", code, body, hits.Load())
	}
	waitFor(t, "the slots to be free again", func() bool { n, _, _ := rt.Snapshot(); return n == 0 })
}
