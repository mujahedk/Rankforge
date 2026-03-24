#!/usr/bin/env bash
# Stop all Rankforge services.
# Pass --hard to also delete the index (var/) and generated corpus (data/generated/).
#
# Usage:
#   ./scripts/reset.sh          # stop services only
#   ./scripts/reset.sh --hard   # stop services + wipe all generated data

set -euo pipefail

echo "Stopping Rankforge services..."
lsof -ti :8000 -ti :8011 -ti :8012 -ti :8013 | xargs kill -9 2>/dev/null || true
echo "  Services stopped."

if [ "${1:-}" = "--hard" ]; then
  echo "Wiping generated data..."
  rm -rf var/ data/generated/
  echo "  Deleted var/ and data/generated/."
  echo ""
  echo "Clean slate. Run 'make demo' to rebuild from scratch."
else
  echo ""
  echo "Services stopped. Index is intact — run 'make start' to restart quickly."
  echo "Run 'make reset-hard' to also wipe the index and corpus."
fi
