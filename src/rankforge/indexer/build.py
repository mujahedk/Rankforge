from __future__ import annotations

import csv
import math
import os
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

WORD_RE = re.compile(r"[a-z0-9]+")


def stable_hash(s: str) -> int:
    """
    Deterministic hash (unlike Python's built-in hash which is randomized per process).
    We use a simple FNV-1a variant for stability.
    """
    h = 2166136261
    for ch in s.encode("utf-8"):
        h ^= ch
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def tokenize(text: str) -> List[str]:
    return WORD_RE.findall(text.lower())


@dataclass
class Doc:
    doc_id: int
    title: str
    url: str
    body: str


def read_metadata(meta_path: Path) -> Dict[int, Tuple[str, str]]:
    meta: Dict[int, Tuple[str, str]] = {}
    with meta_path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            doc_id = int(row["doc_id"])
            meta[doc_id] = (row.get("title", f"Doc {doc_id}") or f"Doc {doc_id}", row.get("url", f"/docs/{doc_id}") or f"/docs/{doc_id}")
    return meta


def read_docs(docs_dir: Path, meta: Dict[int, Tuple[str, str]]) -> List[Doc]:
    docs: List[Doc] = []
    for p in sorted(docs_dir.glob("*.txt"), key=lambda x: int(x.stem)):
        doc_id = int(p.stem)
        body = p.read_text(encoding="utf-8", errors="replace")
        title, url = meta.get(doc_id, (f"Doc {doc_id}", f"/docs/{doc_id}"))
        docs.append(Doc(doc_id=doc_id, title=title, url=url, body=body))
    return docs


def read_edges(edges_path: Path) -> List[Tuple[int, int]]:
    edges: List[Tuple[int, int]] = []
    with edges_path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            edges.append((int(row["from_doc_id"]), int(row["to_doc_id"])))
    return edges


def compute_pagerank(num_docs: int, edges: List[Tuple[int, int]], d: float = 0.85, iters: int = 30) -> List[float]:
    """
    Simple PageRank over doc_id range [0..num_docs-1].
    If a doc has no outlinks, it distributes to all (dangling node fix).
    """
    outlinks: List[List[int]] = [[] for _ in range(num_docs)]
    for src, dst in edges:
        if 0 <= src < num_docs and 0 <= dst < num_docs:
            outlinks[src].append(dst)

    pr = [1.0 / num_docs for _ in range(num_docs)]
    base = (1.0 - d) / num_docs

    for _ in range(iters):
        new = [base for _ in range(num_docs)]
        dangling_sum = sum(pr[i] for i in range(num_docs) if len(outlinks[i]) == 0)

        # Distribute dangling mass equally
        dangling_contrib = d * dangling_sum / num_docs
        for j in range(num_docs):
            new[j] += dangling_contrib

        for i in range(num_docs):
            outs = outlinks[i]
            if not outs:
                continue
            share = d * pr[i] / len(outs)
            for j in outs:
                new[j] += share

        pr = new

    return pr


