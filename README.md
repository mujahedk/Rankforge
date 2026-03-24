# Rankforge

A sharded search engine combining **TF-IDF cosine similarity** with a **PageRank boost**, served
through a **gateway** that routes queries to only the shards needed, fans them out concurrently,
and merges results. Includes a **live dashboard** for latency and index observability.

**Stack:** Python, FastAPI, SQLite, AsyncIO, HTTPX, Jinja2

---

## What it demonstrates

- **Term-hash shard routing** — `shard_id = stable_hash(term) % 3` at index and query time
- **Concurrent fan-out** — `asyncio.gather` over selected shards via HTTPX
- **TF-IDF + PageRank ranking** — cosine similarity blended with offline PageRank authority
- **Observability dashboard** — p50/p95 latency, per-shard timings, shards queried ratio, index stats
- **10,000-doc synthetic corpus** — realistic TF-IDF distributions across 10 topic clusters

---

## Quickstart

**First time** (generates corpus, builds index, starts services, seeds demo queries):

```bash
make install   # creates .venv and installs the package
make demo      # ~2 min first run; skips corpus/index on repeat runs
```

**Repeat runs** (index already built):

```bash
make start     # starts services + seeds queries in ~10 seconds
```

**Open in browser:**

| URL | Purpose |
|---|---|
| http://127.0.0.1:8000/ | Search UI |
| http://127.0.0.1:8000/dashboard | Observability dashboard |
| http://127.0.0.1:8000/api/search?q=pagerank | JSON API |

**All commands:**

| Command | What it does |
|---|---|
| `make install` | Create `.venv` and install dependencies |
| `make corpus` | Generate 10,000 synthetic docs in `data/generated/` |
| `make index` | Build 3 SQLite shard DBs in `var/` |
| `make run` | Start gateway + 3 shards (no health checks) |
| `make demo` | Full first-run: corpus (if needed) + index (if needed) + services + seed queries |
| `make start` | Start services only (assumes index built); seeds queries |
| `make reset` | Kill all services |
| `make reset-hard` | Kill services + wipe `var/` and `data/generated/` |
| `make bench` | Run p50/p95 benchmark (services must be running) |
| `make docker-up` | Build and run the full stack with Docker Compose |

Services started by `make demo` / `make start`:
- Gateway on `:8000` (search UI + dashboard + API)
- Shard 0 on `:8011`
- Shard 1 on `:8012`
- Shard 2 on `:8013`

---

## Architecture

```
[Client]
   │  GET /search?q=...
   ▼
[Gateway :8000]
   │  1. tokenize(q) → ["pagerank", "algorithm"]
   │  2. shard_ids = {stable_hash(t) % 3 for t in terms}  → {2, 0}
   │  3. asyncio.gather([shard_0, shard_2])               → skip shard_1
   │  4. merge + deduplicate by doc_id
   ▼
[Shard 0 :8011]  [Shard 2 :8013]
   │  postings lookup → cosine + α·PageRank → top-K
   ▼
[Gateway] sort by score → return top-K + routing metadata
```

**Sharding:** Postings are partitioned at index time by `stable_hash(term) % 3`.
At query time, the gateway applies the same hash to route each term to the shard that
owns it, querying only the shards needed.

**Routing efficiency:** A single-term query touches 1 of 3 shards (~66% load reduction).
Multi-term queries touch 1–3 shards depending on hash distribution.

**Ranking:**
```
score = cosine(query, doc) + 0.15 * PageRank(doc)
```
TF-IDF cosine gives relevance; PageRank gives authority. Each shard scores independently
using precomputed weights and L2 norms stored in its SQLite database.

---

## Repo layout

```
src/rankforge/
  shared.py              # tokenize + stable_hash (same function used everywhere)
  indexer/build.py       # offline index pipeline: TF-IDF, PageRank, shard DBs
  services/shard/        # shard FastAPI service (scores queries from SQLite)
  services/search/       # gateway FastAPI service + Jinja2 templates

data/
  sample/                # 10-doc toy corpus (quick test)
  generated/             # 10,000-doc synthetic corpus (make corpus)

scripts/
  generate_corpus.py     # synthetic corpus generator
  build_index.sh         # build SQLite shard DBs
  run_local.sh           # start gateway + 3 shards
  benchmark.py           # measure p50/p95 latency

eval/
  queries.json           # 20 benchmark queries

var/                     # generated SQLite index files (gitignored)
docs/                    # architecture, resume alignment, demo script
```

