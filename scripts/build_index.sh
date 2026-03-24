#!/usr/bin/env bash
set -euo pipefail

VENV_PY="./.venv/bin/python"
if [ ! -x "$VENV_PY" ]; then
  echo "ERROR: venv python not found at $VENV_PY"
  echo "Run: python3 -m venv .venv && source .venv/bin/activate && pip install -e ."
  exit 1
fi

# Use the generated 10k corpus if available; fall back to the toy sample.
if [ -d "data/generated/docs" ]; then
  CORPUS_DIR="data/generated"
else
  CORPUS_DIR="data/sample"
  echo "NOTE: using toy sample corpus (10 docs). Run 'make corpus' to generate the full 10k dataset."
fi

$VENV_PY -m rankforge.indexer.build "$CORPUS_DIR"
