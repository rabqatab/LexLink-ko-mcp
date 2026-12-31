"""Response-size limits for search tools (issue #106).

Why: a search with ``display=100`` used to be 60,000-320,000 characters of pretty JSON (e.g.
``prec_search`` with the full-text default: 96,469), more than half of it the same rows twice
(``raw_content`` is the upstream body as one escaped string, ``ranked_data``/``parsed_data`` the
same rows parsed). Generic MCP clients do not read results that large in place: Claude Code moves a
tool result of about 50,000 characters or more to a file. (The LexAgent app is not the reason: it
reads ``ranked_data``, else the parsed ``raw_content``, else the whole dict, serializes it compactly
without links and cuts that at 24,000 characters. For tools with ``ranked_data`` it never saw the
duplication and does not see ``size_note``/``statement``; for ``parsed_data``-only tools it falls back
to the whole dict once ``raw_content`` is gone, so it then does.)

The limits count the text the client receives: the pretty JSON (indent=2) the MCP SDK makes from
the tool's dict. They apply to the MCP-facing call of the search tools only (``server.py``), on
every deployment (also without SLIM_RESPONSE). Two thresholds:

1. A result within ``LEXLINK_SEARCH_MAX_CHARS`` (soft, default 22,000) is returned unchanged.
2. Over it, ``raw_content`` (and its ``id_note``) is left out (also when only the hard limit is on,
   before any row is cut) when ``ranked_data``/``parsed_data``
   carries the same rows; ``raw_content_omitted: true`` and ``size_note`` say so. No row is lost.
3. Only if the result is still over ``LEXLINK_SEARCH_HARD_MAX_CHARS`` (hard, default 45,000, a
   margin under the ~50,000-character spill) are trailing rows of the page's row list dropped (tools
   with ``display`` only; the first N rows in the order the tool returned stay). A body that only
   exists as ``raw_content`` (e.g. ``elaw_search`` without ranking) is cut inside the JSON string.
   ``rows_returned``, ``rows_omitted``, ``total_count`` and ``next`` (page/display continuing right
   after the last returned row) say what was left out, and a Korean line goes into ``warnings``
   (the field clients such as LexAgent forward to the model). Rows are never dropped silently.

Offsets use the display the tool served (law_search, ordin_search and lnkLs_search serve more than
100; a ``display_capped`` warning means 100; a page that is not the last but holds fewer upstream rows
than requested means the upstream capped silently, and its row count is used). ``next`` is null when following it could skip rows:
when the rows were re-ranked within the one upstream page (keyword search with display=100 on page
2+, display > 100, or ``lnkLs_search``, which ranks without the over-fetch window), for ``aiSearch``
(``page`` is ignored) and for ``prec_search`` with ``case_type``. For a re-ranked page ``refetch``
names consecutive pages of a smaller display (100/50/25/...) that hold the same upstream rows again,
with the exact page numbers. type=XML pages the same way as JSON (the over-fetch window asks the
upstream for display=100 in both formats since #111).
``sort`` is suggested only where it turns the re-ranking off (prec, detc, expc, decc, special_decc).
``ranked_data``'s ``display``/``numOfRows`` keep the requested values.

Two tools that cannot page with page/display (issues #118, #121):

* ``aiSearch`` (``page`` is ignored upstream): rows are not dropped first. The first ``k`` rows keep
  their full text and the rest become compact (``compact_row``: identifiers plus ``조문내용_발췌``,
  the full article via law_josub), with the largest ``k`` that fits; ``rows_compacted`` and a warning
  say so. Only if every row compact is still over the hard limit are trailing compact rows dropped
  (warned; they cannot be fetched with this tool).
* ``lstrm_rlt_jo_search`` (one lookup, rows nested under each term in ``법령용어 → 연계법령``): the
  tool pages the nested list with ``offset``/``limit``; over the hard limit the first nested rows
  that fit stay and ``next`` is ``{offset, limit}`` (the requested limit, else the rows that fit).

Service tools are not cut. On the service tools with ``offset``/``max_chars`` paging, a whole-text
answer over the soft limit keeps everything and gains a ``size_note`` naming that paging.

``0``/``off`` turns a limit off.
"""
from __future__ import annotations

import functools
import inspect
import json
import logging
import os
from typing import Any, Optional

import contextvars

import pydantic_core

from ._helpers import slim_enabled

logger = logging.getLogger(__name__)

# #127: a law_service/eflaw_service paging call leaves {"rebuild": max_chars -> final answer} here
PAGE_REBUILD: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar("lexlink_page_rebuild", default=None)

