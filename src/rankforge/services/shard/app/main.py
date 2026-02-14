from __future__ import annotations

import os
import re
import sqlite3
import time
from functools import lru_cache
from typing import Any, Dict, List, Tuple

from fastapi import FastAPI, Query

app = FastAPI(title="Rankforge Shard", version="0.2.0")

WORD_RE = re.compile(r"[a-z0-9]+")


def _now_ms() -> int:
    return int(time.time() * 1000)


def tokenize(text: str) -> List[str]:
    return WORD_RE.findall(text.lower())


def stable_hash(s: str) -> int:
    h = 2166136261
    for ch in s.encode("utf-8"):
        h ^= ch
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def get_shard_id() -> int:
    return int(os.environ.get("RANKFORGE_SHARD_ID", "0"))


def get_shards() -> int:
    return int(os.environ.get("RANKFORGE_NUM_SHARDS", "3"))


def get_index_dir() -> str:
    return os.environ.get("RANKFORGE_INDEX_DIR", "var")


def shard_for_term(term: str) -> int:
    return stable_hash(term) % get_shards()


@lru_cache(maxsize=8)
def get_conn(shard_id: int) -> sqlite3.Connection:
    db_path = os.path.join(get_index_dir(), f"index_shard_{shard_id}.sqlite3")
    if not os.path.exists(db_path):
        raise RuntimeError(f"Shard DB not found: {db_path}. Did you run ./scripts/build_index.sh ?")
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def fetch_postings(conn: sqlite3.Connection, term: str) -> List[sqlite3.Row]:
    cur = conn.execute("SELECT doc_id, tfidf, idf FROM postings WHERE term = ?", (term,))
    return cur.fetchall()


def fetch_doc_norm(conn: sqlite3.Connection, doc_id: int) -> float:
    row = conn.execute("SELECT norm FROM doc_norms WHERE doc_id = ?", (doc_id,)).fetchone()
    return float(row["norm"]) if row else 1.0


def fetch_pagerank(conn: sqlite3.Connection, doc_id: int) -> float:
    row = conn.execute("SELECT score FROM pagerank WHERE doc_id = ?", (doc_id,)).fetchone()
    return float(row["score"]) if row else 0.0


def fetch_doc_meta(conn: sqlite3.Connection, doc_id: int) -> Dict[str, Any]:
    row = conn.execute("SELECT title, url, snippet FROM docs WHERE doc_id = ?", (doc_id,)).fetchone()
    if not row:
        return {"title": f"Doc {doc_id}", "url": f"/docs/{doc_id}", "snippet": ""}
    return {"title": row["title"], "url": row["url"], "snippet": row["snippet"]}


@app.get("/health")
def health() -> dict[str, Any]:
    shard_id = get_shard_id()
    db_path = os.path.join(get_index_dir(), f"index_shard_{shard_id}.sqlite3")
    return {"ok": True, "service": "rankforge-shard", "shard_id": shard_id, "db_path": db_path, "db_exists": os.path.exists(db_path)}


@app.get("/api/shard/search")
def shard_search(q: str = Query(..., min_length=1), k: int = 10, alpha: float = 0.15) -> dict[str, Any]:
    shard_id = get_shard_id()
    start = _now_ms()

    terms_all = tokenize(q)
    terms = [t for t in terms_all if shard_for_term(t) == shard_id]

    conn = get_conn(shard_id)

    if not terms:
        return {"shard_id": shard_id, "q": q, "k": k, "alpha": alpha, "took_ms": _now_ms() - start, "terms_used": [], "results": []}

    q_tf: Dict[str, int] = {}
    for t in terms:
        q_tf[t] = q_tf.get(t, 0) + 1

    q_w: Dict[str, float] = {}
    for term in q_tf:
        rows = fetch_postings(conn, term)
        if not rows:
            continue
        idf_val = float(rows[0]["idf"])
        q_w[term] = float(q_tf[term]) * idf_val

    if not q_w:
        return {"shard_id": shard_id, "q": q, "k": k, "alpha": alpha, "took_ms": _now_ms() - start, "terms_used": [], "results": []}

    q_norm = sum(w * w for w in q_w.values()) ** 0.5 or 1.0

    dot: Dict[int, float] = {}
    for term, qw in q_w.items():
        for row in fetch_postings(conn, term):
            doc_id = int(row["doc_id"])
            dot[doc_id] = dot.get(doc_id, 0.0) + qw * float(row["tfidf"])

    scored: List[Tuple[int, float, float, float]] = []
    for doc_id, dot_val in dot.items():
        doc_norm = fetch_doc_norm(conn, doc_id) or 1.0
        cosine = dot_val / (q_norm * doc_norm)
        pr = fetch_pagerank(conn, doc_id)
        final = cosine + alpha * pr
        scored.append((doc_id, final, cosine, pr))

    scored.sort(key=lambda x: x[1], reverse=True)

    results = []
    for doc_id, final, cosine, pr in scored[:k]:
        meta = fetch_doc_meta(conn, doc_id)
        results.append(
            {
                "doc_id": doc_id,
                "title": meta["title"],
                "url": meta["url"],
                "snippet": meta["snippet"],
                "score": float(final),
                "score_cosine": float(cosine),
                "pagerank": float(pr),
            }
        )

    return {
        "shard_id": shard_id,
        "q": q,
        "k": k,
        "alpha": alpha,
        "terms_used": sorted(q_w.keys()),
        "took_ms": _now_ms() - start,
        "results": results,
    }
