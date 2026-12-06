package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strconv"
	"strings"
	"time"
)

// DefaultUpstreamHeaderTimeout is how long the gateway waits for an engine to START answering. A non-streaming answer
// starts only when the whole text has been generated, and a streaming one only after the prompt has been read, so this
// limits how long a request may take. A dead worker is the heartbeat's job.
const DefaultUpstreamHeaderTimeout = 900 * time.Second

// Inference is the OpenAI-compatible data-plane entry point: admission control
// (rate limit, bounded queue, 429/503 + Retry-After), least-loaded routing and
// a streaming reverse proxy to the chosen worker's llama-server.
//
// Tenant identity comes from the API key when AuthRequired is set. Without it (dev mode) it
// comes from the X-Tenant-ID header, which is NOT authenticated.
type Inference struct {
	R       *Router
	L       *Limiter
	Client  *http.Client
	MaxBody int64
	// Tenants, when set together with AuthRequired, replaces the unauthenticated X-Tenant-ID
	// header by API keys (Authorization: Bearer aicf_...).
	Tenants      *TenantStore
	AuthRequired bool
	// FallbackDefaultModel routes requests that name an unknown/old model to the active default
	// routable model instead of returning 503 (useful when switching the cluster's single merged model).
	FallbackDefaultModel bool
}

func NewInference(r *Router, l *Limiter) *Inference {
	// Keep-alive to llama-server is OFF on purpose: measured on the real engine, reused
	// connections to its streaming endpoint go stale ("EOF" / "server closed idle
	// connection": 24 of 88 requests failed at 8 concurrent clients, 0 of 72 with keep-alive
	// disabled, same throughput). A fresh LAN connection costs well under a millisecond.
	tr := &http.Transport{DisableKeepAlives: true, ResponseHeaderTimeout: DefaultUpstreamHeaderTimeout}
	return &Inference{R: r, L: l, Client: &http.Client{Transport: tr}, MaxBody: 32 << 20}
}

// SetUpstreamHeaderTimeout changes that limit; call it before serving.
func (in *Inference) SetUpstreamHeaderTimeout(d time.Duration) {
	if tr, ok := in.Client.Transport.(*http.Transport); ok {
		tr.ResponseHeaderTimeout = d
	}
}

// answeredTooLate reports that the engine took the request but did not start its answer in time (net/http has no
// exported error for this).
func answeredTooLate(err error) bool {
	return strings.Contains(err.Error(), "timeout awaiting response headers")
}

func reject(w http.ResponseWriter, code int, retry time.Duration, msg string) {
	if retry > 0 {
		secs := int(retry.Seconds() + 0.999)
		w.Header().Set("Retry-After", strconv.Itoa(secs))
	}
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	json.NewEncoder(w).Encode(map[string]any{"error": map[string]any{"message": msg, "code": code}})
}

// authenticate resolves the caller's tenant, or answers 401 and returns ok=false.
func (in *Inference) authenticate(w http.ResponseWriter, r *http.Request) (tenant string, ok bool) {
	if in.AuthRequired && in.Tenants != nil {
		t, found := in.Tenants.Authenticate(strings.TrimPrefix(r.Header.Get("Authorization"), "Bearer "))
		if !found {
			w.Header().Set("WWW-Authenticate", `Bearer realm="aicf"`)
			reject(w, http.StatusUnauthorized, 0, "missing, invalid or disabled API key")
			return "", false
		}
		return t.ID, true
	}
	if tenant = r.Header.Get("X-Tenant-ID"); tenant == "" {
		tenant = "anonymous" // dev mode only: this header is not authenticated
	}
	return tenant, true
}

// listModels answers GET /v1/models (IDE plug-ins call it to fill their model picker) from the models the
// workers report as running; RPC members are not routable and so never listed.
func (in *Inference) listModels(w http.ResponseWriter) {
	seen := map[string]bool{}
	data := []map[string]any{}
	for _, rt := range in.R.reg.Routable() {
		if rt.Model != "" && !seen[rt.Model] {
			seen[rt.Model] = true
			data = append(data, withContextLength(BuildOpenAIModelEntries(rt.Model), cachedEngineContext(rt.URL))...)
		}
	}
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(map[string]any{"object": "list", "data": data})
}

