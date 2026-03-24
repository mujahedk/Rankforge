"""
Measures end-to-end query latency against a running Rankforge gateway.

Runs all queries in eval/queries.json (or a subset), prints p50/p95/p99,
per-query timings, and the shard routing breakdown for each query.

Usage:
  # Start the services first:
  #   make run   (or ./scripts/run_local.sh)

  python scripts/benchmark.py                     # all queries, 3 warmup runs
  python scripts/benchmark.py --runs 5            # 5 passes
  python scripts/benchmark.py --gateway http://127.0.0.1:8000
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import urllib.request
import urllib.parse
from pathlib import Path


def query_gateway(base_url: str, q: str, k: int = 10) -> dict:
    params = urllib.parse.urlencode({"q": q, "k": k})
    url = f"{base_url}/api/search?{params}"
    with urllib.request.urlopen(url, timeout=5) as resp:
        return json.loads(resp.read())


def percentile(data: list[float], p: float) -> float:
    if not data:
        return 0.0
    sorted_data = sorted(data)
    idx = (p / 100) * (len(sorted_data) - 1)
    lo = int(idx)
    hi = min(lo + 1, len(sorted_data) - 1)
    frac = idx - lo
    return sorted_data[lo] + frac * (sorted_data[hi] - sorted_data[lo])


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark Rankforge gateway latency")
    parser.add_argument("--gateway", default="http://127.0.0.1:8000", help="Gateway base URL")
    parser.add_argument("--runs", type=int, default=3, help="Number of passes over the query set")
    parser.add_argument("--warmup", type=int, default=2, help="Warmup passes (not counted)")
    parser.add_argument("--queries", default="eval/queries.json", help="Path to queries JSON")
    args = parser.parse_args()

    queries_path = Path(args.queries)
    if not queries_path.exists():
        print(f"ERROR: {queries_path} not found. Run from the repo root.")
        sys.exit(1)

    queries: list[str] = json.loads(queries_path.read_text())
    if not queries:
        print("ERROR: queries.json is empty.")
        sys.exit(1)

    print(f"Gateway:  {args.gateway}")
    print(f"Queries:  {len(queries)}")
    print(f"Warmup:   {args.warmup} pass(es)")
    print(f"Measured: {args.runs} pass(es)")
    print()

    # Warmup — not measured
    print("Warming up...")
    for _ in range(args.warmup):
        for q in queries:
            try:
                query_gateway(args.gateway, q)
            except Exception:
                pass

    # Measured runs
    all_ms: list[float] = []
    routing_stats: dict[str, list[int]] = {}  # query → [shards_queried, ...]

    print("Running benchmark...")
    for run in range(args.runs):
        for q in queries:
            t0 = time.perf_counter()
            try:
                resp = query_gateway(args.gateway, q)
                elapsed = (time.perf_counter() - t0) * 1000
                all_ms.append(elapsed)
                sq = resp.get("shards_queried", 0)
                st = resp.get("shards_total", 3)
                if q not in routing_stats:
                    routing_stats[q] = []
                routing_stats[q].append(sq)
            except Exception as exc:
                print(f"  FAIL: {q!r} — {exc}")

    print()
    print("=" * 50)
    print(f"  Queries measured: {len(all_ms)}")
    print(f"  p50 latency:      {percentile(all_ms, 50):.1f} ms")
    print(f"  p75 latency:      {percentile(all_ms, 75):.1f} ms")
    print(f"  p95 latency:      {percentile(all_ms, 95):.1f} ms")
    print(f"  p99 latency:      {percentile(all_ms, 99):.1f} ms")
    print(f"  min:              {min(all_ms):.1f} ms")
    print(f"  max:              {max(all_ms):.1f} ms")
    print(f"  mean:             {statistics.mean(all_ms):.1f} ms")
    print("=" * 50)
    print()

    # Routing summary — show how many shards were queried per query
    print("Shard routing per query (avg shards queried / total):")
    total_shards = 3
    for q, counts in sorted(routing_stats.items()):
        avg = statistics.mean(counts)
        reduction = (1 - avg / total_shards) * 100
        print(f"  {q!r:40s}  {avg:.1f}/{total_shards}  ({reduction:.0f}% load reduction)")

    overall_avg = statistics.mean(
        [c for counts in routing_stats.values() for c in counts]
    )
    overall_reduction = (1 - overall_avg / total_shards) * 100
    print()
    print(f"  Overall avg shards queried: {overall_avg:.2f}/{total_shards}")
    print(f"  Overall avg load reduction: {overall_reduction:.0f}%")
    print()


if __name__ == "__main__":
    main()
