#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# FinTrade Safe Deploy Script — /home/dung/scripts/deploy-fintrade.sh
# Usage:
#   ./deploy-fintrade.sh           # Deploy BE + FE
#   ./deploy-fintrade.sh --quant   # Deploy BE + FE + Python Quant Worker
# ==============================================================================

APP_DIR="/home/dung/apps/fintrade"
ENABLE_QUANT=false

if [[ "${1:-}" == "--quant" ]]; then
  ENABLE_QUANT=true
fi

echo "[1/5] Pulling latest git commits..."
if [[ -d "${APP_DIR}/fintrade-be/.git" ]]; then
  git -C "${APP_DIR}/fintrade-be" pull --ff-only
fi
if [[ -d "${APP_DIR}/fintrade-fe/.git" ]]; then
  git -C "${APP_DIR}/fintrade-fe" pull --ff-only
fi

cd "${APP_DIR}"

echo "[2/5] Building production Docker images..."
if [[ "${ENABLE_QUANT}" == true ]]; then
  docker compose --profile quant build fintrade-be fintrade-fe quant-worker
else
  docker compose build fintrade-be fintrade-fe
fi

echo "[3/5] Running database migrations (idempotent)..."
docker compose run --rm --no-deps fintrade-be npm run migration:prod

echo "[4/5] Starting updated containers..."
if [[ "${ENABLE_QUANT}" == true ]]; then
  docker compose --profile quant up -d --remove-orphans
else
  docker compose up -d fintrade-be fintrade-fe
fi

echo "[5/5] Verifying health through local Caddy gateway..."
for i in $(seq 1 20); do
  if curl -fsS http://127.0.0.1:8080/api/health >/dev/null 2>&1; then
    echo "SUCCESS: FinTrade Backend is healthy!"
    docker compose ps
    exit 0
  fi
  sleep 2
done

echo "ERROR: Healthcheck timed out! Check logs with: docker compose logs --tail=80 fintrade-be"
exit 1
