"""One-line ``statement`` at the front of core tool results (issue #71).

Additive only: the result gets a new top-level ``statement`` key placed first; no existing key
is renamed, moved, reshaped or removed. A result that already carries a ``statement`` (law_as_of,
prec_status, law_constitutional_check, article views from #64) is returned as is, and so are
errors, non-dict results and anything the builder cannot read. The statement only reports what
the response itself holds (counts, the case/rule/law it names, whether the body is whole); it
never adds a legal conclusion.

It is applied by the tool registration wrapper in ``server.py`` to the MCP-facing call only, so
results that one tool embeds from another stay unchanged.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional

from .article_struct import parse_body
from ._helpers import _total_count, detect_items_key

logger = logging.getLogger(__name__)

# tool -> (label of what is searched, list key in ranked_data when known)
SEARCH_TOOLS = {
    "law_search": ("법령(공포일 기준)", "law"),
    "eflaw_search": ("법령(시행일 기준)", "law"),
    "prec_search": ("판례", "prec"),
    "detc_search": ("헌재결정례", "Detc"),
    "expc_search": ("법령해석례", "expc"),
    "decc_search": ("행정심판례", "decc"),
    "admrul_search": ("행정규칙", "admrul"),
    "cgm_expc_search": ("중앙부처 해석", "cgmExpc"),
    "ordin_search": ("자치법규", "law"),
    "aiSearch": ("법령 조문 지능형", None),
    "lstrm_ai_search": ("법령용어", "법령용어"),
}

SERVICE_TOOLS = {"law_service", "eflaw_service", "law_josub", "eflaw_josub", "prec_service",
                 "detc_service", "expc_service", "decc_service", "admrul_service",
                 "cgm_expc_service", "ordin_service"}

COMPOSITE_TOOLS = {"article_citation", "law_amendment_summary", "article_amendment_diff"}

STATEMENT_TOOLS = frozenset(SEARCH_TOOLS) | SERVICE_TOOLS | COMPOSITE_TOOLS


def _s(v: Any) -> str:
    return str(v).strip() if v not in (None, "") and not isinstance(v, (dict, list)) else ""


def _date(v: Any) -> str:
    """20220819 / 2022.08.19 / 20250702120700 -> 2022-08-19; anything else as given."""
    t = _s(v)
    m = re.fullmatch(r"(\d{4})[.\-]?(\d{2})[.\-]?(\d{2})(?:\d{6})?\.?", t)
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else t


def _n(v: Any) -> str:
    try:
        return f"{int(v):,}"
    except (TypeError, ValueError):
        return _s(v)


def _join(*parts: str, sep: str = " ") -> str:
    return sep.join(p for p in parts if p)


# ---------------------------------------------------------------- search

def _rows(ranked: Any, key: Optional[str]) -> Optional[list]:
    if not isinstance(ranked, dict):
        return None
    k = key if key and key in ranked else detect_items_key(ranked)
    if k is None:
        return None
    v = ranked.get(k)
    if isinstance(v, dict):
        return [v]
    return v if isinstance(v, list) else None


def _row_label(tool: str, r: dict) -> str:
    if tool in ("law_search", "eflaw_search"):
        bits = [_s(r.get("법령구분명")), _s(r.get("현행연혁코드")),
                f"시행 {_date(r.get('시행일자'))}" if _s(r.get("시행일자")) else "",
                f"MST {_s(r.get('법령일련번호'))}" if _s(r.get("법령일련번호")) else ""]
        return f"{_s(r.get('법령명한글'))}({_join(*bits, sep=', ')})"
    if tool == "prec_search":
        return _join(_s(r.get("법원명")), _date(r.get("선고일자")), _s(r.get("사건번호")), _s(r.get("판결유형"))) + (
            f"({_s(r.get('사건명'))})" if _s(r.get("사건명")) else "")
    if tool == "detc_search":
        return _join(_date(r.get("종국일자")), _s(r.get("사건번호"))) + (
            f"({_s(r.get('사건명'))})" if _s(r.get("사건명")) else "")
    if tool == "expc_search":
        return _join(_s(r.get("회신기관명")), _date(r.get("회신일자")), _s(r.get("안건번호")))
    if tool == "decc_search":
        return _join(_s(r.get("재결청")), _date(r.get("의결일자")), _s(r.get("사건번호")))
    if tool == "admrul_search":
        kind = _join(_s(r.get("행정규칙종류")), _s(r.get("현행연혁구분")), sep=", ")
        return _s(r.get("행정규칙명")) + (f"({kind})" if kind else "")
    if tool == "cgm_expc_search":
        return _join(_s(r.get("해석기관명")), _date(r.get("해석일자")), _s(r.get("안건명")))
    if tool == "ordin_search":
        return _join(_s(r.get("지자체기관명")), _s(r.get("자치법규명")))
    if tool == "aiSearch":
        no = _s(r.get("조문번호")).lstrip("0")
        br = _s(r.get("조문가지번호")).lstrip("0")
        art = f"제{no}조" + (f"의{br}" if br else "") if no else ""
        return _join(_s(r.get("법령명")), art)
    if tool == "lstrm_ai_search":
        return _s(r.get("법령용어명"))
    return ""


def _search_statement(tool: str, result: dict, args: dict) -> Optional[str]:
    label, key = SEARCH_TOOLS[tool]
    ranked = result.get("ranked_data")
    rows = _rows(ranked, key)
    total = _total_count(result)
    if total is None and isinstance(ranked, dict) and _s(ranked.get("검색결과개수")):
        total = int(_s(ranked["검색결과개수"])) if _s(ranked["검색결과개수"]).isdigit() else None
    if rows is None and total is None:
        return None  # HTML or an unreadable body: nothing reliable to say
    query = _s(args.get("query")) or (_s(ranked.get("키워드")) if isinstance(ranked, dict) else "")
    if tool == "cgm_expc_search" and _s(args.get("ministry")):
        label = f"{label}({_s(args['ministry'])})"
    scope = result.get("search_applied")
    scope_txt = f", {scope['scope']}" if isinstance(scope, dict) and _s(scope.get("scope")) else ""
    head = f"{label} 검색" + (f' "{query}"' if query and query != "*" else "") + scope_txt
    if rows is not None and not rows or total == 0:
        return f"{head}: 결과 0건."
    n = len(rows or [])
    page = _s(args.get("page")) or (_s(ranked.get("page")) if isinstance(ranked, dict) else "") or "1"
    if tool == "aiSearch":
        body = f"{n}건"
    elif total is not None:
        body = f"총 {_n(total)}건 중 {n}건({page}쪽)"
    else:
        body = f"{n}건({page}쪽)"
    first = _row_label(tool, rows[0]) if rows and isinstance(rows[0], dict) else ""
    text = f"{head}: {body}"
    if tool in ("law_search", "eflaw_search") and rows:
        q = _s((ranked or {}).get("키워드")) or query
        exact = [r for r in rows if isinstance(r, dict) and _s(r.get("법령명한글")) == q]
        if exact:
            return f"{text}. 이름이 정확히 일치하는 행: {_row_label(tool, exact[0])}."
        return f"{text}. 이 쪽에 이름이 정확히 일치하는 법령 없음; 첫 행: {first}." if first else f"{text}."
    if result.get("case_type_filter") and isinstance(result["case_type_filter"], dict):
        text += " (사건종류 필터 후, 총 건수는 필터 전)"
    return f"{text}. 첫 행: {first}." if first else f"{text}."


# ---------------------------------------------------------------- service

def _root(result: dict) -> Optional[dict]:
    data = parse_body(result.get("raw_content"), str(result.get("upstream_type") or "JSON"))
    if not isinstance(data, dict) or not data:
        return None
    root = next(iter(data.values()))
    return root if isinstance(root, dict) else None


def _size_tail(result: dict, body_name: str, args: Optional[dict] = None) -> str:
    """How much of the body this response holds, from the size fields LexLink already sets."""
    full = result.get("full_body_chars")
    full_txt = f" {_n(full)}자" if isinstance(full, int) else ""
    if result.get("warning") == "empty_body":
        return f"업스트림이 {body_name}을(를) 비워 보냄(empty_body)"
    if result.get("sections") == "summary":
        return f"{body_name}{full_txt} 제외(sections=summary, 인용 불가)"
    if result.get("sections") == "summary_fallback":
        return f"판시사항·판결요지가 비어 {body_name} 포함(summary_fallback)"
    if result.get("next_offset") is not None:
        return f"{body_name}{full_txt} 중 일부 쪽(다음 offset={result['next_offset']})"
    paged = any((args or {}).get(k) is not None for k in ("offset", "max_chars"))
    if paged and result.get("toc_total") is None:
        return f"{body_name}{full_txt} 중 마지막 쪽(다음 offset 없음)"
    if result.get("toc_total") is not None and result.get("truncated"):
        return f"목차만(조문 {_n(result['toc_total'])}개, 조문 본문{full_txt} 제외)"
    if result.get("truncated"):
        return f"{body_name}{full_txt} 중 일부만(truncated; 전체는 sections=\"full\" 또는 offset/max_chars)"
    return f"{body_name} 전체" + (f"({_n(full)}자)" if isinstance(full, int) else "")


def _service_statement(tool: str, result: dict, args: dict) -> Optional[str]:
    if tool == "ordin_service" and isinstance(result.get("resolved"), dict):
        r = result["resolved"]
        root = _root(result) or {}
        basic = root.get("자치법규기본정보") if isinstance(root.get("자치법규기본정보"), dict) else {}
        when = _date(basic.get("시행일자"))
        return (f"자치법규 {_join(_s(r.get('지자체기관명')), _s(r.get('자치법규명')))}"
                f"(자치법규ID {_s(r.get('자치법규ID'))}, 일련번호 {_s(r.get('자치법규일련번호'))}"
                + (f", 시행 {when}" if when else "") + "). 요청한 법규인지 resolved와 대조하세요.")
    root = _root(result)
    if root is None:
        return None
    if tool in ("law_service", "eflaw_service", "law_josub", "eflaw_josub"):
        basic = root.get("기본정보") if isinstance(root.get("기본정보"), dict) else {}
        name = _s(basic.get("법령명_한글")) or _s(basic.get("법령명한글"))
        if not name:
            return None
        kind = basic.get("법종구분")
        bits = [_s(kind.get("content")) if isinstance(kind, dict) else _s(kind),
                f"시행 {_date(basic.get('시행일자'))}" if _s(basic.get("시행일자")) else "",
                f"공포 {_date(basic.get('공포일자'))}" if _s(basic.get("공포일자")) else ""]
        head = f"{name}({_join(*bits, sep=', ')})" if any(bits) else name
        return f"{head}: {_size_tail(result, '조문 본문', args)}."
    if tool == "prec_service":
        head = _join(_s(root.get("법원명")), _date(root.get("선고일자")), _s(root.get("선고")),
                     _s(root.get("사건번호")), _s(root.get("판결유형")))
        name = _s(root.get("사건명"))
        if not head:
            return None
        return f"{head}" + (f"({name})" if name else "") + f": {_size_tail(result, '판례내용', args)}."
    if tool == "detc_service":
        head = _join("헌법재판소", _date(root.get("종국일자")), _s(root.get("사건번호")), "결정")
        name = _s(root.get("사건명"))
        if not _s(root.get("사건번호")):
            return None
        return f"{head}" + (f"({name})" if name else "") + f": {_size_tail(result, '전문', args)}."
    if tool == "expc_service":
        if not _s(root.get("안건번호")) and not _s(root.get("안건명")):
            return None
        head = _join(_s(root.get("해석기관명")), _date(root.get("해석일자")), "회신", _s(root.get("안건번호")))
        return f"법령해석례 {head}: {_size_tail(result, '이유', args)}."
    if tool == "decc_service":
        if not _s(root.get("사건번호")) and not _s(root.get("사건명")):
            return None
        head = _join(_s(root.get("재결청")), _date(root.get("의결일자")), _s(root.get("사건번호")))
        name = _s(root.get("사건명"))
        return f"행정심판례 {head}" + (f"({name})" if name else "") + f": {_size_tail(result, '이유', args)}."
    if tool == "admrul_service":
        basic = root.get("행정규칙기본정보") if isinstance(root.get("행정규칙기본정보"), dict) else {}
        name = _s(basic.get("행정규칙명"))
        if not name:
            return None
        cur = _s(basic.get("현행여부"))
        bits = [_s(basic.get("행정규칙종류")), f"발령 {_date(basic.get('발령일자'))}" if _s(basic.get("발령일자")) else "",
                f"시행 {_date(basic.get('시행일자'))}" if _s(basic.get("시행일자")) else "",
                {"Y": "현행", "N": "현행 아님"}.get(cur, "")]
        return f"행정규칙 {name}({_join(*bits, sep=', ')}): 본문 전체(크기 제어 없음)."
    if tool == "cgm_expc_service":
        if not _s(root.get("안건명")):
            return None
        head = _join(_s(root.get("해석기관명")), _date(root.get("해석일자")), _s(root.get("안건번호")))
        return f"중앙부처 해석 {head}: {_s(root.get('안건명'))}."
    return None


# ---------------------------------------------------------------- composite

def _composite_statement(tool: str, result: dict, args: dict) -> Optional[str]:
    if tool == "article_citation":
        name, art = _s(result.get("law_name")), _s(result.get("article"))
        if result.get("success") is False:
            errs = result.get("errors") or []
            why = _s(errs[0]) if errs else ""
            return f"{name} {art}: 인용을 추출하지 못했습니다" + (f" ({why[:160]})" if why else "") + "."
        if result.get("citation_count") is None:
            return None
        return (f"{name} {art}: 인용 {result['citation_count']}건"
                f"(다른 법령 {result.get('external_count', 0)}, 같은 법령 {result.get('internal_count', 0)}).")
    if tool == "law_amendment_summary":
        if result.get("status") != "ok" or "revisions" not in result:
            return None
        revs = result.get("revisions") or []
        basis = "시행일" if result.get("date_basis") == "effective" else "공포일"
        head = f"{_s(result.get('law_name'))}(법령ID {_s(result.get('law_id'))}): {basis} 기준 {_s(result.get('period'))}"
        if not revs:
            return f"{head} 개정 0건."
        r0 = revs[0] if isinstance(revs[0], dict) else {}
        latest = _join(f"공포 {_date(r0.get('date'))}" if _s(r0.get("date")) else "",
                       f"시행 {_date(r0.get('effective_date'))}" if _s(r0.get("effective_date")) else "",
                       _s(r0.get("type")), f"MST {_s(r0.get('mst'))}" if _s(r0.get("mst")) else "",
                       f"({_s(r0.get('status'))})" if _s(r0.get("status")) else "")
        order = "시행일 최신순" if basis == "시행일" else "공포일 최신순"
        return f"{head} {len(revs)}건. 첫 행({order}): {latest}."
    if tool == "article_amendment_diff":
        if result.get("status") != "ok" or "has_changes" not in result:
            return None
        o, n = result.get("old_version") or {}, result.get("new_version") or {}
        name = _s(n.get("law_name")) or _s(o.get("law_name"))

        def side(v):
            eff = _date(v.get("effective_date"))
            return f"MST {_s(v.get('mst'))}" + (f"(시행 {eff})" if eff else "")
        verdict = (f"문구 변경 있음(변경 묶음 {len(result.get('changes') or [])}개)" if result["has_changes"]
                   else "문구 변경 없음")
        return f"{_join(name, _s(result.get('article')))}: {side(o)} → {side(n)}, {verdict}."
    return None


def build_statement(tool: str, result: Any, args: dict) -> Optional[str]:
    if tool in SEARCH_TOOLS:
        return _search_statement(tool, result, args)
    if tool in SERVICE_TOOLS:
        return _service_statement(tool, result, args)
    if tool in COMPOSITE_TOOLS:
        return _composite_statement(tool, result, args)
    return None


def add_statement(tool: str, result: Any, args: Optional[dict] = None) -> Any:
    """``result`` with ``statement`` as its first key, or ``result`` unchanged (see module doc)."""
    if tool not in STATEMENT_TOOLS or not isinstance(result, dict) or "statement" in result:
        return result
    if result.get("status") not in (None, "ok"):
        return result
    try:
        s = build_statement(tool, result, args or {})
    except Exception:  # never fail a call over the summary line
        logger.debug("statement skipped for %s", tool, exc_info=True)
        return result
    if not s:
        return result
    return {"statement": s, **result}


SLIM_CUT_SUFFIX = " 단, SLIM_RESPONSE 크기 한도로 이 응답의 일부가 잘렸습니다(truncated_fields)."


def _cut_marks(result: Any) -> tuple:
    """What the size guard writes when it cuts (enforce_slim_limit / mark_slim_cut)."""
    if not isinstance(result, dict):
        return ()
    return tuple(json.dumps(result.get(k), ensure_ascii=False, default=str)
                 for k in ("truncated", "truncated_fields", "truncated_note", "truncated_notes"))


def with_statement(tool: str, fn, limit=None):
    """Wrap a sync or async tool function: ``add_statement`` on its full result, then ``limit``
    (the SLIM_RESPONSE size guard). The statement is built from the full result, so when the
    guard then shortens the response the statement says so instead of describing the cut part."""
    import functools
    import inspect

    sig = inspect.signature(fn)

    def _args(a, kw) -> dict:
        try:
            return dict(sig.bind_partial(*a, **kw).arguments)
        except TypeError:
            return dict(kw)

    def finish(res, a, kw):
        had = isinstance(res, dict) and "statement" in res
        out = add_statement(tool, res, _args(a, kw))
        if limit is None:
            return out
        before = _cut_marks(out)
        out = limit(out)
        if (not had and isinstance(out, dict) and isinstance(out.get("statement"), str)
                and _cut_marks(out) != before):
            out = {**out, "statement": out["statement"] + SLIM_CUT_SUFFIX}
            out = limit(out)
        return out

    if inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def async_wrapper(*a, **kw):
            return finish(await fn(*a, **kw), a, kw)
        return async_wrapper

    @functools.wraps(fn)
    def sync_wrapper(*a, **kw):
        return finish(fn(*a, **kw), a, kw)
    return sync_wrapper
