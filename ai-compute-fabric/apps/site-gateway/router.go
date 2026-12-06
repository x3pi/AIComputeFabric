package main

import (
	"errors"
	"sort"
	"sync"
	"time"
)

// Admission errors map to HTTP statuses in the proxy.
var (
	ErrQueueFull       = errors.New("queue full")                              // 429
	ErrTenantQueueFull = errors.New("tenant queue share full")                 // 429
	ErrWaitTimeout     = errors.New("queue wait expired")                      // 503 with Retry-After
	ErrNoWorker        = errors.New("no worker serves this model")             // 503
	ErrNoAgent         = errors.New("pinned agent is offline or not routable") // 503
	ErrPinnedAgentBusy = errors.New("pinned agent is busy")                    // 503 with Retry-After
	ErrWouldMiss       = errors.New("estimated wait exceeds the deadline")     // 429 with the estimate as Retry-After
)

// Priorities: interactive requests are always dispatched before batch ones.
const (
	PrioInteractive = 0
	PrioBatch       = 1
)

// RouterConfig bounds the data plane. Everything is bounded on purpose: an
// unbounded queue turns overload into unbounded latency and memory.
type RouterConfig struct {
	MaxQueue          int           // requests allowed to wait (all tenants)
	MaxQueuePerTenant int           // one tenant's share of the queue (0 = MaxQueue/4, at least 1)
	MaxInflightTenant int           // one tenant's concurrent requests (0 = unlimited)
	MaxWait           time.Duration // longest a request may wait for a slot
	Cooldown          time.Duration // a worker that failed a request is skipped this long
	RefreshEach       time.Duration // routable-worker cache refresh
	Fair              bool          // false = one shared FIFO (the v1 behaviour, kept for A/B measurement)
	Weights           map[string]float64
	// Policy, when set, overrides Weights and the global concurrency cap per tenant.
	Policy func(tenant string) (weight float64, maxInflight int)
	// Affinity: a conversation's next turn prefers the worker that served the previous one, because
	// that worker still holds the prompt's KV cache (measured: 38 ms vs 1,390 ms time to first token
	// for a ~2,000-token prefix). AffinityPatience is how long a request waits for that worker
	// before accepting any other (0 disables affinity); AffinityEntries bounds the memory.
	AffinityPatience time.Duration
	AffinityTTL      time.Duration
	AffinityEntries  int
}

// Req is one admission request.
type Req struct {
	Model  string
	Agent  string // X-AICF-Agent: pin strictly to this compute agent ID (never fall back)
	Label  string // X-AICF-Label: require an agent carrying this capability label
	Skip   string // worker this request already failed on (retry goes elsewhere if it can)
	Tenant string
	Prio   int
	// Session identifies the conversation (empty = no preference).
	Session string
	// Deadline is how long the caller is willing to wait for a slot (0 = RouterConfig.MaxWait).
	Deadline time.Duration
}

type waiter struct {
	Req
	since  time.Time
	prefer string // worker holding this conversation's cache, if known and still routable
	seq    uint64
	ch     chan Route // buffered 1
	done   bool
}

// Router assigns each request to a worker slot. Placement is least-loaded. Among
// waiting requests dispatch order is: priority class, then the tenant with the
// smallest virtual time (weighted fair queuing: each grant advances the tenant's
// clock by 1/weight), then arrival order. Per-tenant caps on queue share and on
// concurrent requests stop one tenant from filling the queue or the slots.
type Router struct {
	cfg    RouterConfig
	reg    *Registry
	now    func() time.Time
	IsBusy func(workerID string) bool // optional topology switch lock check

	mu        sync.Mutex
	routes    []Route
	inflight  map[string]int // per worker
	tInflight map[string]int // per tenant
	tQueued   map[string]int // per tenant
	vtime     map[string]float64
	seq       uint64
	bad       map[string]time.Time
	fails     map[string]int // consecutive failures per worker
	queue     []*waiter
	stats     Stats
	served    map[string]uint64 // per tenant, bounded
	svcEWMA   float64           // seconds one request holds a slot (EWMA of successful requests)
	lastWait  time.Duration     // estimate behind the most recent ErrWouldMiss
	sessions  map[string]sessionEntry
	recent    []activity // arrival times for the status page, bounded

	lastCall      map[string]int64 // per tenant: Unix time of the latest request, bounded (lastcall.go)
	lastCallDirty bool             // changed since the last save
}

