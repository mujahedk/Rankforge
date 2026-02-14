#!/usr/bin/env bash
set -euo pipefail

VENV_PY="./.venv/bin/python"
if [ ! -x "$VENV_PY" ]; then
  echo "ERROR: venv python not found at $VENV_PY"
  exit 1
fi

$VENV_PY -m rankforge.indexer.build
