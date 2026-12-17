# AI Architect Web & Express BFF

Web frontend (Vanilla JS, Three.js, `web-ifc`, Vite 8, Tailwind CSS v4) and Express BFF (`server.ts`) for the **AI Architect** 10-stage architectural CAD, OpenBIM, and 3D design platform.

- Architecture & AI Agent Guide: [AGENTS.md](./AGENTS.md)
- Cross-Stack System Architecture: [AI_ARCHITECT_ARCHITECTURE.md](../docs/AI_ARCHITECT_ARCHITECTURE.md)
- Python BIM/Blender Backend: [../ai-architect-backend/README.md](../ai-architect-backend/README.md)

## Prerequisites

- **Node.js >= 22** (uses built-in `node:sqlite` and `node --test`)
- **Python Backend** (`../ai-architect-backend`) via either:
  - Remote multi-worker HTTP service (`AI_ARCHITECT_BACKEND_URL=http://127.0.0.1:8100`), or
  - Local spawned `aa_rpc_worker` stdio subprocess pool (default when `AI_ARCHITECT_BACKEND_URL` is unset).

## Quick Start

```bash
cd ai-architect
npm install
cp .env.example .env   # Configure PORT, backend URL/token, optional OTP/payment keys

# Development (Express + Vite HMR middleware on :3000)
npm run dev

# Production build & run
npm run build
npm start
```

## Available Scripts

| Command | Description |
|---|---|
| `npm run dev` | Run Express BFF + Vite dev middleware (`tsx server.ts`) |
| `npm start` | Run production server serving `dist/` (`NODE_ENV=production tsx server.ts`) |
| `npm run build` | Build production frontend bundle to `dist/` (copies `src/assets` & `public/wasm/web-ifc.wasm`) |
| `npm run lint` | TypeScript check for both frontend (`tsconfig.json`) and server (`tsconfig.server.json`) |
| `npm test` | Run frontend geometry/3D tests (`tests/*.mjs`) and server repository tests (`server/*.test.ts`) |
| `npm run check` | Run `npm run lint && npm test && npm run build` |

## Key Environment Variables (`.env.example`)

- `PORT` (default `3000`), `NODE_ENV` (`development` | `production`)
- `AI_ARCHITECT_BACKEND_URL` / `AI_ARCHITECT_BACKEND_TOKEN`: Connect to `ai-architect-backend` HTTP service (`:8100`); leave empty to spawn local stdio workers
- `AI_ARCHITECT_BACKEND_DIR`, `AI_ARCHITECT_PYTHON`, `AI_ARCHITECT_FAST_WORKERS`, `AI_ARCHITECT_HEAVY_WORKERS`, `AI_ARCHITECT_MAX_QUEUE_SIZE`
- `CADFABRIC_RUNTIME_ROOT`: Runtime BIM project workspace root (default `.data/projects`)
- `OTP_PROVIDER_API_KEY`, `OTP_PROVIDER_ENDPOINT`, `PAYMENT_GATEWAY_API_KEY`, `PAYMENT_WEBHOOK_SECRET`, `SEPAY_WEBHOOK_API_KEY`: Optional live OTP & VietQR/SePay payment webhooks (defaults to local demo mode when unset)

## Project Structure

- `server.ts` — Thin Express entrypoint (security/COOP/COEP headers, route mounting, Vite/static serving)
- `server/` — Config, SQLite WAL store, project repository, auth/billing, RPC client, bundle adapter, and domain `routes/*.ts`
- `src/` — Three.js 3D & floorplan engines, `web-ifc` viewer, reactive store, 10-stage UI controllers, and modular CSS (`src/styles/sections/`)
- `tests/` & `server/*.test.ts` — Node test suites (`PlanarGraphEngine`, `DecoupledAssetInstancer`, `ProjectRepository`)
- `Dockerfile` — Multi-stage production container build (deletes `.map` files in `dist/`)
