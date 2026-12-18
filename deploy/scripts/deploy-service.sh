#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# FinTrade Atomic Service Deploy & Rollback Script (Used by GitHub Actions CD)
# Location on server: /home/dung/scripts/deploy-service.sh
#
# Usage:
#   ./deploy-service.sh be [--quant]   # Build -> Migrate -> Up -> Healthcheck
#   ./deploy-service.sh fe             # Build -> Up -> Healthcheck
#   ./deploy-service.sh rollback be|fe # Instant rollback to :rollback image
# ==============================================================================

APP_DIR="/home/dung/apps/fintrade"
LOCK_FILE="/tmp/fintrade-deploy.lock"
CADDY_URL="http://127.0.0.1:8080"

ACTION="${1:-}"
EXTRA_FLAG="${2:-}"

if [[ -z "${ACTION}" ]]; then
  echo "Usage: $0 {be [--quant] | fe | rollback be|fe}"
  exit 1
fi

# Serialize concurrent BE/FE deployments safely with flock
exec 200>"${LOCK_FILE}"
echo "[deploy] Waiting for deploy lock (${LOCK_FILE})..."
flock -w 300 200
echo "[deploy] Lock acquired. Action=${ACTION} Extra=${EXTRA_FLAG:-none} SHA=${GIT_SHA:-local}"

cd "${APP_DIR}"

wait_for_url() {
  local url="$1"
  local label="$2"
  local attempts="${3:-25}"
  for i in $(seq 1 "${attempts}"); do
    if curl -fsS --max-time 3 "${url}" >/dev/null 2>&1; then
      echo "[deploy] OK: ${label} is healthy (${url})"
      return 0
    fi
    sleep 2
  done
  echo "[deploy] ERROR: ${label} healthcheck failed after ${attempts} attempts (${url})"
  return 1
}

tag_rollback_image() {
  local service="$1"
  local container="$2"
  local img_ref
  # Prefer named image ref (.Config.Image) over raw digest (.Image) for Docker 29 containerd compatibility
  img_ref="$(docker inspect --format='{{.Config.Image}}' "${container}" 2>/dev/null || true)"
  if [[ -z "${img_ref}" ]] || ! docker image inspect "${img_ref}" >/dev/null 2>&1; then
    img_ref="$(docker inspect --format='{{.Image}}' "${container}" 2>/dev/null || true)"
  fi

  if [[ -n "${img_ref}" ]] && docker image inspect "${img_ref}" >/dev/null 2>&1; then
    if docker tag "${img_ref}" "fintrade-${service}:rollback" 2>/dev/null; then
      echo "[deploy] Saved rollback tag: fintrade-${service}:rollback -> ${img_ref}"
      return 0
    fi
  fi
  echo "[deploy] Notice: Skipped rollback tag (previous image not taggable locally)."
}

case "${ACTION}" in
  be)
    tag_rollback_image "be" "fintrade-be"

    echo "[deploy] Building fintrade-be..."
    docker compose build fintrade-be

    echo "[deploy] Running TypeORM migrations (migration:prod)..."
    docker compose run --rm --no-deps fintrade-be npm run migration:prod

    echo "[deploy] Recreating fintrade-be (zero-touch on infra containers)..."
    docker compose up -d --no-deps fintrade-be

    if ! wait_for_url "${CADDY_URL}/api/health" "fintrade-be" 30; then
      echo "[deploy] Showing last 60 lines of fintrade-be logs:"
      docker compose logs --tail=60 fintrade-be
      echo "[deploy] Hint: rollback with '/home/dung/scripts/deploy-service.sh rollback be'"
      exit 1
    fi

    # Optionally rebuild quant-worker if requested via --quant OR if container is already running and explicitly asked
    if [[ "${EXTRA_FLAG}" == "--quant" ]]; then
      echo "[deploy] Building & restarting quant-worker..."
      docker compose --profile quant build quant-worker
      docker compose --profile quant up -d --no-deps quant-worker
    fi

    docker image prune -f --filter "until=24h" >/dev/null 2>&1 || true
    docker compose ps
    ;;

  fe)
    tag_rollback_image "fe" "fintrade-fe"

    echo "[deploy] Building fintrade-fe (baking NEXT_PUBLIC_* from .env)..."
    docker compose build fintrade-fe

    echo "[deploy] Recreating fintrade-fe..."
    docker compose up -d --no-deps fintrade-fe

    if ! wait_for_url "${CADDY_URL}/" "fintrade-fe" 25; then
      echo "[deploy] Showing last 60 lines of fintrade-fe logs:"
      docker compose logs --tail=60 fintrade-fe
      echo "[deploy] Hint: rollback with '/home/dung/scripts/deploy-service.sh rollback fe'"
      exit 1
    fi

    docker image prune -f --filter "until=24h" >/dev/null 2>&1 || true
    docker compose ps
    ;;

  rollback)
    TARGET="${EXTRA_FLAG:-}"
    if [[ "${TARGET}" != "be" && "${TARGET}" != "fe" ]]; then
      echo "Usage: $0 rollback {be|fe}"
      exit 1
    fi
    ROLLBACK_IMG="fintrade-${TARGET}:rollback"
    COMPOSE_IMG="fintrade-fintrade-${TARGET}:latest"
    if ! docker image inspect "${ROLLBACK_IMG}" >/dev/null 2>&1; then
      echo "[deploy] ERROR: No rollback image found (${ROLLBACK_IMG})"
      exit 1
    fi
    echo "[deploy] Restoring ${ROLLBACK_IMG} -> ${COMPOSE_IMG}..."
    docker tag "${ROLLBACK_IMG}" "${COMPOSE_IMG}"
    docker compose up -d --no-deps --no-build "fintrade-${TARGET}"
    if [[ "${TARGET}" == "be" ]]; then
      wait_for_url "${CADDY_URL}/api/health" "fintrade-be (rollback)" 25
    else
      wait_for_url "${CADDY_URL}/" "fintrade-fe (rollback)" 25
    fi
    ;;

  *)
    echo "Unknown action: ${ACTION}. Expected: be, fe, or rollback."
    exit 1
    ;;
esac
