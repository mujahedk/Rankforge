# Rankforge Demo Script

A step-by-step walkthrough for live demos and technical interviews.
Total time: ~5 minutes for the full demo; ~2 minutes for a quick pass.

---

## Before the demo (2 min prep)

Run these once before your interview session:

1. **First time only:**
   ```bash
   make install   # creates .venv, installs package
   make demo      # generates 10k docs, builds index, starts services, seeds queries
   ```

2. **Repeat runs** (index already built):
   ```bash
   make start     # kills stale processes, starts services, seeds queries
   ```

3. **Verify the dashboard is populated:**
   Open http://127.0.0.1:8000/dashboard — you should see ~12 recent queries in the log.
   If it's empty, run `./scripts/seed_data.sh` manually.

---

## Setup (do this before the demo)

```bash
# One-time setup (if not already done)
make install

# Full demo startup: generates corpus, builds index, starts all services
make demo
```

Services started:
- Gateway: http://127.0.0.1:8000
- Shard 0: http://127.0.0.1:8011
- Shard 1: http://127.0.0.1:8012
- Shard 2: http://127.0.0.1:8013

---

## Part 1: Show the search UI (1 min)

**URL:** http://127.0.0.1:8000/

**Steps:**
1. Open the URL — show the clean search interface
2. Type `pagerank` and submit
3. Point at the results page:
   - "Total: X ms" — end-to-end latency
   - "Shard routing" section — **one shard with a green checkmark, two greyed out as "skipped"**
   - Result cards with `score`, `cosine`, and `pagerank` breakdown

**Talking point:**
> "The query 'pagerank' is a single term. It hashes to exactly one shard. The gateway
> only contacts that shard — the other two are skipped. That's the 66% load reduction
> from term-hash routing, visible right here in the UI."

---

## Part 2: Show routing with a multi-term query (1 min)

**Steps:**
1. Search `distributed systems`
2. On the results page, observe the shard routing section
3. The two terms may hash to different shards — you may see 2 shards queried

**Talking point:**
> "With two terms, the gateway computes the hash for each — 'distributed' and 'systems'.
> If they hash to different shards, we query both concurrently with asyncio.gather.
> If they both hash to the same shard, we still only query one. The routing is term-level,
> not query-level."

---

## Part 3: Show the dashboard (1 min)

**URL:** http://127.0.0.1:8000/dashboard

**Walk through the page top-to-bottom:**

1. **Metric cards (top row):** Queries total, p50 latency, p95 latency, shard URLs
2. **Index stats:** Docs indexed (10,000), unique terms, total postings rows, index dir
3. **Shard DB table:** Shows each shard file, size in KB, postings row count — proves 3 real shards exist
4. **Recent queries table:** Query string, results count, total ms, **shards queried (e.g. 1/3)**, per-shard ms pills

**Talking point:**
> "The dashboard reads index stats directly from the SQLite files — it doesn't call the
> shard services. So it works even if a shard is down. The 'shards queried' column shows
> the routing efficiency per query. When I ran 'pagerank' just now, it says 1/3 — one
> shard out of three."

---

## Part 4: Show the API response (30 sec)

**URL:** http://127.0.0.1:8000/api/search?q=pagerank&k=5

Point out the JSON structure:
```json
{
  "q": "pagerank",
  "k": 5,
  "total_ms": 12,
  "shards_queried": 1,
  "shards_total": 3,
  "shards": [{"base": "http://127.0.0.1:8012", "ms": 8, "shard_id": 1}],
  "results": [...]
}
```

**Talking point:**
> "`shards_queried: 1, shards_total: 3` — that's the load reduction claim in the response
> body. For a single-term query, we hit 1 of 3 shards."

---

## Part 5: Show the benchmark (1 min)

In a second terminal (with services still running):

```bash
make bench
```

Your output will show real measured numbers for your hardware — they vary by machine.
The structure looks like:

