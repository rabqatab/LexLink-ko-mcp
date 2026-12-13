"""
Intelligent caching for LexLink API responses.

Features:
- Per-tool TTL (search=1hr, service=24hr, aiSearch=30min)
- Semantic cache: normalizes queries so similar queries hit same cache
- LRU eviction when max entries reached
- Cache stats for monitoring
"""

import hashlib
import json
import logging
import os
import threading
import time
from collections import OrderedDict
from typing import Optional

logger = logging.getLogger(__name__)


# Default TTL per tool category (seconds)
TTL_CONFIG = {
    # Search tools — data changes slowly, 1 hour is safe
    "search": 3600,
    # Service tools — law text is stable, 24 hours
    "service": 86400,
    # AI search — results may vary, 30 minutes
    "ai": 1800,
    # Knowledge base — reference data, 24 hours
    "kb": 86400,
    # Default fallback
    "default": 3600,
}

# Map tool targets to TTL categories
TARGET_TTL_MAP = {
    # Search tools → 1hr
    "eflaw": "search", "law": "search", "elaw": "search",
    "admrul": "search", "ordin": "search", "ordinLsCon": "search",
    "prec": "search", "detc": "search", "expc": "search", "decc": "search",
    "trty": "search", "lnkLs": "search", "lnkLsOrdJo": "search", "lnkDep": "search",
    # AI tools → 30min
    "aiSearch": "ai", "aiRltLs": "ai",
    # Knowledge base → 24hr
    "lstrmAI": "kb", "dlytrm": "kb", "lstrmRlt": "kb", "dlytrmRlt": "kb",
    "lstrmRltJo": "kb", "joRltLstrm": "kb", "lsRlt": "kb",
    # Committee/ministry/tribunal search → 1hr
    "ppc": "search", "eiac": "search", "ftc": "search", "acr": "search",
    "fsc": "search", "nlrc": "search", "kcc": "search", "iaciac": "search",
    "oclt": "search", "ecc": "search", "sfc": "search", "nhrck": "search",
    "ttSpecialDecc": "search", "kmstSpecialDecc": "search",
    "acrSpecialDecc": "search", "adapSpecialDecc": "search",
}


def _normalize_query(query: str) -> str:
    """Normalize a query for semantic cache matching.

    Strips whitespace, lowercases, removes common particles/suffixes
    so "민법 제3조" and "민법  제3조 " hit the same cache.
    """
    if not query:
        return ""
    q = query.strip().lower()
    # Normalize whitespace
    q = " ".join(q.split())
    return q


def _make_cache_key(target: str, params: dict) -> str:
    """Create a stable cache key from target + params.

    Normalizes query strings and sorts params for consistent keys.
    """
    # Extract and normalize query
    query = _normalize_query(params.get("query", params.get("QUERY", "")))

    # Response format must be part of the key: a JSON body cached for one
    # request must never be served to a later XML/HTML request (audit 2026-10-25).
    fmt = str(params.get("type", params.get("TYPE", "JSON")) or "JSON").upper()

    # Build key parts: target + format + sorted non-empty params
    key_parts = [f"t={target}", f"f={fmt}", f"q={query}"]
    for k in sorted(params.keys()):
        if k.lower() in ("oc", "type", "query"):
            continue  # Skip auth, already-handled format, and already-handled query
        v = params[k]
        if v is not None and str(v).strip():
            key_parts.append(f"{k}={v}")

    key_str = "|".join(key_parts)
    return hashlib.md5(key_str.encode("utf-8")).hexdigest()