func (in *Inference) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if r.Method == http.MethodGet && strings.TrimSuffix(r.URL.Path, "/") == "/v1/models" {
		if _, ok := in.authenticate(w, r); ok {
			in.listModels(w)
		}
		return
	}
	if r.Method != http.MethodPost {
		http.Error(w, "POST only", http.StatusMethodNotAllowed)
		return
	}
	tenant, ok := in.authenticate(w, r)
	if !ok {
		return
	}
	switch strings.TrimSuffix(r.URL.Path, "/") {
	case "/v1/chat/completions", "/v1/completions", "/v1/embeddings", "/v1/responses":
	default:
		http.NotFound(w, r)
		return
	}
	// A caller can only LOWER its own priority; raising it is not possible.
	prio := PrioInteractive
	if r.Header.Get("X-Priority") == "batch" {
		prio = PrioBatch
	}
	var deadline time.Duration
	if ms, err := strconv.Atoi(r.Header.Get("X-Deadline-Ms")); err == nil && ms > 0 {
		deadline = time.Duration(ms) * time.Millisecond
	}
	if ok, wait := in.L.Allow(tenant); !ok {
		in.R.mu.Lock()
		in.R.stats.RejectedRate++
		in.R.mu.Unlock()
		reject(w, http.StatusTooManyRequests, wait, "tenant rate limit exceeded")
		return
	}
	body, err := io.ReadAll(http.MaxBytesReader(w, r.Body, in.MaxBody))
	if err != nil {
		reject(w, http.StatusRequestEntityTooLarge, 0, "request body too large or unreadable")
		return
	}
	if strings.TrimSuffix(r.URL.Path, "/") == "/v1/chat/completions" {
		var imgErr error
		if body, imgErr = NormalizeImageInputs(r.Context(), body); imgErr != nil {
			reject(w, http.StatusBadRequest, 0, imgErr.Error())
			return
		}
	}
	var probe struct {
		Model    string `json:"model"`
		Messages []struct {
			Role    string          `json:"role"`
			Content json.RawMessage `json:"content"`
		} `json:"messages"`
	}
	if json.Unmarshal(body, &probe) != nil {
		reject(w, http.StatusBadRequest, 0, "body must be JSON")
		return
	}
	agentPin := strings.TrimSpace(r.Header.Get("X-AICF-Agent"))
	labelReq := strings.TrimSpace(r.Header.Get("X-AICF-Label"))
	if in.FallbackDefaultModel && agentPin == "" && labelReq == "" && probe.Model != "" {
		if resolved, fellBack := in.resolveFallbackModel(probe.Model); fellBack {
			if rewritten, ok := rewriteJSONModel(body, resolved); ok {
				body = rewritten
				probe.Model = resolved
				cleanResolved, _ := StripThinkingAlias(resolved)
				w.Header().Set("X-AICF-Model-Fallback", cleanResolved)
			}
		}
	}
	var thinkState *bool
	if p := strings.TrimSuffix(r.URL.Path, "/"); p == "/v1/chat/completions" || p == "/v1/responses" {
		rewritten, cleanModel, ts := ApplyThinkingControl(body, r.Header.Get("X-AICF-Thinking"))
		body = rewritten
		thinkState = ts
		if cleanModel != "" {
			probe.Model = cleanModel
		}
		if thinkState != nil {
			if *thinkState {
				w.Header().Set("X-AICF-Thinking-Mode", "on")
			} else {
				w.Header().Set("X-AICF-Thinking-Mode", "off")
			}
		}
	}

	session := r.Header.Get("X-Session-ID")
	if session == "" {
		session = sessionKey(tenant, probe.Messages)
	} else {
		session = tenant + "|" + session // a client-chosen id is only ever scoped to its own tenant
	}
	skip := ""
	maxAttempts := 2
	if agentPin != "" {
		maxAttempts = 1 // never fall back to another worker when pinned via X-AICF-Agent
	}
	for attempt := 0; attempt < maxAttempts; attempt++ { // one retry on another worker, only before any byte is sent
		rt, err := in.R.Acquire(Req{
			Model:    probe.Model,
			Agent:    agentPin,
			Label:    labelReq,
			Skip:     skip,
			Tenant:   tenant,
			Prio:     prio,
			Deadline: deadline,
			Session:  session,
		}, r.Context().Done())
		switch err {
		case nil:
		case ErrQueueFull:
			reject(w, http.StatusTooManyRequests, time.Second, "server busy: queue full")
			return
		case ErrWouldMiss:
			reject(w, http.StatusTooManyRequests, in.R.LastEstimate(), "estimated wait exceeds your deadline")
			return
		case ErrTenantQueueFull:
			reject(w, http.StatusTooManyRequests, time.Second, "too many waiting requests for this tenant")
			return
		case ErrPinnedAgentBusy:
			reject(w, http.StatusServiceUnavailable, time.Second, "pinned agent is busy")
			return
		case ErrNoAgent:
			reject(w, http.StatusServiceUnavailable, 5*time.Second, "pinned agent is offline or not routable")
			return
		case ErrWaitTimeout:
			if r.Context().Err() == nil {
				reject(w, http.StatusServiceUnavailable, 2*time.Second, "no capacity within the wait limit")
			}
			return
		default:
			reject(w, http.StatusServiceUnavailable, 5*time.Second, "no worker serves this model")
			return
		}
		granted := time.Now()
		done, retry := in.forward(w, r, rt, body, thinkState)
		in.R.Release(rt, tenant, !done, time.Since(granted))
		skip = rt.ID
		if done || !retry {
			return
		}
	}
	reject(w, http.StatusBadGateway, time.Second, "workers failed the request")
}

