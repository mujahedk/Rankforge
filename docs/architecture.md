# Rankforge Architecture

## Overview

Rankforge is a sharded search engine built to demonstrate distributed systems concepts:
term-hash-based shard routing, concurrent fan-out with AsyncIO, TF-IDF cosine ranking
blended with PageRank authority, and live observability via a web dashboard.

---

## System Diagram

```
┌─────────────────────────────────────────────────────┐
│                     Client                          │
│                GET /search?q=...                     │
└──────────────────────┬──────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────┐
│                Gateway  :8000                        │
│                                                      │
│  1. tokenize(q) → ["search", "engine"]               │
│  2. shard_ids = {stable_hash(t) % 3 for t in terms} │
│  3. asyncio.gather([shard_1, shard_2])               │
│  4. merge + deduplicate results by doc_id            │
│  5. return top-K sorted by score                     │
└──────┬──────────────────────────────┬───────────────┘
       │  HTTP (selected shards only) │
  ┌────▼────┐   ┌─────────┐   ┌──────▼──┐
  │ Shard 0 │   │ Shard 1 │   │ Shard 2 │
  │  :8011  │   │  :8012  │   │  :8013  │
  └────┬────┘   └────┬────┘   └────┬────┘
       │             │             │
  ┌────▼────┐   ┌────▼────┐   ┌───▼─────┐
  │shard_0  │   │shard_1  │   │shard_2  │
  │.sqlite3 │   │.sqlite3 │   │.sqlite3 │
  └─────────┘   └─────────┘   └─────────┘
```

---

## Components

### 1. Indexer (`src/rankforge/indexer/build.py`)

Offline pipeline run once before serving. Reads a corpus directory and builds 3 SQLite databases.

**Steps:**
1. Read docs (`.txt` files) and metadata (`metadata.csv`)
2. Read graph edges (`edges.csv`) and compute PageRank via power iteration
3. Compute TF, DF, IDF, and TF-IDF weights for every `(term, doc)` pair
4. Compute L2 doc norms for cosine normalization
5. Write shared tables (`docs`, `pagerank`, `doc_norms`, `meta`) to all 3 shards
6. Route each posting to the shard that owns its term: `shard_id = stable_hash(term) % 3`

**SQLite schema per shard:**
```sql
docs         (doc_id, title, url, snippet)       -- replicated to all shards
pagerank     (doc_id, score)                      -- replicated to all shards
doc_norms    (doc_id, norm)                       -- replicated to all shards
postings     (term, doc_id, tf, idf, tfidf)       -- partitioned by term hash
meta         (key, value)                         -- replicated to all shards
```

The `docs`, `pagerank`, and `doc_norms` tables are replicated to every shard so each
shard can return complete result metadata without cross-shard coordination.

### 2. Shard Service (`src/rankforge/services/shard/app/main.py`)

FastAPI service. One instance runs per shard, identified by `RANKFORGE_SHARD_ID`.

**Query handling:**
1. Tokenize query
2. Filter to terms owned by this shard: `shard_for_term(t) == shard_id`
3. For each owned term, fetch postings and compute query TF-IDF weights
4. Accumulate dot products over matching docs
5. Normalize by query norm and doc norm → cosine similarity
6. Blend with PageRank: `final = cosine + alpha * pagerank`
7. Return top-K results with score breakdown

**Endpoints:**
- `GET /health` — liveness check
- `GET /api/shard/search?q=...&k=10` — scored results for this shard's terms

### 3. Gateway (`src/rankforge/services/search/app/main.py`)

FastAPI service that routes, fans out, and merges.

**Query routing (`_shards_for_query`):**
```python
shard_ids = {stable_hash(term) % num_shards for term in tokenize(query)}
# Only query the shards that own at least one query term
selected_shards = [all_shards[i] for i in sorted(shard_ids)]
```

Single-term queries hit 1 shard (66% load reduction). Multi-term queries may hit 2–3
shards depending on hash distribution.

**Fan-out (`_fanout_to_shards`):**
```python
async with httpx.AsyncClient() as client:
    payloads = await asyncio.gather(*[_fetch_shard(client, s, q, k) for s in selected])
```