def _contains_request_oc(response: dict) -> bool:
    """True when the current request's own OC (per-request header OC) occurs literally in
    ``response``. The server env OC is masked literally before caching (``redact_oc(shared=True)``)."""
    from .oc_context import get_request_oc
    oc = get_request_oc()
    if not oc:
        return False
    try:
        text = json.dumps(response, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return True  # cannot check: do not share
    return oc in text


class ResponseCache:
    """LRU cache with per-tool TTL for API responses."""

    def __init__(self, max_entries: int = 500, max_bytes: Optional[int] = None):
        self._cache: OrderedDict[str, tuple[float, dict]] = OrderedDict()
        self._max_entries = max_entries
        # byte cap (#91: whole law bodies, several MB each, are now cached more often). Size = length of
        # raw_content (characters), a cheap proxy. LEXLINK_CACHE_MAX_BYTES overrides; default 128 MB.
        default_bytes = 128 * 1024 * 1024
        if max_bytes is None:
            env = os.getenv("LEXLINK_CACHE_MAX_BYTES", "").strip()
            try:
                max_bytes = int(env) if env else default_bytes
            except ValueError:
                logger.warning("LEXLINK_CACHE_MAX_BYTES is not an integer; using the default (128 MB)")
                max_bytes = default_bytes
            if max_bytes <= 0:
                logger.warning("LEXLINK_CACHE_MAX_BYTES must be positive; using the default (128 MB)")
                max_bytes = default_bytes
        self._max_bytes = max_bytes if max_bytes > 0 else default_bytes
        self._sizes: dict[str, int] = {}
        self._bytes = 0
        self._hits = 0
        self._misses = 0
        # tool functions run in worker threads (mcp runs sync tools via anyio.to_thread)
        self._lock = threading.RLock()

    def get(self, target: str, params: dict) -> Optional[dict]:
        """Look up cached response. Returns None on miss or expiry."""
        with self._lock:
            return self._get(target, params)

    def _get(self, target: str, params: dict) -> Optional[dict]:
        key = _make_cache_key(target, params)

        if key not in self._cache:
            self._misses += 1
            return None

        timestamp, response = self._cache[key]
        ttl = self._get_ttl(target)

        if time.time() - timestamp > ttl:
            # Expired
            self._drop(key)
            self._misses += 1
            return None

        # Hit — move to end (most recently used)
        self._cache.move_to_end(key)
        self._hits += 1
        logger.debug(f"Cache HIT: {target} (key={key[:8]})")
        # Shallow copy: callers add/replace top-level keys (ranked_data, raw_content...)
        # and must never alter the shared cached entry.
        return dict(response)

    def put(self, target: str, params: dict, response: dict) -> None:
        """Store a response in cache. Only caches successful responses."""
        with self._lock:
            self._put(target, params, response)

    def _put(self, target: str, params: dict, response: dict) -> None:
        if response.get("status") != "ok":
            return  # Don't cache errors
        if _contains_request_oc(response):
            # The caller's own OC (X-LexLink-OC) appears literally in the body (e.g. echoed in
            # free text; OC= params and OC fields are already blanked). The cache is shared by
            # all callers, so the body is served to this caller only (masked in its own copy)
            # and not stored. Masking it here instead could corrupt the body for everyone
            # (an OC such as "totalCnt").
            logger.debug(f"Cache SKIP (request OC in body): {target}")
            return

        key = _make_cache_key(target, params)
        raw = response.get("raw_content")
        size = len(raw) if isinstance(raw, (str, bytes)) else 0
        if self._max_bytes and size > self._max_bytes:
            return   # one response larger than the whole cap is never stored
        if key in self._cache:
            self._drop(key)

        # Evict oldest if at capacity (entries or bytes)
        while self._cache and (len(self._cache) >= self._max_entries
                               or (self._max_bytes and self._bytes + size > self._max_bytes)):
            self._drop(next(iter(self._cache)))

        self._cache[key] = (time.time(), dict(response))
        self._sizes[key] = size
        self._bytes += size
        logger.debug(f"Cache PUT: {target} (key={key[:8]})")

    def _drop(self, key: str) -> None:
        self._cache.pop(key, None)
        self._bytes -= self._sizes.pop(key, 0)

    def invalidate(self, target: str = None) -> int:
        """Clear cache entries. If target given, only clear that target's entries."""
        with self._lock:
            return self._invalidate(target)

    def _invalidate(self, target: str = None) -> int:
        if target is None:
            count = len(self._cache)
            self._cache.clear()
            self._sizes.clear()
            self._bytes = 0
            return count

        # Selective invalidation — need to rebuild since keys are hashed
        # Just clear all for now (target-specific invalidation would need key→target mapping)
        count = len(self._cache)
        self._cache.clear()
        self._sizes.clear()
        self._bytes = 0
        return count

    def stats(self) -> dict:
        """Return cache statistics."""
        with self._lock:
            return self._stats()

    def _stats(self) -> dict:
        total = self._hits + self._misses
        return {
            "entries": len(self._cache),
            "max_entries": self._max_entries,
            "bytes": self._bytes,
            "max_bytes": self._max_bytes,
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": f"{self._hits / total * 100:.1f}%" if total > 0 else "N/A",
            "total_requests": total,
        }

    def _get_ttl(self, target: str) -> int:
        """Get TTL for a given API target."""
        # Check direct target match
        category = TARGET_TTL_MAP.get(target)
        if category:
            return TTL_CONFIG[category]

        # Ministry interpretations: upstream targets are "{code}CgmExpc" (e.g. moelCgmExpc)
        if target.endswith("CgmExpc") or target.startswith("cgmExpc"):
            return TTL_CONFIG["search"]
        # Ordinance linkage family (lnkOrd / lnkLsOrd / lnkOrg) and special tribunals
        if target.startswith("lnk") or target.endswith("SpecialDecc"):
            return TTL_CONFIG["search"]

        # Service endpoints (lawService.do targets)
        # These are typically called with specific IDs — cache longer
        return TTL_CONFIG["default"]


# Global singleton cache instance
_cache = ResponseCache(max_entries=500)


def get_cache() -> ResponseCache:
    """Get the global cache instance."""
    return _cache
