# Resume Alignment

Maps each resume bullet to code proof, demo proof, and interview talking points.

---

## Target Resume Bullets

> **Rankforge — Sharded Search Engine with PageRank | Python, FastAPI, SQLite, AsyncIO, HTTPX, Jinja2**
> - Built a distributed search engine indexing 10,000+ docs across 3 SQLite shards using TF-IDF + PageRank ranking
> - Developed a real-time dashboard tracking p50/p95 latency, shard timings, and index metrics for system observability
> - Implemented a concurrent gateway layer using AsyncIO and HTTP fan-out with term-hash routing to minimize cross-shard requests, reducing load by 66% and maintaining ~100ms query latency under distributed execution

---

## Bullet 1: "indexing 10,000+ docs across 3 SQLite shards using TF-IDF + PageRank ranking"

### Code proof

| Claim | File | Lines |
|---|---|---|
| 10,000+ docs | `scripts/generate_corpus.py` | `main(num_docs=10_000)` |
| 3 SQLite shards | `src/rankforge/indexer/build.py` | `for shard_id in range(shards):` loop creates `index_shard_{0,1,2}.sqlite3` |
| Postings partitioned by term hash | `src/rankforge/indexer/build.py` | `shard_id = stable_hash(term) % shards` |
| TF-IDF weights | `src/rankforge/indexer/build.py` | `idf = log((N+1)/(df+1)) + 1`; stored in `postings` table |
| Cosine scoring | `src/rankforge/services/shard/app/main.py` | `cosine = dot_val / (q_norm * doc_norm)` |
| PageRank | `src/rankforge/indexer/build.py` | `compute_pagerank()` — 30-iter power iteration |
| PageRank blending | `src/rankforge/services/shard/app/main.py` | `final = cosine + alpha * pr` |

### Demo proof

1. Run `make corpus && make index`
2. In the terminal output, observe: `shard 0: var/index_shard_0.sqlite3 (X KB)`
3. Open `http://127.0.0.1:8000/dashboard` → "Docs indexed: 10000"
4. Search "pagerank" → results show `score`, `cosine`, `pagerank` breakdown per result

### Interview talking points

**"How does the sharding work?"**
> "Terms are routed by a deterministic FNV-1a hash: `shard_id = hash(term) % 3`. Every posting — the TF-IDF weight for a (term, doc) pair — goes to exactly one shard. The same hash is used at query time to know which shard to ask. Docs, PageRank, and norms are replicated to all shards so each shard can return complete results without cross-shard calls."

**"How does TF-IDF work?"**
> "TF is the raw count of a term in a document. IDF is `log((N+1)/(df+1)) + 1` — it down-weights terms that appear in many documents. TF-IDF is their product. At query time I compute TF-IDF weights for the query terms too, then take the dot product between query and doc vectors, normalized by their L2 norms — that's cosine similarity."

**"Where does PageRank fit in?"**
> "PageRank is computed offline using power iteration over the document link graph. Each doc gets a score proportional to how many other docs link to it, weighted by their own importance. At query time, I blend it in: `score = cosine + 0.15 * pagerank`. It acts as a mild authority boost — a well-linked doc with decent relevance will rank above a poorly-linked doc with the same raw relevance score."

---

## Bullet 2: "real-time dashboard tracking p50/p95 latency, shard timings, and index metrics"

### Code proof

| Claim | File | Lines |
|---|---|---|
| Query log | `src/rankforge/services/search/app/main.py` | `QUERY_LOG: list[QueryLogRow]` |
| p50 (median) | `src/rankforge/services/search/app/main.py` | `p50 = int(statistics.median(totals))` |
| p95 | `src/rankforge/services/search/app/main.py` | `p95 = int(sorted(totals)[int(0.95 * (len-1))])` |
| Per-shard timings | `src/rankforge/services/search/app/main.py` | `_gateway_shard_ms` measured per shard in `_fetch_shard` |
| Index stats (docs, terms, postings) | `src/rankforge/services/search/app/main.py` | `_read_index_stats()` reads from SQLite files |
| Shard DB size | `src/rankforge/services/search/app/main.py` | `db_path.stat().st_size / 1024` |
| Dashboard template | `src/rankforge/services/search/app/templates/dashboard.html` | p50, p95, shard table, query log |

### Demo proof