type activity struct {
	at     time.Time
	tenant string
}

type sessionEntry struct {
	worker string
	at     time.Time
}

type Stats struct {
	Requests, Served, RejectedQueueFull, RejectedTenantQueue, RejectedDeadline, RejectedWait, RejectedNoWorker, RejectedRate, Failovers uint64
	WaitNanosTotal                                                                                                                      uint64
}

func NewRouter(cfg RouterConfig, reg *Registry) *Router {
	if cfg.Cooldown == 0 {
		cfg.Cooldown = 5 * time.Second
	}
	if cfg.RefreshEach == 0 {
		cfg.RefreshEach = 500 * time.Millisecond
	}
	if cfg.AffinityTTL == 0 {
		cfg.AffinityTTL = 10 * time.Minute
	}
	if cfg.AffinityEntries == 0 {
		cfg.AffinityEntries = 10000
	}
	if cfg.MaxQueuePerTenant == 0 {
		cfg.MaxQueuePerTenant = cfg.MaxQueue / 4
		if cfg.MaxQueuePerTenant < 1 {
			cfg.MaxQueuePerTenant = 1
		}
	}
	r := &Router{cfg: cfg, reg: reg, now: time.Now, inflight: map[string]int{}, tInflight: map[string]int{},
		tQueued: map[string]int{}, vtime: map[string]float64{}, bad: map[string]time.Time{}, fails: map[string]int{},
		served: map[string]uint64{}, sessions: map[string]sessionEntry{}, lastCall: map[string]int64{}}
	r.Refresh()
	return r
}

func (r *Router) Refresh() {
	rt := r.reg.Routable()
	r.mu.Lock()
	r.routes = rt
	r.dispatchLocked()
	r.mu.Unlock()
}

func (r *Router) Run(stop <-chan struct{}) {
	t := time.NewTicker(r.cfg.RefreshEach)
	defer t.Stop()
	for {
		select {
		case <-stop:
			return
		case <-t.C:
			r.Refresh()
		}
	}
}

func modelMatches(want, have string) bool { return want == "" || want == have }

func routeMatchesReq(rt Route, q Req) bool {
	if !modelMatches(q.Model, rt.Model) {
		return false
	}
	if q.Agent != "" && rt.ID != q.Agent {
		return false
	}
	if q.Label != "" && !HasLabel(rt.Model, rt.ID, q.Label) {
		return false
	}
	return true
}

// key collapses all tenants into one when fairness is off.
func (r *Router) key(t string) string {
	if !r.cfg.Fair {
		return ""
	}
	return t
}

func (r *Router) weight(t string) float64 {
	if r.cfg.Policy != nil {
		if w, _ := r.cfg.Policy(t); w > 0 {
			return w
		}
	}
	if w, ok := r.cfg.Weights[t]; ok && w > 0 {
		return w
	}
	return 1
}

// preferredLocked returns the worker that served this conversation last, if it is still routable.
func (r *Router) preferredLocked(q Req) string {
	if q.Agent != "" || r.cfg.AffinityPatience <= 0 || q.Session == "" {
		return ""
	}
	e, ok := r.sessions[q.Session]
	if !ok || r.now().Sub(e.at) > r.cfg.AffinityTTL {
		return ""
	}
	if until, bad := r.bad[e.worker]; bad && r.now().Before(until) {
		return ""
	}
	for _, rt := range r.routes {
		if rt.ID == e.worker && routeMatchesReq(rt, q) && rt.ID != q.Skip {
			return e.worker
		}
	}
	return ""
}

func (r *Router) pickPreferLocked(q Req, prefer string) (Route, bool) {
	if prefer != "" {
		for _, rt := range r.routes {
			if rt.ID == prefer && routeMatchesReq(rt, q) && r.inflight[rt.ID] < rt.Slots {
				if r.IsBusy != nil && r.IsBusy(rt.ID) {
					continue
				}
				return rt, true
			}
		}
	}
	var best Route
	bestScore, found := 1e18, false
	now := r.now()
	for _, rt := range r.routes {
		if !routeMatchesReq(rt, q) || (q.Skip != "" && rt.ID == q.Skip) {
			continue
		}
		if until, ok := r.bad[rt.ID]; ok && now.Before(until) {
			continue
		}
		if r.IsBusy != nil && r.IsBusy(rt.ID) {
			continue
		}
		l := r.inflight[rt.ID]
		if l >= rt.Slots {
			continue
		}
		// Cost-aware score: expected completion factor (inflight + 1) / ReferenceTokS
		// When ReferenceTokS is equal, this reduces strictly to least-inflight (preserving tie-break order).
		tokS := ReferenceTokS(rt.Model, "single", "", rt.URL)
		if tokS <= 0 {
			tokS = 35.0
		}
		score := float64(l+1) / tokS
		if !found || score < bestScore {
			best, bestScore, found = rt, score, true
		}
	}
	return best, found
}

