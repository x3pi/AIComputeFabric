# AI Architect Web & Express BFF (`ai-architect/`)

Node.js / TypeScript Express BFF + Vite Vanilla JS / Three.js / Web-IFC 10-Stage Architectural CAD & BIM Studio.

For cross-stack architecture (Web ↔ Python Backend ↔ Blender OPTIX ↔ MCP), see [AI_ARCHITECT_ARCHITECTURE.md](../docs/AI_ARCHITECT_ARCHITECTURE.md).
For Python BIM/3D/Blender modules, see [ai-architect-backend/AGENTS.md](../ai-architect-backend/AGENTS.md).

---

## 1. Directory & Module Map

### Express BFF (`server.ts` + `server/`)
| File | Responsibility | Key Exports |
|---|---|---|
| `server.ts` | Thin Express entrypoint: COOP/COEP headers, body parsers, SQLite sync hook, route mounting, `/wasm` & `/assets`, Vite dev middleware / `dist/` static SPA fallback, graceful shutdown | `startServer()` (internal) |
| `server/config.ts` | Ports, `APP_ROOT` (parent of `server/`), `DATA_DIR` (`.data`), credit/topup constants (`TOPUP_CATALOG`, `FULL_PACKAGE_SPEC`), OTP & session TTLs, live-gateway flags | `PORT`, `IS_PROD`, `APP_ROOT`, `DATA_DIR`, `TOPUP_CATALOG`, `FULL_PACKAGE_SPEC` |
| `server/types.ts` | TypeScript interfaces for billing, OTP, sessions, holds, orders, and `AuthedRequest` | `AccountRecord`, `LedgerState`, `PaymentOrderRecord`, `TaskEstimate`, `AuthedRequest` |
| `server/billingStore.ts` | SQLite WAL + JSON disk persistence (`sqliteStore`, `projectRepo`), ledger/session/OTP maps, trash purge timer, validation/masking, 4-tier task cost classifier | `sqliteStore`, `projectRepo`, `ledger`, `sessions`, `otpChallenges`, `classifyArchitecturalTask`, `applyPaidOrder`, `startTrashPurgeTimer` |
| `server/authMiddleware.ts` | Cookie/Bearer auth guards, project owner resolution (`resolveProjectOwnerKey`), stage access policy (`evaluateStageAccess`), OTP rate limit & live dispatch, auto-Sovereign job chaining | `requireAuth`, `getOptionalAuthedAccount`, `resolveProjectOwnerKey`, `ensureCadFabricProjectOwnerRecord`, `evaluateStageAccess`, `registerAutoSovereignJobMeta`, `ensureAutoSovereignForBuildJob` |
| `server/adminAccess.ts` | Admin token / localhost timing header guard | `isAdminRequest` |
| `server/sqliteStore.ts` | `node:sqlite` WAL store for accounts, orders, sessions, OTPs, project ownership, trash | `SqliteStore`, `SqliteStats` |
| `server/projectRepository.ts` | Per-owner project CRUD, snapshots, duplicate, 7-day soft-delete trash & restore | `ProjectRepository`, `TRASH_RETENTION_MS`, `StoredProjectMeta` |
| `server/cadfabricRpc.ts` | Dual-mode Python backend client: remote HTTP (`AI_ARCHITECT_BACKEND_URL`) or local stdio `aa_rpc_worker` pool + async job/SSE tracker | `cadfabricRpc`, `AsyncJobRecord`, `RpcPoolStats` |
| `server/cadfabricAdapter.ts` | Project discovery on `CADFABRIC_RUNTIME_ROOT`, asset path safety, WebP thumbnail cache, `buildCadFabricPresentationBundle` (2,543 lines; bundle builder at L2225) | `discoverCadFabricProjects`, `resolveProjectDir`, `resolveProjectAssetPath`, `buildCadFabricPresentationBundle`, `getOrCreateWebpThumb`, `sanitizePublicAiSynthesis` |

