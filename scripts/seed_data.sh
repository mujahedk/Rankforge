#!/usr/bin/env bash
# Fire a set of curated demo queries against the running gateway
# so the dashboard query log is populated immediately for a live demo.
#
# Call this after services are healthy (demo.sh and start.sh do this automatically).

set -euo pipefail

GATEWAY="http://127.0.0.1:8000"

QUERIES=(
  "pagerank"
  "neural networks"
  "distributed systems"
  "tf idf"
  "sqlite indexing"
  "gradient descent"
  "graph algorithms"
  "information retrieval"
  "search engines"
  "async concurrency"
  "cosine similarity"
  "machine learning"
)

count=0
for q in "${QUERIES[@]}"; do
  encoded=$(python3 -c "import urllib.parse; print(urllib.parse.quote('$q'))")
  curl --max-time 3 -s "${GATEWAY}/api/search?q=${encoded}" >/dev/null && count=$((count + 1)) || true
done

echo "  Seeded ${count}/${#QUERIES[@]} queries — dashboard is ready."
