#!/bin/sh
# Check that a clean configuration with only a key added keeps AI answers off. No model request is made.
# Needs the image and a running database: docker compose up -d --wait
set -eu
cd "$(dirname "$0")/.."
status() {
  env -i PATH="$PATH" HOME="$HOME" POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-}" \
    COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-claimgraph}" CLAIMGRAPH_TAG="${CLAIMGRAPH_TAG:-local}" "$@" \
    docker compose --env-file .env.example -f compose.yaml run --rm -T --no-deps app python -c "
from claimgraph import runs
from claimgraph.config import get_settings
from claimgraph.db import close, connect
s = get_settings()
with connect() as c:
    print(s.llm_configured, runs.ai_status(c)['available'], s.session_runs_per_day, s.global_runs_per_day, s.run_workers)
close()"
}
want() { [ "$2" = "$3" ] && echo "ok    $1: $2" || { echo "FAIL  $1: got '$2', want '$3'" >&2; exit 1; }; }
want "clean start (configured, AI on, limits)" "$(status)" "False False 5 10 1"
want "key added, not switched on" "$(status ANTHROPIC_API_KEY=placeholder-not-a-key)" "True False 5 10 1"
want "key added and switched on" "$(status ANTHROPIC_API_KEY=placeholder-not-a-key CLAIMGRAPH_AI_ENABLED=true)" "True True 5 10 1"
