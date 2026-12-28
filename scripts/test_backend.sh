#!/bin/sh
# Run the backend test groups in parallel, each with its own database.
cd "$(dirname "$0")/../backend" || exit 1
py="${PYTHON:-.venv/bin/python}"
out="$(mktemp -d)"
for g in units ingestion access agent; do
  ( TEST_GROUP=$g "$py" -m pytest -q -x --no-header "tests/test_$g.py" "$@" >"$out/$g" 2>&1; echo $? >"$out/$g.rc" ) &
done
wait
rc=0
for g in units ingestion access agent; do
  echo "== $g"; tail -n "${LINES_SHOWN:-40}" "$out/$g"
  [ "$(cat "$out/$g.rc")" = 0 ] || rc=1
done
rm -r "$out"
exit $rc
