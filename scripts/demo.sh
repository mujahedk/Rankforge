#!/usr/bin/env bash
set -euo pipefail

VENV_PY="./.venv/bin/python"
if [ ! -x "$VENV_PY" ]; then
  echo "ERROR: .venv not found."
  echo "Run:"
  echo "  python3 -m venv .venv"
  echo "  source .venv/bin/activate"
  echo "  pip install -U pip setuptools wheel"
  echo "  pip install -e ."
  exit 1
fi

cleanup() {
  # Kill anything still listening on our ports
  lsof -ti :8000 -ti :8011 -ti :8012 -ti :8013 | xargs kill -9 2>/dev/null || true
}
trap cleanup INT TERM EXIT

echo "==> Building index..."
./scripts/build_index.sh

echo "==> Starting services..."
./scripts/run_local.sh &
RUN_PID=$!

echo ""
echo "✅ Rankforge is starting..."
echo "  Search UI:      http://127.0.0.1:8000/"
echo "  Results page:   http://127.0.0.1:8000/search?q=pagerank"
echo "  Dashboard:      http://127.0.0.1:8000/dashboard"
echo "  API search:     http://127.0.0.1:8000/api/search?q=pagerank"
echo ""

wait_for() {
  local url="$1"
  local name="$2"
  local tries="${3:-20}"
  local delay="${4:-0.3}"

  for i in $(seq 1 "$tries"); do
    if curl --max-time 1 -s "$url" >/dev/null; then
      echo "✅ Ready: $name"
      return 0
    fi
    sleep "$delay"
  done

  echo "❌ Not ready: $name ($url)"
  return 1
}

echo "==> Waiting for readiness..."
FAIL=0
wait_for "http://127.0.0.1:8011/health" "shard-0" || FAIL=1
wait_for "http://127.0.0.1:8012/health" "shard-1" || FAIL=1
wait_for "http://127.0.0.1:8013/health" "shard-2" || FAIL=1
wait_for "http://127.0.0.1:8000/"      "gateway-ui" || FAIL=1

if [ "$FAIL" -ne 0 ]; then
  echo ""
  echo "==> Debug info (listening ports)"
  lsof -nP -iTCP:8000 -sTCP:LISTEN || true
  lsof -nP -iTCP:8011 -sTCP:LISTEN || true
  lsof -nP -iTCP:8012 -sTCP:LISTEN || true
  lsof -nP -iTCP:8013 -sTCP:LISTEN || true
  echo ""
  echo "==> Hints:"
  echo " - If shards 1/2 aren't listening, check run_local.sh uses .venv python."
  echo " - Try running ./scripts/run_local.sh in the foreground to see crashes."
  exit 1
fi

echo ""
echo "==> Smoke test..."
curl --max-time 2 -s "http://127.0.0.1:8000/api/search?q=pagerank&k=3" >/dev/null
echo "✅ Smoke test passed."
echo ""
echo "Press Ctrl+C to stop all services."
wait $RUN_PID
