#!/bin/sh
# Back up everything ClaimGraph stores: files, text, vectors, answers, sessions.
#   scripts/backup.sh [directory]      honours COMPOSE_PROJECT_NAME
set -eu
umask 077
dir="${1:-backups}"
mkdir -p "$dir"
out="$dir/claimgraph-$(date -u +%Y%m%dT%H%M%SZ).dump"
docker compose exec -T db pg_dump -U claimgraph -d claimgraph -Fc > "$out.part"
docker compose exec -T db pg_restore --list < "$out.part" > /dev/null
mv "$out.part" "$out"
echo "$out"
