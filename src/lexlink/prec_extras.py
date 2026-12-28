"""prec_search / prec_service helpers: case-number query routing, case-type post-filter,
duplicate-judgment grouping and decision-date sanity warnings.

The law.go.kr precedent index (checked live 2026-11-20) has no case-type parameter (unknown
parameters are ignored), lists the same judgment several times under different 판례일련번호
(same 사건번호, 선고일자, 법원명) and carries a few impossible dates. Each helper makes that visible
instead of hiding it: upstream rows in ``raw_content`` are never rewritten except by the explicit
``case_type`` filter, and no upstream value is ever altered. Pure functions; no network access.
"""

from __future__ import annotations

import json
import re
from typing import Optional

from ._helpers import ToolValidationError
from .precedent_status import CASE_RE, civil_year, parse_case_numbers

# 사건종류명 -> 사건종류코드 as seen in live rows (2026-11-20; the 6 values below covered ~1,000 rows
# of 10 unrelated keyword searches). Other codes may exist.
CASE_TYPES = {
    "민사": "400101", "형사": "400102", "가사": "400103",
    "특허": "400106", "일반행정": "400107", "세무": "400108",
}
CASE_TYPE_ALIASES = {"행정": "일반행정", "조세": "세무", "세금": "세무", "가정": "가사", "지식재산": "특허"}
_CODE_TO_NAME = {v: k for k, v in CASE_TYPES.items()}




def is_constitutional_case_number(query: str) -> bool:
    """헌재 사건번호 (헌가/헌바/헌마/헌라/헌사/헌아...): not in the court precedent index; use detc_search."""
    return sole_constitutional_case_number(query) is not None


_DETC_SOLE_RE = re.compile(r"(\d{2,4})\s*(헌가|헌바|헌마|헌라|헌사|헌아|헌나|헌다)\s*(\d{1,6})")


def sole_constitutional_case_number(query: str) -> Optional[str]:
    """``2013헌바1`` when ``query`` is exactly one 헌재 사건번호 (spaces such as ``2013 헌바 1`` are removed,
    full-width digits become ASCII), else None. Quoted phrases and mixed text are not case numbers here."""
    from .law_extras import ascii_digits
    m = _DETC_SOLE_RE.fullmatch(ascii_digits(query or "").strip())
    return f"{m.group(1)}{m.group(2)}{m.group(3)}" if m else None


def sole_case_number(query: str) -> Optional[str]:
    """``query`` when it is exactly one case number (``63다131``, ``2013다61381``, ``4294민상1350``),
    else None. Mixed text (``63다131 손해배상``), quoted phrases and joined numbers
    (``94므1713, 1720``) are not case numbers here."""
    s = (query or "").strip()
    m = CASE_RE.fullmatch(s)
    if not m or (m.group(4) or "").strip() or is_constitutional_case_number(s):
        return None
    return s


def normalize_case_type(value) -> Optional[tuple]:
    """``(사건종류명, 코드 or None, warning or None)`` for a ``case_type`` argument, None when empty.

    Accepts a name (가사), an alias (행정), or a 6-digit 사건종류코드. A name or code not seen in live rows is
    still applied as an exact match, with a warning, because the list of values is not published."""
    if value is None or str(value).strip() == "":
        return None
    s = re.sub(r"\s+", "", str(value))
    if re.fullmatch(r"\d{6}", s):
        name = _CODE_TO_NAME.get(s)
        return (name or s, s, None if name else
                f"case_type_unknown: 사건종류코드 {s}는 확인된 값(" + ", ".join(f"{n}={c}" for n, c in CASE_TYPES.items()) + ")이 아닙니다. 코드가 일치하는 행만 남깁니다")
    s = CASE_TYPE_ALIASES.get(s, s)
    if s in CASE_TYPES:
        return s, CASE_TYPES[s], None
    return s, None, (f"case_type_unknown: '{s}'는 확인된 사건종류명(" + ", ".join(CASE_TYPES) + ")이 아닙니다. 사건종류명이 정확히 일치하는 행만 남깁니다")