func (r *Router) hasRouteLocked(q Req, skip string) bool {
	for _, rt := range r.routes {
		if routeMatchesReq(rt, q) && rt.ID != skip {
			return true
		}
	}
	return false
}

func (r *Router) tenantAtCapLocked(t string) bool {
	if !r.cfg.Fair {
		return false
	}
	limit := r.cfg.MaxInflightTenant
	if r.cfg.Policy != nil {
		if _, m := r.cfg.Policy(t); m > 0 {
			limit = m
		}
	}
	return limit > 0 && r.tInflight[t] >= limit
}

// grantLocked books the slot for a tenant and advances its virtual clock.
func (r *Router) grantLocked(t string, rt Route, session string) {
	r.rememberLocked(session, rt.ID)
	r.inflight[rt.ID]++
	r.tInflight[t]++
	r.vtime[t] += 1 / r.weight(t)
}

func (r *Router) rememberLocked(session, worker string) {
	if r.cfg.AffinityPatience <= 0 || session == "" {
		return
	}
	if len(r.sessions) >= r.cfg.AffinityEntries { // bounded: drop expired entries, then the oldest
		now := r.now()
		for k, v := range r.sessions {
			if now.Sub(v.at) > r.cfg.AffinityTTL {
				delete(r.sessions, k)
			}
		}
		for len(r.sessions) >= r.cfg.AffinityEntries {
			oldest, ot := "", now
			for k, v := range r.sessions {
				if oldest == "" || v.at.Before(ot) {
					oldest, ot = k, v.at
				}
			}
			delete(r.sessions, oldest)
		}
	}
	r.sessions[session] = sessionEntry{worker, r.now()}
}

// startVtimeLocked: a tenant that was idle re-enters at the current minimum, so
// it neither hoards credit from its idle time nor starts behind everyone.
func (r *Router) startVtimeLocked(t string) {
	if r.tQueued[t] > 0 || r.tInflight[t] > 0 {
		return
	}
	min, any := 0.0, false
	for k, v := range r.vtime {
		if r.tQueued[k] > 0 || r.tInflight[k] > 0 {
			if !any || v < min {
				min, any = v, true
			}
		}
	}
	if any && r.vtime[t] < min {
		r.vtime[t] = min
	}
}

// dispatchLocked repeatedly gives free slots to the best dispatchable waiter.
func (r *Router) dispatchLocked() {
	for {
		bestIdx, bestRoute := -1, Route{}
		var best *waiter
		for i, w := range r.queue {
			if w.done || r.tenantAtCapLocked(w.Tenant) {
				continue
			}
			rt, ok := r.pickPreferLocked(w.Req, w.prefer)
			if !ok {
				continue
			}
			if w.prefer != "" && rt.ID != w.prefer && r.now().Sub(w.since) < r.cfg.AffinityPatience {
				continue // keep waiting for the worker that has the cache
			}
			if best == nil || r.beforeLocked(w, best) {
				best, bestIdx, bestRoute = w, i, rt
			}
		}
		if best == nil {
			break
		}
		best.done = true
		r.grantLocked(best.Tenant, bestRoute, best.Session)
		r.tQueued[best.Tenant]--
		best.ch <- bestRoute
		r.queue = append(r.queue[:bestIdx], r.queue[bestIdx+1:]...)
	}
	kept := r.queue[:0]
	for _, w := range r.queue {
		if !w.done {
			kept = append(kept, w)
		}
	}
	for i := len(kept); i < len(r.queue); i++ {
		r.queue[i] = nil
	}
	r.queue = kept
}

func (r *Router) beforeLocked(a, b *waiter) bool {
	if a.Prio != b.Prio {
		return a.Prio < b.Prio
	}
	va, vb := r.vtime[a.Tenant], r.vtime[b.Tenant]
	if va != vb {
		return va < vb
	}
	return a.seq < b.seq
}

