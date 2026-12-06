#!/usr/bin/env bash
# Upgrade both Linux (pc-001) and Windows (pc-win-01) from llama.cpp b11913 -> staged b13023
# and switch the merged 2-GPU group (RTX 3060 + RTX 5070) to Qwen4-35B-A3B-Uncensored-Q4_K_M.gguf.
#
# Presets:
#   default (--balanced): -ncmoe 6, tensor_split=50,50 (~900-960 MiB free/GPU at 98k ctx q8_0, vision on CPU)
#   --mtp               : -ncmoe 8 + MTP draft head on CUDA0, tensor_split=48,52 (~2x decode speedup over RPC)
#
# Usage:
#   WIN_PASS='...' deploy/demo/apply_qwen4_merged.sh                     # safe (refuses if requests inflight)
#   WIN_PASS='...' deploy/demo/apply_qwen4_merged.sh --force             # switch immediately (balanced preset)
#   WIN_PASS='...' deploy/demo/apply_qwen4_merged.sh --force --mtp       # switch immediately (MTP turbo preset)
set -euo pipefail

FORCE=0
PRESET="balanced"
for arg in "$@"; do
  case "$arg" in
    --force) FORCE=1 ;;
    --mtp) PRESET="mtp" ;;
    --balanced) PRESET="balanced" ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

GW="${GW:-http://127.0.0.1:18080}"
TOKEN="${AICF_ADMIN_TOKEN:-demo-admin-token}"
MODEL="${MODEL:-Qwen4-35B-A3B-Uncensored-Q4_K_M.gguf}"
# Note: /api/cluster/topology takes primary-first (pc-001 RTX 3060, pc-win-01 RTX 5070)
# and automatically reorders to RPC0,CUDA0 for llama-server.
if [[ "$PRESET" == "mtp" ]]; then
  SPLIT="${SPLIT:-50,50}"
  FLAGS_SRC="/mnt/Data/aicf-3node/vision/qwen4.flags.mtp"
else
  SPLIT="${SPLIT:-50,50}"
  FLAGS_SRC="/mnt/Data/aicf-3node/vision/qwen4.flags.balanced"
fi
KV="${KV:-q8_0}"
WIN_HOST="${WIN_HOST:-10.42.0.225}"
WIN_USER="${WIN_USER:-fios02}"
WIN_PASS="${WIN_PASS:-}"

# 1. Check active traffic unless --force
if [[ "$FORCE" -eq 0 ]]; then
  INFLIGHT="$(curl -sf -H "Authorization: Bearer $TOKEN" "$GW/api/usage" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("inflight",0)+d.get("queued",0))' 2>/dev/null || echo 0)"
  if [[ "$INFLIGHT" -gt 0 ]]; then
    echo "ERROR: $INFLIGHT request(s) currently inflight/queued on $GW. Wait until idle or re-run with --force." >&2
    exit 1
  fi
fi

# 2. Select preset flags
cp -f "$FLAGS_SRC" /mnt/Data/aicf-3node/vision/qwen4.flags
echo "[0/3] Active Qwen4 preset: $PRESET (SPLIT=$SPLIT, KV=$KV)"
echo "      flags: $(cat /mnt/Data/aicf-3node/vision/qwen4.flags)"

# 3. Upgrade Windows RPC node (C:\aicf\llama -> C:\aicf\llama-b13023) if not already on b13023
SSH_CMD=(ssh -o StrictHostKeyChecking=no -o ConnectTimeout=10 "${WIN_USER}@${WIN_HOST}")
if [[ -n "$WIN_PASS" ]]; then
  SSH_CMD=(sshpass -p "$WIN_PASS" "${SSH_CMD[@]}")
fi

WIN_VER="$("${SSH_CMD[@]}" 'C:\aicf\llama\llama-server.exe --version' 2>&1 || true)"
if [[ "$WIN_VER" != *"13023"* ]]; then
  echo "[1/3] Upgrading Windows node $WIN_HOST C:\\aicf\\llama -> b13023..."
  "${SSH_CMD[@]}" 'powershell -NoProfile -Command "Stop-Service AICFWorkerGuard -Force -ErrorAction SilentlyContinue; Start-Sleep 2; Get-Process ggml-rpc-server,llama-server -ErrorAction SilentlyContinue | Stop-Process -Force; Start-Sleep 1; if (-not (Test-Path C:\aicf\llama-b11913-bak)) { Rename-Item C:\aicf\llama C:\aicf\llama-b11913-bak } else { Remove-Item C:\aicf\llama -Recurse -Force }; Copy-Item C:\aicf\llama-b13023 C:\aicf\llama -Recurse -Force; Start-Service AICFWorkerGuard; & C:\aicf\llama\llama-server.exe --version"'
else
  echo "[1/3] Windows node $WIN_HOST already on b13023."
fi

# 4. Enable b13023 in Linux llama-server-vision wrapper
echo "[2/3] Enabling b13023 in Linux llama-server-vision wrapper..."
touch /mnt/Data/aicf-3node/use-b13023

# Wait for both workers online
for _ in $(seq 1 60); do
  curl -sf -H "Authorization: Bearer $TOKEN" "$GW/api/cluster/topology" | python3 -c 'import json,sys
w=json.load(sys.stdin)["workers"]; sys.exit(0 if {"pc-001","pc-win-01"} <= set(w) and all(v["online"] for v in w.values()) else 1)' && break
  sleep 3
done

# 5. Switch merged group via gateway API
echo "[3/3] Switching merged 2-GPU group to $MODEL (tensor_split=$SPLIT, kv_type=$KV)..."
curl -sf -m 900 -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" "$GW/api/cluster/topology" \
  -d "{\"mode\":\"merged\",\"model\":\"$MODEL\",\"primary_worker_id\":\"pc-001\",\"rpc_worker_ids\":[\"pc-win-01\"],\"tensor_split\":\"$SPLIT\",\"kv_type\":\"$KV\",\"rpc_port\":50052}" \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("error") or ("ready", [(g["id"], g["model"], g["tensor_split"]) for g in d["groups"]]))'
