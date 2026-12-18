#!/usr/bin/env bash
set -euo pipefail

# Weekly safe cleanup of dangling images & old build cache (> 7 days) to protect NVMe SSD
# Cron example (Sunday 04:00):
#   0 4 * * 0 /home/dung/scripts/docker-prune.sh >> /home/dung/backups/prune.log 2>&1

echo "[$(date -Is)] Pruning dangling Docker images and stale build cache..."
docker image prune -f --filter "until=168h"
docker builder prune -f --filter "until=168h"
df -h /