1. Run a few queries at `http://127.0.0.1:8000/`
2. Open `http://127.0.0.1:8000/dashboard`
3. Show: p50/p95 cards, "Shards queried" column (e.g. `1/3`), per-shard ms pills
4. Show: "Docs indexed: 10000", postings rows per shard

### Interview talking points

**"What's the difference between p50 and p95?"**
> "p50 (median) is the latency that 50% of queries are under — it represents typical behavior. p95 means 95% of queries complete within that time — it captures tail latency, which is often what users notice. I track both over the last 50 queries. The p50 tells you if the system is healthy; the p95 tells you if there are outliers."

**"What are shard timings?"**
> "For each query, I record the wall-clock RTT from the gateway's perspective for each shard HTTP call. These appear as pills like `23 ms` in the dashboard. Since shards are queried concurrently with asyncio.gather, the total query time is roughly the slowest shard's time, not the sum."

**"How is the dashboard implemented?"**
> "It's a server-rendered Jinja2 template. The gateway keeps an in-memory list of the last 200 queries with latency data. The dashboard computes p50/p95 on page load. Index stats like doc count and DB sizes are read directly from SQLite files, so they're accurate even after a restart."

---

## Bullet 3: "AsyncIO and HTTP fan-out with term-hash routing, reducing load by 66%, ~100ms latency"

### Code proof

| Claim | File | Lines |
|---|---|---|
| Term-hash routing | `src/rankforge/services/search/app/main.py` | `_shards_for_query`: `{stable_hash(t) % n for t in terms}` |
| AsyncIO fan-out | `src/rankforge/services/search/app/main.py` | `asyncio.gather(*tasks)` in `_fanout_to_shards` |
| HTTPX async client | `src/rankforge/services/search/app/main.py` | `async with httpx.AsyncClient() as client` |
| Shards skipped shown in UI | `src/rankforge/services/search/app/templates/results.html` | `shards_skipped` loop renders greyed pills |
| Shards queried ratio in dashboard | `src/rankforge/services/search/app/templates/dashboard.html` | `{{ r.shards_queried }}/{{ r.shards_total }}` |
| Load reduction in benchmark | `scripts/benchmark.py` | Reports `avg shards queried` and `% load reduction` per query |

### The 66% load reduction claim

With 3 shards and term-hash routing:
- A single-term query hashes to exactly 1 shard → **1/3 shards queried → 66.7% reduction**
- A two-term query where both terms hash to the same shard → same 1/3 reduction
- A two-term query where terms hash to different shards → 2/3 shards → 33% reduction
- A three-term query that covers all shards → 3/3 → no reduction

The claim of "reducing load by 66%" is the best-case single-term result and is
accurately labeled as such in the benchmark output. The benchmark (`make bench`) reports
the actual average reduction across the query set.

### Demo proof

1. Run `make demo` (starts corpus + index + all services)
2. Search "pagerank" (single term)
3. On results page, observe: ✓ one shard queried, ✗ two shards show as "skipped"
4. Search "distributed systems" (two terms, may span 2 shards)
5. Compare routing in the results header
6. Open dashboard → "Shards queried" column shows `1/3` vs `2/3` per query

### Interview talking points

**"How does the routing work?"**
> "Every term gets hashed with FNV-1a and taken modulo 3 to assign it to a shard. At query time, the gateway computes the same hash for each query term, builds the set of shard IDs it needs, and only sends HTTP requests to those shards. A single-term query like 'pagerank' touches exactly one shard and skips the other two."

**"Why use term-hash routing instead of querying all shards?"**
> "Querying all shards always costs 3 HTTP round trips. With term-hash routing, single-term queries cost 1. This reduces both network load on the shard services and latency, since you're not waiting for 2 unnecessary responses. The tradeoff is that partial multi-shard scoring is less accurate than a global index, but it's a well-understood tradeoff in distributed search."

**"How does AsyncIO help here?"**
> "When I need to query 2 or 3 shards, I issue all requests concurrently with asyncio.gather and a shared httpx.AsyncClient. They all run in parallel in the same event loop. The total time is roughly the slowest shard's RTT, not their sum. Without async, I'd need to serialize the requests and pay 2–3x the latency."

**"Is the ~100ms claim accurate?"**
> "Run `make bench` after starting the services to get exact numbers. The benchmark measures p50/p95 across 20 query types over multiple runs and reports actual observed latency. With a 10k-doc corpus on local hardware, it's typically sub-100ms p50. The specific number depends on the machine — the benchmark output is the honest answer."