SEARCH_MAX_CHARS_DEFAULT = 22_000        # soft: raw_content is dropped above this
SEARCH_HARD_MAX_CHARS_DEFAULT = 45_000   # hard: rows are dropped above this (Claude Code spills ~50K)
SEARCH_MAX_CHARS_MIN = 4_000
MAX_DISPLAY = 100
OVER_FETCH_WINDOW = 100
ROW_CONTAINERS = ("ranked_data", "parsed_data")
# tools whose page argument is not a row offset: no page/display continuation exists
NO_PAGE_TOOLS = frozenset({"aiSearch"})
# tools that rank keyword rows within each upstream page without the over-fetch window
NO_WINDOW_TOOLS = frozenset({"lnkLs_search"})
# #121: aiSearch cannot page, so rows that do not fit with full text are kept in a compact form
# (identifiers + a short excerpt; the full article via law_josub) instead of being dropped.
COMPACT_ROW_TOOLS = frozenset({"aiSearch"})
COMPACT_DROP_FIELDS = frozenset({"법령편장절관코드", "소관부처코드", "조문일련번호", "공포번호", "공포일자",
                                 "제개정구분명", "소관부처명"})
COMPACT_EXCERPT_CHARS = 60
COMPACT_EXCERPT_FIELDS = ("조문내용",)   # only these become ``<field>_발췌``; names, titles and ids stay whole
# #118: tools whose rows are nested under each term (no display/page upstream): (outer key, row list key).
# The tool pages the nested list with offset/limit; the hard-limit cut keeps the first rows and sets next.
NESTED_ROW_TOOLS = {"lstrm_rlt_jo_search": ("법령용어", "연계법령")}
_OFF = {"0", "off", "false", "no", "none"}


def _env_chars(name: str, default: int) -> Optional[int]:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    if raw in _OFF:
        return None
    try:
        return max(int(raw.replace(",", "").replace("_", "")), SEARCH_MAX_CHARS_MIN)
    except ValueError:
        logger.warning("%s=%r is not a number; using %d", name, raw, default)
        return default


def search_max_chars() -> Optional[int]:
    """Soft limit (raw_content is dropped above it), or None when turned off."""
    return _env_chars("LEXLINK_SEARCH_MAX_CHARS", SEARCH_MAX_CHARS_DEFAULT)


def search_hard_max_chars() -> Optional[int]:
    """Hard limit (rows are dropped above it), or None when turned off."""
    return _env_chars("LEXLINK_SEARCH_HARD_MAX_CHARS", SEARCH_HARD_MAX_CHARS_DEFAULT)


def text_len(obj: Any) -> int:
    """Characters of the text the MCP SDK sends for a dict tool result (its own serializer)."""
    return len(pydantic_core.to_json(obj, fallback=str, indent=2).decode())


def _longest_row_list(c: dict):
    best = None
    for k, v in c.items():
        if isinstance(v, list) and len(v) > 1 and all(isinstance(x, dict) for x in v):
            if best is None or len(v) > len(best[1]):
                best = (k, v)
    return best


def _row_list(result: dict):
    """``(container key, list key, rows)`` of the page's row list, or None.

    The row list is the longest list of dicts directly under ``ranked_data`` or ``parsed_data``
    (the list that ``page``/``display`` count). Nested lists (one law's related laws, ...) are not
    rows of the page and are never cut."""
    for ck in ROW_CONTAINERS:
        c = result.get(ck)
        if isinstance(c, dict):
            best = _longest_row_list(c)
            if best:
                return ck, best[0], best[1]
    return None


def _raw_rows(result: dict):
    """``(parsed raw JSON, root key, list key, rows)`` when the rows only exist in a JSON raw_content."""
    raw = result.get("raw_content")
    if not isinstance(raw, str) or raw.lstrip()[:1] != "{" or any(isinstance(result.get(ck), dict) for ck in ROW_CONTAINERS):
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict) or len(data) != 1:
        return None
    root = next(iter(data))
    if not isinstance(data[root], dict):
        return None
    best = _longest_row_list(data[root])
    return (data, root, best[0], best[1]) if best else None


def _total(result: dict) -> Optional[int]:
    from ._helpers import _total_count
    total = _total_count(result)
    if total is not None:
        return total
    for ck in ROW_CONTAINERS:
        c = result.get(ck)
        if isinstance(c, dict):
            for k in ("totalCnt", "검색결과개수", "total"):
                v = c.get(k)
                if v not in (None, ""):
                    try:
                        return int(str(v).replace(",", "").strip())
                    except ValueError:
                        pass
    return None