All selected shards are queried concurrently. Wall time ≈ slowest shard, not the sum.

**Merge (`_merge_results`):**
Deduplicates by `doc_id` (keeping highest score), sorts globally by score, returns top-K.

**Dashboard (`/dashboard`):**
Reads p50/p95 from in-memory query log. Reads index stats directly from SQLite files
(works even when shard services are down).

---

## Sharding Strategy

| Property | Detail |
|---|---|
| Hash function | FNV-1a 32-bit (`stable_hash` in `src/rankforge/shared.py`) |
| Partition key | Term string |
| Assignment | `shard_id = stable_hash(term) % num_shards` |
| Replication | None for postings; `docs`/`pagerank`/`doc_norms` replicated to all shards |
| Cross-shard | Not needed — each shard returns full metadata independently |

The same `stable_hash` function is used in all three modules (indexer, shard, gateway).
This is critical: if the hash differed between index time and query time, terms would
route to the wrong shard and return zero results.

---

## Ranking Formula

```
score = cosine_similarity(query, doc) + alpha * PageRank(doc)
```

**Cosine similarity:**
```
cosine = dot(q_weights, doc_weights) / (|q| * |doc|)
```
where weights are TF-IDF values and norms are precomputed L2 norms.

**TF-IDF:**
```
tf(t, d)  = raw count of term t in document d
idf(t)    = log((N + 1) / (df(t) + 1)) + 1    # smoothed to avoid zero
tfidf(t, d) = tf(t, d) * idf(t)
```

**PageRank:**
Power iteration with damping factor `d=0.85`, 30 iterations.
Dangling nodes (no outlinks) distribute mass uniformly.

**Blending (`alpha=0.15`):**
PageRank acts as a tie-breaker and authority boost. Setting alpha=0 gives pure cosine;
alpha=1 gives pure PageRank. 0.15 gives relevance-first with mild authority influence.

---

## Observability

The gateway maintains an in-memory `QUERY_LOG` (capped at 200 entries).

Each entry records:
- Query string
- Total end-to-end latency (ms)
- Number of shards queried vs. total
- Per-shard gateway-side RTT (ms)
- Number of results returned

The `/dashboard` page computes p50/p95 over the last 50 queries using `statistics.median`
and index arithmetic. Index stats (doc count, term count, postings rows, DB size) are read
directly from the SQLite files so they remain accurate even if shard services restart.

---

## Data Flow

```
Request:   GET /search?q=pagerank+algorithm

Gateway:
  tokenize → ["pagerank", "algorithm"]
  stable_hash("pagerank") % 3 → shard 2
  stable_hash("algorithm") % 3 → shard 0
  selected = [shard_0, shard_2]   # shard_1 skipped

  asyncio.gather:
    shard_0: "algorithm" postings → cosine + PR scores
    shard_2: "pagerank" postings  → cosine + PR scores

  merge: deduplicate by doc_id, sort by score, top-10
  return: results + routing metadata

Response:
  { shards_queried: 2, shards_total: 3, results: [...] }
```

---

## Configuration

| Env var | Default | Description |
|---|---|---|
| `RANKFORGE_SHARDS` | `http://127.0.0.1:8011,...` | Comma-separated shard URLs |
| `RANKFORGE_INDEX_DIR` | `var` | Directory containing shard SQLite files |
| `RANKFORGE_SHARD_ID` | `0` | This shard's ID (used by shard service) |
| `RANKFORGE_NUM_SHARDS` | `3` | Total shard count (used for hash routing) |

---

## Known Tradeoffs

**Partial scoring**: Each shard scores only its owned terms. A document matching on
terms across 2 shards will produce 2 separate partial scores; the gateway keeps the
higher one. This is a simplification — a production system would aggregate partial
scores per document before ranking.

**In-memory query log**: `QUERY_LOG` is per-process. Multiple gateway workers or
restarts reset the log. Suitable for demo; a production system would use a persistent
store (Redis, time-series DB).

**Replicated metadata**: `docs`, `pagerank`, and `doc_norms` tables are copied to all
3 shards. This wastes ~2x disk space but eliminates cross-shard RPC at query time.
For a 10k-doc corpus the overhead is negligible (~10 MB total).