// forward proxies one attempt. done=true means a response was delivered (success or
// client-side end). retry=true means nothing was sent to the client yet.
func (in *Inference) forward(w http.ResponseWriter, r *http.Request, rt Route, body []byte, thinkState *bool) (done, retry bool) {
	req, err := http.NewRequestWithContext(r.Context(), http.MethodPost, rt.URL+r.URL.Path, bytes.NewReader(body))
	if err != nil {
		return false, true
	}
	req.Header.Set("Content-Type", "application/json")
	resp, err := in.Client.Do(req)
	if err != nil {
		if r.Context().Err() != nil {
			return true, false // client left
		}
		if answeredTooLate(err) {
			// No retry: the same long generation would only run, and run out of time, a second time.
			reject(w, http.StatusGatewayTimeout, 0, "the model did not start answering in time; ask for a shorter answer or use stream=true")
			return false, false
		}
		return false, true
	}
	defer resp.Body.Close()
	if resp.StatusCode >= 500 {
		io.Copy(io.Discard, io.LimitReader(resp.Body, 1<<16))
		return false, true
	}
	for k, v := range resp.Header {
		if k == "Content-Length" {
			continue
		}
		w.Header()[k] = v
	}
	w.Header().Set("X-AICF-Worker", rt.ID)
	w.Header().Set("X-AICF-Agent", rt.ID)
	ct := strings.ToLower(resp.Header.Get("Content-Type"))
	if strings.Contains(ct, "application/json") && strings.TrimSuffix(r.URL.Path, "/") == "/v1/chat/completions" {
		rawResp, rerr := io.ReadAll(resp.Body)
		if rerr != nil {
			return false, false
		}
		normResp := NormalizeOpenAIChatResponse(rawResp, thinkState)
		w.WriteHeader(resp.StatusCode)
		_, _ = w.Write(normResp)
		return true, false
	}
	w.WriteHeader(resp.StatusCode)
	fl, _ := w.(http.Flusher)
	buf := make([]byte, 8192)
	for {
		n, rerr := resp.Body.Read(buf)
		if n > 0 {
			if _, werr := w.Write(buf[:n]); werr != nil {
				return true, false
			}
			if fl != nil {
				fl.Flush()
			}
		}
		if rerr != nil {
			// A mid-stream upstream failure cannot be retried: bytes already reached the client.
			return rerr == io.EOF || r.Context().Err() != nil, false
		}
	}
}

