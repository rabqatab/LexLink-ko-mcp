"""Response-size budget for search tools (issue #106).

Clients cut or drop large tool results: Claude Code moves a result of about 50,000 characters or
more to a file, and the LexAgent app cuts a tool result at 24,000 characters. A search with
``display=100`` (e.g. ``prec_search`` with the full-text default) used to be about 100,000
characters, more than half of it the same rows twice (``raw_content`` is the upstream body as one
escaped string, ``ranked_data``/``parsed_data`` the same rows parsed).

The budget counts the text the client receives: the pretty JSON (indent=2) the MCP SDK makes from
the tool's dict. It is applied to the MCP-facing call of the search tools only (``server.py``), on
every deployment (also without SLIM_RESPONSE). In order:

1. A result within the budget is returned unchanged (byte for byte).
2. ``raw_content`` (and its ``id_note``) is left out when ``ranked_data``/``parsed_data`` carries
   the same rows; ``raw_content_omitted: true`` says so. A smaller ``display`` that fits keeps it.
3. If the result is still over, trailing rows of the row list are dropped (the first N rows in the
   order the tool returned them stay), but only for tools with ``display``: ``rows_returned``,
   ``rows_omitted``, ``total_count`` and ``next`` (page/display values that continue right after
   the last returned row) say what was left out. Rows are never dropped silently.

``size_note`` is a one-line Korean note (first key, or right after ``statement``); a core tool's
``statement`` is rebuilt for the rows it now holds and names the cut. Tool names, parameters,
``_meta`` and upstream calls do not change.

Service tools are not cut. On the service tools with ``offset``/``max_chars`` paging (prec, detc,
expc, decc, law, eflaw), a whole-text answer (``sections`` omitted or ``"full"``, no paging
arguments, not one article or a table of contents) over the budget keeps everything and only gains
a ``size_note`` naming that paging (a long 헌재 결정 with ``sections="full"`` is 70,000-84,000
characters).

The budget is ``LEXLINK_SEARCH_MAX_CHARS`` (default 22,000, a margin under the app's 24,000);
``0``/``off`` turns it off.
"""
from __future__ import annotations

import functools
import inspect
import logging
import os
from typing import Any, Optional

import pydantic_core

logger = logging.getLogger(__name__)

SEARCH_MAX_CHARS_DEFAULT = 22_000
SEARCH_MAX_CHARS_MIN = 4_000
MAX_DISPLAY = 100
ROW_CONTAINERS = ("ranked_data", "parsed_data")
# tools whose page argument is not a row offset: no page/display continuation exists
NO_PAGE_TOOLS = frozenset({"aiSearch"})


def search_max_chars() -> Optional[int]:
    """The budget in characters, or None when ``LEXLINK_SEARCH_MAX_CHARS`` turns it off."""
    raw = os.getenv("LEXLINK_SEARCH_MAX_CHARS", "").strip().lower()
    if not raw:
        return SEARCH_MAX_CHARS_DEFAULT
    if raw in {"0", "off", "false", "no", "none"}:
        return None
    try:
        return max(int(raw.replace(",", "").replace("_", "")), SEARCH_MAX_CHARS_MIN)
    except ValueError:
        logger.warning("LEXLINK_SEARCH_MAX_CHARS=%r is not a number; using %d", raw, SEARCH_MAX_CHARS_DEFAULT)
        return SEARCH_MAX_CHARS_DEFAULT


def text_len(obj: Any) -> int:
    """Characters of the text the MCP SDK sends for a dict tool result (its own serializer)."""
    return len(pydantic_core.to_json(obj, fallback=str, indent=2).decode())


