from __future__ import annotations

import asyncio
import os
import sqlite3
import statistics
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from rankforge.shared import tokenize, stable_hash

app = FastAPI(title="Rankforge Search", version="0.1.0")

templates = Jinja2Templates(directory=os.path.join(os.path.dirname(__file__), "templates"))

DEFAULT_SHARDS = [
    "http://127.0.0.1:8011",
    "http://127.0.0.1:8012",
    "http://127.0.0.1:8013",
]

def _shards_for_query(q: str) -> list[str]:
    shards = _parse_shards()
    n = len(shards)

    terms = tokenize(q)
    if not terms:
        return shards

    shard_ids = sorted({stable_hash(t) % n for t in terms})
    return [shards[i] for i in shard_ids]

def _now_ms() -> int:
    return int(time.time() * 1000)

def _index_dir() -> str:
    return os.environ.get("RANKFORGE_INDEX_DIR", "var")


def _read_shard_meta(shard_id: int) -> dict[str, Any]:
    # Reads directly from the SQLite file — works even if the shard service is down.
    db_path = Path(_index_dir()) / f"index_shard_{shard_id}.sqlite3"
    info: dict[str, Any] = {
        "shard_id": shard_id,
        "db_path": str(db_path),
        "db_exists": db_path.exists(),
        "db_kb": round(db_path.stat().st_size / 1024, 1) if db_path.exists() else None,
        "num_docs": None,
        "num_terms": None,
        "postings_rows": None,
        "error": None,
    }

    if not db_path.exists():
        return info

    try:
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row

        meta_rows = conn.execute("SELECT key, value FROM meta").fetchall()
        meta = {r["key"]: r["value"] for r in meta_rows}

        info["num_docs"] = int(meta.get("num_docs", "0"))
        info["num_terms"] = int(meta.get("num_terms", "0"))

        row = conn.execute("SELECT COUNT(*) AS c FROM postings").fetchone()
        info["postings_rows"] = int(row["c"]) if row else 0

        conn.close()
        return info
    except Exception as e:
        info["error"] = repr(e)
        return info

def _read_index_stats() -> dict[str, Any]:
    shards = _parse_shards()
    shard_count = len(shards)

    shard_infos = [_read_shard_meta(i) for i in range(shard_count)]

    # num_docs and num_terms are replicated to every shard; use any that has them.
    num_docs = next((s["num_docs"] for s in shard_infos if isinstance(s.get("num_docs"), int) and s["num_docs"] > 0), 0)
    num_terms = next((s["num_terms"] for s in shard_infos if isinstance(s.get("num_terms"), int) and s["num_terms"] > 0), 0)

    total_postings = sum(s["postings_rows"] or 0 for s in shard_infos)

    return {
        "index_dir": _index_dir(),
        "shard_count": shard_count,
        "num_docs": num_docs,
        "num_terms": num_terms,
        "total_postings": total_postings,
        "shards": shard_infos,
    }


@dataclass
class QueryLogRow:
    ts_ms: int
    q: str
    results: int
    total_ms: int
    shards_queried: int
    shards_total: int
    shard_ms: list[int]


QUERY_LOG: list[QueryLogRow] = []


def _log_query(q: str, results: int, total_ms: int, selected: list[str], all_shards: list[str], shard_ms: list[int]) -> None:
    QUERY_LOG.append(QueryLogRow(
        ts_ms=_now_ms(), q=q, results=results, total_ms=total_ms,
        shards_queried=len(selected), shards_total=len(all_shards), shard_ms=shard_ms,
    ))
    if len(QUERY_LOG) > 200:
        del QUERY_LOG[:50]


def _parse_shards() -> list[str]:
    raw = os.environ.get("RANKFORGE_SHARDS", "")
    if raw.strip():
        return [s.strip() for s in raw.split(",") if s.strip()]
    return DEFAULT_SHARDS


async def _fetch_shard(client: httpx.AsyncClient, base: str, q: str, k: int) -> dict[str, Any]:
    start = _now_ms()
    url = f"{base}/api/shard/search"
    try:
        r = await client.get(url, params={"q": q, "k": k})
        r.raise_for_status()
        payload = r.json()
        payload["_gateway_shard_ms"] = _now_ms() - start
        payload["_shard_base"] = base
        payload["_error"] = None
        return payload
    except Exception as e:
        return {
            "shard_id": None,
            "q": q,
            "k": k,
            "results": [],
            "_gateway_shard_ms": _now_ms() - start,
            "_shard_base": base,
            "_error": repr(e),
        }


