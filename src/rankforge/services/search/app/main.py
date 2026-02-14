from __future__ import annotations

import asyncio
import os
import statistics
import time
from dataclasses import dataclass
from typing import Any
import sqlite3
from pathlib import Path
import httpx
from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

app = FastAPI(title="Rankforge Search", version="0.1.0")

templates = Jinja2Templates(directory=os.path.join(os.path.dirname(__file__), "templates"))

DEFAULT_SHARDS = [
    "http://127.0.0.1:8011",
    "http://127.0.0.1:8012",
    "http://127.0.0.1:8013",
]


def _now_ms() -> int:
    return int(time.time() * 1000)

def _index_dir() -> str:
    return os.environ.get("RANKFORGE_INDEX_DIR", "var")


def _read_shard_meta(shard_id: int) -> dict[str, Any]:
    """
    Reads lightweight stats from the shard SQLite DB.
    Works even if shards are not running (dashboard reads files directly).
    """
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

        # meta table (we wrote this in the indexer)
        meta_rows = conn.execute("SELECT key, value FROM meta").fetchall()
        meta = {r["key"]: r["value"] for r in meta_rows}

        info["num_docs"] = int(meta.get("num_docs", "0"))
        info["num_terms"] = int(meta.get("num_terms", "0"))

        # postings count per shard (fast enough for MVP)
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

    # For num_docs/num_terms, they should match across shards (we duplicated meta).
    # Use first shard that has values.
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
    shard_ms: list[int]


QUERY_LOG: list[QueryLogRow] = []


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


async def _fanout_to_shards(q: str, k: int) -> tuple[list[dict[str, Any]], list[int]]:
    shards = _parse_shards()

    # Hard time limit so the gateway NEVER hangs.
    timeout = httpx.Timeout(connect=0.5, read=1.5, write=1.0, pool=0.5)

    async with httpx.AsyncClient(timeout=timeout) as client:
        tasks = [_fetch_shard(client, s, q, k) for s in shards]
        payloads = await asyncio.gather(*tasks, return_exceptions=False)

    shard_times = [int(p.get("_gateway_shard_ms", 0)) for p in payloads]
    return list(payloads), shard_times



def _merge_results(payloads: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
    """
    MVP merge:
    - collect shard results
    - sort by score desc
    - take top_k

    Later we'll add:
      - stable tie-breaking
      - per-term routing optimization
      - richer score breakdowns
    """
    combined: list[dict[str, Any]] = []
    for p in payloads:
        combined.extend(p.get("results", []))
    combined.sort(key=lambda x: float(x.get("score", 0.0)), reverse=True)
    return combined[:top_k]


@app.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/api/search")
async def api_search(q: str = Query(..., min_length=1), k: int = 10) -> dict[str, Any]:
    start = _now_ms()
    payloads, shard_ms = await _fanout_to_shards(q, k)
    results = _merge_results(payloads, k)
    total_ms = _now_ms() - start

    QUERY_LOG.append(QueryLogRow(ts_ms=_now_ms(), q=q, results=len(results), total_ms=total_ms, shard_ms=shard_ms))
    if len(QUERY_LOG) > 200:
        del QUERY_LOG[:50]  # keep bounded

    return {
        "q": q,
        "k": k,
        "total_ms": total_ms,
        "shards": [{"base": p.get("_shard_base"), "ms": p.get("_gateway_shard_ms"), "shard_id": p.get("shard_id")} for p in payloads],
        "results": results,
    }

@app.get("/search", response_class=HTMLResponse)
async def search_page(request: Request, q: str = Query(..., min_length=1), k: int = 10) -> HTMLResponse:
    start = _now_ms()
    payloads, shard_ms = await _fanout_to_shards(q, k)
    results = _merge_results(payloads, k)
    total_ms = _now_ms() - start

    # Log for dashboard
    QUERY_LOG.append(QueryLogRow(ts_ms=_now_ms(), q=q, results=len(results), total_ms=total_ms, shard_ms=shard_ms))
    if len(QUERY_LOG) > 200:
        del QUERY_LOG[:50]

    shards_view = []
    for p in payloads:
        shards_view.append(
            {
                "base": p.get("_shard_base"),
                "ms": p.get("_gateway_shard_ms"),
                "error": p.get("_error"),
            }
        )

    return templates.TemplateResponse(
        "results.html",
        {
            "request": request,
            "q": q,
            "k": k,
            "total_ms": total_ms,
            "shards": shards_view,
            "results": results,
        },
    )

@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request) -> HTMLResponse:
    # compute p50/p95 over last 50
    recent = QUERY_LOG[-50:]
    totals = [r.total_ms for r in recent] or [0]
    p50 = int(statistics.median(totals))
    p95 = int(sorted(totals)[max(0, int(0.95 * (len(totals) - 1)))]) if len(totals) > 1 else totals[0]

    index_stats = _read_index_stats()

    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "query_log": list(reversed(recent))[:25],
            "p50": p50,
            "p95": p95,
            "count": len(QUERY_LOG),
            "shards": _parse_shards(),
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
