#!/bin/sh
# Check the running stack: routing, hardening, persistence, backup and restore.
# Use a disposable stack: it restarts services and replaces the database with its own backup.
set -eu
cd "$(dirname "$0")/.."
base="http://127.0.0.1:${CLAIMGRAPH_PORT:-58280}"
path="${CLAIMGRAPH_BASE_PATH:-/claimgraph}"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
ok() { echo "ok    $1"; }
fail() { echo "FAIL  $1" >&2; exit 1; }
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }
api() { curl -fsS -b "$tmp/jar" -c "$tmp/jar" -H 'X-ClaimGraph: 1' "$@"; }

[ "$(code "$base$path/health")" = 200 ] && [ "$(code "$base$path/ready")" = 200 ] || fail "health and readiness"
ok "health and readiness"
[ "$(code "$base$path")" = 308 ] && [ "$(code "$base$path/")" = 200 ] || fail "base path"
curl -fsS "$base$path/" | grep -q "<base href=\"$path/\">" || fail "base href"
[ "$(code "$base/")" = 404 ] && [ "$(code "$base/api/session")" = 404 ] || fail "nothing outside $path"
ok "served only under $path/"
for s in app worker; do
  [ "$(docker compose exec -T $s id -u)" = 10001 ] || fail "$s is non-root"
  docker compose exec -T $s sh -c 'touch /app/x 2>/dev/null' && fail "$s root filesystem is read-only"
done
ok "app and worker run as uid 10001 on a read-only filesystem"
db="$(docker compose ps -q db)"
[ "$(docker inspect -f '{{range $p, $b := .NetworkSettings.Ports}}{{if $b}}published{{end}}{{end}}' "$db")" = "" ] || fail "database port is private"
docker compose exec -T worker python -c "import socket; socket.create_connection(('1.1.1.1', 443), 3)" 2>/dev/null && fail "worker has no internet access"
ok "database port is not published; worker has no internet access"

api "$base$path/api/session" > /dev/null
cid="$(api -H 'Content-Type: application/json' -d '{"name":"Persistence check"}' "$base$path/api/collections" | sed 's/.*"id":"\([^"]*\)".*/\1/')"
printf 'The marker word is quasar.\n' > "$tmp/a.txt"
api -F "file=@$tmp/a.txt" "$base$path/api/collections/$cid/documents" > /dev/null
i=0
until api "$base$path/api/collections/$cid/documents" | grep -q '"status":"ready"'; do
  i=$((i + 1)); [ $i -lt 60 ] || fail "ingestion"; sleep 1
done
find_marker() { api -H 'Content-Type: application/json' -d '{"query":"marker word"}' "$base$path/api/collections/$cid/search" | grep -q quasar; }
find_marker || fail "search"
ok "upload, ingestion and search"
[ "$(head -c 9000000 /dev/zero | code -b "$tmp/jar" -H 'X-ClaimGraph: 1' -F 'file=@-;filename=b.txt' "$base$path/api/collections/$cid/documents")" = 413 ] || fail "upload limit"
ok "oversized upload refused"
docker compose restart db app worker > /dev/null 2>&1
docker compose up -d --wait app worker > /dev/null 2>&1
find_marker || fail "data after restart"
ok "session, documents and index survive a restart"
dump="$(scripts/backup.sh "$tmp" | tail -1)"
api -X DELETE "$base$path/api/collections/$cid" > /dev/null
find_marker 2> /dev/null && fail "deletion"
scripts/restore.sh "$dump" --yes > /dev/null 2>&1
find_marker || fail "data after restore"
ok "backup and restore"
api -X DELETE "$base$path/api/session" > /dev/null
ok "all checks passed"
