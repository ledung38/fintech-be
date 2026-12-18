#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# Automated PostgreSQL Backup — /home/dung/scripts/backup-postgres.sh
# Cron example (03:00 daily):
#   0 3 * * * /home/dung/scripts/backup-postgres.sh >> /home/dung/backups/backup.log 2>&1
# ==============================================================================

BACKUP_DIR="/home/dung/backups/postgres"
RETENTION_DAYS=14
CONTAINER_NAME="fintrade-pg"
INFRA_ENV="/home/dung/infra/.env"

mkdir -p "${BACKUP_DIR}"
chmod 700 "${BACKUP_DIR}"

# Load DB_USERNAME & DB_NAME from infra .env
if [[ -f "${INFRA_ENV}" ]]; then
  # shellcheck disable=SC1090
  source <(grep -E '^(DB_USERNAME|DB_NAME)=' "${INFRA_ENV}")
fi

DB_USER="${DB_USERNAME:-postgres}"
DB_TARGET="${DB_NAME:-fintrade_db}"
TIMESTAMP="$(date -u +%Y%m%d_%H%M%S)"
OUT_FILE="${BACKUP_DIR}/${DB_TARGET}_${TIMESTAMP}.sql.gz"

echo "[$(date -Is)] Starting backup for ${DB_TARGET}..."
docker exec "${CONTAINER_NAME}" pg_dump -U "${DB_USER}" -d "${DB_TARGET}" --no-owner --no-acl \
  | gzip -9 > "${OUT_FILE}"

chmod 600 "${OUT_FILE}"

# Prune backups older than RETENTION_DAYS
find "${BACKUP_DIR}" -type f -name "*.sql.gz" -mtime +"${RETENTION_DAYS}" -delete

echo "[$(date -Is)] Backup completed: ${OUT_FILE} ($(du -h "${OUT_FILE}" | cut -f1))"
