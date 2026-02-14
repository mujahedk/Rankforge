#!/usr/bin/env bash
set -euo pipefail

# Always run using the repo-local venv so imports are correct.
VENV_PY="./.venv/bin/python"
if [ ! -x "$VENV_PY" ]; then
  echo "ERROR: venv python not found at $VENV_PY"
  echo "Create it with: python3 -m venv .venv && . .venv/bin/activate && pip install -e ."
  exit 1
fi

export PYTHONUNBUFFERED=1
export RANKFORGE_NUM_SHARDS=3
export RANKFORGE_INDEX_DIR=var

echo "Using python: $($VENV_PY -c 'import sys; print(sys.executable)')"

echo "Starting Rankforge shards..."
RANKFORGE_SHARD_ID=0 $VENV_PY -m uvicorn rankforge.services.shard.app.main:app --port 8011 &
PID1=$!
RANKFORGE_SHARD_ID=1 $VENV_PY -m uvicorn rankforge.services.shard.app.main:app --port 8012 &
PID2=$!
RANKFORGE_SHARD_ID=2 $VENV_PY -m uvicorn rankforge.services.shard.app.main:app --port 8013 &
PID3=$!

echo "Starting Rankforge search gateway..."
$VENV_PY -m uvicorn rankforge.services.search.app.main:app --port 8000 &
PID4=$!

trap 'echo "Stopping..."; kill $PID1 $PID2 $PID3 $PID4 2>/dev/null || true' INT TERM
wait