def _store_rows(ranked: dict, rows: list, was_dict: bool) -> None:
    """Write ``rows`` back; a single-row dict stays a dict (the shape the upstream/parser gave)."""
    ranked["prec"] = rows[0] if (was_dict and len(rows) == 1) else rows


def _prec_rows(response: dict):
    """``(ranked_data, rows_list)`` for a prec response, or ``(None, None)``."""
    ranked = response.get("ranked_data") if isinstance(response, dict) else None
    if not isinstance(ranked, dict) or "prec" not in ranked:
        return None, None
    rows = ranked["prec"]
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list):
        return None, None
    return ranked, rows


_CT_SCOPE = ("한 번에 업스트림 100행(page = 100행 단위 쪽)을 받아 그 안에서만 거릅니다. 업스트림에는 사건종류 검색 변수가 없어 "
             "totalCnt는 거르기 전 전체 건수이고, 남은 행 수가 아닙니다. 다음 쪽(page+1)에 더 있을 수 있습니다. display는 이때 무시됩니다")


def apply_case_type_filter(response: dict, case_type: tuple) -> dict:
    """Keep only rows of the requested 사건종류 (post-filter of one upstream window).

    Applies to ``ranked_data`` and, when present, to the JSON ``raw_content`` (so both agree).
    Reports ``case_type_filter`` with the counts. Not a search over the whole index: a page of upstream
    rows is filtered, so a rare type can leave few or no rows on a page while later pages still have them."""
    name, code, warn = case_type
    ranked, rows = _prec_rows(response)
    if ranked is None:
        if response.get("status") == "ok":
            response["case_type_filter"] = {"case_type": name, "code": code, "rows_before_filter": 0,
                                            "rows_after_filter": 0, "scope": _CT_SCOPE}
        return response

    def match(row):
        if not isinstance(row, dict):
            return False
        if code:
            return str(row.get("사건종류코드", "")).strip() == code or str(row.get("사건종류명", "")).strip() == name
        return str(row.get("사건종류명", "")).strip() == name

    kept = [r for r in rows if match(r)]
    _store_rows(ranked, kept, isinstance(ranked["prec"], dict))
    raw = response.get("raw_content")
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
            root_key = next(iter(data)) if isinstance(data, dict) and len(data) == 1 else None
            if root_key and isinstance(data[root_key], dict) and "prec" in data[root_key]:
                orig = data[root_key]["prec"]
                kept_raw = [r for r in _as_list(orig) if match(r)]
                data[root_key]["prec"] = kept_raw[0] if (isinstance(orig, dict) and len(kept_raw) == 1) else kept_raw
                response["raw_content"] = json.dumps(data, ensure_ascii=False)
        except ValueError:
            pass
    info = {
        "case_type": name, "code": code,
        "rows_before_filter": len(rows), "rows_after_filter": len(kept),
        "upstream_total": ranked.get("totalCnt"),
        "scope": _CT_SCOPE,
    }
    response["case_type_filter"] = info
    return response


def _as_list(v):
    return v if isinstance(v, list) else ([v] if v else [])


def _norm_case_no(v) -> str:
    return re.sub(r"\s+", "", str(v or ""))


_COURT_OWN_SOURCES = ("대법원", "법원도서관", "헌법재판소")
_DIFF_FIELDS = ("데이터출처명", "판결유형", "사건종류명", "사건명")


def _source_rank(row: dict) -> int:
    """0 = the court's own source, 1 = unknown/empty, 2 = a copy from a tax/pension/compensation system."""
    src = str(row.get("데이터출처명") or "").strip()
    if not src or src in _COURT_OWN_SOURCES:
        return 0 if src else 1
    return 2