---

## API

```bash
# Gateway
GET  /api/search?q=<query>&k=10    # merged results with routing metadata
GET  /api/metrics                  # raw query log
POST /api/clear_log                # reset query log

# Shard (direct, for debugging)
GET  http://127.0.0.1:8011/api/shard/search?q=pagerank
GET  http://127.0.0.1:8011/health
```

**Example response from `/api/search?q=pagerank`:**
```json
{
  "q": "pagerank",
  "total_ms": 14,
  "shards_queried": 1,
  "shards_total": 3,
  "shards": [{"base": "http://127.0.0.1:8012", "ms": 9, "shard_id": 1}],
  "results": [
    {"doc_id": 3, "title": "Understanding PageRank", "score": 0.8341,
     "score_cosine": 0.7211, "pagerank": 0.0753, ...}
  ]
}
```

---

## Benchmark

```bash
# With services running (make run):
make bench
```

Runs 20 queries from `eval/queries.json` over 3 measured passes and prints p50/p95/p99
latency and per-query shard routing breakdown. Run it on your own hardware to get
numbers you can actually defend — they will vary by machine.

Example output shape:
```
p50 latency:   X ms
p95 latency:   X ms
Routing:
  'pagerank'           → 1/3 shards (67% load reduction)
  'neural networks'    → 2/3 shards (33% load reduction)
  Overall avg:         ~1.5/3 shards queried
```

---

## Tradeoffs

| Decision | Why | What it costs |
|---|---|---|
| Postings partitioned by term hash | Each shard holds only its terms; single-term queries hit 1/3 shards | Multi-term queries across shards get partial per-term scores |
| Docs/PageRank/norms replicated to all shards | Each shard returns complete metadata independently; no cross-shard joins at query time | ~3x storage for those tables (acceptable at 10k docs) |
| In-memory query log | Zero setup; works for single-process demo | Resets on restart; not safe for multi-worker deployments |
| SQLite per shard | Simple, zero-dependency storage; WAL mode allows concurrent reads | Not distributed; adding shards requires a full re-index |
| Merge keeps highest partial score per doc | Avoids double-counting a doc that matches on two shards | Under-scores docs whose relevance spans multiple shards |

---

## Future improvements

- **Two-phase re-ranking:** collect all matching doc IDs from shards, then fetch complete scores for the top candidates before final ranking
- **Persistent metrics store:** replace in-memory `QUERY_LOG` with SQLite or Redis for multi-worker / cross-restart observability
- **Stopword filtering:** remove "the", "is", "a" etc. at index time to reduce postings table size and improve IDF signal
- **Consistent-hash shard expansion:** add shards without full re-index by migrating only the moved partition's postings
- **Shard health failover:** if a shard is down, return degraded results rather than erroring; surface degraded state in dashboard

---

## Demo queries

```
pagerank
neural networks
search engines
distributed systems
tf idf cosine
sqlite indexing
gradient descent
graph algorithms
information retrieval
```

---

## Deployment

### Docker Compose (recommended)

```bash
# Build the image and run the full stack
docker compose up

# Or step by step:
docker compose run --rm indexer          # build index once
docker compose up shard-0 shard-1 shard-2 gateway
```

The `docker-compose.yml` defines:
- `indexer` — generates the 10k corpus and builds SQLite shard DBs, then exits
- `shard-0 / shard-1 / shard-2` — shard services (start after indexer completes)
- `gateway` — search gateway + dashboard (starts after shards are up)

All services share a `./var` volume for the SQLite files.

### Cloud deployment (Railway / Render / Fly.io)

This project requires **persistent disk** (for SQLite) and **4 long-lived HTTP processes**.
Vercel is not suitable — it runs serverless functions with no persistent storage.

Recommended platforms:
- **[Railway](https://railway.app)** — supports multiple services with persistent volumes; straightforward Docker deployment
- **[Render](https://render.com)** — supports Docker services with persistent disks on paid plans
- **[Fly.io](https://fly.io)** — Docker-based, persistent volumes available, generous free tier

For any cloud deployment: run the `indexer` service first to populate the shared volume,
then start the shard and gateway services pointing at the same volume path.

---

## Docs

- [Architecture](docs/architecture.md) — system diagram, sharding strategy, ranking formula, tradeoffs
- [Resume Alignment](docs/resume-alignment.md) — each resume bullet mapped to code + interview talking points
- [Demo Script](docs/demo-script.md) — step-by-step walkthrough for live demos and interviews