#### Route Modules (`server/routes/`)
| Module | URL Prefix / Endpoints |
|---|---|
| `server/routes/systemRoutes.ts` | `/api/system/health`, `/api/system/workers`, `/api/billing/policy`, `/api/stages/:stageId/authorize`, `/api/stages/:stageId` |
| `server/routes/authRoutes.ts` | `/api/auth/otp/request`, `/api/auth/otp/resend`, `/api/auth/otp/verify`, `/api/auth/logout` |
| `server/routes/billingRoutes.ts` | `/api/billing/me`, `/api/billing/tasks/{estimate,hold,commit,release}`, `/api/billing/orders`, `/api/billing/orders/:orderId/{status,demo-confirm}`, `/api/billing/webhook`, `/api/billing/sepay-webhook` |
| `server/routes/aiArchitectRoutes.ts` | `/api/ai/architect/{exterior-2d,exterior-3d,jobs}`, `/api/ai/architect/stages/:stageId/run` |
| `server/routes/cadfabricLegacyRoutes.ts` | Ownership middleware `/api/cadfabric/projects/:projectId`; `/api/cadfabric/projects`, `/bundle`, `/asset`, `/thumb`, `/presenter-session`, `/import-dxf`, `/decoupled-manifest`, `/fast-render` |
| `server/routes/projectsRoutes.ts` | `/api/projects`, `/api/projects/trash`, `/api/projects/trash/:trashId/restore`, `/api/projects/:projectCode`, `/state`, `/duplicate`, `/revisions`, `DELETE` |
| `server/routes/cadfabricV2Routes.ts` | Ownership middleware `/api/cadfabric/v2/projects/:projectId`; `/references/*`, `/feasibility/decide`, `/spec/mutate`, `/budget/simulate`, `/floorplan`, `/bim-params`, `/interior/*`, `/archviz/render`, `/gauntlet/*`, `/sovereign/refine`, `/structure`, `/mep/*`, `/boq/*`, `/approvals`, `/sync`, `/handover/*`, `/video/export`, `/package.zip`, `/revisions/*`, `/locks`, `/bim-cad/*`, `/chat-edit`, `/bim-families`, `/spatial/*`, `/parametric/{louver,smart-roof}`, `/generate/*`, `/refine-to-image`, `/history/*` (incl. `/diff`), `/tx/*`, `/jobs/:jobId`, `/jobs/:jobId/stream` |

### Frontend (`src/`)
| Directory | Responsibility & Key Files |
|---|---|
| `src/main.js` | Bootstraps homepage layout, `ShowcaseAnimationController`, chat, interactions, lazy-loads `workspaceController.js` |
| `src/config/appMode.js` | Runtime live vs mock backend mode (`APP_CONFIG`, `isLiveBackendMode`) |
| `src/state/store.js` | Central reactive `architectStore` (5,850 lines): undo/redo (L656), CadFabric sync (L1013), `applyCadFabricBundle` (L1422), billing/auth chat cards (L3831–4334), NL prompt submit (L4425–4943) |
| `src/services/` | `apiClient.js` (`RestApiClient`), `platformServices.js` (`aiService`, `uploadService`, credit helpers), `mockBackendService.js` |
| `src/cadfabric/` | `cadfabricService.js` (HTTP/SSE client), `cadfabricPresenter.js`, `cadfabricCommandMapper.js`, `glbOptimizer.js` (`loadOptimizedCadFabricGlb`, clipping, X-ray) |
| `src/studio/` | `house3DEngine.js` (Three.js 5,216L; Stage 03 HUD L3800, camera L4540, walkthrough L4615, measure L4667), `decoupledAssetInstancer.js` (`DecoupledAssetInstancer`), `openBimIfcViewer.js` (`web-ifc`), `blueprint3dMeshFactory.js`, `materialLibrary.js`, `stage3BudgetHud.js`, `studioToolbar.js`, `walkthroughController.js`, `walkProfile.js`, `penAnnotationLayer.js` |
| `src/floorplan/` | `planarGraphEngine.js` (`buildPlanarGraphFromWalls`, `reconcileRoomsFromPlanarFaces`), `floorplanModel.js`, `floorplanIso3DEngine.js`, `floorplanExporter.js` (SVG/DXF/PDF), `floorplanStudioController.js` (4,120L; SVG L1754, CAD export L2671, pointer drag L2729) |
| `src/cad/` | `cadCommandPlanner.js`, `cadGeometryEngine.js` (`CAD_LAYERS`, `CadGeometryEngine`), `cadToolRegistry.js` (`CAD_TOOLS`, `STAGE_CAD_CONFIG`), `cadWorkspaceController.js` |
| `src/ui/` | `appLayout.js`, `chatController.js`, `interactionsController.js`, `historyTimelinePanel.js` (1-click AI rollback bar & timeline cards), `workspaceController.js` (6,410L: event delegation L2748, Stage 01 customizer L3601, toolbar L4314, Stages 01–10 handlers L4540–5952, drag L6012), `stages/renderDesigningOverlay.js`, `stages/renderStage01To05.js`, `stages/renderStage06To10.js`, `assetAutoFit.js`, `icons.js` |
| `src/animation/` | `showcaseController.js` (`ShowcaseAnimationController`), `aiStageRunner.js` (`aiStageRunner`), `aiDrawingCanvas.js` |
| `src/data/` | `designTemplateLibrary.js`, `houseTemplates.js`, `stagesData.js`, `workflowStages.js`, `walkthroughProfile.json` |
| `src/workers/` | `facadeAnalyzer.worker.js` (off-main-thread image analysis Web Worker) |
| `src/styles/` | `main.css` (`@import` manifest) importing ordered partials `sections/01-base-and-homepage.css` through `sections/08-stage04-floorplan-and-stage02-toolbar.css` |