def _pick_representative(members: list) -> dict:
    """Court's own source first, then a row whose 판시사항 is known to be non-empty (only when the search row
    carries the field), else upstream order (``min`` keeps the first of equal keys)."""
    def key(row):
        has_head = 0 if str(row.get("판시사항") or "").strip() else (1 if "판시사항" in row else 0)
        return (_source_rank(row), has_head)
    return min(members, key=key)


def group_duplicate_rows(response: dict) -> dict:
    """Group rows with the same 사건번호 + 선고일자 + 법원명 (different 판례일련번호).

    These are NOT guaranteed to be the same text: live groups differ in 데이터출처명 (대법원 vs 지방세법령정보시스템),
    사건종류, 판결유형 and in whether 판시사항 is filled. ``ranked_data["prec"]`` keeps one row per group (preferring the
    court's own 데이터출처명 ``대법원``, then a row with a non-empty 판시사항 when the row shows it, else upstream order)
    and gives it ``same_case_ids``. ``duplicate_groups`` lists every member with 데이터출처명/판결유형/사건종류명/사건명
    and ``differs_from_representative``. Those summary fields are all that is left of a grouped-away row when
    ``raw_content`` is dropped (SLIM_RESPONSE, the #106 search budget): its other fields (detail link, 사건종류코드, ...)
    go with it; prec_service(id=<판례일련번호>) reads it. ``rows_before_grouping`` is the count before grouping; ``rank``
    can have gaps and the page can hold fewer rows than ``display``. This function leaves ``raw_content`` untouched."""
    ranked, rows = _prec_rows(response)
    if ranked is None or len(rows) < 2:
        return response
    groups: dict = {}
    order: list = []  # one entry per row or group, in first-seen order: ("row", row) | ("group", key)
    for row in rows:
        if not isinstance(row, dict):
            order.append(("row", row))
            continue
        key = (_norm_case_no(row.get("사건번호")), str(row.get("선고일자", "")).strip(), str(row.get("법원명", "")).strip())
        if not key[0] or not key[1]:
            order.append(("row", row))
            continue
        if key in groups:
            groups[key].append(row)
        else:
            groups[key] = [row]
            order.append(("group", key))
    if not any(len(v) > 1 for v in groups.values()):
        return response
    summary = []
    out = []
    for kind, val in order:
        if kind == "row":
            out.append(val)
            continue
        members = groups[val]
        if len(members) == 1:
            out.append(members[0])
            continue
        rep = _pick_representative(members)
        ids = [str(m.get("판례일련번호", "")) for m in members]
        rep_id = str(rep.get("판례일련번호", ""))
        rep["same_case_ids"] = [i for i in ids if i != rep_id]
        out.append(rep)
        detail = []
        for m in members:
            entry = {"판례일련번호": str(m.get("판례일련번호", ""))}
            for f in _DIFF_FIELDS:
                entry[f] = m.get(f)
            if m is not rep:
                entry["differs_from_representative"] = [f for f in _DIFF_FIELDS if m.get(f) != rep.get(f)]
            detail.append(entry)
        summary.append({"사건번호": val[0], "선고일자": val[1], "법원명": val[2],
                        "representative": rep_id, "판례일련번호": ids, "members": detail})
    _store_rows(ranked, out, isinstance(ranked["prec"], dict))
    response["rows_before_grouping"] = len(rows)
    response["duplicate_groups"] = summary
    response["duplicate_groups_note"] = (
        "사건번호·선고일자·법원명이 같은 행을 묶었습니다. 데이터출처가 다른 사본일 수 있어(예: 대법원 vs 지방세법령정보시스템) "
        "본문·판시사항·판결유형·사건종류가 서로 다를 수 있습니다(members 참조). ranked_data에는 그룹당 한 행(대법원 출처 우선)만 두고 "
        "나머지 번호를 same_case_ids에 적었습니다. 어느 판례일련번호를 읽었는지 기록하세요. rank에 빈 번호가 생기고 한 쪽이 "
        "display보다 적을 수 있으며 묶기 전 행 수는 rows_before_grouping입니다. raw_content(있으면)는 업스트림 행 그대로입니다")
    return response