// Metrics renders Prometheus text exposition for the data plane.
func (in *Inference) Metrics(w http.ResponseWriter, _ *http.Request) {
	inflight, queued, s := in.R.Snapshot()
	w.Header().Set("Content-Type", "text/plain; version=0.0.4")
	p := func(name, typ, help string, v any) {
		fmt.Fprintf(w, "# HELP %s %s\n# TYPE %s %s\n%s %v\n", name, help, name, typ, name, v)
	}
	p("aicf_inflight_requests", "gauge", "Requests currently on a worker", inflight)
	p("aicf_queued_requests", "gauge", "Requests waiting for a slot", queued)
	p("aicf_requests_total", "counter", "Inference requests received", s.Requests)
	p("aicf_served_total", "counter", "Requests completed", s.Served)
	p("aicf_failovers_total", "counter", "Attempts that failed on a worker", s.Failovers)
	fmt.Fprintf(w, "# TYPE aicf_rejected_total counter\n")
	fmt.Fprintf(w, "aicf_rejected_total{reason=\"queue_full\"} %d\n", s.RejectedQueueFull)
	fmt.Fprintf(w, "aicf_rejected_total{reason=\"tenant_queue_full\"} %d\n", s.RejectedTenantQueue)
	fmt.Fprintf(w, "aicf_rejected_total{reason=\"deadline\"} %d\n", s.RejectedDeadline)
	fmt.Fprintf(w, "aicf_rejected_total{reason=\"wait_timeout\"} %d\n", s.RejectedWait)
	fmt.Fprintf(w, "aicf_rejected_total{reason=\"no_worker\"} %d\n", s.RejectedNoWorker)
	fmt.Fprintf(w, "aicf_rejected_total{reason=\"rate_limit\"} %d\n", s.RejectedRate)
	p("aicf_queue_wait_seconds_total", "counter", "Total time served requests spent queued", float64(s.WaitNanosTotal)/1e9)
}

// sessionKey identifies a conversation without any client support: the tenant plus every
// message up to and including the first user message. Later turns repeat that prefix, so
// they map to the same key (and to the worker whose cache holds the prefix).
func sessionKey(tenant string, msgs []struct {
	Role    string          `json:"role"`
	Content json.RawMessage `json:"content"`
}) string {
	h := sha256.New()
	h.Write([]byte(tenant))
	seenUser := false
	for _, m := range msgs {
		h.Write([]byte{0})
		h.Write([]byte(m.Role))
		h.Write([]byte{0})
		h.Write(m.Content)
		if m.Role == "user" {
			seenUser = true
			break
		}
	}
	if !seenUser {
		return "" // nothing to anchor a conversation on
	}
	return hex.EncodeToString(h.Sum(nil)[:12])
}

// resolveFallbackModel checks whether any routable worker serves rawModel (ignoring thinking alias suffixes).
// If none matches and at least one routable worker is online, it returns the active default model name
// (preserving any :think/:no_think alias suffix) and fellBack=true.
func (in *Inference) resolveFallbackModel(rawModel string) (string, bool) {
	base, aliasOverride := StripThinkingAlias(rawModel)
	if base == "" {
		return rawModel, false
	}
	routes := in.R.reg.Routable()
	if len(routes) == 0 {
		return rawModel, false
	}
	defaultModel := ""
	for _, rt := range routes {
		if rt.Model == "" {
			continue
		}
		if rt.Model == base {
			return rawModel, false
		}
		low := strings.ToLower(rt.Model)
		if defaultModel == "" || (strings.Contains(strings.ToLower(defaultModel), "embed") && !strings.Contains(low, "embed")) {
			defaultModel = rt.Model
		}
	}
	if defaultModel == "" {
		return rawModel, false
	}
	if aliasOverride != nil {
		if *aliasOverride {
			return defaultModel + ":think", true
		}
		return defaultModel + ":no_think", true
	}
	return defaultModel, true
}

func rewriteJSONModel(body []byte, model string) ([]byte, bool) {
	var payload map[string]any
	if json.Unmarshal(body, &payload) != nil || payload == nil {
		return body, false
	}
	payload["model"] = model
	out, err := json.Marshal(payload)
	if err != nil {
		return body, false
	}
	return out, true
}
