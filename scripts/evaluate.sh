#!/bin/sh
# Run eval/run.py inside the running stack. Never overwrites an existing result file.
#   scripts/evaluate.sh <new-result-name> answers|retrieval dev|heldout [--only d01] [--resume]
set -eu
cd "$(dirname "$0")/.."
[ $# -ge 3 ] || { sed -n '2,3p' "$0" >&2; exit 2; }
name="$1"; shift
case " $* " in
  *" --resume "*) ;;
  *) [ ! -e "eval/results/$name.json" ] || { echo "eval/results/$name.json exists. Choose another name." >&2; exit 1; } ;;
esac
docker compose run --rm -T --no-deps --user "$(id -u)" -v "$PWD/eval:/app/eval" -e PYTHONDONTWRITEBYTECODE=1 \
  app python /app/eval/run.py "$@" --parallel 1 --out "$name" --url "http://app:8080${CLAIMGRAPH_BASE_PATH:-/claimgraph}"
