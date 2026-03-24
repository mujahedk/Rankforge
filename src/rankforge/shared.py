"""
Shared utilities used across the indexer, shard service, and gateway.

Keeping these in one place ensures that term hashing is identical at index
time and query time — if they ever diverged, documents would be routed to the
wrong shard and return zero results.
"""
from __future__ import annotations

import re

WORD_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return WORD_RE.findall(text.lower())


def stable_hash(s: str) -> int:
    """FNV-1a 32-bit hash.

    Python's built-in hash() is randomized per process (PYTHONHASHSEED), so
    we use this deterministic variant to guarantee consistent shard assignment
    across the indexer, shard services, and gateway.
    """
    h = 2166136261
    for ch in s.encode("utf-8"):
        h ^= ch
        h = (h * 16777619) & 0xFFFFFFFF
    return h