---

## 2. Critical Engineering Invariants

1. **Explicit `.ts` Extensions in `server/`**: `tsconfig.server.json` uses `"allowImportingTsExtensions": true` + `"noEmit": true` (`tsx` runtime). Every relative import inside `server.ts` and `server/**` MUST use `.ts` (e.g. `'../billingStore.ts'`).
2. **`APP_ROOT` Path Resolution**: `server/config.ts` resolves `APP_ROOT` as `path.resolve(dirname, '..')` so `DATA_DIR` always points to `ai-architect/.data`, never `ai-architect/server/.data`.
3. **Cross-Origin Isolation (COOP/COEP) & `web-ifc.wasm`**: `server.ts` sets `Cross-Origin-Opener-Policy: same-origin` and `Cross-Origin-Embedder-Policy: require-corp` globally, and serves `/wasm/web-ifc.wasm` with `application/wasm` + `Cross-Origin-Resource-Policy: same-origin`. `vite.config.ts` copies `src/assets` and `public/wasm/web-ifc.wasm` into `dist/` on build.
4. **SQLite WAL Sync**: `server.ts` runs `syncMemoryFromSqliteIfChanged()` before `/api/{auth,billing,projects,ai/architect,cadfabric}` routes so external SQLite updates stay coherent with in-memory maps.
5. **Strict Per-User Isolation & Safe File Paths**: Ownership middlewares on `/api/cadfabric/projects/:projectId` and `/api/cadfabric/v2/projects/:projectId` MUST be registered before route handlers in `cadfabricLegacyRoutes.ts` and `cadfabricV2Routes.ts`. Image paths passed to `/api/cadfabric/v2/generate/*` and `/refine-to-image` are gated by `resolveSafeHttpImagePath()`.
6. **CSS Cascade Order**: Never reorder `@import` lines in `src/styles/main.css`; edit the corresponding section file under `src/styles/sections/`.
7. **Model-Agnostic UI**: Never hardcode transient model IDs in UI or Express BFF; backend model resolution is owned by `ai-architect-backend/model_registry.py`.

---

## 3. Verification Commands

```bash
cd ai-architect

# Full check (TypeScript client + server typecheck, unit tests, production Vite build)
npm run check

# Individual steps
npm run lint          # tsc --noEmit && tsc -p tsconfig.server.json --noEmit
npm test              # node --test tests/*.mjs && tsx --test server/*.test.ts
npm run build         # vite build (outputs dist/, sourcemap disabled)

# Live HTTP smoke test against a running server
node scripts/smoke_server_api.mjs http://127.0.0.1:3000
```
