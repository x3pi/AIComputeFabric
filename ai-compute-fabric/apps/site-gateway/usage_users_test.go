package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

func usageUsers(t *testing.T, h http.Handler) []UserUsage {
	t.Helper()
	rec := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodGet, "/api/usage", nil)
	req.Header.Set("Authorization", "Bearer tok")
	h.ServeHTTP(rec, req)
	var u Usage
	if rec.Code != 200 || json.Unmarshal(rec.Body.Bytes(), &u) != nil {
		t.Fatalf("usage: %d %s", rec.Code, rec.Body.String())
	}
	return u.Users
}

func TestUsageListsWhoIsBusyWithNamesAndCounts(t *testing.T) {
	reg := NewRegistry(time.Hour)
	rt := NewRouter(RouterConfig{MaxQueue: 8, MaxWait: time.Second, Fair: true}, reg)
	addWorker(reg, "w1", "http://x", "m", 2)
	rt.Refresh()
	now := time.Unix(1_000_000, 0)
	rt.now = func() time.Time { return now }
	ts, _ := NewTenantStore("")
	alice, _, _ := ts.Create("alice", 1, 0)
	bob, _, _ := ts.Create("bob", 1, 0)
	h := NewAPIServerless(NewFleet(reg), ts, NewAuth("tok"), nil, nil, nil, nil, nil, rt)

	if got := usageUsers(t, h); len(got) != 0 {
		t.Fatalf("idle: %+v", got)
	}
	a, _ := rt.Acquire(Req{Model: "m", Tenant: alice.ID}, nil) // alice keeps a request running
	b, _ := rt.Acquire(Req{Model: "m", Tenant: bob.ID}, nil)
	rt.Release(b, bob.ID, false) // bob is done
	now = now.Add(30 * time.Second)
	rt.Acquire(Req{Model: "m", Tenant: "admin-token", Agent: "nobody"}, nil) // a non-tenant principal that was rejected still shows up
	got := usageUsers(t, h)
	if len(got) != 3 {
		t.Fatalf("want alice, bob and the admin principal: %+v", got)
	}
	if got[0].Name != "alice" || got[0].Inflight != 1 || got[0].Requests != 1 || got[0].ID != alice.ID {
		t.Fatalf("the busy user comes first with the name from the tenant list: %+v", got[0])
	}
	if got[1].Name != "admin-token" || got[1].LastRequest != 1_000_030 {
		t.Fatalf("the most recent idle one next, a non-tenant is shown by its own name: %+v", got[1])
	}
	if got[2].Name != "bob" || got[2].Inflight != 0 || got[2].Requests != 1 || got[2].LastRequest != 1_000_000 {
		t.Fatalf("bob finished: %+v", got[2])
	}
	rt.Release(a, alice.ID, false)

	now = now.Add(10 * time.Minute) // everybody falls out of the 5 minute window
	if got := usageUsers(t, h); len(got) != 0 {
		t.Fatalf("after the window: %+v", got)
	}
}

func TestUsageUserListIsBounded(t *testing.T) {
	rt := NewRouter(RouterConfig{Fair: true}, NewRegistry(time.Hour))
	rt.mu.Lock()
	for i := 0; i < maxUsageUsers+25; i++ {
		rt.noteActivityLocked(string(rune('a'+i%26)) + string(rune('a'+i/26)))
	}
	rt.mu.Unlock()
	if n := len(rt.Usage(time.Minute).Users); n != maxUsageUsers {
		t.Fatalf("%d users listed", n)
	}
}