```
Gateway:  http://127.0.0.1:8000
Queries:  20
Warmup:   2 pass(es)
Measured: 3 pass(es)

Warming up...
Running benchmark...

==================================================
  Queries measured: 60
  p50 latency:      XX ms    ← your actual measurement
  p75 latency:      XX ms
  p95 latency:      XX ms
  p99 latency:      XX ms
  min:              XX ms
  max:              XX ms
  mean:             XX ms
==================================================

Shard routing per query (avg shards queried / total):
  'pagerank'             1.0/3  (67% load reduction)
  'neural networks'      2.0/3  (33% load reduction)
  'distributed systems'  2.0/3  (33% load reduction)
  ...

  Overall avg shards queried: X.X/3
  Overall avg load reduction: XX%
```

**Talking point:**
> "The benchmark runs all 20 queries 3 times after warmup and reports p50/p95. The routing
> column shows single-term queries consistently hit 1/3 shards (67% load reduction);
> multi-term queries hit 1–2 depending on hash distribution. The overall average will vary
> by query mix and hardware, but single-term routing is deterministically 1/3."

---

## Interview Questions — What to Be Ready For

### "Walk me through a query from request to response."

> "The client sends GET /search?q=pagerank to the gateway on port 8000.
> The gateway tokenizes the query, computes `stable_hash('pagerank') % 3` to find which
> shard owns the term, then makes one async HTTP request to that shard using httpx.
> The shard looks up the posting list for 'pagerank', computes TF-IDF cosine similarity
> against all matching docs, blends in each doc's PageRank score, and returns the top-K
> results. The gateway merges (deduplicated by doc_id), sorts by final score, and renders
> the results page."

### "Why SQLite instead of a real distributed database?"

> "SQLite is a great fit for a local demo: zero setup, single-file, fast reads. Each shard
> is one SQLite file. A production system would replace this with a key-value store like
> RocksDB or a distributed store like Cassandra. The shard service is a thin HTTP layer
> over the storage, so swapping the storage backend would only affect the shard service."

### "What's the failure mode if a shard is down?"

> "The gateway's `_fetch_shard` wraps each HTTP call in a try/except. If a shard times out
> or errors, it returns an empty result set for that shard rather than failing the whole
> query. The gateway merges whatever results it gets. This means a downed shard causes
> degraded results (missing its postings) rather than a hard failure. The results page
> shows errored shards with a red X."

### "How would you scale this?"

> "Horizontally: add more shards and re-index with a larger modulus. The consistent-ish
> term-hash assignment means adding a shard requires re-indexing (or a migration), but at
> steady state, more shards means smaller posting lists per shard and lower per-shard
> query time. Vertically: SQLite with WAL mode supports concurrent reads well for a
> read-heavy workload like search."

### "What are the limitations of your ranking approach?"

> "Two main ones. First, partial scoring: a document matching on terms from two different
> shards gets two partial scores; I keep the highest rather than summing them. This can
> mis-rank docs where relevance comes from multiple terms spreading across shards. A
> production system would use a two-phase approach — shard scoring followed by gateway
> re-ranking with combined scores. Second, my PageRank is computed on a synthetic edge
> graph, so it's illustrative rather than meaningful. In a real system, edges would come
> from actual links."

---

## Quick Reference URLs

| URL | What to show |
|---|---|
| http://127.0.0.1:8000/ | Search UI |
| http://127.0.0.1:8000/search?q=pagerank | Single-term routing (1/3 shards) |
| http://127.0.0.1:8000/search?q=neural+networks | Two-term routing |
| http://127.0.0.1:8000/dashboard | p50/p95, shard table, query log |
| http://127.0.0.1:8000/api/search?q=pagerank&k=5 | Raw JSON with shards_queried field |
| http://127.0.0.1:8011/health | Shard 0 health check |
| http://127.0.0.1:8011/api/shard/search?q=pagerank | Direct shard query (no routing) |