def _row_list(result: dict):
    """``(container key, list key, rows)`` of the page's row list, or None.

    The row list is the longest list of dicts directly under ``ranked_data`` or ``parsed_data``
    (the list that ``page``/``display`` count). Nested lists (one law's related laws, ...) are not
    rows of the page and are never cut."""
    for ck in ROW_CONTAINERS:
        c = result.get(ck)
        if not isinstance(c, dict):
            continue
        best = None
        for k, v in c.items():
            if isinstance(v, list) and len(v) > 1 and all(isinstance(x, dict) for x in v):
                if best is None or len(v) > len(best[1]):
                    best = (k, v)
        if best:
            return ck, best[0], best[1]
    return None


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
    with a page of at most ``n`` rows (``n`` fit this budget). An exact page boundary is preferred
    down to n/2 rows; otherwise the page starts up to ``overlap_rows`` rows earlier (repeats, never gaps)."""
    n = max(1, min(n, MAX_DISPLAY))
    for d in range(n, max(1, (n + 1) // 2) - 1, -1):
        if offset % d == 0:
            return {"page": offset // d + 1, "display": d}
    page = offset // n + 1
    return {"page": page, "display": n, "overlap_rows": offset - (page - 1) * n}


def _prune_prec_extras(out: dict, kept: list) -> None:
    """Keep prec_search's per-row side lists in step with the kept rows."""
    groups = out.get("duplicate_groups")
    if isinstance(groups, list):
        ids = {str(r.get("판례일련번호", "")) for r in kept if isinstance(r, dict)}
        left = [g for g in groups if not isinstance(g, dict) or str(g.get("representative", "")) in ids]
        if left:
            out["duplicate_groups"] = left
        else:
            out.pop("duplicate_groups", None)
            out.pop("duplicate_groups_note", None)
    if "date_warning_rows" in out:
        n = sum(1 for r in kept if isinstance(r, dict) and r.get("date_warning"))
        if n:
            out["date_warning_rows"] = n
        else:
            out.pop("date_warning_rows", None)


def _raw_note(limit: int) -> str:
    return (f"응답 크기 한도({limit:,}자)로 raw_content(업스트림 원문 문자열)를 뺐습니다. 같은 행은 ranked_data/parsed_data에 "
            "모두 있습니다. 원문이 필요하면 display를 줄여 한도 안에서 받으세요.")


def _rows_note(limit: int, n: int, page_rows: int, nxt: Optional[dict], why_no_next: str, raw: bool) -> str:
    raw_txt = ", raw_content도 뺌" if raw else ""
    head = f"응답 크기 한도({limit:,}자)로 이 쪽 {page_rows}건 중 앞 {n}건만 실었습니다(생략 {page_rows - n}건{raw_txt}). "
    if nxt:
        more = f"(그 쪽의 앞 {nxt['overlap_rows']}건은 이미 받은 행과 겹침)" if nxt.get("overlap_rows") else ""
        return head + f"나머지는 같은 인자에 이 값을 주어 이어 받으세요: page={nxt['page']}, display={nxt['display']}{more}."
    return head + why_no_next


def apply_search_budget(tool: str, result: Any, args: dict, has_display: bool,
                        limit: Optional[int] = None) -> Any:
    """``result`` within ``limit`` characters of final text (see module doc). Never raises."""
    if limit is None:
        limit = search_max_chars()
    if limit is None or not isinstance(result, dict) or result.get("status") != "ok":
        return result
    try:
        if text_len(result) <= limit:
            return result
        return _shrink(tool, result, args, has_display, limit)
    except Exception:  # the budget must never fail a call
        logger.warning("search budget skipped for %s", tool, exc_info=True)
        return result


def _with_note(tool: str, body: dict, args: dict, note: str, rows_cut: bool, had_statement: bool,
               orig_statement: Optional[str]) -> dict:
    """``body`` with the statement (rebuilt when rows were cut) and ``size_note`` in front."""
    st = orig_statement
    if had_statement and rows_cut:
        from .statements import _statement_for
        st = _statement_for(tool, body, args) or orig_statement
        if st:
            st = st.rstrip() + " 단, 크기 한도로 이 쪽의 일부 행만 실었습니다(size_note)."
    front = {}
    if st is not None:
        front["statement"] = st
    front["size_note"] = note
    return {**front, **body}