// Acquire returns a slot or an admission error. cancel is closed when the caller
// goes away (client disconnect) so a dead request never keeps a place in the queue.
func (r *Router) Acquire(q Req, cancel <-chan struct{}) (Route, error) {
	who := q.Tenant
	q.Tenant = r.key(q.Tenant)
	r.mu.Lock()
	if q.Skip == "" {
		r.stats.Requests++ // a retry is not a new request
		r.noteActivityLocked(who)
		r.noteLastCallLocked(who, r.now())
	}
	// Strict pinned-agent semantics (§2B.3 & Check Pass c): never fall back to another agent.
	if q.Agent != "" {
		if r.IsBusy != nil && r.IsBusy(q.Agent) {
			r.stats.RejectedWait++
			r.mu.Unlock()
			return Route{}, ErrPinnedAgentBusy
		}
		if !r.hasRouteLocked(q, "") {
			r.stats.RejectedNoWorker++
			r.mu.Unlock()
			return Route{}, ErrNoAgent
		}
		r.startVtimeLocked(q.Tenant)
		if r.tenantAtCapLocked(q.Tenant) {
			r.stats.RejectedWait++
			r.mu.Unlock()
			return Route{}, ErrPinnedAgentBusy
		}
		if rt, ok := r.pickPreferLocked(q, ""); ok {
			r.grantLocked(q.Tenant, rt, q.Session)
			r.mu.Unlock()
			return rt, nil
		}
		r.stats.RejectedWait++
		r.mu.Unlock()
		return Route{}, ErrPinnedAgentBusy
	}
	if q.Skip != "" && !r.hasRouteLocked(q, q.Skip) {
		q.Skip = "" // no other worker exists: retrying the same one beats failing
	}
	if !r.hasRouteLocked(q, "") {
		r.stats.RejectedNoWorker++
		r.mu.Unlock()
		return Route{}, ErrNoWorker
	}
	r.startVtimeLocked(q.Tenant)
	prefer := r.preferredLocked(q)
	if rt, ok := r.pickPreferLocked(q, prefer); ok && len(r.queue) == 0 && !r.tenantAtCapLocked(q.Tenant) &&
		(prefer == "" || rt.ID == prefer) {
		r.grantLocked(q.Tenant, rt, q.Session)
		r.mu.Unlock()
		return rt, nil
	}
	if len(r.queue) >= r.cfg.MaxQueue {
		r.stats.RejectedQueueFull++
		r.mu.Unlock()
		return Route{}, ErrQueueFull
	}
	if r.cfg.Fair && r.tQueued[q.Tenant] >= r.cfg.MaxQueuePerTenant {
		r.stats.RejectedTenantQueue++
		r.mu.Unlock()
		return Route{}, ErrTenantQueueFull
	}
	deadline := q.Deadline
	if deadline <= 0 || deadline > r.cfg.MaxWait {
		deadline = r.cfg.MaxWait
	}
	if est := r.estimateWaitLocked(q); est > deadline {
		r.stats.RejectedDeadline++
		r.lastWait = est
		r.mu.Unlock()
		return Route{}, ErrWouldMiss
	}
	r.seq++
	w := &waiter{Req: q, seq: r.seq, ch: make(chan Route, 1), since: r.now(), prefer: prefer}
	if prefer != "" {
		time.AfterFunc(r.cfg.AffinityPatience, func() { r.mu.Lock(); r.dispatchLocked(); r.mu.Unlock() })
	}
	r.queue = append(r.queue, w)
	r.tQueued[q.Tenant]++
	start := r.now()
	r.dispatchLocked() // a free slot may exist that earlier waiters cannot use
	r.mu.Unlock()

	timer := time.NewTimer(deadline)
	defer timer.Stop()
	select {
	case rt := <-w.ch:
		r.mu.Lock()
		r.stats.WaitNanosTotal += uint64(r.now().Sub(start))
		r.mu.Unlock()
		return rt, nil
	case <-timer.C:
	case <-cancel:
	}
	r.mu.Lock()
	defer r.mu.Unlock()
	if w.done { // dispatched between the select and the lock: give the slot back
		rt := <-w.ch
		r.inflight[rt.ID]--
		r.tInflight[q.Tenant]--
		r.dispatchLocked()
		return Route{}, ErrWaitTimeout
	}
	w.done = true
	r.tQueued[q.Tenant]--
	r.stats.RejectedWait++
	r.dispatchLocked() // purge the abandoned entry so it stops counting against MaxQueue
	return Route{}, ErrWaitTimeout
}