# --- nb exact match (#153) ------------------------------------------------------------

# the 국세 source writes 사건번호 as "대법원-2025-두-34754" (also with a two-digit year: "대법원-85-누-565")
_DASH_CASE_RE = re.compile(r"[가-힣]+-(\d{2,4})-([가-힣]+)-(\d+)")


def _row_case_keys(case_no) -> list:
    s = re.sub(r"\s+", "", str(case_no or ""))
    m = _DASH_CASE_RE.fullmatch(s)
    if m:
        s = f"{m.group(1)}{m.group(2)}{m.group(3)}"
    return parse_case_numbers(s)


def nb_exact_predicate(nb: Optional[str]):
    """``row -> bool``: the row's 사건번호 names the case ``nb`` names. Two- and four-digit years are the same
    case (85누5 = 1985누5), any number of a joined 사건번호 counts ("2010다1, 2010다2" matches nb=2010다2),
    spaces and the 국세 dash form are ignored. When ``nb`` is not a parsable case number: plain string equality
    (spaces removed), as before #153."""
    keys = parse_case_numbers(nb or "")
    if len(keys) == 1:
        key = keys[0]
        return lambda row: isinstance(row, dict) and key in _row_case_keys(row.get("사건번호"))
    plain = re.sub(r"\s+", "", str(nb or ""))
    return lambda row: isinstance(row, dict) and _norm_case_no(row.get("사건번호")) == plain


def _int_or_none(v) -> Optional[int]:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def mark_nb_exact_rows(response: dict, nb: Optional[str], page: int, display: int):
    """#153: the upstream ``nb`` search is a prefix match (nb=85누5 listed 62 rows with 85누5 last). Exact rows get
    ``exact_case_number_match: true`` (absent on the other rows) and move to the front; the others keep their order.
    ``rank`` (the upstream row number) stays on every row; ``upstream_rank`` is added only to a row without it.
    Response fields: ``exact_case_number_rows`` (the upstream positions of the exact rows on this page, [] when
    none) and ``exact_case_number_moved: true`` when a row was moved (the page is then not in upstream order; the size
    limit reads this flag). Matching is by case number (:func:`nb_exact_predicate`), so the 국세 form and a lower
    court's row with the same number count as exact. Returns ``(predicate, warning)``: the predicate for
    :func:`guards.check_nb_exactness` (None when nothing was marked) and, when this page has no exact row and the
    list goes on, an ``nb_exact_not_on_page`` warning (else None). ``raw_content`` is not touched."""
    ranked, rows = _prec_rows(response)
    if not nb or ranked is None or response.get("status") != "ok":
        return None, None
    is_exact = nb_exact_predicate(nb)
    page, display = max(1, page), max(1, display)
    start = (page - 1) * display
    positions, hits, others = [], [], []
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            others.append(row)
            continue
        rank = _int_or_none(row.get("rank", row.get("id")))
        if rank is None:
            rank = row["upstream_rank"] = start + i + 1
        if is_exact(row):
            row["exact_case_number_match"] = True
            positions.append(rank)
            hits.append(row)
        else:
            others.append(row)
    response["exact_case_number_rows"] = positions
    if hits and others and rows[:len(hits)] != hits:
        _store_rows(ranked, hits + others, isinstance(ranked["prec"], dict))
        response["exact_case_number_moved"] = True
    total = _int_or_none(ranked.get("totalCnt"))
    warning = None
    if not hits and rows and total is not None and start + len(rows) < total:
        where = (f"page={page + 1}로 다음 쪽을 보거나 display=100으로 늘려 다시 조회하세요" if display < 100
                 else f"page={page + 1}로 다음 쪽을 보세요")
        if page > 1:
            where = f"앞 쪽(page 1~{page - 1})에 있었을 수도 있습니다. " + where
        warning = (
            f"nb_exact_not_on_page: 사건번호 검색(nb)은 앞부분 일치라 nb={nb}로 {total}건이 나왔고, 이 쪽"
            f"({start + 1}~{start + len(rows)}번째)에는 사건번호가 정확히 일치하는 행이 없습니다. 이것만으로 이 사건이 목록에 "
            f"없다고 볼 수는 없습니다: {where}(sort=\"dasc\"(선고일 오름차순)이면 짧은 번호가 앞쪽에 오는 경우가 많습니다)")
    return is_exact, warning