def _shrink(tool: str, result: dict, args: dict, has_display: bool, limit: int) -> dict:
    had_statement = "statement" in result
    orig_statement = result.get("statement")
    body = {k: v for k, v in result.items() if k != "statement"}
    total = _total(result)
    raw = False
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
        cand = _with_note(tool, body, args, _raw_note(limit), False, had_statement, orig_statement)
        if text_len(cand) <= limit:
            return cand
    found = _row_list(body) if has_display else None
    if not found:
        if not raw:
            return result  # nothing duplicated and no pageable rows: unchanged
        note = _raw_note(limit) + f" 그래도 {text_len(body):,}자라 한도를 넘지만 이 도구는 쪽 나누기가 없어 행은 모두 실었습니다."
        return _with_note(tool, body, args, note, False, had_statement, orig_statement)
    ck, lk, rows = found
    page = max(1, _int(args.get("page"), 1))
    display = min(max(1, _int(args.get("display"), len(rows))), MAX_DISPLAY)
    case_type = tool == "prec_search" and isinstance(body.get("case_type_filter"), dict)
    if tool in NO_PAGE_TOOLS:
        why = "이 도구는 page를 지원하지 않아 나머지 행은 받을 수 없습니다. 검색어를 좁히세요."
    elif case_type:
        why = ("case_type 필터 결과는 page/display로 나눌 수 없습니다(page는 업스트림 100행 단위). "
               "나머지는 curt/prnc_yd 등으로 범위를 좁혀 받으세요.")
    else:
        why = ""

    def compose(n: int) -> dict:
        kept = rows[:n]
        out = dict(body)
        out[ck] = {**body[ck], lk: kept}
        if tool == "prec_search":
            _prune_prec_extras(out, kept)
        nxt = None
        if not why:
            nxt = next_hint((page - 1) * display + n, n)
        out["rows_returned"] = n
        out["rows_omitted"] = len(rows) - n
        out["total_count"] = total
        out["next"] = nxt
        note = _rows_note(limit, n, len(rows), nxt, why, raw)
        return _with_note(tool, out, args, note, True, had_statement, orig_statement)

    lo, hi = 1, len(rows) - 1  # at least one row stays; all rows are known not to fit
    best = compose(1)
    while lo <= hi:
        mid = (lo + hi) // 2
        cand = compose(mid)
        if text_len(cand) <= limit:
            best, lo = cand, mid + 1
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


def search_budgeted(tool: str, fn):
    """Wrap a search tool's MCP-facing function (sync or async) with ``apply_search_budget``."""
    sig = inspect.signature(fn)
    has_display = "display" in sig.parameters

    def finish(res, a, kw):
        return apply_search_budget(tool, res, _bound_args(sig, a, kw), has_display)

    if inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def awrapper(*a, **kw):
            return finish(await fn(*a, **kw), a, kw)
        awrapper.lexlink_size_guard = "search"
        return awrapper

    @functools.wraps(fn)
    def wrapper(*a, **kw):
        return finish(fn(*a, **kw), a, kw)
    wrapper.lexlink_size_guard = "search"
    return wrapper


def full_text_note(limit: int, size: int) -> str:
    return (f"응답이 {size:,}자로 크기 한도({limit:,}자)를 넘습니다(본문 전체를 그대로 실음). 클라이언트가 자를 수 있으니 "
            "offset/max_chars(최대 24000)로 나누어 받고 next_offset으로 이어 받으세요.")


def full_text_sized(tool: str, fn):
    """Service tools with offset/max_chars paging: a whole-text answer over the budget keeps
    everything and gains a ``size_note`` (after ``statement``) naming the paging arguments."""
    sig = inspect.signature(fn)

    def finish(res, a, kw):
        limit = search_max_chars()
        if limit is None or not isinstance(res, dict) or res.get("status") != "ok":
            return res
        args = _bound_args(sig, a, kw)
        if args.get("offset") is not None or args.get("max_chars") is not None:
            return res
        if args.get("sections") not in (None, "full") or res.get("truncated"):
            return res  # summary/brief views are not the whole text
        if res.get("next_offset") is not None or "size_note" in res or "lexlink_toc" in res or args.get("jo"):
            return res  # a page, a table of contents or one article: offset paging does not apply
        try:
            size = text_len(res)
            if size <= limit:
                return res
            note = full_text_note(limit, size)
        except Exception:
            logger.warning("size note skipped for %s", tool, exc_info=True)
            return res
        if "statement" in res:
            return {"statement": res["statement"], "size_note": note,
                    **{k: v for k, v in res.items() if k != "statement"}}
        return {"size_note": note, **res}

    if inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def awrapper(*a, **kw):
            return finish(await fn(*a, **kw), a, kw)
        awrapper.lexlink_size_guard = "full_text"
        return awrapper

    @functools.wraps(fn)
    def wrapper(*a, **kw):
        return finish(fn(*a, **kw), a, kw)
    wrapper.lexlink_size_guard = "full_text"
    return wrapper