// Release frees the slot; failed marks the worker as bad after repeated failures. held is how long the
// request occupied the slot (feeds the wait estimate); pass 0 when unknown.
func (r *Router) Release(rt Route, tenant string, failed bool, held ...time.Duration) {
	tenant = r.key(tenant)
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.inflight[rt.ID] > 0 {
		r.inflight[rt.ID]--
	}
	if r.tInflight[tenant] > 0 {
		r.tInflight[tenant]--
	}
	if failed {
		r.stats.Failovers++
		// One failure may be a blip; skipping the only worker for seconds would turn it into an outage.
		if r.fails[rt.ID]++; r.fails[rt.ID] >= 2 {
			r.bad[rt.ID] = r.now().Add(r.cfg.Cooldown)
		}
	} else {
		r.stats.Served++
		r.fails[rt.ID] = 0
		if len(held) > 0 && held[0] > 0 {
			if r.svcEWMA == 0 {
				r.svcEWMA = held[0].Seconds()
			} else {
				r.svcEWMA = 0.8*r.svcEWMA + 0.2*held[0].Seconds()
			}
		}
		if len(r.served) < 1000 || r.served[tenant] > 0 {
			r.served[tenant]++
		}
	}
	r.dispatchLocked()
}

// estimateWaitLocked predicts how long a new request would queue: the requests that
// will be served before it, times the typical slot hold time, divided by the slots.
// Unknown service time (nothing completed yet) means no estimate, so nothing is rejected on it.
func (r *Router) estimateWaitLocked(q Req) time.Duration {
	if r.svcEWMA == 0 {
		return 0
	}
	slots := 0
	for _, rt := range r.routes {
		if modelMatches(q.Model, rt.Model) {
			slots += rt.Slots
		}
	}
	if slots == 0 {
		return 0
	}
	ahead := 0
	for _, w := range r.queue {
		if !w.done && modelMatches(q.Model, w.Model) && (w.Prio < q.Prio || (w.Prio == q.Prio && (!r.cfg.Fair || w.Tenant == q.Tenant))) {
			ahead++
		}
	}
	return time.Duration(float64(ahead+1) / float64(slots) * r.svcEWMA * float64(time.Second))
}

// LastEstimate is the wait estimate behind the latest ErrWouldMiss (for Retry-After).
func (r *Router) LastEstimate() time.Duration {
	r.mu.Lock()
	defer r.mu.Unlock()
	return r.lastWait
}

// Snapshot of live gauges + counters (for /metrics and tests).
func (r *Router) Snapshot() (inflight, queued int, s Stats) {
	r.mu.Lock()
	defer r.mu.Unlock()
	for _, v := range r.inflight {
		inflight += v
	}
	for _, w := range r.queue {
		if !w.done {
			queued++
		}
	}
	return inflight, queued, r.stats
}

// ServedByTenant returns completed requests per tenant (at most 1000 tenants tracked).
func (r *Router) ServedByTenant() map[string]uint64 {
	r.mu.Lock()
	defer r.mu.Unlock()
	out := make(map[string]uint64, len(r.served))
	for k, v := range r.served {
		out[k] = v
	}
	return out
}

// Limiter is a per-tenant token bucket.
type Limiter struct {
	mu      sync.Mutex
	rate    float64 // tokens per second
	burst   float64
	buckets map[string]*bucket
	now     func() time.Time
}

type bucket struct {
	tokens float64
	at     time.Time
}

func NewLimiter(rate float64, burst int) *Limiter {
	return &Limiter{rate: rate, burst: float64(burst), buckets: map[string]*bucket{}, now: time.Now}
}

