"""Optional local dataset of 판례 변경 관계 (overruling edges) used as a SECONDARY evidence source (#98).

The primary evidence stays the live law.go.kr scan in ``precedent_status``. When ``LEXLINK_OVERRULE_GRAPH``
points to a JSONL file (one edge per line), responses of ``prec_status`` and ``prec_service(check_overruled)``
gain a ``dataset_check`` and ``citation_verdicts`` flags disagreements as ``ambiguous`` (확인 필요). The dataset
alone never concludes "overruled". With the variable unset (or the file unusable) nothing changes in any response.

Line format (unknown fields ignored)::

    {"overruling": {"case_no", "decided_on", "en_banc", ...},
     "overruled": {"case_no", "case_no_raw", "case_no_list", ...},
     "scope": "full|to_extent_inconsistent|partial|unknown", "quote": "...",
     "sources": [...], "dataset_version": "...", "status": "verified|single_source|conflict"}

Required: an overruled case number (``case_no_list`` / ``case_no_raw`` / ``case_no``), ``overruling.case_no``, ``status``.
The file is read lazily and re-read when its mtime/size changes. Lookups are local: no upstream call.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from typing import Any, Iterable, Optional

from .precedent_status import CaseKey, OVERRULED_FOUND, parse_case_numbers

logger = logging.getLogger(__name__)

ENV_VAR = "LEXLINK_OVERRULE_GRAPH"
STATUSES = ("verified", "single_source", "conflict")
SCOPES = ("full", "to_extent_inconsistent", "partial", "unknown")
QUOTE_MAX = 400
DRAFT_NOTE = "초안(변호사 미검수, AI 추출) 보조 근거"

# dataset_check.status
AGREES, DATASET_ONLY, LIVE_ONLY, NOT_IN_DATASET, CONFLICT = (
    "agrees", "dataset_only", "live_only", "not_in_dataset", "conflict_in_dataset")


def _s(v: Any) -> str:
    return v.strip() if isinstance(v, str) else ""


def _numbers(v: Any) -> list[str]:
    if isinstance(v, str):
        return [v]
    if isinstance(v, (list, tuple)):
        return [x for x in v if isinstance(x, str)]
    return []


def _parse_edge(obj: Any) -> Optional[tuple[dict, list[CaseKey]]]:
    """(compact edge, overruled case keys) or None when a required field is missing/invalid."""
    if not isinstance(obj, dict):
        return None
    ing, ed = obj.get("overruling"), obj.get("overruled")
    if not isinstance(ing, dict) or not isinstance(ed, dict):
        return None
    status = _s(obj.get("status"))
    ing_no = _s(ing.get("case_no"))
    if status not in STATUSES or not ing_no:
        return None
    keys: list[CaseKey] = []
    for text in _numbers(ed.get("case_no_list")) + _numbers(ed.get("case_no_raw")) + _numbers(ed.get("case_no")):
        for k in parse_case_numbers(text):
            if k not in keys:
                keys.append(k)
    if not keys:
        return None
    scope = _s(obj.get("scope"))
    quote = _s(obj.get("quote"))
    if len(quote) > QUOTE_MAX:
        quote = quote[:QUOTE_MAX] + "…"
    sources = obj.get("sources")
    edge = {
        "overruling": {"case_no": ing_no, "decided_on": ing.get("decided_on"), "en_banc": ing.get("en_banc")},
        "scope": scope if scope in SCOPES else "unknown",
        "quote": quote,
        "status": status,
        "sources": sources if isinstance(sources, list) else [],
        "dataset_version": obj.get("dataset_version"),
    }
    return edge, keys


class OverruleGraph:
    """Thread-safe lazy loader around one JSONL path."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._path: Optional[str] = None
        self._sig: Any = None
        self._index: Optional[dict[CaseKey, list[dict]]] = None   # None = no usable dataset
        self._versions: list[str] = []
        self._warned: Optional[tuple] = None

    def _warn(self, path: str, why: str) -> None:
        marker = (path, why)
        if self._warned != marker:
            self._warned = marker
            logger.warning("%s=%s: %s; continuing without the dataset", ENV_VAR, path, why)

    def _load(self, path: str) -> None:
        try:
            st = os.stat(path)
        except OSError as e:
            self._index, self._sig, self._path = None, ("missing",), path
            self._warn(path, f"cannot read ({type(e).__name__})")
            return
        sig = (st.st_mtime_ns, st.st_size)
        if path == self._path and sig == self._sig:
            return
        self._path, self._sig = path, sig
        index: dict[CaseKey, list[dict]] = {}
        versions: set[str] = set()
        good = bad = 0
        try:
            with open(path, "r", encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        parsed = _parse_edge(json.loads(line))
                    except ValueError:
                        parsed = None
                    if parsed is None:
                        bad += 1
                        continue
                    good += 1
                    edge, keys = parsed
                    if edge["dataset_version"]:
                        versions.add(str(edge["dataset_version"]))
                    for k in keys:
                        index.setdefault(k, []).append(edge)
        except (OSError, UnicodeDecodeError) as e:
            self._index = None
            self._warn(path, f"unreadable file ({type(e).__name__})")
            return
        if bad and not good:
            self._index = None
            self._warn(path, f"no valid line ({bad} skipped)")
            return
        if bad:
            logger.warning("%s=%s: skipped %d unusable line(s), loaded %d", ENV_VAR, path, bad, good)
        self._index, self._versions, self._warned = index, sorted(versions), None

    def snapshot(self) -> Optional[tuple[dict[CaseKey, list[dict]], list[str]]]:
        path = os.getenv(ENV_VAR, "").strip()
        if not path:
            return None
        with self._lock:
            self._load(path)
            return None if self._index is None else (self._index, self._versions)


_GRAPH = OverruleGraph()


def enabled() -> bool:
    return _GRAPH.snapshot() is not None


def dataset_check(keys: Iterable[CaseKey], live_status: Optional[str]) -> Optional[dict]:
    """``dataset_check`` for the target case keys (the typed case plus joined numbers), or None when no dataset
    is configured/usable. ``live_status`` is the live ``overruling_status`` (None when the scan did not run)."""
    snap = _GRAPH.snapshot()
    if snap is None:
        return None
    index, versions = snap
    seen: dict[int, dict] = {}
    for k in keys:
        for e in index.get(k, ()):
            seen.setdefault(id(e), e)
    edges = list(seen.values())
    order = {s: i for i, s in enumerate(STATUSES)}
    edges.sort(key=lambda e: order[e["status"]])
    verified = any(e["status"] == "verified" for e in edges)
    live = live_status == OVERRULED_FOUND
    if any(e["status"] == "conflict" for e in edges):
        status = CONFLICT
    elif verified:
        status = AGREES if live else DATASET_ONLY
    else:
        status = LIVE_ONLY if live else NOT_IN_DATASET
    used = sorted({str(e["dataset_version"]) for e in edges if e["dataset_version"]}) or versions
    return {"status": status, "edges": edges, "dataset_version": ", ".join(used) or None, "note": DRAFT_NOTE}