async def _fanout_to_shards(q: str, k: int) -> tuple[list[dict[str, Any]], list[int], list[str], list[str]]:
    all_shards = _parse_shards()
    selected = _shards_for_query(q)
    skipped = [s for s in all_shards if s not in selected]

    timeout = httpx.Timeout(connect=0.5, read=1.5, write=1.0, pool=0.5)
    async with httpx.AsyncClient(timeout=timeout) as client:
        tasks = [_fetch_shard(client, s, q, k) for s in selected]
        payloads = await asyncio.gather(*tasks, return_exceptions=False)

    shard_times = [int(p.get("_gateway_shard_ms", 0)) for p in payloads]
    return list(payloads), shard_times, selected, skipped


def _merge_results(payloads: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
    # Deduplicate by doc_id, keeping the highest score for each document.
    # A doc can score on multiple shards if its terms hash to different shards;
    # we keep the best partial score rather than double-counting.
    best: dict[int, dict[str, Any]] = {}
    for p in payloads:
        for r in p.get("results", []):
            doc_id = r.get("doc_id")
            if doc_id is None:
                continue
            if doc_id not in best or float(r.get("score", 0.0)) > float(best[doc_id].get("score", 0.0)):
                best[doc_id] = r
    combined = sorted(best.values(), key=lambda x: float(x.get("score", 0.0)), reverse=True)
    return combined[:top_k]


@app.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/api/search")
async def api_search(q: str = Query(..., min_length=1), k: int = 10) -> dict[str, Any]:
    start = _now_ms()
    payloads, shard_ms, selected, skipped = await _fanout_to_shards(q, k)
    results = _merge_results(payloads, k)
    total_ms = _now_ms() - start

    all_shards = _parse_shards()
    _log_query(q, len(results), total_ms, selected, all_shards, shard_ms)

    return {
        "q": q,
        "k": k,
        "total_ms": total_ms,
        "shards_queried": len(selected),
        "shards_total": len(all_shards),
        "shards": [{"base": p.get("_shard_base"), "ms": p.get("_gateway_shard_ms"), "shard_id": p.get("shard_id")} for p in payloads],
        "results": results,
    }

@app.get("/search", response_class=HTMLResponse)
async def search_page(request: Request, q: str = Query(..., min_length=1), k: int = 10) -> HTMLResponse:
    start = _now_ms()
    payloads, shard_ms, selected, skipped = await _fanout_to_shards(q, k)
    results = _merge_results(payloads, k)
    total_ms = _now_ms() - start

    all_shards = _parse_shards()
    _log_query(q, len(results), total_ms, selected, all_shards, shard_ms)

    queried_view = [{"base": p.get("_shard_base"), "ms": p.get("_gateway_shard_ms"), "error": p.get("_error")} for p in payloads]
    skipped_view = [{"base": s} for s in skipped]

    return templates.TemplateResponse(
        "results.html",
        {
            "request": request,
            "q": q,
            "k": k,
            "total_ms": total_ms,
            "shards_queried": queried_view,
            "shards_skipped": skipped_view,
            "results": results,
        },
    )

@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request) -> HTMLResponse:
    recent = QUERY_LOG[-50:]
    totals = [r.total_ms for r in recent] or [0]
    p50 = int(statistics.median(totals))
    p95 = int(sorted(totals)[max(0, int(0.95 * (len(totals) - 1)))]) if len(totals) > 1 else totals[0]

    index_stats = _read_index_stats()

    # Build a display-friendly shard list: [{"label": "shard-0 :8011", "url": "http://..."}]
    shards_display = []
    for i, url in enumerate(_parse_shards()):
        port = url.rsplit(":", 1)[-1]
        shards_display.append({"label": f"shard-{i} :{port}", "url": url})

    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "query_log": list(reversed(recent))[:25],
            "p50": p50,
            "p95": p95,
            "count": len(QUERY_LOG),
            "shards": shards_display,
            "index": index_stats,
        },
    )


@app.get("/api/metrics")
def api_metrics() -> dict[str, Any]:
    recent = QUERY_LOG[-50:]
    totals = [r.total_ms for r in recent]
    return {
        "queries_total": len(QUERY_LOG),
        "recent_window": len(recent),
        "total_ms": totals,
        "shards": _parse_shards(),
    }

@app.post("/api/clear_log")
def clear_log() -> dict[str, Any]:
    QUERY_LOG.clear()
    return {"ok": True, "cleared": True}
