#!/usr/bin/env bash
# Start gateway + 3 shard services.
# Assumes the index is already built — run 'make index' first if needed.
# Kills any stale processes on the ports before starting.
set -euo pipefail

VENV_PY="./.venv/bin/python"
if [ ! -x "$VENV_PY" ]; then
  echo "ERROR: .venv not found. Run: make install"
  exit 1
fi

if [ ! -f "var/index_shard_0.sqlite3" ]; then
  echo "ERROR: index not found at var/index_shard_0.sqlite3"
  echo "Run 'make index' (or 'make demo' for full first-time setup) first."
  exit 1
fi

# Kill anything stale on our ports.
lsof -ti :8000 -ti :8011 -ti :8012 -ti :8013 | xargs kill -9 2>/dev/null || true
sleep 0.2

echo "Starting Rankforge..."
./scripts/run_local.sh &
RUN_PID=$!

wait_for() {
  local url="$1"
  local name="$2"
  local tries="${3:-20}"
  local delay="${4:-0.3}"
  for i in $(seq 1 "$tries"); do
    if curl --max-time 1 -s "$url" >/dev/null; then
      echo "  ready: $name"
      return 0
    fi
    sleep "$delay"
  done
  echo "  NOT ready: $name"
  return 1
}

FAIL=0
wait_for "http://127.0.0.1:8011/health" "shard-0" || FAIL=1
wait_for "http://127.0.0.1:8012/health" "shard-1" || FAIL=1
wait_for "http://127.0.0.1:8013/health" "shard-2" || FAIL=1
wait_for "http://127.0.0.1:8000/"      "gateway"  || FAIL=1

if [ "$FAIL" -ne 0 ]; then
  echo "One or more services failed to start."
  exit 1
fi

echo ""
echo "  Search UI:   http://127.0.0.1:8000/"
echo "  Dashboard:   http://127.0.0.1:8000/dashboard"
echo "  API:         http://127.0.0.1:8000/api/search?q=pagerank"
echo ""

echo "Seeding demo queries..."
./scripts/seed_data.sh

echo ""
echo "Ready. Press Ctrl+C to stop."
trap 'kill $RUN_PID 2>/dev/null || true' INT TERM
wait $RUN_PID
