"""One-line ``statement`` at the front of core tool results (issue #71).

Additive only: the result gets a new top-level ``statement`` key placed first; no existing key
is renamed, moved, reshaped or removed. A result that already carries a ``statement`` (law_as_of,
prec_status, law_constitutional_check, article views from #64) is returned as is, and so are
errors, non-dict results and anything the builder cannot read. The statement only reports what
the response itself holds (counts, the case/rule/law it names, whether the body is whole); it
never adds a legal conclusion. Under SLIM_RESPONSE the statement may be shortened at a clause
boundary or left out when the response has no room for it (prepend_within_limit).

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


QUERY_ECHO_MAX = 60
STATUS_ORDER = {"현행": 0, "시행예정": 1, "연혁": 2}


def _echo(q: str) -> str:
    return q if len(q) <= QUERY_ECHO_MAX else q[:QUERY_ECHO_MAX] + "…"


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
    head = f"{label} 검색" + (f' "{_echo(query)}"' if query and query != "*" else "") + scope_txt
    page = _s(args.get("page")) or (_s(ranked.get("page")) if isinstance(ranked, dict) else "") or "1"
    ctf = result.get("case_type_filter") if isinstance(result.get("case_type_filter"), dict) else None
    if total == 0:
        return f"{head}: 결과 0건."
    n = len(rows or [])
    if ctf is not None:
        # case_type post-filters one 100-row upstream page; totalCnt is the unfiltered upstream count
        after = ctf.get("rows_after_filter", n)
        body = (f"사건종류 {_s(ctf.get('case_type'))} 필터: 업스트림 {page}번째 100행 묶음 중 "
                f"{_n(after)}건 일치(필터 전 업스트림 총 {_n(total) if total is not None else '?'}건)")
        if not rows:
            return f"{head}: {body}, 이 묶음에는 일치하는 행 없음(다음 page에 있을 수 있음)."
    elif not rows:
        if total:
            return f"{head}: 총 {_n(total)}건, {page}쪽에는 행 없음(마지막 쪽 초과)."
        return f"{head}: 결과 0건."
    elif tool == "aiSearch":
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
            # 현행 before 시행예정 before 연혁; upstream order within a status
            best = sorted(exact, key=lambda r: STATUS_ORDER.get(_s(r.get("현행연혁코드")), 3))[0]
            more = f" 외 {len(exact) - 1}행" if len(exact) > 1 else ""
            return f"{text}. 이름이 정확히 일치하는 행: {_row_label(tool, best)}{more}."
        return f"{text}. 이 쪽에 이름이 정확히 일치하는 법령 없음; 첫 행: {first}." if first else f"{text}."
    return f"{text}. 첫 행: {first}." if first else f"{text}."


# ---------------------------------------------------------------- service

def _root(result: dict) -> Optional[dict]:
    data = parse_body(result.get("raw_content"), str(result.get("upstream_type") or "JSON"))
    if not isinstance(data, dict) or not data:
        return None
    root = next(iter(data.values()))
    return root if isinstance(root, dict) else None


# body name in the statement -> field names that hold that body in the upstream payload
BODY_FIELDS = {"판례내용": ("판례내용",), "전문": ("전문",), "이유": ("이유",), "조문 본문": ("조문단위", "조문")}
_CUT_RE = re.compile(r"^(?P<path>[^:]+): (?P<b>\d+)(?P<u>자|건) 중 (?P<a>\d+)(?:자|건)만 표시")


NEXT_OFFSET_WARNING = "주의: next_offset은 잘린 부분을 건너뜀 — max_chars를 줄여 다시 호출"
# #84: one article larger than the SLIM limit; a smaller max_chars cannot help, a smaller unit can
ONE_UNIT_WARNING = "주의: 이 조문은 SLIM 크기 한도보다 커서 전부 받을 수 없음(next_offset은 잘린 부분을 건너뜀)"
SKIP_WARNINGS = (NEXT_OFFSET_WARNING, ONE_UNIT_WARNING)
_UNIT_LEVELS = {"항": 1, "paragraphs": 1, "호": 2, "items": 2, "목": 3, "subitems": 3}


def _numbered_hang(result: dict) -> bool:
    """True when the (first) article of the response has numbered 항 (항번호)."""
    try:
        from .sizing import _raw_units
        units = _raw_units(result) or []
    except Exception:
        return True
    if not units:
        return True
    hang = units[0].get("항")
    items = hang if isinstance(hang, list) else [hang] if isinstance(hang, dict) else []
    return any(isinstance(h, dict) and str(h.get("항번호") or "").strip() for h in items)


def unit_hint(result: dict, slim_cut: list) -> str:
    """What actually gets a cut article whole under SLIM: the josub unit arguments one level
    below the deepest 항/호/목 list the guard cut (no hang for an article without numbered 항)."""
    need = 0
    for entry in slim_cut:
        m = _CUT_RE.match(str(entry))
        if not m:
            continue
        path = m.group("path")
        if not (path.startswith("article") or _in_article_unit(path)):
            continue
        need = max([need] + [_UNIT_LEVELS[x] for x in path.split(".") if x in _UNIT_LEVELS])
    if need == 0:
        return "조문 본문 자체가 한도보다 큼 — SLIM_RESPONSE 없이 조회"
    numbered = _numbered_hang(result)
    if need == 1 and numbered:
        return "law_josub/eflaw_josub에 jo와 hang을 주어 항 단위로 조회(한 항도 크면 ho까지)"
    args = (["jo", "hang"] if numbered else ["jo"]) + ["ho"] + (["mok"] if need >= 3 else [])
    unit = "목" if need >= 3 else "호"
    listed = " 와 ".join(args).replace(" 와 ", "와 ") if len(args) == 2 else ", ".join(args)
    return f"law_josub/eflaw_josub에 {listed}를 주어 {unit} 단위로 조회"


def _warning_tail(statement: str) -> Optional[str]:
    """The skip warning at the end of a statement (with its hint), or None."""
    for w in SKIP_WARNINGS:
        i = statement.find(w)
        if i >= 0:
            return statement[i:].rstrip(".")
    return None
PAGED_LISTS = ("조문단위", "lexlink_toc")  # paged item lists: a dropped item is skipped by next_offset


def _leaf(path: str) -> str:
    """Last path segment that is a field name (list indexes skipped)."""
    segs = [x for x in path.split(".") if not x.isdigit()]
    return segs[-1] if segs else path


def _units_on_page(result: dict) -> Optional[int]:
    try:
        from .sizing import _raw_units
        units = _raw_units(result)
    except Exception:
        return None
    return len(units) if units is not None else None


def _skip_warning(result: dict, slim_cut: list) -> Optional[str]:
    """The warning a paged response needs when the guard cut what next_offset counts past:
    whole items of 조문단위/lexlink_toc dropped, or text cut inside the page body. None when
    there is no next page or nothing paged was cut."""
    if result.get("next_offset") is None:
        return None
    toc_page = isinstance(result.get("lexlink_toc"), list)   # next_offset counts TOC entries there
    body_leaves = {f for fields in BODY_FIELDS.values() for f in fields}
    nested = dropped = text = False
    for entry in slim_cut:
        m = _CUT_RE.match(str(entry))
        if not m:
            continue
        path, leaf = m.group("path"), m.group("path").split(".")[-1]
        if path.startswith("article"):
            continue                               # #64 structured copy of the body, not the page
        if toc_page:
            dropped = dropped or (leaf == "lexlink_toc" and m.group("u") == "건")
            continue
        if _in_article_unit(path):
            nested = True
        elif leaf in PAGED_LISTS and m.group("u") == "건":
            dropped = True
        elif m.group("u") == "자" and (leaf in body_leaves or path == "raw_content"):
            text = True
    if nested and not dropped and _units_on_page(result) == 1:
        return f"{ONE_UNIT_WARNING} — {unit_hint(result, slim_cut)}"
    return NEXT_OFFSET_WARNING if (nested or dropped or text) else None


def _in_article_unit(path: str) -> bool:
    """A cut inside one 조문단위 item (its text), not a drop of whole items from the list."""
    return "조문단위" in path.split(".")[:-1]


def _slim_body_cut(slim_cut: list, body_name: str) -> tuple:
    """(entry describing the body cut or None, leaf names of the other cut fields)."""
    keys = BODY_FIELDS.get(body_name, (body_name,))
    body, others = None, []
    for entry in slim_cut:
        m = _CUT_RE.match(str(entry))
        if not m:
            continue
        leaf = m.group("path").split(".")[-1]
        if leaf in keys or m.group("path") == "raw_content" or ("조문단위" in keys and _in_article_unit(m.group("path"))):
            body = body or m
        elif _leaf(m.group("path")) not in others:
            others.append(_leaf(m.group("path")))
    return body, others


def _paging_args(args: Optional[dict]) -> bool:
    """offset/max_chars given; max_chars=0 or "0" (#161: the whole law at once) is not paging."""
    from .search_budget import is_whole_or_unset
    a = args or {}
    return a.get("offset") is not None or not is_whole_or_unset(a.get("max_chars"))


def _law_first_page(result: dict, args: Optional[dict]) -> bool:
    """#161: an unpaged law answer served as its offset=0 page (sizing.page_law; the 조문단위 entry
    leads truncated_detail): its statement is the offset=0 call's."""
    detail = result.get("truncated_detail")
    return (not (args or {}).get("offset") and "lexlink_toc" not in result and isinstance(detail, list)
            and bool(detail) and isinstance(detail[0], dict) and detail[0].get("field") == "조문단위")


def _size_tail(result: dict, body_name: str, args: Optional[dict] = None, slim_cut: Optional[list] = None) -> str:
    """How much of the body this response holds, from the size fields LexLink already sets.
    ``slim_cut``: the SLIM_RESPONSE guard's new truncated_fields entries when it shortened
    this response (None when it did not)."""
    if slim_cut is not None:
        body, others = _slim_body_cut(slim_cut, body_name)
        if body is not None:
            leaf = body.group("path").split(".")[-1]
            nested = _in_article_unit(body.group("path"))
            what = ("응답 본문(raw_content)" if body.group("path") == "raw_content"
                    else f"조문단위 안 {leaf}" if nested
                    else leaf if body.group("u") == "건" else body_name)
            u, b, a = body.group("u"), int(body.group("b")), body.group("a")
            full = result.get("full_body_chars")
            paged = result.get("next_offset") is not None or _paging_args(args)
            if u == "자" and what == body_name and isinstance(full, int) and full > b:
                view = "이 쪽" if paged else "brief"
                head = f"{body_name} {_n(full)}자 중 {view} {_n(b)}자, 그중 {_n(a)}자만 남음"
            else:
                head = f"{what} {_n(b)}{u} 중 {_n(a)}{u}만 남음"
            text = head + "(SLIM_RESPONSE 크기 한도로 잘림, truncated_fields 참조)"
            # #84: paging fits a page to the guard, so this is the residual case (one over-size
            # unit, a case page the shrink could not save) or the safety net
            warn = _skip_warning(result, slim_cut)
            return text + (f". {warn}" if warn else "")
        if not others:
            return f"{body_name} 일부만 남았을 수 있음(SLIM_RESPONSE 크기 한도로 잘림, truncated_fields 참조)"
        tail = _size_tail(result, body_name, args)
        warn = _skip_warning(result, slim_cut)
        return (f"{tail}; SLIM_RESPONSE 크기 한도로 다른 필드({', '.join(others[:3])})가 잘림"
                + (f". {warn}" if warn else ""))
    full = result.get("full_body_chars")
    full_txt = f" {_n(full)}자" if isinstance(full, int) else ""
    if result.get("warning") == "empty_body":
        return f"업스트림이 {body_name}을(를) 비워 보냄(empty_body)"
    if result.get("sections") == "summary":
        return f"{body_name}{full_txt} 제외(sections=summary, 인용 불가)"
    if result.get("sections") == "summary_fallback":
        return f"판시사항·판결요지가 비어 {body_name} 포함(summary_fallback)"
    if result.get("toc_total") is not None and isinstance(result.get("lexlink_toc"), list) and result.get("next_offset") is not None:
        start = int((args or {}).get("offset") or 0)
        end = start + len(result["lexlink_toc"])
        from .sizing import toc_next
        nxt = toc_next(result["next_offset"], (args or {}).get("sections") is None)
        return (f"목차만(조문 {_n(result['toc_total'])}개 중 {start + 1}~{end}번째, 다음 {nxt}; "
                f"조문 본문{full_txt} 제외)")
    if result.get("next_offset") is not None:
        return f"{body_name}{full_txt} 중 일부 쪽(다음 offset={result['next_offset']})"
    paged = _paging_args(args) or _law_first_page(result, args)
    if paged and result.get("toc_total") is None:
        if str((args or {}).get("offset") or 0).strip() in ("0", ""):
            return f"{body_name} 전체" + (f"({_n(full)}자, 한 쪽)" if isinstance(full, int) else "(한 쪽)")
        return f"{body_name}{full_txt} 중 마지막 쪽(다음 offset 없음)"
    if result.get("toc_total") is not None and result.get("truncated"):
        return f"목차만(조문 {_n(result['toc_total'])}개, 조문 본문{full_txt} 제외)"
    if result.get("truncated"):
        return f"{body_name}{full_txt} 중 일부만(truncated; 전체는 sections=\"full\" 또는 offset/max_chars)"
    return f"{body_name} 전체" + (f"({_n(full)}자)" if isinstance(full, int) else "")


def _service_statement(tool: str, result: dict, args: dict, slim_cut: Optional[list] = None) -> Optional[str]:
    if tool == "ordin_service" and isinstance(result.get("resolved"), dict):
        r = result["resolved"]
        root = _root(result) or {}
        basic = root.get("자치법규기본정보") if isinstance(root.get("자치법규기본정보"), dict) else {}
        when = _date(basic.get("시행일자"))
        return (f"자치법규 {_join(_s(r.get('지자체기관명')), _s(r.get('자치법규명')))}"
                f"(자치법규ID {_s(r.get('자치법규ID'))}, 일련번호 {_s(r.get('자치법규일련번호'))}"
                + (f", 시행 {when}" if when else "") + "). 요청한 법규인지 resolved와 대조하세요."
                + (SLIM_CUT_SUFFIX if slim_cut is not None else ""))
    root = _root(result)
    if root is None:
        return None
    if tool in ("law_service", "eflaw_service", "law_josub", "eflaw_josub"):
        basic = root.get("기본정보") if isinstance(root.get("기본정보"), dict) else {}
        name = _s(basic.get("법령명_한글")) or _s(basic.get("법령명한글"))
        if not name:
            return None
        kind = basic.get("법종구분")
        eff = _date(basic.get("시행일자")) if _s(basic.get("시행일자")) else ""
        if tool.startswith("eflaw") or not eff:
            eff_txt = f"시행 {eff}" if eff else ""
        else:  # law_*: 기본정보 시행일자 of that 공포본, not necessarily the date in force today
            eff_txt = f"기본정보 시행일자 {eff}(현재 시행일과 다를 수 있음; 날짜 기준 본문은 law_as_of)"
        bits = [_s(kind.get("content")) if isinstance(kind, dict) else _s(kind),
                f"공포 {_date(basic.get('공포일자'))}" if _s(basic.get("공포일자")) else "", eff_txt]
        head = f"{name}({_join(*bits, sep=', ')})" if any(bits) else name
        return f"{head}: {_size_tail(result, '조문 본문', args, slim_cut)}."
    if tool == "prec_service":
        head = _join(_s(root.get("법원명")), _date(root.get("선고일자")), _s(root.get("선고")),
                     _s(root.get("사건번호")), _s(root.get("판결유형")))
        name = _s(root.get("사건명"))
        if not head:
            return None
        return f"{head}" + (f"({name})" if name else "") + f": {_size_tail(result, '판례내용', args, slim_cut)}."
    if tool == "detc_service":
        head = _join("헌법재판소", _date(root.get("종국일자")), _s(root.get("사건번호")), "결정")
        name = _s(root.get("사건명"))
        if not _s(root.get("사건번호")):
            return None
        return f"{head}" + (f"({name})" if name else "") + f": {_size_tail(result, '전문', args, slim_cut)}."
    if tool == "expc_service":
        if not _s(root.get("안건번호")) and not _s(root.get("안건명")):
            return None
        head = _join(_s(root.get("해석기관명")), _date(root.get("해석일자")), "회신", _s(root.get("안건번호")))
        return f"법령해석례 {head}: {_size_tail(result, '이유', args, slim_cut)}."
    if tool == "decc_service":
        if not _s(root.get("사건번호")) and not _s(root.get("사건명")):
            return None
        head = _join(_s(root.get("재결청")), _date(root.get("의결일자")), _s(root.get("사건번호")))
        name = _s(root.get("사건명"))
        return f"행정심판례 {head}" + (f"({name})" if name else "") + f": {_size_tail(result, '이유', args, slim_cut)}."
    if tool == "admrul_service":
        basic = root.get("행정규칙기본정보") if isinstance(root.get("행정규칙기본정보"), dict) else {}
        name = _s(basic.get("행정규칙명"))
        if not name:
            return None
        cur = _s(basic.get("현행여부"))
        bits = [_s(basic.get("행정규칙종류")), f"발령 {_date(basic.get('발령일자'))}" if _s(basic.get("발령일자")) else "",
                f"시행 {_date(basic.get('시행일자'))}" if _s(basic.get("시행일자")) else "",
                {"Y": "현행", "N": "현행 아님"}.get(cur, "")]
        body = "본문 전체(크기 제어 없음)" if slim_cut is None else "응답 일부가 잘림(SLIM_RESPONSE 크기 한도, truncated_fields 참조)"
        return f"행정규칙 {name}({_join(*bits, sep=', ')}): {body}."
    if tool == "cgm_expc_service":
        if not _s(root.get("안건명")):
            return None
        head = _join(_s(root.get("해석기관명")), _date(root.get("해석일자")), _s(root.get("안건번호")))
        return f"중앙부처 해석 {head}: {_s(root.get('안건명'))}." + (SLIM_CUT_SUFFIX if slim_cut is not None else "")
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
        name = _s(n.get("law_name")) or _s(o.get("law_name")) or _s((result.get("law") or {}).get("law_name"))
        edge = {"before_first_version": "법령 시행 전", "repealed": "법령 폐지 후"}
        copula = {"before_first_version": "이라", "repealed": "라"}

        def side(v):
            eff = _date(v.get("effective_date"))
            if _s(v.get("as_of")):   # a date side: the text in force that day
                if v.get("side_status") in edge:
                    return f"{_date(v.get('as_of'))}({edge[v['side_status']]})"
                mst = f"MST {_s(v.get('mst'))}" if _s(v.get("mst")) else "해당 버전 없음"
                return f"{_date(v.get('as_of'))} 시행 문구({mst}" + (f", 시행 {eff})" if eff and _s(v.get("mst")) else ")")
            return f"MST {_s(v.get('mst'))}" + (f"(시행 {eff})" if eff else "")
        changes = [c for c in (result.get("changes") or []) if isinstance(c, dict)]
        real = [c for c in changes if not (c.get("whitespace_only") or c.get("format_only"))]
        old_has, new_has = bool(_s(o.get("text"))), bool(_s(n.get("text")))
        if not old_has and not new_has:
            verdict = "두 판 모두에서 이 조문 본문을 찾지 못함"
        elif not old_has and o.get("side_status") in edge:
            verdict = f"이전 기준일에는 {edge[o['side_status']]}{copula[o['side_status']]} 비교할 조문이 없음(새 판 {len(changes)}줄)"
        elif not old_has:
            verdict = f"이전 판에는 없고 새 판에 있음(신설로 보임, {len(changes)}줄)"
        elif not new_has and n.get("side_status") in edge:
            verdict = f"새 기준일에는 {edge[n['side_status']]}{copula[n['side_status']]} 비교할 조문이 없음(이전 판 {len(changes)}줄)"
        elif not new_has:
            verdict = f"새 판에는 없음(삭제로 보임, 이전 판 {len(changes)}줄)"
        elif result["has_changes"]:
            kinds = {k: sum(1 for c in real if c.get("type") == k) for k in ("modified", "added", "deleted")}
            verdict = (f"문구 변경 있음(변경된 줄 {len(real)}개: 수정 {kinds['modified']}, "
                       f"추가 {kinds['added']}, 삭제 {kinds['deleted']})")
        else:
            n_ws = sum(1 for c in changes if c.get("whitespace_only"))
            n_fmt = sum(1 for c in changes if c.get("format_only"))
            bits = ([f"공백만 다른 줄 {n_ws}개"] if n_ws else []) + ([f"표기만 다른 줄 {n_fmt}개"] if n_fmt else [])
            verdict = "문구 변경 없음" + (f"({', '.join(bits)})" if bits else "")
        warn = _s(result.get("warning"))
        tail = f" 주의: {warn[:160]}" if warn else ""
        future = [f"{lbl} 쪽은 {_date(v.get('article_effective'))} 시행 기준 본문"
                  for lbl, v in (("구", o), ("신", n)) if v.get("not_yet_effective")]
        if future:
            tail += f" 주의: {', '.join(future)}(오늘 기준 시행 전, 현재 시행 문구와 다를 수 있음)."
        later = [f"{lbl} 쪽 기준일 {_date(v.get('as_of'))}" for lbl, v in (("구", o), ("신", n)) if v.get("as_of_in_future")]
        if later:
            tail += f" 주의: {', '.join(later)}는 미래 날짜(오늘 알려진 개정만 반영)."
        if result.get("sides_reversed"):
            tail += " 주의: 구 쪽 시행일이 신 쪽보다 늦음(구/신이 뒤바뀌었는지 확인)."
        return f"{_join(name, _s(result.get('article')))}: {side(o)} → {side(n)}, {verdict}.{tail}"
    return None


def build_statement(tool: str, result: Any, args: dict, slim_cut: Optional[list] = None) -> Optional[str]:
    if tool in SEARCH_TOOLS:
        text = _search_statement(tool, result, args)
    elif tool in SERVICE_TOOLS:
        return _service_statement(tool, result, args, slim_cut)
    elif tool in COMPOSITE_TOOLS:
        text = _composite_statement(tool, result, args)
    else:
        return None
    if text and slim_cut is not None:
        text += SLIM_CUT_SUFFIX
    return text


def _statement_for(tool: str, result: Any, args: Optional[dict], slim_cut: Optional[list] = None) -> Optional[str]:
    if tool not in STATEMENT_TOOLS or not isinstance(result, dict) or "statement" in result:
        return None
    if result.get("status") not in (None, "ok"):
        return None
    try:
        return build_statement(tool, result, args or {}, slim_cut) or None
    except Exception:  # never fail a call over the summary line
        logger.debug("statement skipped for %s", tool, exc_info=True)
        return None


def add_statement(tool: str, result: Any, args: Optional[dict] = None) -> Any:
    """``result`` with ``statement`` as its first key, or ``result`` unchanged (see module doc)."""
    s = _statement_for(tool, result, args)
    return {"statement": s, **result} if s else result


SLIM_CUT_SUFFIX = " 단, SLIM_RESPONSE 크기 한도로 이 응답의 일부가 잘렸습니다(truncated_fields)."
STATEMENT_MIN_CHARS = 20


def _cut_marks(result: Any) -> tuple:
    """What the size guard writes when it cuts (enforce_slim_limit)."""
    if not isinstance(result, dict):
        return ()
    return tuple(json.dumps(result.get(k), ensure_ascii=False, default=str)
                 for k in ("truncated", "truncated_fields", "truncated_note"))


def _new_cut_fields(before: dict, after: dict) -> Optional[list]:
    """The guard's new truncated_fields entries, [] when it cut without naming fields, None when it did not cut."""
    if _cut_marks(before) == _cut_marks(after):
        return None
    old = before.get("truncated_fields") if isinstance(before.get("truncated_fields"), list) else []
    new = after.get("truncated_fields") if isinstance(after.get("truncated_fields"), list) else []
    return [str(e) for e in new[len(old):]] if new[:len(old)] == old else [str(e) for e in new]


def _clause_ends(text: str) -> list:
    """Indexes just after a sentence/clause mark (. ; , : or a closing parenthesis) that is
    outside parentheses and followed by a space."""
    ends, depth = [], 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if depth == 0 and ch in ".;,:)" and i + 1 < len(text) and text[i + 1] == " ":
            ends.append(i + 1)
    return ends


def _short_forms(statement: str):
    """Shorter statements, longest first: cut at a sentence/clause boundary outside parentheses,
    keeping the SLIM notice and the next_offset warning when the statement had them."""
    seen = len(statement)
    for end in sorted(_clause_ends(statement), reverse=True):
        head = statement[:end].rstrip()
        if len(head) < STATEMENT_MIN_CHARS:
            break
        warn = []
        if "SLIM_RESPONSE" in statement and "SLIM_RESPONSE" not in head:
            warn.append("[SLIM_RESPONSE로 잘림]")
        tail = _warning_tail(statement)
        if tail and tail not in head:
            warn.append(tail)
        text = head + "…" + ("".join(" " + w for w in warn))
        if len(text) < seen:
            seen = len(text)
            yield text
    warn = ([w for w in ("[SLIM_RESPONSE로 잘림]",) if "SLIM_RESPONSE" in statement]
            + [w for w in (_warning_tail(statement),) if w])
    if warn and len(" ".join(warn)) < seen:
        yield " ".join(warn)


def prepend_within_limit(statement: str, out: dict, limit_bytes: Optional[int]) -> dict:
    """``{"statement": statement, **out}``. Under a byte limit (SLIM_RESPONSE) the statement is
    shortened at a clause boundary, keeping the SLIM warning when possible, or left out entirely
    when even that does not fit: the rest of ``out`` is never cut for it."""
    from ._helpers import _json_size
    cand = {"statement": statement, **out}
    if limit_bytes is None or _json_size(cand) <= limit_bytes:
        return cand
    for text in _short_forms(statement):
        cand = {"statement": text, **out}
        if _json_size(cand) <= limit_bytes:
            return cand
    return out


_COUNTS_RE = re.compile(r"항 \d+개(?:\(번호 없는 본문\))?, 호 \d+개(?:, 목 \d+개)?(?:, 삭제 \d+개)?")
ARTICLE_CUT_NOTE = "항·호 수 생략(SLIM_RESPONSE 크기 한도로 조문이 잘림, truncated_fields 참조)"


def amend_own_statement(result: dict, out: dict, slim_cut: list, limit_bytes: Optional[int]) -> dict:
    """A tool's own statement (#64 article view, law_as_of ...) after the SLIM guard cut ``out``:
    the 항/호 counts are replaced when the guard cut the article, and the next_offset warning is
    appended when the cut skips part of a page. Only the statement value changes; when the
    longer text would not fit the limit, shorter variants are tried, then the guard's output as is."""
    from ._helpers import _json_size
    st = out.get("statement")
    if not isinstance(st, str):
        return out
    article_cut = False
    for entry in slim_cut:
        m = _CUT_RE.match(str(entry))
        if m and (m.group("path").startswith("article") or _in_article_unit(m.group("path"))):
            article_cut = True
    base = _COUNTS_RE.sub(ARTICLE_CUT_NOTE, st, count=1) if article_cut else st
    short = _COUNTS_RE.sub("SLIM_RESPONSE로 잘림", st, count=1) if article_cut else st
    if article_cut and short == st:      # a statement without the counts: say it was cut
        base, short = st + ". " + ARTICLE_CUT_NOTE, st + ". SLIM_RESPONSE로 잘림"
    warn = _skip_warning(result, slim_cut)
    head = st.split(", ")[0]
    variants = []
    if warn:  # the skip warning survives whenever anything with it fits
        variants += [base + f". {warn}", short + f". {warn}", head + f". {warn}", warn]
    if article_cut:
        hint = unit_hint(result, slim_cut)
        variants += [base + f". 전부 받으려면 {hint}", short + f". 전부 받으려면 {hint}"]
    variants += [base, short]
    for text in variants:
        if text == st:
            return out
        cand = dict(out)
        cand["statement"] = text
        if limit_bytes is None or _json_size(cand) <= limit_bytes:
            return cand
    return out


def toc_page_note(result: dict, out: dict, args: Optional[dict], limit_bytes: Optional[int]) -> dict:
    """A tool's own statement (#64 article view) on a TOC page with a next page (brief + jo):
    add which TOC entries this page holds and the next offset. Left as is when it does not fit."""
    from ._helpers import _json_size
    st, toc, nxt = out.get("statement"), result.get("lexlink_toc"), result.get("next_offset")
    if not isinstance(st, str) or not isinstance(toc, list) or nxt is None:
        return out
    try:
        start = int((args or {}).get("offset") or 0)
    except (TypeError, ValueError):
        start = 0
    total = result.get("toc_total")
    note = (f"목차 {_n(total) + '개 중 ' if isinstance(total, int) else ''}{start + 1}~{start + len(toc)}번째만"
            f"(다음 offset={nxt})")
    cand = dict(out)
    cand["statement"] = st.rstrip(".") + f"; {note}"
    if limit_bytes is not None and _json_size(cand) > limit_bytes:
        return out
    return cand


def with_statement(tool: str, fn, limit=None):
    """Wrap a sync or async tool function. ``limit`` (the SLIM_RESPONSE size guard) runs on the
    result WITHOUT the statement, so everything else is exactly what the tool returned before
    #71; the statement is built from the full result (naming any cut the guard made) and then
    prepended, shortened or left out so that it never pushes the response over the limit."""
    import functools
    import inspect
    from ._helpers import SLIM_MAX_BYTES, slim_enabled

    sig = inspect.signature(fn)

    def _args(a, kw) -> dict:
        try:
            return dict(sig.bind_partial(*a, **kw).arguments)
        except TypeError:
            return dict(kw)

    def finish(res, a, kw):
        if limit is None:
            return add_statement(tool, res, _args(a, kw))
        out = limit(res)
        if not isinstance(out, dict) or not isinstance(res, dict):
            return out
        cut = _new_cut_fields(res, out)
        if "statement" in res and "statement" in out:
            lim = SLIM_MAX_BYTES if slim_enabled() else None
            out = toc_page_note(res, out, _args(a, kw), lim)
            return amend_own_statement(res, out, cut, lim) if cut is not None else out
        st = _statement_for(tool, res, _args(a, kw), cut)
        if not st or "statement" in out:
            return out
        return prepend_within_limit(st, out, SLIM_MAX_BYTES if slim_enabled() else None)

    if inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def async_wrapper(*a, **kw):
            return finish(await fn(*a, **kw), a, kw)
        return async_wrapper

    @functools.wraps(fn)
    def sync_wrapper(*a, **kw):
        return finish(fn(*a, **kw), a, kw)
    return sync_wrapper