def _int(v, default: int) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def next_hint(offset: int, n: int) -> dict:
    """page/display that start right after row ``offset`` (0-based count of rows already returned),
    with a page of at most ``n`` rows. An exact page boundary is preferred down to n/2 rows;
    otherwise the page starts up to ``overlap_rows`` rows earlier (repeats, never gaps)."""
    n = max(1, min(n, MAX_DISPLAY))
    for d in range(n, max(1, (n + 1) // 2) - 1, -1):
        if offset % d == 0:
            return {"page": offset // d + 1, "display": d}
    page = offset // n + 1
    return {"page": page, "display": n, "overlap_rows": offset - (page - 1) * n}


REFETCH_DISPLAYS = (100, 50, 25, 20, 10, 5, 1)


def refetch_hint(page: int, display: int, n: int, served_rows: Optional[int] = None) -> dict:
    """Consecutive pages of a smaller display that together hold every upstream row of page ``page``
    of the served ``display`` (rows ``(page-1)*display+1`` .. ``+served_rows``), possibly with a few rows
    before and after it. Pages of display <= 100 at those offsets read the same upstream rows as a set
    (within the first 100 the ranked window, past it upstream order; lnkLs ranks each small page), so
    nothing is skipped. The display is the largest of 100/50/25/20/10/5/1 that is <= ``n`` (rows that fit)."""
    d = next(x for x in REFETCH_DISPLAYS if x <= max(1, min(n, MAX_DISPLAY)))
    first0 = (page - 1) * display
    last0 = first0 + max(1, served_rows if served_rows is not None else display) - 1
    first, last = first0 // d + 1, last0 // d + 1
    return {"page": first, "display": d, "pages": last - first + 1,
            "rows_from": first0 + 1, "rows_to": last0 + 1}


# tools whose explicit ``sort`` turns the relevance re-ranking off (ranking_field is None when sort is set)
SORT_DISABLES_RANKING = frozenset({"prec_search", "detc_search", "expc_search", "decc_search", "special_decc_search"})


def served_display(result: dict, args: dict, page_rows: int, total: Optional[int] = None) -> int:
    """The display the tool actually served. Some tools (law_search, ordin_search, lnkLs_search) serve
    more than 100; a ``display_capped`` warning means 100 (cgm_expc, oldAndNew, thdCmp, lstrm, licbyl,
    lsHstInf, lsJoHstInf, delHst and lsAbrv used to serve 100 for display=150 without it; they report it
    now). Fallback for a cap nobody reports: when a page that is not the last one holds fewer upstream
    rows than requested, the served display is that row count (this check cannot see a cap near the
    last page, hence the warnings)."""
    page = max(1, _int(args.get("page"), 1))
    d = max(1, _int(args.get("display"), page_rows))
    warns = result.get("warnings") or []
    if d > MAX_DISPLAY and any(isinstance(w, str) and w.startswith("display_capped") for w in warns):
        return MAX_DISPLAY
    upstream_rows = _int(result.get("rows_before_grouping"), page_rows)  # prec groups duplicates after
    if 0 < upstream_rows < d and total is not None and (page - 1) * d + upstream_rows < total:
        return upstream_rows
    return d


def _reranked(rows: list) -> bool:
    """True when the rows' upstream positions (``rank``, the renamed upstream ``id``) are not in order."""
    ranks = []
    for r in rows:
        v = r.get("rank", r.get("id")) if isinstance(r, dict) else None
        try:
            ranks.append(int(str(v).strip()))
        except (TypeError, ValueError):
            return False
    return any(b <= a for a, b in zip(ranks, ranks[1:]))


def _adjust_after_cut(tool: str, out: dict, container: Optional[dict], kept: list) -> None:
    """Keep per-page side fields in step with the kept rows (``display``/``numOfRows`` keep the
    requested values; ``rows_returned`` says how many rows are on the page)."""
    if tool != "prec_search":
        return
    groups = out.get("duplicate_groups")
    if isinstance(groups, list):
        ids = {str(r.get("판례일련번호", "")) for r in kept if isinstance(r, dict)}
        left = [g for g in groups if not isinstance(g, dict) or str(g.get("representative", "")) in ids]
        if left:
            out["duplicate_groups"] = left
        else:
            out.pop("duplicate_groups", None)
            out.pop("duplicate_groups_note", None)
    if "rows_before_grouping" in out:
        out["rows_before_grouping"] = sum(1 + len(r.get("same_case_ids") or []) for r in kept if isinstance(r, dict))
    if "date_warning_rows" in out:
        n = sum(1 for r in kept if isinstance(r, dict) and r.get("date_warning"))
        if n:
            out["date_warning_rows"] = n
        else:
            out.pop("date_warning_rows", None)
    ctf = out.get("case_type_filter")
    if isinstance(ctf, dict):
        out["case_type_filter"] = {**ctf, "rows_after_filter": len(kept),
                                   "rows_after_filter_before_size_cut": ctf.get("rows_after_filter")}


def compact_row(row: Any) -> Any:
    """A row cut down to its identifiers: verbose metadata fields are left out and the article text
    (조문내용) is replaced by ``조문내용_발췌`` (its first COMPACT_EXCERPT_CHARS characters, whitespace
    joined, ``…`` when cut). Every other field (법령명, 조문제목, ids) keeps its name and value.
    ``compact: true`` marks the row."""
    if not isinstance(row, dict):
        return row
    out = {}
    for k, v in row.items():
        if k in COMPACT_DROP_FIELDS:
            continue
        if k in COMPACT_EXCERPT_FIELDS and isinstance(v, str):
            s = " ".join(v.split())
            out[f"{k}_발췌"] = s[:COMPACT_EXCERPT_CHARS] + ("…" if len(s) > COMPACT_EXCERPT_CHARS else "")
        elif isinstance(v, (dict, list)):
            continue
        else:
            out[k] = v
    out["compact"] = True
    return out


def normalize_nested(container: Any, outer: str, inner: str) -> Any:
    """Copy of ``container`` where a holder's single row given as a dict (XML parses one row so; a
    JSON term with one linked row has it too) becomes a one-row list. Other values are unchanged."""
    if not isinstance(container, dict) or outer not in container:
        return container

    def one(h):
        return {**h, inner: [h[inner]]} if isinstance(h, dict) and isinstance(h.get(inner), dict) else h
    o = container.get(outer)
    return {**container, outer: [one(h) for h in o] if isinstance(o, list) else one(o)}


def nested_holders(container: Any, outer: str, inner: str) -> list:
    """The dicts under ``container[outer]`` (one dict or a list of them) that hold a row list ``inner``."""
    o = container.get(outer) if isinstance(container, dict) else None
    holders = o if isinstance(o, list) else [o]
    return [h for h in holders if isinstance(h, dict) and isinstance(h.get(inner), list)]


def slice_nested(container: dict, outer: str, inner: str, start: int, stop: int) -> dict:
    """Copy of ``container`` whose nested rows (concatenated over the holders, in order) are cut to
    ``[start:stop]``. A holder keeps its other fields; its row list may become empty."""
    pos = 0

    def cut(h):
        nonlocal pos
        if not isinstance(h, dict) or not isinstance(h.get(inner), list):
            return h
        rows = h[inner]
        a, b = max(0, start - pos), max(0, stop - pos)
        pos += len(rows)
        return {**h, inner: rows[a:b]}
    o = container.get(outer)
    return {**container, outer: [cut(h) for h in o] if isinstance(o, list) else cut(o)}


def _raw_note(limit: int, grouped: bool, has_display: bool) -> str:
    note = (f"응답 크기 기준({limit:,}자)을 넘어 raw_content(업스트림 원문 문자열)를 뺐습니다. 행은 ranked_data/parsed_data에 "
            "모두 있습니다." + (" 원문이 필요하면 display를 줄여 받으세요." if has_display else ""))
    if grouped:
        note += (" 같은 사건으로 묶인 행(same_case_ids)은 duplicate_groups의 요약 필드만 남고 나머지 필드(상세링크 등)는 "
                 "raw_content와 함께 빠졌으니 prec_service(id=판례일련번호)로 조회하세요.")
    return note


def apply_search_budget(tool: str, result: Any, args: dict, has_display: bool,
                        soft: Optional[int] = None, hard: Optional[int] = None) -> Any:
    """``result`` under the soft/hard limits (see module doc). Never raises."""
    soft = search_max_chars() if soft is None else soft
    hard = search_hard_max_chars() if hard is None else hard
    if not isinstance(result, dict) or result.get("status") != "ok" or (soft is None and hard is None):
        return result
    if soft is not None and hard is not None:
        hard = max(hard, soft)
    try:
        size = text_len(result)
        if size <= min(x for x in (soft, hard) if x is not None):
            return result
        return _shrink(tool, result, args, has_display, soft, hard)
    except Exception:  # the limits must never fail a call
        logger.warning("search budget skipped for %s", tool, exc_info=True)
        return result


def _front(body: dict, statement: Optional[str], note: str) -> dict:
    front = {"statement": statement} if statement is not None else {}
    front["size_note"] = note
    return {**front, **body}


def _shrink(tool: str, result: dict, args: dict, has_display: bool, soft: Optional[int], hard: Optional[int]) -> dict:
    orig_statement = result.get("statement")
    had_statement = "statement" in result
    body = {k: v for k, v in result.items() if k != "statement"}
    total = _total(result)
    raw = False
    note = None
    # duplicated raw goes first, also when only the hard limit is on (rows are never cut while it stays)
    if "raw_content" in body and any(isinstance(body.get(ck), dict) for ck in ROW_CONTAINERS):
        body.pop("raw_content")
        # id_note explains the ids inside raw_content; its ordinance part (which id ordin_service takes) stays
        from ._helpers import ORDIN_ID_NOTE
        if isinstance(body.get("id_note"), str) and ORDIN_ID_NOTE in body["id_note"]:
            body["id_note"] = ORDIN_ID_NOTE.strip()
        else:
            body.pop("id_note", None)
        body["raw_content_omitted"] = True
        raw = True
        note = _raw_note(soft if soft is not None else hard, bool(body.get("duplicate_groups")), has_display)
    cand = _front(body, orig_statement, note) if note else result
    if hard is None or text_len(cand) <= hard:
        return cand
    nest = NESTED_ROW_TOOLS.get(tool)
    if nest and isinstance(body.get("parsed_data"), dict):
        body["parsed_data"] = normalize_nested(body["parsed_data"], *nest)   # count and cut the same rows
        n_rows = sum(len(h[nest[1]]) for h in nested_holders(body["parsed_data"], *nest))
        if n_rows > 1:
            return _shrink_nested(tool, body, orig_statement, note, args, nest, n_rows, hard)
    found = _row_list(body) if has_display else None
    raw_found = _raw_rows(body) if has_display and not found else None
    if not found and not raw_found:
        if not raw:
            return result
        extra = (f" 그래도 {text_len(cand):,}자로 상한({hard:,}자)을 넘지만 이 도구는 쪽 나누기가 없어 행은 모두 실었습니다.")
        return _front(body, orig_statement, note + extra)
    rows = found[2] if found else raw_found[3]
    if tool in COMPACT_ROW_TOOLS and found:
        done, body, note = _compact_rows(tool, body, orig_statement, note, found, total, hard)
        if done is not None:
            return done
        rows = body[found[0]][found[1]]   # every row compact and still over: cut those (warned below)
    page = max(1, _int(args.get("page"), 1))
    display = served_display(result, args, len(rows), total)
    served_rows = _int(result.get("rows_before_grouping"), len(rows))
    if tool in NO_PAGE_TOOLS:
        why = "이 도구는 page를 지원하지 않아 나머지 행은 이 도구로 받을 수 없습니다(검색어를 좁히세요)."
    elif tool == "prec_search" and isinstance(body.get("case_type_filter"), dict):
        why = ("case_type 필터 결과는 page/display로 나눌 수 없습니다(page는 업스트림 100행 단위). "
               "나머지는 curt/prnc_yd 등으로 범위를 좁혀 받으세요.")
    elif tool == "prec_search" and body.get("exact_case_number_moved") is True:
        # #153: prec_search moved exact nb rows to the front (its explicit flag; grouping alone also breaks the
        # rank order, so the ranks are not read here); an offset continuation would skip the rows they displaced
        why = "이 쪽은 사건번호가 정확히 일치하는 행을 앞으로 옮겨 업스트림 순서가 아니므로, 작은 display로 이어 받으면 행이 빠질 수 있습니다."
    elif _reranked(rows) and (tool in NO_WINDOW_TOOLS or display > OVER_FETCH_WINDOW
                               or (page >= 2 and display >= OVER_FETCH_WINDOW)):
        # ranked within this one upstream page; smaller pages rank another set (the first-100 window, or
        # each small page), so a continuation by offset would skip rows
        why = "이 쪽은 관련도 순으로 쪽 안에서 다시 정렬되어, 작은 display로 이어 받으면 행이 빠질 수 있습니다."
    else:
        why = ""

    def compose(n: int) -> dict:
        kept = rows[:n]
        out = dict(body)
        if found:
            ck, lk = found[0], found[1]
            out[ck] = {**body[ck], lk: kept}
            _adjust_after_cut(tool, out, out[ck], kept)
        else:
            data, root, lk = raw_found[0], raw_found[1], raw_found[2]
            inner = {**data[root], lk: kept}
            _adjust_after_cut(tool, out, inner, kept)
            out["raw_content"] = json.dumps({root: inner}, ensure_ascii=False)
            out["raw_content_partial"] = True
        nxt = rf = None
        if not why:
            nxt = next_hint((page - 1) * display + n, n)
        elif why.startswith(("이 쪽은 관련도", "이 쪽은 사건번호")):
            rf = refetch_hint(page, display, n, served_rows)
        out["rows_returned"] = n
        out["rows_omitted"] = len(rows) - n
        if "rows_compacted" in out:
            out["rows_compacted"] = n   # every row was compact before this cut
        out["total_count"] = total
        out["next"] = nxt
        if rf:
            out["refetch"] = rf
        if nxt:
            tail = f"다음: page={nxt['page']}, display={nxt['display']}" + (
                f"(앞 {nxt['overlap_rows']}건은 이미 받은 행과 겹침)" if nxt.get("overlap_rows") else "")
        elif rf:
            sort_txt = ("sort를 지정해 다시 조회하거나 " if tool in SORT_DISABLES_RANKING and why.startswith("이 쪽은 관련도")
                        else "")
            tail = (why + f" 이 쪽의 행(업스트림 {rf['rows_from']}~{rf['rows_to']}번째)을 모두 받으려면 {sort_txt}"
                    f"page={rf['page']}부터 {rf['page'] + rf['pages'] - 1}까지 display={rf['display']}로 받으세요"
                    "(이미 받은 행과 앞뒤 행 포함).")
        else:
            tail = why
        slim = "(SLIM_RESPONSE 적용 후)" if slim_enabled() else ""
        warn = f"크기 상한({hard:,}자)으로 이 쪽{slim} {len(rows)}건 중 앞 {n}건만 표시했습니다(생략 {len(rows) - n}건). {tail}"
        out["warnings"] = list(out.get("warnings") or []) + [warn]
        st = orig_statement
        if had_statement:
            from .statements import _statement_for
            st = _statement_for(tool, out, args) or orig_statement
            if st:
                st = st.rstrip() + " 단, 크기 상한으로 이 쪽의 일부 행만 실었습니다(warnings)."
        row_note = (note + " " if note else "") + warn
        return _front(out, st, row_note)

    lo, hi = 1, len(rows) - 1  # at least one row stays; all rows are known not to fit
    best = compose(1)
    while lo <= hi:
        mid = (lo + hi) // 2
        c = compose(mid)
        if text_len(c) <= hard:
            best, lo = c, mid + 1
        else:
            hi = mid - 1
    return best


COMPACT_HOW = "전문은 law_josub(mst=법령일련번호, jo=조문번호(조문가지번호가 00이 아니면 '번호의가지번호'))로 조회하세요."


def _compact_rows(tool: str, body: dict, statement: Optional[str], note: Optional[str], found, total, hard: int):
    """#121: keep every row, the first ``k`` with full text and the rest compact (``compact_row``), with
    the largest ``k`` that fits. Returns ``(result, body, note)``; result is None when even all-compact
    rows do not fit, and then ``body`` has all rows compact (and a warning) for the row cut."""
    ck, lk, rows = found
    small = [compact_row(r) for r in rows]
    n = len(rows)

    def compose(k: int) -> dict:
        out = dict(body)
        out[ck] = {**body[ck], lk: rows[:k] + small[k:]}
        m = n - k
        warn = (f"크기 상한({hard:,}자)으로 이 쪽 {n}건 중 {k + 1}~{n}번째 {m}건은 조문내용을 앞 "
                f"{COMPACT_EXCERPT_CHARS}자 발췌(조문내용_발췌)로 줄이고 일부 메타데이터를 뺐습니다(compact: true). "
                "이 도구는 쪽 나누기가 없어 행을 빼지 않고 줄였습니다. " + COMPACT_HOW)
        out["rows_returned"] = n
        out["rows_omitted"] = 0
        out["rows_compacted"] = m
        out["total_count"] = total
        out["next"] = None
        out["warnings"] = list(out.get("warnings") or []) + [warn]
        st = statement.rstrip() + f" 단, 크기 상한으로 {k + 1}~{n}번째 행은 조문 발췌만 실었습니다(warnings)." if statement else None
        return _front(out, st, (note + " " if note else "") + warn)

    if text_len(compose(0)) > hard:
        warn = (f"크기 상한({hard:,}자)으로 이 쪽 {n}건 모두 조문내용을 앞 {COMPACT_EXCERPT_CHARS}자 발췌로 줄였는데도 "
                "넘어 아래와 같이 뒤쪽 행을 뺐습니다(compact: true). " + COMPACT_HOW)
        out = dict(body)
        out[ck] = {**body[ck], lk: small}
        out["rows_compacted"] = n
        out["warnings"] = list(out.get("warnings") or []) + [warn]
        return None, out, (note + " " if note else "") + warn
    lo, hi, best = 1, n - 1, compose(0)   # all n full-text rows are known not to fit
    while lo <= hi:
        mid = (lo + hi) // 2
        c = compose(mid)
        if text_len(c) <= hard:
            best, lo = c, mid + 1
        else:
            hi = mid - 1
    return best, body, note


def _shrink_nested(tool: str, body: dict, statement: Optional[str], note: Optional[str], args: dict,
                   nest: tuple, n_rows: int, hard: int) -> dict:
    """#118: keep the first nested rows that fit; ``next`` continues with the tool's offset/limit."""
    outer, inner = nest
    offset = max(0, _int(args.get("offset"), 0))
    total = _int(body.get("rows_total"), offset + n_rows)
    asked = _int(args.get("limit"), 0)   # a requested limit is kept for the next page (it may be cut again)

    def compose(n: int) -> dict:
        out = dict(body)
        out["parsed_data"] = slice_nested(body["parsed_data"], outer, inner, 0, n)
        nxt = {"offset": offset + n, "limit": asked if asked > 0 else n}
        out["offset"] = offset
        out["rows_returned"] = n
        out["rows_omitted"] = n_rows - n
        out["rows_total"] = total
        out["next"] = nxt
        warn = (f"크기 상한({hard:,}자)으로 {inner} {offset + 1}~{offset + n_rows}번째 {n_rows}건 중 앞 {n}건만 "
                f"표시했습니다(생략 {n_rows - n}건, 전체 {total}건). 다음: offset={nxt['offset']}, limit={nxt['limit']}")
        out["warnings"] = list(out.get("warnings") or []) + [warn]
        return _front(out, statement, (note + " " if note else "") + warn)

    lo, hi, best = 1, n_rows - 1, compose(1)
    while lo <= hi:
        mid = (lo + hi) // 2
        c = compose(mid)
        if text_len(c) <= hard:
            best, lo = c, mid + 1
        else:
            hi = mid - 1
    return best


def _bound_args(sig: inspect.Signature, a, kw) -> dict:
    try:
        bound = sig.bind_partial(*a, **kw)
        bound.apply_defaults()
        return dict(bound.arguments)
    except TypeError:
        return dict(kw)


def _wrap(fn, finish, mark: str):
    if inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def awrapper(*a, **kw):
            return finish(await fn(*a, **kw), a, kw)
        awrapper.lexlink_size_guard = mark
        return awrapper

    @functools.wraps(fn)
    def wrapper(*a, **kw):
        return finish(fn(*a, **kw), a, kw)
    wrapper.lexlink_size_guard = mark
    return wrapper


def search_budgeted(tool: str, fn):
    """Wrap a search tool's MCP-facing function (sync or async) with ``apply_search_budget``."""
    sig = inspect.signature(fn)
    has_display = "display" in sig.parameters

    def finish(res, a, kw):
        return apply_search_budget(tool, res, _bound_args(sig, a, kw), has_display)
    return _wrap(fn, finish, "search")


# Page size to recommend: the first page also carries every other field of the document.
def recommend_max_chars(limit: int, ratio: float) -> int:
    """max_chars whose page stays within ``limit`` characters of final text (3,000 kept for the page banner and margin)."""
    # 1.25: pages hold whole units and their structure varies (eflaw 민법 reached 4.3x max_chars)
    room = int((limit - 3_000) / (max(ratio, 1.0) * 1.25)) // 1_000 * 1_000
    return max(1_000, min(24_000, room))


def _chars_per_text_char(res: dict) -> float:
    """Characters of final text per character of document text (keys, structure and escaping).
    The paging tools count ``max_chars`` in document text (case pages include the other fields;
    law pages put 부칙/별표 on the first page only when they fit), so a page of ``max_chars`` text
    is about this many times ``max_chars`` in the answer."""
    from .article_struct import parse_body
    from .sizing import count_text_chars
    raw = res.get("raw_content")
    data = parse_body(raw, str(res.get("upstream_type") or "JSON")) if isinstance(raw, str) else None
    text = count_text_chars(data if data is not None else res)
    return max(1.0, text_len(res) / max(text, 1))


def full_text_note(limit: int, size: int, rec: int, tool: str = "", fallback: bool = False) -> str:
    jo = " 조문 하나만 필요하면 jo를 주세요." if tool in ("law_service", "eflaw_service") else ""
    head = ("판시사항·판결요지가 비어 있어 sections=\"summary\" 대신 본문 전체를 실었습니다(summary_fallback). " if fallback else "")
    how = f'sections="full", offset=0, max_chars={rec}' if fallback else f"offset=0, max_chars={rec}"
    return (f"{head}응답이 {size:,}자로 크기 기준({limit:,}자)을 넘습니다(본문 전체를 그대로 실음). 클라이언트가 자를 수 있으니 "
            f"{how}로 나누어 받고 next_offset으로 이어 받으세요.{jo}")


EXPLICIT_FIT_MARGIN = 1_000   # a suggested max_chars is checked to give at most limit - this (21,000)


def fitting_max_chars(limit: int, size: int, cur: int, measure) -> Optional[int]:
    """#127: the largest tried ``max_chars`` below ``cur`` whose page, rebuilt by ``measure(max_chars)``
    (final text length, from the body already fetched for the answer), is within ``limit - EXPLICIT_FIT_MARGIN``.
    A proportional guess first, then lower guesses down to MIN_PAGE_CHARS; None when even that does
    not fit. Page size is not proportional to max_chars (the first page takes 부칙/별표 only when they
    fit), so every suggested value is measured, never only estimated."""
    from .sizing import MIN_PAGE_CHARS
    target = limit - EXPLICIT_FIT_MARGIN

    def guess(mc: int, got: int) -> int:
        return max(MIN_PAGE_CHARS, min(mc - 1_000, int(mc * target / max(got, 1)) // 1_000 * 1_000))

    rec = guess(cur, size)
    if rec >= cur:
        return None
    for _ in range(30):
        got = measure(rec)
        if got <= target:
            return rec
        if rec <= MIN_PAGE_CHARS:
            return None
        rec = guess(rec, got)
    return None


def explicit_law_note(limit: int, size: int, args: dict, rec: Optional[int] = None) -> str:
    """#127: the note of a law_service/eflaw_service answer over ``limit`` for a call that named jo or
    offset/max_chars. The content is kept as asked; the note gives the next step: ``rec`` (a measured
    max_chars, fitting_max_chars), or jo when no max_chars fits."""
    head = (f"응답이 {size:,}자로 크기 기준({limit:,}자)을 넘습니다(요청한 내용을 그대로 실음). "
            "클라이언트가 자를 수 있습니다.")
    if args.get("jo"):
        if args.get("sections") == "brief":
            return head + ' 조문만 필요하면 sections를 빼고 jo만 주세요(목차 제외).'
        return head
    if rec is None:
        return head + " 더 작은 max_chars로도 기준을 넘으므로(한 쪽에 조문단위를 하나 이상 담음) jo로 조문을 하나씩 받으세요."
    return head + f" max_chars={rec}로 줄여 offset={args.get('offset') or 0}부터 다시 받으세요."


def _noted(res: dict, make_note) -> dict:
    """``res`` with a leading ``size_note`` (after ``statement``) that names the final size, the note included."""
    def build(size):
        note = make_note(size)
        if "statement" in res:
            return {"statement": res["statement"], "size_note": note,
                    **{k: v for k, v in res.items() if k != "statement"}}
        return {"size_note": note, **res}
    out = build(text_len(res))
    for _ in range(3):
        size = text_len(out)
        out = build(size)
        if text_len(out) == size:
            break
    return out


def is_whole_or_unset(max_chars: Any) -> bool:
    """max_chars not given, or 0 / "0" / 0.0 (#161: the whole law at once): not a paging argument.
    The value is read as an integer the way the tool's validation does (guards._int_arg)."""
    if max_chars is None:
        return True
    from .guards import _int_arg
    try:
        return _int_arg(max_chars, "max_chars") == 0
    except ValueError:   # not an integer: the tool rejects it; it is not the whole-law opt-in
        return False


def whole_text_noted(tool: str, res: dict, limit: Optional[int], fallback: bool = False) -> dict:
    """A whole-text answer as sent: with a leading ``size_note`` when over the soft ``limit``."""
    if limit is None or text_len(res) <= limit:
        return res
    rec = recommend_max_chars(limit, _chars_per_text_char(res))
    return _noted(res, lambda size: full_text_note(limit, size, rec, tool, fallback))


def full_text_sized(tool: str, fn):
    """Service tools with offset/max_chars paging: a whole-text answer over the soft limit keeps
    everything and gains a ``size_note`` (after ``statement``) naming the paging arguments.
    law_service/eflaw_service calls that name jo or offset/max_chars (#127) keep their content too and
    gain a ``size_note`` when over the limit (explicit_law_note)."""
    sig = inspect.signature(fn)

    def finish(res, a, kw, slot):
        limit = search_max_chars()
        if limit is None or not isinstance(res, dict) or res.get("status") != "ok":
            return res
        args = _bound_args(sig, a, kw)
        explicit = args.get("offset") is not None or not is_whole_or_unset(args.get("max_chars"))
        if tool in ("law_service", "eflaw_service") and (explicit or args.get("jo")):
            if "size_note" in res:
                return res
            try:
                size = text_len(res)
                if size <= limit:
                    return res
                rec = None
                rebuild = slot.get("rebuild")
                if not args.get("jo") and rebuild is not None:
                    from .sizing import DEFAULT_PAGE_CHARS
                    cur = int(args.get("max_chars") or DEFAULT_PAGE_CHARS)
                    # the rebuild mirrors the answer; any small difference is carried over as an offset
                    delta = size - text_len(rebuild(cur))
                    rec = fitting_max_chars(limit, size, cur, lambda mc: text_len(rebuild(mc)) + delta)
                return _noted(res, lambda size: explicit_law_note(limit, size, args, rec))
            except Exception:
                logger.warning("size note skipped for %s", tool, exc_info=True)
                return res
        if explicit:
            return res
        # sections="summary" whose 판시사항·판결요지 are empty falls back to the whole text (summary_fallback)
        fallback = args.get("sections") == "summary" and res.get("sections") == "summary_fallback"
        if (args.get("sections") not in (None, "full") and not fallback) or res.get("truncated"):
            return res  # summary/brief views are not the whole text
        if res.get("next_offset") is not None or "size_note" in res or "lexlink_toc" in res or args.get("jo"):
            return res  # a page, a table of contents or one article: offset paging does not apply
        try:
            return whole_text_noted(tool, res, limit, fallback)
        except Exception:
            logger.warning("size note skipped for %s", tool, exc_info=True)
            return res

    # PAGE_REBUILD: the law paging view leaves a pure rebuild of its page (same fetched body, other
    # max_chars) for this call only; the tool is never run again, so no upstream call or cache lookup.
    if inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def awrapper(*a, **kw):
            slot: dict = {}
            token = PAGE_REBUILD.set(slot)
            try:
                res = await fn(*a, **kw)
            finally:
                PAGE_REBUILD.reset(token)
            return finish(res, a, kw, slot)
        awrapper.lexlink_size_guard = "full_text"
        return awrapper

    @functools.wraps(fn)
    def wrapper(*a, **kw):
        slot: dict = {}
        token = PAGE_REBUILD.set(slot)
        try:
            res = fn(*a, **kw)
        finally:
            PAGE_REBUILD.reset(token)
        return finish(res, a, kw, slot)
    wrapper.lexlink_size_guard = "full_text"
    return wrapper