// Allow reports whether the tenant may send a request now; retryAfter is how long until it can.
func (l *Limiter) Allow(tenant string) (bool, time.Duration) {
	if l.rate <= 0 {
		return true, 0
	}
	l.mu.Lock()
	defer l.mu.Unlock()
	now := l.now()
	if len(l.buckets) > 10000 { // tenant ids come from a header: never let the map grow without bound
		for k, v := range l.buckets {
			if now.Sub(v.at).Seconds()*l.rate >= l.burst {
				delete(l.buckets, k)
			}
		}
	}
	b := l.buckets[tenant]
	if b == nil {
		b = &bucket{tokens: l.burst, at: now}
		l.buckets[tenant] = b
	}
	b.tokens += now.Sub(b.at).Seconds() * l.rate
	if b.tokens > l.burst {
		b.tokens = l.burst
	}
	b.at = now
	if b.tokens >= 1 {
		b.tokens--
		return true, 0
	}
	return false, time.Duration((1 - b.tokens) / l.rate * float64(time.Second))
}

const maxRecentActivity = 20000

func (r *Router) noteActivityLocked(tenant string) {
	r.recent = append(r.recent, activity{at: r.now(), tenant: tenant})
	if n := len(r.recent); n > maxRecentActivity {
		r.recent = append(r.recent[:0:0], r.recent[n-maxRecentActivity/2:]...)
	}
}

// Usage is a coarse, anonymous picture of load for the public status page.
type Usage struct {
	Slots          int         `json:"slots"`           // concurrent requests the routable workers accept
	Inflight       int         `json:"inflight"`        // requests running now
	Queued         int         `json:"queued"`          // requests waiting for a slot
	UsersBusy      int         `json:"users_busy"`      // tenants with a request running or queued
	UsersRecent    int         `json:"users_recent"`    // distinct tenants that sent a request within the window
	RequestsRecent int         `json:"requests_recent"` // requests received within the window
	WindowSeconds  int         `json:"window_seconds"`
	LastRequest    int64       `json:"last_request_unix"` // 0 = none since the gateway started
	Now            int64       `json:"now_unix"`
	Users          []UserUsage `json:"users"` // who is busy or was active within the window, busiest first
}

// UserUsage is one tenant's share of the picture. Router.Usage fills ID only; the admin endpoint adds Name from the tenant list.
type UserUsage struct {
	ID          string `json:"id"`
	Name        string `json:"name"`
	Inflight    int    `json:"inflight"`
	Queued      int    `json:"queued"`
	Requests    int    `json:"requests"`          // within the window
	LastRequest int64  `json:"last_request_unix"` // 0 = none within the window
}

const maxUsageUsers = 50

// Usage holds tenant ids but never keys or names: names are added by the admin-only endpoint, which is the only caller.
func (r *Router) Usage(window time.Duration) Usage {
	r.mu.Lock()
	defer r.mu.Unlock()
	now := r.now()
	u := Usage{WindowSeconds: int(window / time.Second), Now: now.Unix()}
	for _, rt := range r.routes {
		u.Slots += rt.Slots
	}
	for _, v := range r.inflight {
		u.Inflight += v
	}
	busy := map[string]bool{}
	per := map[string]*UserUsage{}
	of := func(id string) *UserUsage {
		x := per[id]
		if x == nil {
			x = &UserUsage{ID: id}
			per[id] = x
		}
		return x
	}
	for _, w := range r.queue {
		if !w.done {
			u.Queued++
			busy[w.Tenant] = true
			of(w.Tenant).Queued++
		}
	}
	for t, n := range r.tInflight {
		if n > 0 {
			busy[t] = true
			of(t).Inflight = n
		}
	}
	u.UsersBusy = len(busy)
	seen := map[string]bool{}
	for _, a := range r.recent {
		u.LastRequest = a.at.Unix()
		if now.Sub(a.at) <= window {
			u.RequestsRecent++
			seen[a.tenant] = true
			x := of(a.tenant)
			x.Requests++
			x.LastRequest = a.at.Unix()
		}
	}
	u.UsersRecent = len(seen)
	u.Users = make([]UserUsage, 0, len(per))
	for _, x := range per {
		u.Users = append(u.Users, *x)
	}
	sort.Slice(u.Users, func(i, j int) bool {
		a, b := u.Users[i], u.Users[j]
		if a.Inflight+a.Queued != b.Inflight+b.Queued {
			return a.Inflight+a.Queued > b.Inflight+b.Queued
		}
		if a.LastRequest != b.LastRequest {
			return a.LastRequest > b.LastRequest
		}
		return a.ID < b.ID
	})
	if len(u.Users) > maxUsageUsers {
		u.Users = u.Users[:maxUsageUsers]
	}
	return u
}