# --- decision-date sanity ---------------------------------------------------------

def case_number_year(case_no) -> Optional[int]:
    """Calendar year in a 사건번호 (``2024므14761``, ``63다131`` = 1963, ``4294민상1350`` = 1961), None when unparsable."""
    m = CASE_RE.search(str(case_no or ""))
    if not m:
        return None
    y = int(m.group(1))
    if len(m.group(1)) == 2:
        y += 1900  # two-digit years were used only up to 1999; 4-digit years start in 2000
    return civil_year(y)


def _date_parts(s) -> Optional[tuple]:
    digits = re.sub(r"\D", "", str(s or ""))
    if len(digits) == 8:
        return int(digits[:4]), int(digits[4:6]), int(digits[6:])
    return None


def date_warning(case_no, decision_date) -> Optional[str]:
    """Warning when the decision year is earlier than the year in the case number (impossible: the case
    cannot be decided before it was filed). Never alters the upstream value."""
    cy = case_number_year(case_no)
    parts = _date_parts(decision_date)
    if cy is None or parts is None or cy < 1948 or parts[0] >= cy:
        return None
    return (f"date_before_case_year: 선고일자 {parts[0]}년이 사건번호({str(case_no).strip()})의 연도 {cy}년보다 앞섭니다. "
            f"업스트림 데이터 오류일 수 있으니 판결문의 선고일을 직접 확인하세요(값은 바꾸지 않았습니다)")


def add_row_date_warnings(response: dict) -> dict:
    """Add ``date_warning`` to ranked rows with an impossible 선고일자, and a ``date_warnings`` count note."""
    ranked, rows = _prec_rows(response)
    if ranked is None:
        return response
    n = 0
    for row in rows:
        if isinstance(row, dict):
            w = date_warning(row.get("사건번호"), row.get("선고일자"))
            if w:
                row["date_warning"] = w
                n += 1
    if n:
        response["date_warning_rows"] = n
    return response


_WONSIM_RE = re.compile(r"【원심판결】(.{0,200}?)(?:【|$)", re.S)
_DATE_IN_TEXT_RE = re.compile(r"(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.")


def service_date_warnings(response: dict) -> list:
    """Warnings for a prec_service result: decision year before the case-number year, and a decision date
    earlier than the date of the 원심판결 named in the body (first date after 【원심판결】). Never raises."""
    try:
        raw = response.get("raw_content") if isinstance(response, dict) else None
        if not isinstance(raw, str):
            return []
        data = json.loads(raw)
        root = next(iter(data.values())) if isinstance(data, dict) and data else None
        if not isinstance(root, dict):
            return []
        out = []
        w = date_warning(root.get("사건번호"), root.get("선고일자"))
        if w:
            out.append(w)
        parts = _date_parts(root.get("선고일자"))
        body = root.get("판례내용")
        if parts and isinstance(body, str):
            m = _WONSIM_RE.search(body)
            d = _DATE_IN_TEXT_RE.search(m.group(1)) if m else None
            if d:
                lower = (int(d.group(1)), int(d.group(2)), int(d.group(3)))
                if lower > parts:
                    out.append(f"date_before_lower_court: 선고일자 {parts[0]}.{parts[1]}.{parts[2]}가 판결문의 원심판결 선고일 "
                               f"{lower[0]}.{lower[1]}.{lower[2]}보다 앞섭니다. 업스트림 데이터 오류일 수 있으니 판결문의 선고일을 직접 확인하세요(값은 바꾸지 않았습니다)")
        return out
    except Exception:
        return []


