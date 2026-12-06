// site-gateway: the per-site control point workers register with (plan P2.2).
// Implemented: Register/Heartbeat over gRPC, in-memory registry, offline
// detection, operator pause directive, fleet page, optional mTLS. NOT implemented:
// NATS JetStream, PostgreSQL, leases.
package main

import (
	"flag"
	"log"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	pb "github.com/aicf/ai-compute-fabric/contracts/gen/go"
	"google.golang.org/grpc"
)

func main() {
	grpcAddr := flag.String("grpc", "127.0.0.1:7443", "gRPC listen address")
	httpAddr := flag.String("http", "127.0.0.1:8080", "HTTP/dashboard listen address")
	hbEvery := flag.Duration("heartbeat-interval", time.Second, "how often workers heartbeat (told to them at registration); raise it for a large fleet")
	offline := flag.Duration("offline-after", 0, "mark a worker offline after this long without heartbeat (0 = 3 x heartbeat-interval)")
	maxQueue := flag.Int("max-queue", 64, "requests allowed to wait for a slot")
	maxWait := flag.Duration("max-wait", 10*time.Second, "longest a request waits for a slot")
	upstreamTimeout := flag.Duration("upstream-timeout", DefaultUpstreamHeaderTimeout, "longest an engine may take to start answering (a non-streaming answer starts when it is complete)")
	defThink := flag.String("default-thinking", "model", "thinking when a request does not say: model (model's own default), off or on; only hybrid models are affected")
	fallbackDefaultModel := flag.Bool("fallback-default-model", false, "route requests naming an unknown/old model to the active default model instead of returning 503")
	rate := flag.Float64("tenant-rate", 0, "requests/s per tenant (0 = unlimited)")
	burst := flag.Int("tenant-burst", 20, "token bucket burst per tenant")
	fair := flag.Bool("fair", true, "weighted fair queuing per tenant (false = one shared FIFO)")
	perTenantQueue := flag.Int("tenant-queue", 0, "queue slots one tenant may use (0 = max-queue/4)")
	perTenantInflight := flag.Int("tenant-inflight", 0, "concurrent requests one tenant may run (0 = unlimited)")
	weightsFlag := flag.String("tenant-weights", "", "comma list tenant=weight, e.g. sales=3,ops=1")
	tenantsFile := flag.String("tenants-file", "", "JSON file with tenants and hashed API keys (enables API-key auth)")
	adminToken := flag.String("admin-token", os.Getenv("AICF_ADMIN_TOKEN"), "bearer token for /api/* (admin); required when listening beyond loopback")
	adminUser := flag.String("admin-user", os.Getenv("AICF_ADMIN_USER"), "admin username for Username+Password console login (default: admin)")
	adminPassword := flag.String("admin-password", os.Getenv("AICF_ADMIN_PASSWORD"), "admin password (>=12 chars, hashed with Argon2id in memory) for Username+Password console login")
	adminPasswordHash := flag.String("admin-password-hash", os.Getenv("AICF_ADMIN_PASSWORD_HASH"), "pre-computed argon2id$ password hash for the admin user")
	rolesFile := flag.String("roles-file", "", "JSON roles file (viewer/operator/admin, SHA-256 token hashes or Argon2id password hashes) for the admin API")
	studioURL := flag.String("studio-url", "", "AI Studio service (python -m studio), served at /api/studio/")
	agentsURL := flag.String("agents-url", "", "agent workflow view service (agents/dag_api.py), served read-only at /api/agents/")
	serverlessURL := flag.String("serverless-url", "", "serverless GPU/Python service (python -m serverless), served at /api/serverless/ (off when empty)")
	serverlessSecretFile := flag.String("serverless-secret-file", "", "file with the secret shared with the serverless service (X-Aicf-Proxy-Secret); required with --serverless-url")
	bestofnURL := flag.String("bestofn-url", "", "Best-of-N code generation service (python -m bestofn.service), served at /api/bestofn/")
	foundry3dEnabled := flag.Bool("foundry3d-enabled", false, "enable AICF 3D Asset Foundry proxy at /api/foundry3d/ (default false)")
	foundry3dURL := flag.String("foundry3d-url", "", "AICF 3D Foundry service (python -m foundry3d.service), served at /api/foundry3d/")
	foundry3dSecretFile := flag.String("foundry3d-secret-file", "", "shared secret file for foundry3d service (X-Aicf-Proxy-Secret)")
	foundry3dMaxInflight := flag.Int("foundry3d-max-inflight", 2, "max concurrent /api/foundry3d/ requests per tenant")
	flag.IntVar(&WorkerControlPort, "worker-control-port", 8099, "port of the worker-guard control API (worker-guard --listen) used by POST /api/cluster/topology; 0 = same as the worker engine_url")
	topologyFile := flag.String("topology-file", "", "JSON file to persist cluster topology state across restarts (default: <dir-of-tenants-file>/topology.json when -tenants-file is set)")
	auditPath := flag.String("audit-log", "", "append-only hash-chained audit log of admin actions")
	affinity := flag.Duration("affinity-patience", 300*time.Millisecond, "wait this long for the worker holding a conversation's cache (0 = off)")
	maxLease := flag.Duration("max-lease-ttl", 10*time.Minute, "longest TTL a lease may have; clients extend while the job runs")
	tlsCert := flag.String("tls-cert", "", "gateway server certificate (enables mTLS on the gRPC port)")
	tlsKey := flag.String("tls-key", "", "gateway server private key")
	tlsCA := flag.String("tls-client-ca", "", "CA that must have signed every worker certificate")
	httpTLSCert := flag.String("http-tls-cert", "", "HTTPS certificate for the HTTP/dashboard listener (production B2)")
	httpTLSKey := flag.String("http-tls-key", "", "HTTPS private key for the HTTP/dashboard listener (production B2)")
	allowSignup := flag.Bool("allow-signup", false, "allow public tenant registration via /api/serverless/v1/signup and /api/serverless/v1/auth/register (default false)")
	signupAutoApprove := flag.Bool("signup-auto-approve", false, "auto-approve public signups instead of placing them in pending state (demo/dev only)")
	vramSidecarFlag := flag.String("vram-sidecar-url", "", "GGUF facts service (python -m core.vram_sidecar), enables POST /api/v1/models/estimate-vram")
	flag.Parse()
	dt, err := ParseDefaultThinking(*defThink)
	if err != nil {
		log.Fatal(err)
	}
	DefaultThinking = dt
	if *topologyFile != "" {
		DefaultTopologyFile = *topologyFile
	} else if *tenantsFile != "" {
		DefaultTopologyFile = filepath.Join(filepath.Dir(*tenantsFile), "topology.json")
	}
	vramSidecar = NewSidecar(*vramSidecarFlag)
	offlineAfter, err := resolveOffline(*hbEvery, *offline)
	if err != nil {
		log.Fatalf("gateway: %v", err)
	}
	reg := NewRegistry(offlineAfter)
	lis, err := net.Listen("tcp", *grpcAddr)
	if err != nil {
		log.Fatal(err)
	}
	var opts []grpc.ServerOption
	if *tlsCert != "" {
		creds, err := ServerCreds(*tlsCert, *tlsKey, *tlsCA)
		if err != nil {
			log.Fatal("mTLS: ", err)
		}
		opts = append(opts, grpc.Creds(creds))
	} else if h, _, _ := net.SplitHostPort(*grpcAddr); h != "127.0.0.1" && h != "localhost" && h != "::1" {
		log.Print("WARNING: gRPC is listening beyond loopback without mTLS (--tls-cert/--tls-key/--tls-client-ca)")
	}
	s := grpc.NewServer(opts...)
	pb.RegisterFleetGatewayServer(s, &GRPC{Reg: reg, HeartbeatEvery: *hbEvery})
	leases := NewLeaseManager(reg, *maxLease)
	leases.StartSweeper(time.Second, nil)
	pb.RegisterLeaseServiceServer(s, leases)
	go func() { log.Fatal(s.Serve(lis)) }()
	log.Printf("site-gateway gRPC %s, http://%s", *grpcAddr, *httpAddr)
	fleet := NewFleet(reg)
	go fleet.Run(time.Second, nil)
	weights := map[string]float64{}
	for _, kv := range strings.Split(*weightsFlag, ",") {
		if p := strings.SplitN(kv, "=", 2); len(p) == 2 {
			if w, err := strconv.ParseFloat(p[1], 64); err == nil && w > 0 {
				weights[strings.TrimSpace(p[0])] = w
			}
		}
	}
	store, err := NewTenantStore(*tenantsFile)
	if err != nil {
		log.Fatal(err)
	}
	store.AllowSignup = *allowSignup
	store.SignupAutoApprove = *signupAutoApprove
	var policy func(string) (float64, int)
	if *tenantsFile != "" {
		policy = store.Policy
	}
	router := NewRouter(RouterConfig{Policy: policy, MaxQueue: *maxQueue, MaxWait: *maxWait, Fair: *fair, MaxQueuePerTenant: *perTenantQueue,
		MaxInflightTenant: *perTenantInflight, Weights: weights, AffinityPatience: *affinity}, reg)
	go router.Run(nil)
	if *tenantsFile != "" {
		lastCallFile := *tenantsFile + ".lastcall"
		if err := router.LoadLastCalls(lastCallFile); err != nil {
			log.Printf("last-call file %s ignored: %v", lastCallFile, err) // display data only: never blocks startup
		}
		go router.RunLastCallSaver(lastCallFile, 15*time.Second, nil)
	}
	auth := NewAuth(*adminToken)
	admUsername := strings.TrimSpace(*adminUser)
	if admUsername == "" {
		admUsername = "admin"
	}
	if strings.TrimSpace(*adminPasswordHash) != "" {
		if err := auth.SetUserPasswordHash(admUsername, admUsername+"@aicf.local", RoleAdmin, "", *adminPasswordHash); err != nil {
			log.Fatalf("--admin-password-hash: %v", err)
		}
	} else if *adminPassword != "" {
		if err := auth.SetUserPassword(admUsername, admUsername+"@aicf.local", RoleAdmin, "", *adminPassword); err != nil {
			log.Fatalf("--admin-password: %v", err)
		}
	}
	if *rolesFile != "" {
		if err := auth.LoadRoles(*rolesFile); err != nil {
			log.Fatal(err)
		}
	}
	var audit *AuditLog
	if *auditPath != "" {
		if audit, err = OpenAudit(*auditPath); err != nil {
			log.Fatal(err)
		}
	}
	if err := ValidateListenAuth(*httpAddr, auth); err != nil {
		log.Fatal(err)
	}
	inf := NewInference(router, NewLimiter(*rate, *burst))
	inf.FallbackDefaultModel = *fallbackDefaultModel
	inf.SetUpstreamHeaderTimeout(*upstreamTimeout)
	StartEngineContextProbe(inf.Client, router.reg)
	inf.Tenants, inf.AuthRequired = store, *tenantsFile != ""
	if !inf.AuthRequired {
		log.Print("WARNING: no --tenants-file: tenants are taken from the unauthenticated X-Tenant-ID header (dev mode)")
	}
	mux := http.NewServeMux()
	mux.Handle("/v1/", inf)
	mux.HandleFunc("/metrics", WrapRequireViewer(auth, inf.Metrics))
	var agents http.Handler
	if *agentsURL != "" {
		if agents, err = AgentsProxy(*agentsURL); err != nil {
			log.Fatal(err)
		}
	}
	var studio http.Handler
	if *studioURL != "" {
		if studio, err = StudioProxy(*studioURL, 64<<20); err != nil {
			log.Fatal(err)
		}
	}
	var bestofn http.Handler
	if *bestofnURL != "" {
		if bestofn, err = BestOfNProxy(*bestofnURL, 4<<20); err != nil {
			log.Fatal(err)
		}
	}
	var serverless http.Handler
	if *serverlessURL != "" {
		secret, serr := ReadSecretFile(*serverlessSecretFile)
		if serr != nil {
			log.Fatalf("--serverless-secret-file: %v", serr)
		}
		if serverless, err = ServerlessProxy(*serverlessURL, secret, MaxServerlessBody, leases); err != nil {
			log.Fatal(err)
		}
	}
	var foundry3d http.Handler
	if *foundry3dEnabled && *foundry3dURL != "" {
		fSecret, ferr := ReadSecretFile(*foundry3dSecretFile)
		if ferr != nil {
			log.Fatalf("-foundry3d-secret-file: %v", ferr)
		}
		if foundry3d, err = Foundry3DProxy(*foundry3dURL, fSecret, MaxFoundry3DBody, *foundry3dMaxInflight); err != nil {
			log.Fatal(err)
		}
	}
	mux.Handle("/", NewAPIFoundry3D(fleet, store, auth, audit, agents, studio, bestofn, serverless, foundry3d, router))
	httpSrv := newHTTPServer(*httpAddr, mux, defaultTimeouts)
	if *httpTLSCert != "" || *httpTLSKey != "" {
		log.Fatal(httpSrv.ListenAndServeTLS(*httpTLSCert, *httpTLSKey))
	}
	log.Fatal(httpSrv.ListenAndServe())
}