def init_db(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA temp_store=MEMORY;")

    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS docs (
          doc_id INTEGER PRIMARY KEY,
          title TEXT NOT NULL,
          url TEXT NOT NULL,
          snippet TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS pagerank (
          doc_id INTEGER PRIMARY KEY,
          score REAL NOT NULL
        );

        -- postings: one row per (term, doc)
        CREATE TABLE IF NOT EXISTS postings (
          term TEXT NOT NULL,
          doc_id INTEGER NOT NULL,
          tf REAL NOT NULL,
          idf REAL NOT NULL,
          tfidf REAL NOT NULL,
          PRIMARY KEY (term, doc_id)
        );

        CREATE INDEX IF NOT EXISTS idx_postings_term ON postings(term);

        CREATE TABLE IF NOT EXISTS doc_norms (
          doc_id INTEGER PRIMARY KEY,
          norm REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS meta (
          key TEXT PRIMARY KEY,
          value TEXT NOT NULL
        );
        """
    )
    return conn


def build_index(sample_dir: str = "data/sample", out_dir: str = "var", shards: int = 3) -> None:
    sample = Path(sample_dir)
    docs_dir = sample / "docs"
    meta_path = sample / "metadata.csv"
    edges_path = sample / "edges.csv"

    meta = read_metadata(meta_path) if meta_path.exists() else {}
    docs = read_docs(docs_dir, meta)
    if not docs:
        raise RuntimeError(f"No docs found in {docs_dir}")

    max_doc_id = max(d.doc_id for d in docs)
    num_docs = max_doc_id + 1

    edges = read_edges(edges_path) if edges_path.exists() else []
    pr = compute_pagerank(num_docs=num_docs, edges=edges)

    # TF and DF
    tf: Dict[Tuple[str, int], float] = {}
    df: Dict[str, int] = {}

    for d in docs:
        terms = tokenize(d.body)
        counts: Dict[str, int] = {}
        for t in terms:
            counts[t] = counts.get(t, 0) + 1

        for term, c in counts.items():
            tf[(term, d.doc_id)] = float(c)
            df[term] = df.get(term, 0) + 1

    # IDF + TF-IDF and doc norms
    idf: Dict[str, float] = {}
    for term, docfreq in df.items():
        # smooth: avoid division by 0, and keep stable for small corpora
        idf[term] = math.log((num_docs + 1) / (docfreq + 1)) + 1.0

    # compute tf-idf and norms
    doc_norm_sq: Dict[int, float] = {d.doc_id: 0.0 for d in docs}
    tfidf: Dict[Tuple[str, int], float] = {}

    for (term, doc_id), tval in tf.items():
        w = tval * idf[term]
        tfidf[(term, doc_id)] = w
        doc_norm_sq[doc_id] = doc_norm_sq.get(doc_id, 0.0) + w * w

    doc_norm: Dict[int, float] = {doc_id: math.sqrt(v) if v > 0 else 1.0 for doc_id, v in doc_norm_sq.items()}

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    # Init shard DBs
    conns: List[sqlite3.Connection] = []
    db_paths: List[Path] = []
    for shard_id in range(shards):
        p = out / f"index_shard_{shard_id}.sqlite3"
        if p.exists():
            p.unlink()
        conn = init_db(p)
        conns.append(conn)
        db_paths.append(p)

    # Insert docs + pagerank into all shards (duplication for simplicity)
    for conn in conns:
        conn.executemany(
            "INSERT INTO docs(doc_id,title,url,snippet) VALUES (?,?,?,?)",
            [
                (
                    d.doc_id,
                    d.title,
                    d.url,
                    (d.body.strip().replace("\n", " ")[:180] + ("..." if len(d.body) > 180 else "")),
                )
                for d in docs
            ],
        )
        conn.executemany(
            "INSERT INTO pagerank(doc_id,score) VALUES (?,?)",
            [(i, float(pr[i])) for i in range(num_docs)],
        )
        conn.executemany(
            "INSERT INTO doc_norms(doc_id,norm) VALUES (?,?)",
            [(doc_id, float(norm)) for doc_id, norm in doc_norm.items()],
        )
        conn.executemany(
            "INSERT INTO meta(key,value) VALUES (?,?)",
            [
                ("num_docs", str(num_docs)),
                ("num_terms", str(len(df))),
                ("shards", str(shards)),
                ("sample_dir", str(sample.resolve())),
            ],
        )

    # Insert postings into correct shard by term hash
    for (term, doc_id), w in tfidf.items():
        shard_id = stable_hash(term) % shards
        conn = conns[shard_id]
        conn.execute(
            "INSERT INTO postings(term,doc_id,tf,idf,tfidf) VALUES (?,?,?,?,?)",
            (term, doc_id, float(tf[(term, doc_id)]), float(idf[term]), float(w)),
        )

    for conn in conns:
        conn.commit()
        conn.close()

    print("✅ Built Rankforge index:")
    for shard_id, p in enumerate(db_paths):
        size_kb = p.stat().st_size / 1024
        print(f"  - shard {shard_id}: {p} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    build_index()
