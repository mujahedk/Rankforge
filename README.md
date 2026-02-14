# Rankforge

A sharded search engine demo that combines **TF-IDF cosine similarity** with a **PageRank boost**, served through a **gateway** that queries **3 shard services concurrently** and merges results. Includes a lightweight **dashboard** for latency + index stats.

## What you get

- ✅ Offline **indexer** that builds 3 SQLite shard DBs (`var/index_shard_*.sqlite3`)
- ✅ 3 **shard services** that score queries from SQLite (term-hash sharding)
- ✅ **search gateway** that fans out requests concurrently and merges top-K
- ✅ **results UI** + **dashboard** (queries, p50/p95, index stats)

---

## Quickstart (2 minutes)

### 1) Create a venv + install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -U pip setuptools wheel
pip install -e .
```

### 2) One-command demo

```bash
./scripts/demo.sh
```

Open:

- Search: [http://127.0.0.1:8000/](http://127.0.0.1:8000/)
- Dashboard: [http://127.0.0.1:8000/dashboard](http://127.0.0.1:8000/dashboard)
- Example query: [http://127.0.0.1:8000/search?q=pagerank](http://127.0.0.1:8000/search?q=pagerank)

---

## Architecture (high level)

- **Indexer (offline):** reads docs + edges → computes TF/DF/IDF, doc norms, PageRank → writes SQLite shard DBs
- **Shard services (online):** query → postings lookup → cosine score → add PageRank boost → top-K
- **Gateway (online):** concurrently calls all shards → merges results → serves UI + metrics dashboard

Sharding strategy: `shard(term) = stable_hash(term) % 3`

---

## Repo layout

- `src/rankforge/indexer/` — index build pipeline
- `src/rankforge/services/shard/` — shard service (SQLite-backed scoring)
- `src/rankforge/services/search/` — gateway + UI + dashboard
- `data/sample/` — small sample corpus + edges for PageRank
- `var/` — generated SQLite indices (ignored by git)

---

## API

- `GET /api/search?q=...&k=10` → merged results
- Shards: `GET http://127.0.0.1:8011/api/shard/search?q=...`

---

## Demo tips

Try queries like:

- `pagerank`
- `search engines`
- `distributed systems`
- `tf idf`
- `sqlite indexing`

````

---

# Step 3 — Add a clean demo walkthrough doc

Edit `docs/demo.md` and paste:

```md
# Rankforge Demo (2 minutes)

## 1) Start
```bash
./scripts/demo.sh
````

## 2) Show the UI

- Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/)
- Search: `pagerank`
- Point out: results include score breakdown (cosine + pagerank)

## 3) Show the “distributed” part

- Open [http://127.0.0.1:8000/dashboard](http://127.0.0.1:8000/dashboard)
- Highlight:

  - shard timings
  - p50/p95 latency
  - index stats (docs/terms/postings)
  - shard DB sizes

## 4) Optional: show the API

- [http://127.0.0.1:8000/api/search?q=pagerank&k=5](http://127.0.0.1:8000/api/search?q=pagerank&k=5)

````

---

# Step 4 — Quick run to validate
Run:

```bash
./scripts/demo.sh
````

If it starts and passes smoke tests, your repo is now **forkable and demo-ready**.

---