# --- 참조법령(jo) article forms, issue #66 --------------------------------------------------------
# Measured live 2026-12-13 (lawSearch.do target=prec; JO filters only when NO query is sent): JO="민법 제840조" ->
# 367 rows, but JO="민법 제839조의2" (also "839조의2", "제839조의2", "민법제839조의2") -> 0 although 200+ rows cite
# it. The upstream tokenises the string: "제839조의 2" (a space after 의) matches (203 rows), "제839조" matches the
# same rows. The suffix is a loose token match, not an exact article filter. A trailing 항 ("제840조 제1항",
# "제3항") returns 0 rows for plain and 가지 articles alike; a trailing 호 ("제3호") still returns rows.
_NUM = str.maketrans("０１２３４５６７８９", "0123456789")
_JO_RE = re.compile(
    r"^\s*(?P<law>.*?)\s*(?:제\s*)?(?P<n>\d+)\s*조(?:\s*의\s*(?P<m>\d+))?\s*(?P<rest>.*?)\s*$")
_OTHER_ARTICLE_RE = re.compile(r"\d+\s*조")


def normalize_ref_jo(jo: Optional[str]) -> tuple:
    """(upstream_jo, info) for a 참조법령 value; info is None when jo has no article (law name only).

    info = {requested, sent, law, article, branch, dropped, extra_articles}. A 가지조문 gets a space after
    ``의`` (the plain form returns 0 upstream). A trailing 항 text is dropped for any article and for a
    가지조문 any trailing text is dropped (both return 0 rows with it); a second article ("제839조의2, 제840조")
    is dropped too and reported separately, the first article is used.
    """
    if not jo or not isinstance(jo, str):
        return jo, None
    m = _JO_RE.match(jo.translate(_NUM))
    if not m:
        return jo, None
    law = m.group("law").strip()
    n, br = int(m.group("n")), m.group("m")
    rest = m.group("rest") or ""
    extra = bool(_OTHER_ARTICLE_RE.search(rest))
    branch = br is not None
    base = f"제{n}조" + (f"의 {int(br)}" if branch else "")
    article = f"제{n}조" + (f"의{int(br)}" if branch else "")
    drop = bool(rest) and (extra or branch or "항" in rest)
    sent = f"{law} {base}".strip()
    if rest and not drop:
        sent = f"{sent} {rest}"
    if not branch and not drop:
        sent = jo  # plain article: byte-identical to what the caller wrote
    return sent, {"requested": jo, "sent": sent, "article": article, "law": law, "branch": branch,
                  "dropped": (rest if drop and not extra else None), "extra_articles": rest if extra else None}


def ref_jo_notes(info: dict) -> list:
    msgs = []
    if info["branch"]:
        msgs.append(
            f"참조법령 jo={info['requested']!r}은 가지조문({info['article']})입니다. 업스트림은 'JO=제N조의M' 형태를 항상 0건으로 "
            f"처리하므로(2026-12-13 실측) {info['sent']!r}로 바꿔 보냈습니다. 업스트림의 조문 필터는 정확 일치가 아니라 "
            f"토큰 일치라서 다른 조문을 인용한 판결이 섞일 수 있습니다. 참조조문에 {info['article']}가 있는지는 "
            f"prec_service의 참조조문으로 확인하거나, query='\"{info['article']}\"', search=2(본문 전문검색)로 교차 확인하세요")
    if info.get("extra_articles"):
        msgs.append(f"jo에 조문이 둘 이상입니다. 첫 조문({info['article']})만 사용하고 나머지({info['extra_articles']!r})는 보내지 않았습니다 "
                    "(업스트림은 여러 조문을 한 번에 거르지 못하며 0건이 됩니다). 조문마다 따로 호출하세요")
    if info.get("dropped"):
        msgs.append(f"jo 끝의 {info['dropped']!r}(항·호·목)는 업스트림이 0건을 돌려주므로 보내지 않았습니다 (조문 단위까지만 거릅니다)")
    return msgs
