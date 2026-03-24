#!/usr/bin/env bash
set -euo pipefail

VENV_PY="./.venv/bin/python"
if [ ! -x "$VENV_PY" ]; then
  echo "ERROR: .venv not found."
  echo "Run: make install"
  exit 1
fi

cleanup() {
  lsof -ti :8000 -ti :8011 -ti :8012 -ti :8013 | xargs kill -9 2>/dev/null || true
}
trap cleanup INT TERM EXIT

# Generate corpus only if it doesn't already exist.
if [ ! -d "data/generated/docs" ]; then
  echo "==> Generating corpus (10,000 docs)..."
  $VENV_PY scripts/generate_corpus.py
else
  echo "==> Corpus already exists — skipping generation."
fi

# Build index only if it doesn't already exist.
if [ ! -f "var/index_shard_0.sqlite3" ]; then
  echo "==> Building index..."
  ./scripts/build_index.sh
else
  echo "==> Index already exists — skipping build."
fi

echo "==> Starting services..."
./scripts/run_local.sh &
RUN_PID=$!

echo ""
echo "Rankforge is starting..."
echo "  Search UI:   http://127.0.0.1:8000/"
echo "  Dashboard:   http://127.0.0.1:8000/dashboard"
echo "  API:         http://127.0.0.1:8000/api/search?q=pagerank"
echo ""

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

  echo "  NOT ready: $name ($url)"
  return 1
}

echo "==> Waiting for services..."
FAIL=0
wait_for "http://127.0.0.1:8011/health" "shard-0" || FAIL=1
wait_for "http://127.0.0.1:8012/health" "shard-1" || FAIL=1
wait_for "http://127.0.0.1:8013/health" "shard-2" || FAIL=1
wait_for "http://127.0.0.1:8000/"      "gateway"  || FAIL=1

if [ "$FAIL" -ne 0 ]; then
  echo ""
  echo "==> One or more services did not start. Debug info:"
  lsof -nP -iTCP:8000 -sTCP:LISTEN || true
  lsof -nP -iTCP:8011 -sTCP:LISTEN || true
  lsof -nP -iTCP:8012 -sTCP:LISTEN || true
  lsof -nP -iTCP:8013 -sTCP:LISTEN || true
  echo ""
  echo "Hint: run ./scripts/run_local.sh in the foreground to see crash output."
  exit 1
fi

echo ""
echo "==> Seeding demo queries..."
./scripts/seed_data.sh

echo ""
echo "All set. Press Ctrl+C to stop."
wait $RUN_PID
