#!/bin/sh
# Replace the database with a backup. Stops the app and worker while it runs.
#   scripts/restore.sh <file.dump> --yes
set -eu
[ $# -eq 2 ] && [ "$2" = "--yes" ] && [ -f "$1" ] || {
  echo "usage: $0 <file.dump> --yes   (replaces all current data)" >&2; exit 2; }
docker compose exec -T db pg_restore --list < "$1" > /dev/null
docker compose stop app worker
docker compose exec -T db psql -q -U claimgraph -d postgres -v ON_ERROR_STOP=1 \
  -c "DROP DATABASE IF EXISTS claimgraph WITH (FORCE)" -c "CREATE DATABASE claimgraph"
docker compose exec -T db pg_restore -U claimgraph -d claimgraph --exit-on-error < "$1"
docker compose up -d --wait app worker
echo "restored $1"
