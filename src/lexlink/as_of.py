"""Pure helpers for ``law_as_of``: date normalization and 'version in force on D'.

law.go.kr has no 'in force on day D' query. ``eflaw`` lists one row per
(법령일련번호 MST, 시행일자); a single MST can carry several 시행일자 (staged
enforcement) and ``lawService target=eflaw`` returns a different body per
(MST, efYd) pair. The version in force on D is therefore the candidate with the
largest 시행일자 <= D (ties: latest 공포일자 / 공포번호 / MST).
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Iterable, Optional, Union

_DATE_RE = re.compile(
    r"^\s*(\d{4})\s*(?:[-./]|년)\s*(\d{1,2})\s*(?:[-./]|월)\s*(\d{1,2})\s*(?:일)?\s*\.?\s*$"
)


def normalize_as_of(value: Union[str, int, None]) -> str:
    """Return ``YYYYMMDD`` for 2016-05-03, 2016.5.3., 2016/5/3, 20160503, 2016년 5월 3일.

    Raises ValueError for anything else, including impossible dates (20160231).
    """
    if value is None or isinstance(value, bool) or str(value).strip() == "":
        raise ValueError("as_of (기준일) is required, e.g. '2016-05-03' or '20160503'.")
    text = str(value).strip()
    if re.fullmatch(r"\d{8}", text):
        y, m, d = int(text[:4]), int(text[4:6]), int(text[6:])
    else:
        mt = _DATE_RE.match(text)
        if not mt:
            raise ValueError(
                f"Invalid as_of date: {value!r} (expected YYYYMMDD, YYYY-MM-DD or YYYY.M.D.)"
            )
        y, m, d = (int(g) for g in mt.groups())
    try:
        parsed = date(y, m, d)
    except ValueError:
        raise ValueError(f"Invalid as_of date: {value!r} (no such calendar date)") from None
    if parsed.year < 1900:
        raise ValueError(f"as_of year must be >= 1900, got {value!r}")
    return parsed.strftime("%Y%m%d")


def day_before(yyyymmdd: str) -> str:
    return (date(int(yyyymmdd[:4]), int(yyyymmdd[4:6]), int(yyyymmdd[6:])) - timedelta(days=1)).strftime("%Y%m%d")


def _int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _order_key(c: dict) -> tuple:
    row = c["row"]
    return (c["effective_date"], row.get("공포일자", "") or "", _int(row.get("공포번호")), _int(c["mst"]))


def build_candidates(rows: Iterable[dict]) -> list[dict]:
    """One candidate per distinct (MST, 시행일자), oldest first."""
    seen: dict[tuple, dict] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        mst = str(row.get("법령일련번호", "") or "")
        eff = str(row.get("시행일자", "") or "")
        if not mst or not re.fullmatch(r"\d{8}", eff):
            continue
        seen.setdefault((mst, eff), {"mst": mst, "effective_date": eff, "row": row})
    return sorted(seen.values(), key=_order_key)


REPEAL_KINDS = ("폐지", "타법폐지", "일괄폐지")


def is_repeal(row: dict) -> bool:
    """Exact repeal kinds only: '폐지제정' (repeal-and-re-enact) means enacted that day."""
    return (row.get("제개정구분명", "") or "").strip() in REPEAL_KINDS


def select_as_of(cands: list[dict], d: str) -> dict:
    """Pick the candidate in force on ``d`` (YYYYMMDD).

    Returns ``{"outcome", "selected", "same_day", "previous", "next"}`` with outcome one of
    ``in_force`` | ``before_first_version`` | ``repealed``.
    """
    if not cands:
        return {"outcome": "before_first_version", "selected": None, "same_day": [], "previous": None, "next": None}
    past = [c for c in cands if c["effective_date"] <= d]
    if not past:
        return {"outcome": "before_first_version", "selected": None, "same_day": [],
                "previous": None, "next": cands[0]}
    selected = past[-1]
    same_day = [c for c in past if c["effective_date"] == selected["effective_date"] and c is not selected]
    idx = cands.index(selected)
    after = [c for c in cands[idx + 1:] if c["effective_date"] > selected["effective_date"]]
    before = [c for c in cands[:idx] if c["effective_date"] < selected["effective_date"]]
    outcome = "repealed" if is_repeal(selected["row"]) else "in_force"
    return {
        "outcome": outcome,
        "selected": selected,
        "same_day": same_day,
        "previous": before[-1] if before else None,
        "next": after[0] if after else None,
    }


def describe(c: Optional[dict]) -> Optional[dict]:
    """Compact version record for a candidate."""
    if not c:
        return None
    row = c["row"]
    return {
        "mst": c["mst"],
        "law_name": row.get("법령명한글", ""),
        "effective_date": c["effective_date"],
        "announced_date": row.get("공포일자", ""),
        "announcement_no": row.get("공포번호", ""),
        "revision_type": row.get("제개정구분명", ""),
        "status": row.get("현행연혁코드", ""),
    }


# ---------------------------------------------------------------------------
# 삭제 articles
# ---------------------------------------------------------------------------

_DELETED_RE = re.compile(r"^\s*제\d+조(?:의\d+)?\s*(?:\([^)]*\)\s*)?삭제(?:\s*<[^>]*>)?\s*$")


def is_deleted_article(text: str) -> bool:
    """True when the article body is just '제N조 삭제 <date>' (a 삭제 placeholder)."""
    return bool(text) and bool(_DELETED_RE.match(text.strip()))


# ---------------------------------------------------------------------------
# 부칙: article-level staged enforcement ("제55조제2항의 개정규정은 … 2021년 1월 1일부터")
# ---------------------------------------------------------------------------

_CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
_KDATE_RE = re.compile(r"(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일")
_NEW_CHUNK_RE = re.compile(rf"^\s*(?:[{_CIRCLED}]|제\d+조(?:의\d+)?\s*[\(\s]|부칙)")


def _flatten_lines(content: Any) -> list[str]:
    """부칙내용 is a list of lists of strings, or its repr, or plain text."""
    if isinstance(content, str):
        text = content.strip()
        if text[:1] in "[(":
            import ast
            try:
                return _flatten_lines(ast.literal_eval(text))
            except (ValueError, SyntaxError):
                pass
        return [ln for ln in text.splitlines() if ln.strip()]
    if isinstance(content, (list, tuple)):
        out: list[str] = []
        for item in content:
            out.extend(_flatten_lines(item))
        return out
    return []


def bupchik_units(data: dict) -> list[dict]:
    """The 부칙단위 entries of a parsed lawService body ([] when absent)."""
    law = data.get("법령") if isinstance(data.get("법령"), dict) else data
    bup = law.get("부칙") if isinstance(law, dict) else None
    units = bup.get("부칙단위") if isinstance(bup, dict) else None
    if isinstance(units, dict):
        units = [units]
    return [u for u in (units or []) if isinstance(u, dict)]


_DATE_PATTERNS = (
    re.compile(r"(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일"),
    re.compile(r"(?<!\d)(\d{4})\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})\s*\.?(?!\d)"),
    re.compile(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)"),
)
# "제A조[의B]부터 제C조[의D]까지" (groups 1-4) and the older "제A조[의B] 내지 제C조[의D]" (groups 1-2, 5-6)
_RANGE_RE = re.compile(
    r"제(\d+)조(?:의(\d+))?\s*(?:부터\s*제(\d+)조(?:의(\d+))?\s*까지|내지\s*제(\d+)조(?:의(\d+))?)")
_CLAUSE_SPLIT_RE = re.compile(r"(?<=시행하고,)\s*|(?<=시행하며,)\s*|(?<=시행하되,)\s*")
# the scope scan also splits after 시행하나/시행하지만 (the article scan keeps those clauses together, as before)
_CLAUSE_SPLIT_SCOPE_RE = re.compile(
    r"(?<=시행하고,)\s*|(?<=시행하며,)\s*|(?<=시행하되,)\s*|(?<=시행하나,)\s*|(?<=시행하지만,)\s*")
_SENT_SPLIT_RE = re.compile(r"(?<=다)\.(?:\s+|(?=다만))|(?:^|\s)다만,?\s*")


def _dates_in(text: str) -> set[str]:
    text = re.sub(r"<[^>]*>", " ", text)  # drop "<개정 2018.3.20>" style annotations
    found = set()
    for pat in _DATE_PATTERNS:
        for y, mo, dd in pat.findall(text):
            try:
                found.add(date(int(y), int(mo), int(dd)).strftime("%Y%m%d"))
            except ValueError:
                pass
    return found


# Relative enforcement dates. "공포 후 6개월이 경과한 날" follows 민법 제157조 (초일불산입) and 제160조:
# the period starts the day after 공포일 and the date it reaches is the day it has "elapsed"
# (공포 2021-04-20 + 6개월 -> 2021-10-21). Checked against eflaw 시행일자 of real laws.
_REL_RE = re.compile(
    r"공포\s*(?P<han>한\s*날\s*)?(?:후|부터)\s*"
    r"(?:(?P<y>\d{1,3})\s*년\s*)?(?:(?P<m>\d{1,3})\s*(?:개월|월)\s*)?(?:(?P<dd>\d{1,3})\s*일\s*)?"
    r"(?:이\s*)?(?:경과한|지난)\s*날"
)
# what follows "…경과한 날": "이 속하는 달의 1일" / "의 다음 날" are computed, any other continuation
# ("이 속하는 달의 다음 달 1일", "의 전날", "부터 1년 이내") makes the date unresolved
_TAIL_FIRST_OF_MONTH = re.compile(r"^\s*이\s*속하는\s*(?:달|월)의\s*(?:1일|초일)")
_TAIL_NEXT_DAY = re.compile(r"^\s*의\s*다음\s*날")
_TAIL_OTHER = re.compile(r"^\s*(?:이|의|로부터|까지|부터\s*\d)")
# dates this module cannot compute from the 부칙 alone
_DELEGATED_RE = re.compile(
    r"(?:대통령령|총리령|[가-힣]{1,12}부령|대법원규칙|헌법재판소규칙|[가-힣]{1,12}규칙)\s*(?:으로|으로서)?\s*정(?:하는|한|하여\s*고시하는)\s*날"
    r"|(?:이\s*법\s*)?시행\s*(?:후|일부터)\s*\d{1,3}\s*(?:개월|월|년|일)\s*(?:이\s*)?(?:경과한|지난)\s*날"
    r"|공포\s*(?:한\s*날\s*)?(?:후|부터)\s*\d{1,3}\s*(?:개월|월|년|일)\s*(?:이\s*)?(?:되는|이내)"
    r"|공포\s*\d{1,3}\s*(?:개월|월|년|일)\s*(?:이\s*)?후"   # "공포 6개월 후": counted from the 공포일 or the day after?
)


# "공포한 날부터 시행", "공포한 날의 다음 날부터 시행": the 공포일 itself / the day after it
_SIMPLE_ANNOUNCE_RE = re.compile(
    r"공포\s*(?:한\s*날|일)(?P<nx>\s*의\s*다음\s*날)?\s*(?:부터|에|로부터)?\s*(?=(?:이\s*법을\s*)?(?:시행|적용))")
# Any other 공포-relative wording that names a date ("공포 후 1년 6개월이 되는 날", "공포한 날이 속하는 달의
# 다음 달 1일", "공포일부터 1년이 경과한 날"): not computed here, so it is reported as unresolved, never ignored.
_GENERIC_REL_RE = re.compile(
    r"공포[^.;。]{0,60}?(?:후|부터|이\s*속하는|다음|경과|지난|이내|되는\s*날)[^.;。]{0,30}")


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    last = (nxt - timedelta(days=1)).day
    if d.day <= last:
        return date(y, m, d.day)
    return nxt  # 민법 제160조 제3항: no such day -> the period ends on the month's last day, elapsed the next day


def relative_enforcement_date(announced: str, n: int, unit: str) -> Optional[str]:
    """Date on which "공포 후 N개월/년/일이 경과한 날" falls; ``None`` for an unusable 공포일."""
    if not re.fullmatch(r"\d{8}", announced or ""):
        return None
    try:
        a = date(int(announced[:4]), int(announced[4:6]), int(announced[6:]))
    except ValueError:
        return None
    if unit == "일":
        return (a + timedelta(days=n + 1)).strftime("%Y%m%d")
    months = n * 12 if unit == "년" else n
    return _add_months(a + timedelta(days=1), months).strftime("%Y%m%d")


def _relative_dates(text: str, announced: str) -> tuple[set, list]:
    """(computed dates, unresolved phrases) for the relative/delegated dates in ``text``."""
    text = re.sub(r"<[^>]*>", " ", text)
    dates: set = set()
    unresolved: list = []
    for m in _REL_RE.finditer(text):
        y, mo, dd = (int(m.group(k)) if m.group(k) else 0 for k in ("y", "m", "dd"))
        # "공포한 날부터 N개월이 경과한 날" is not checked against real data: left unresolved, like a
        # number-less match or days mixed with months
        if not (y or mo or dd) or m.group("han") or (dd and (y or mo)):
            unresolved.append(m.group(0))
            continue
        got = (relative_enforcement_date(announced, y * 12 + mo, "개월") if (y or mo)
               else relative_enforcement_date(announced, dd, "일"))
        tail = text[m.end():m.end() + 40]
        if got and _TAIL_FIRST_OF_MONTH.match(tail):
            got = got[:6] + "01"
        elif got and _TAIL_NEXT_DAY.match(tail):
            got = (date(int(got[:4]), int(got[4:6]), int(got[6:])) + timedelta(days=1)).strftime("%Y%m%d")
        elif got and _TAIL_OTHER.match(tail):
            unresolved.append(m.group(0) + tail.split("시행")[0][:30])
            continue
        if got:
            dates.add(got)
        else:
            unresolved.append(m.group(0))
    spans = [m.span() for m in _REL_RE.finditer(text)]
    for m in _DELEGATED_RE.finditer(text):
        unresolved.append(m.group(0))
        spans.append(m.span())
    for m in _SIMPLE_ANNOUNCE_RE.finditer(text):
        spans.append(m.span())
        if re.fullmatch(r"\d{8}", announced or ""):
            try:
                a = date(int(announced[:4]), int(announced[4:6]), int(announced[6:]))
            except ValueError:
                continue
            dates.add((a + timedelta(days=1) if m.group("nx") else a).strftime("%Y%m%d"))
    for m in _GENERIC_REL_RE.finditer(text):
        if any(m.start() < e and s < m.end() for s, e in spans):
            continue
        phrase = m.group(0).strip()
        if phrase not in unresolved:
            unresolved.append(phrase)
    return dates, unresolved


def _is_other_law_prefix(prefix: str) -> bool:
    """True when the text before a 제N조/제N장 reference marks it as another law's (「…」, …법, 부칙 제N조)."""
    prefix = prefix.rstrip()
    if prefix.endswith(("」", "』", "부칙")):
        return True
    if prefix.endswith(("이 법", "이 법률", "본법", "개정법", "이 영", "이 규칙")):
        return False  # this law
    return prefix.endswith(("법", "법률", "령", "규칙"))


def _names_article(sentence: str, article: int, branch: int, at_chunk_start: bool) -> bool:
    """True when ``sentence`` refers to this law's 제N조[의B] (alone or inside a 부터…까지 / 내지 range)."""
    other_law = _is_other_law_prefix

    for m in _RANGE_RE.finditer(sentence):
        if other_law(sentence[:m.start()]):
            continue
        lo = (int(m.group(1)), int(m.group(2) or 0))
        if m.group(3) is not None:
            hi = (int(m.group(3)), int(m.group(4) or 0))
        else:
            hi = (int(m.group(5)), int(m.group(6) or 0))
        if lo <= (article, branch) <= hi:
            return True
    ref = re.compile(rf"제{article}조" + (rf"의{branch}(?!\d)" if branch else r"(?!\d)(?!의\d)"))
    for m in ref.finditer(sentence):
        if at_chunk_start and m.start() == 0 and re.match(r"[\s(]", sentence[m.end():m.end() + 1] or " "):
            continue  # "제1조(시행일)": the 부칙's own article number
        if other_law(sentence[:m.start()]):
            continue
        return True
    return False


_ITEM_RE = re.compile(r"^\s*(?:\d{1,2}|[가-힣])[.)]\s")


def _is_own_unit(unit: dict, own: Optional[tuple]) -> bool:
    """Is ``unit`` the 부칙 of the amendment ``own`` = (공포일자, 공포번호)? ``own=None``: every unit counts."""
    if own is None:
        return True
    if str(unit.get("부칙공포일자", "") or "") != str(own[0] or ""):
        return False
    return not own[1] or _int(unit.get("부칙공포번호")) == _int(own[1])


def scan_bupchik(units: list[dict], article: int, branch: int, d: str, limit: int = 5,
                 own: Optional[tuple] = None) -> list[dict]:
    """부칙 clauses that tie ``제N조[의B]`` of this law to a 시행 date later than ``d``.

    A chunk is one 항-sized passage (starts at ①.., 제N조, or a 부칙 header). Within it the
    sentence naming the article (alone or in a "제A조부터 제C조까지" range; not another law's
    article such as 「…법」 제4조, not the 부칙's own 제N조(...)) must contain '시행'. Only dates
    of that sentence count; when it says "각 호" the following item lines belong to it.
    Relative dates ("공포 후 6개월이 경과한 날") are computed from the 부칙's own 공포일
    (``relative_enforcement_date``). A date that cannot be computed (대통령령으로 정하는 날, 시행일 기준
    상대일, unknown 공포일) gives a hit with ``unresolved`` and no ``later_dates`` when it comes from the
    chosen version's own 부칙 (``own`` = (공포일자, 공포번호)); in an older amendment's 부칙 the same
    phrase is a ``settled_unresolved`` hit (a later revision has taken effect since, so it cannot
    decide whether the article is in force). Item lines under a "각 호" head that name the article are
    evaluated on their own. Returns quoted text only.
    """
    hits: list[dict] = []
    for unit in units:
        is_own = _is_own_unit(unit, own)
        lines = _flatten_lines(unit.get("부칙내용"))
        header = lines[0].strip() if lines and lines[0].lstrip().startswith("부칙") else ""
        chunks: list[list[str]] = []
        for ln in lines:
            if not chunks or _NEW_CHUNK_RE.match(ln):
                chunks.append([ln])
            else:
                chunks[-1].append(ln)
        for chunk in chunks:
            if "다음과 같이 개정한다" in "".join(chunk):
                continue
            under_each_ho = False  # a "...다음 각 호의 구분에 따른 날부터 시행한다" head precedes these lines
            for li, line in enumerate(chunk):
                is_item = bool(_ITEM_RE.match(line)) and under_each_ho
                if "각 호" in line and "시행" in line:
                    under_each_ho = True
                elif not _ITEM_RE.match(line) and li > 0:
                    under_each_ho = False
                sentences = [seg for sent_ in _SENT_SPLIT_RE.split(line.strip())
                             for seg in _CLAUSE_SPLIT_RE.split(sent_)]  # "…시행하고, …시행하며, …시행한다"
                for si, sent in enumerate(sentences):
                    if not _names_article(sent, article, branch, at_chunk_start=(li == 0 and si == 0)):
                        continue
                    if "시행" not in sent and not is_item:
                        continue
                    clause = sent + ("\n" + "\n".join(s.strip() for s in chunk[li + 1:]) if "각 호" in sent else "")
                    announced = str(unit.get("부칙공포일자", "") or "")
                    rel_dates, unresolved = _relative_dates(clause, announced)
                    later = sorted(x for x in _dates_in(clause) | rel_dates if x > d)
                    if later or unresolved:
                        hit = {"bupchik": header or unit.get("부칙공포번호", ""),
                               "announced_date": announced,
                               "text": clause[:600], "later_dates": later}
                        if is_item:
                            hit["from_item_list"] = True
                        if rel_dates:
                            hit["computed_from_announcement"] = sorted(rel_dates)
                        if unresolved and not later:
                            # a date the 부칙 gives but that cannot be computed here
                            hit["unresolved" if is_own else "settled_unresolved"] = unresolved
                        hits.append(hit)
                        if len(hits) >= limit:
                            return hits
    return hits


# ---------------------------------------------------------------------------
# 부칙 scopes that are not tied to an article number (장/편/절/관, "~에 관한 부분", ...)
# ---------------------------------------------------------------------------

_SCOPE_TOKEN_RE = re.compile(r"제(\d+)(편|장|절|관)(?:의(\d+))?")
_SUBJECT_RE = re.compile(r"에\s*관한\s*(?:부분|규정|사항|조항)")
_ANY_ARTICLE_RE = re.compile(r"제\d+조(?:의\d+)?")
_ENFORCE_RE = re.compile(r"시행(?!령|규칙|세칙)")
_SENTENCE_HEAD_RE = re.compile(r"^\s*(?:[" + _CIRCLED + r"]\s*)?(?:제\d+조(?:의\d+)?\s*\([^)]*\)\s*)?(?:\d{1,2}[.)]\s*)?")
_WHOLE_LAW_RE = re.compile(r"^(?:이\s*(?:법|영|규칙|조례)|본\s*법)\s*(?:은|는)")
_SCOPE_LEVEL = {"편": 1, "장": 2, "절": 3, "관": 4}
_LEVEL_NAME = {v: k for k, v in _SCOPE_LEVEL.items()}
_SCOPE_KIND = {"편": "part", "장": "chapter", "절": "section", "관": "subsection"}


_QUOTED_LAW_RE = re.compile(
    r"[「『][^」』]*[」』](?P<jung>\s*중(?![가-힣]))?(?:\s*제\d+(?:조|장|편|절|관|항|호|목)(?:의\d+)?)*")
_ENFORCING_RE = re.compile(r"(?:부터|에|로)\s*(?:각각\s*)?(?:이를\s*)?시행\s*(?:한다|하고|하며|하되|하나|하지만|함|된다)"
    r"|시행일(?:은|을)|(?:을|를)\s*시행일로\s*한다")
_ENFORCE_NOISE_RE = re.compile(r"이\s*(?:법|영|규칙)\s*시행\s*(?:당시|전|후|이후|일)")


def _mask_quoted_laws(text: str) -> str:
    """Replace 「…」/『…』 (with the 제N조/장 references attached to it) by '§' ('¶' when followed by 중, i.e. "「…」 중 …" qualifies that law); what remains concerns this law."""
    return _QUOTED_LAW_RE.sub(lambda m: "¶" if m.group("jung") else "§", text)


_CHAIN_PAREN_RE = re.compile(r"제\d+(?:편|장|절|관)(?:의\d+)?\s*\([^)]*§[^)]*$")


def _has_own_subject(mbody: str) -> bool:
    """Does the masked sentence hold a "~에 관한 부분/규정/사항" phrase that qualifies THIS law?

    Every match is examined. A match is another law's when a '¶' ("「…」 중") stands in its own conjunct (the
    text since the previous 및 , · ㆍ), or when it sits inside the parenthesis right after a 편/장/절/관 token
    that quotes another law ("제3장(「민법」 제750조의 특례에 관한 부분을 포함한다)")."""
    for m in _SUBJECT_RE.finditer(mbody):
        before = mbody[:m.start()]
        seg = before[max(before.rfind(c) for c in ("및", ",", "·", "ㆍ")) + 1:]
        if "¶" in seg or _CHAIN_PAREN_RE.search(before):
            continue
        return True
    return False


def _sentences(line: str) -> list[str]:
    return [seg for sent_ in _SENT_SPLIT_RE.split(line.strip()) for seg in _CLAUSE_SPLIT_SCOPE_RE.split(sent_)]


def _bupchik_chunks(lines: list[str]) -> list[list[str]]:
    chunks: list[list[str]] = []
    for ln in lines:
        if not chunks or _NEW_CHUNK_RE.match(ln):
            chunks.append([ln])
        else:
            chunks[-1].append(ln)
    return chunks


def law_structure(data: dict) -> Optional[dict]:
    """편/장/절/관 structure of a parsed lawService body, or ``None`` when it has no usable 조문.

    ``headings``: [(level, label, path)] in body order, where ``label`` is e.g. "3" / "3의2" and ``path`` the
    {level: label} state after the heading (a 장 inside a 편 carries both). ``articles``: {(조, 가지): path}.
    Rows with 조문여부 "전문" whose 조문내용 starts "제N장 …" are the headings.
    """
    from .article_text import find_article_units
    headings: list = []
    articles: dict = {}
    path: dict = {}
    for u in find_article_units(data):
        if not isinstance(u, dict):
            continue
        kind = str(u.get("조문여부", "") or "")
        text = str(u.get("조문내용", "") or "")
        if kind == "전문":
            m = _SCOPE_TOKEN_RE.match(text.strip())
            if m:
                lvl = _SCOPE_LEVEL[m.group(2)]
                label = m.group(1) + (f"의{m.group(3)}" if m.group(3) else "")
                path = {k: v for k, v in path.items() if k < lvl}
                path[lvl] = label
                headings.append((lvl, label, dict(path)))
        elif kind == "조문":
            n, b = _int(u.get("조문번호")), _int(u.get("조문가지번호"))
            if n:
                articles[(n, b)] = dict(path)
    if not articles:
        return None
    return {"headings": headings, "articles": articles}


def _scope_chains(sentence: str) -> list[list[tuple]]:
    """Chains of adjacent 편/장/절/관 tokens of this law ("제2편제1장" is one chain), each token
    (level, label); a chain followed by 부터/내지 (a range) is returned with a leading ``None`` marker."""
    chains: list[list] = []
    last_end = -1
    for m in _SCOPE_TOKEN_RE.finditer(sentence):
        if _is_other_law_prefix(sentence[:m.start()]):
            # "민법 제3장" without 「」: cannot tell another law from an abbreviation of this one -> unresolved
            chains.append([None, (_SCOPE_LEVEL[m.group(2)], m.group(1))])
            last_end = -1
            continue
        tok = (_SCOPE_LEVEL[m.group(2)], m.group(1) + (f"의{m.group(3)}" if m.group(3) else ""))
        if chains and m.start() == last_end:
            chains[-1].append(tok)
        else:
            chains.append([tok])
        last_end = m.end()
        if re.match(r"\s*(?:부터|내지|~)", sentence[m.end():m.end() + 4]):
            chains[-1].insert(0, None)
    return chains


def _chain_contains(chain: list, structure: Optional[dict], article: int, branch: int) -> Optional[bool]:
    """Is the queried article inside the 편/장/절/관 named by ``chain``? ``None`` = cannot tell."""
    if structure is None or None in chain or (article, branch) not in structure["articles"]:
        return None
    toks = dict(chain)
    if len(toks) != len(chain) or list(toks) != sorted(toks):
        return None  # repeated level or levels out of order
    deepest = max(toks)
    rows = [p for lvl, label, p in structure["headings"] if lvl == deepest and all(p.get(k) == v for k, v in toks.items())]
    anchors = {tuple(sorted((k, v) for k, v in p.items() if k <= deepest)) for p in rows}
    if len(anchors) != 1:
        return None  # not in this version's structure, or the same number occurs under several parents
    anchor = dict(next(iter(anchors)))
    art = structure["articles"][(article, branch)]
    return all(art.get(k) == v for k, v in anchor.items())


def scan_bupchik_scopes(units: list[dict], article: int, branch: int, d: str, own: Optional[tuple] = None,
                        structure: Optional[dict] = None, limit: int = 10) -> tuple[list[dict], list[dict]]:
    """부칙 sentences that set a later 시행일 for a scope NOT named by article number.

    Returns ``(chapter_hits, unresolved_scopes)``.

    A sentence qualifies when it has '시행' (an item line under a "각 호" head needs none) and a date later
    than ``d`` (absolute, or computed from the 부칙's 공포일) or a date that cannot be computed (대통령령으로
    정하는 날 ...). An uncomputable date in the chosen version's own 부칙 is ``unresolved_dates``; in an
    older unit it is ``settled_unresolved_dates`` (a later revision has taken effect since, so it cannot
    decide in_force, but like ``scan_bupchik``'s ``settled_unresolved`` hit it still makes the scan
    incomplete); a date <= d is irrelevant), and it names a scope: 편/장/절/관 of this law,
    "~에 관한 부분/규정/사항", or (kind "other") any wording with no 제N조 that has an enforcing predicate
    ("…부터 시행한다", "시행일은 …"; "이 법 시행 당시/전/후" is ignored, so 경과조치 deadlines are not flagged).
    Left out: sentences that name this article (the article scan owns them) or other articles only, the
    law-level "이 법은 … 시행한다" (kept when it also holds a scope token, a "관한 부분" phrase or 다만),
    "다음과 같이 개정한다" chunks, dates <= d. 「…」/『…』 spans and the 제N조/장 attached to them are masked
    first, so another law's reference inside a sentence does not hide this law's scope and a sentence naming
    only another law's scope is excluded. "민법 제3장" without 「」 is ambiguous and stays unresolved;
    "이 법률/본법/개정법/이 영/이 규칙 제N장" is this law. Under a "다음 각 호" head the items are
    evaluated together with the head. Not covered by either scan: "…부터 적용한다" and "효력을
    발생한다" wording. At most ``limit`` unresolved items are returned (reaching it means "or more").

    Chapter mapping: with ``structure`` (``law_structure`` of the chosen version's body; "개정규정" means the
    post-amendment numbering, which is that body) a 편/장/절/관 scope of the chosen version's own 부칙 is
    resolved when the named heading exists exactly once. The queried article inside it gives a ``chapter_hits``
    entry (a normal match with ``matched_by="chapter_scope"``); outside it, the sentence is dropped. Anything
    else (no structure, heading missing or ambiguous, a range, an older unit's numbering, a "관한 부분"
    qualifier) stays in ``unresolved_scopes``. The list holds at most ``limit`` items.
    """
    hits: list[dict] = []
    unresolved_scopes: list[dict] = []
    for unit in units:
        is_own = _is_own_unit(unit, own)
        lines = _flatten_lines(unit.get("부칙내용"))
        header = lines[0].strip() if lines and lines[0].lstrip().startswith("부칙") else ""
        announced = str(unit.get("부칙공포일자", "") or "")
        for chunk in _bupchik_chunks(lines):
            if "다음과 같이 개정한다" in "".join(chunk):
                continue
            under_each_ho = False
            head_kind, head_sent = "", ""  # of a "...다음 각 호의 구분에 따른 날부터 시행한다" head: whole|article|scope
            for li, line in enumerate(chunk):
                is_item = bool(_ITEM_RE.match(line)) and under_each_ho
                is_head = "각 호" in line and "시행" in line
                if is_head:
                    under_each_ho = True
                elif not _ITEM_RE.match(line) and li > 0:
                    under_each_ho = False
                for si, sent in enumerate(_sentences(line)):
                    body = sent[_SENTENCE_HEAD_RE.match(sent).end():]
                    if not under_each_ho:
                        head_kind = ""
                    if is_head:
                        head_sent = sent
                        head_kind = "whole" if _WHOLE_LAW_RE.match(body.strip()) else "scope"
                    if is_item:
                        if head_kind == "scope":
                            sent = head_sent + " " + sent  # the items give the dates of the head's scope
                            body = sent[_SENTENCE_HEAD_RE.match(sent).end():]
                    if not (is_item or _ENFORCE_RE.search(sent)):
                        continue
                    if _names_article(sent, article, branch, at_chunk_start=(li == 0 and si == 0)):
                        continue
                    mbody = _mask_quoted_laws(body)
                    chains = _scope_chains(mbody)
                    subject = _has_own_subject(mbody)
                    if is_head and head_kind != "scope":
                        continue
                    if (_WHOLE_LAW_RE.match(body.strip()) and not is_item
                            and not (chains or subject or "다만" in sent)):
                        continue
                    if not chains and _SCOPE_TOKEN_RE.search(mbody):
                        continue
                    own_article_refs = [m for m in _ANY_ARTICLE_RE.finditer(mbody)
                                        if not _is_other_law_prefix(mbody[:m.start()])]
                    if not (chains or subject) and (_ANY_ARTICLE_RE.search(mbody) or is_item or "§" in mbody or "¶" in mbody):
                        continue  # ties articles / an item without a scope / only another law: not a scope sentence
                    if own_article_refs and not chains:
                        continue
                    if not chains:  # subject / other: only an enforcing predicate makes it a 시행일 clause
                        if not _ENFORCING_RE.search(_ENFORCE_NOISE_RE.sub(" ", mbody)):
                            continue
                    rel_dates, unresolved = _relative_dates(sent, announced)
                    later = sorted(x for x in _dates_in(sent) | rel_dates if x > d)
                    unresolved_dates = unresolved if (unresolved and not later) else []
                    if not later and not unresolved_dates:
                        continue
                    ranged = any(None in c for c in chains)  # "제2장부터 제3장까지": the members are not mapped
                    verdicts = [None if (ranged or not is_own) else _chain_contains(c, structure, article, branch)
                                for c in chains]
                    if chains and not subject and verdicts and all(v is False for v in verdicts):
                        continue  # every named 편/장/절/관 lies elsewhere in the same body
                    base = {"bupchik": header or unit.get("부칙공포번호", ""), "announced_date": announced}
                    if chains and not subject and any(v is True for v in verdicts):
                        hit = dict(base, text=sent[:600], later_dates=later, matched_by="chapter_scope",
                                   scope_refs=["".join(f"제{lab}{_LEVEL_NAME[lv]}" for lv, lab in c)
                                               for c in chains if None not in c])
                        if rel_dates:
                            hit["computed_from_announcement"] = sorted(rel_dates)
                        if unresolved_dates:
                            hit["unresolved" if is_own else "settled_unresolved"] = unresolved_dates
                        hits.append(hit)
                        continue
                    if len(unresolved_scopes) >= limit:
                        continue
                    if subject:
                        kind = "subject"
                    elif chains:
                        kind = _SCOPE_KIND[_LEVEL_NAME[[t for t in chains[0] if t is not None][-1][0]]]
                    else:
                        kind = "other"
                    item = dict(base, text=sent.strip()[:300], later_dates=later, scope_kind=kind)
                    if unresolved_dates:
                        item["unresolved_dates" if is_own else "settled_unresolved_dates"] = unresolved_dates
                    unresolved_scopes.append(item)
    return hits, unresolved_scopes


_SECTION_TITLE_RE = re.compile(r"^\s*(제\d+조(?:의\d+)?)\s*\(([^)]*)\)")


def _transitional_kind(title: str, text: str) -> str:
    """'적용례' / '경과조치' for a 부칙 passage, '' when it is neither (시행일 clauses, 개정 instructions)."""
    if "적용례" in title:
        return "적용례"
    if "경과조치" in title:
        return "경과조치"
    if "종전의 규정" in text or "종전 규정" in text or "경과조치" in text:
        return "경과조치"
    if "적용한다" in text or "적용하지 아니한다" in text or "적용되지 아니한다" in text:
        return "적용례"
    return ""


SCAN_LIMIT = 5


def scan_is_complete(units: list[dict], hits: list[dict], limit: int = SCAN_LIMIT,
                     unresolved_scopes: Iterable = ()) -> bool:
    """Did ``scan_bupchik`` read every 부칙 unit of the chosen version without gaps?

    False when there is no 부칙 at all (cannot tell a parse failure from none), a unit's 부칙내용
    yields no text, the hit cap (``limit``) was reached (more hits may exist), or any hit carries a
    date that cannot be computed (``unresolved`` / ``settled_unresolved``), or ``unresolved_scopes``
    (``scan_bupchik_scopes``: a later 시행일 for a 장/편/"관한 부분" scope that could not be tied to the article).
    """
    if not units or len(hits) >= limit or list(unresolved_scopes):
        return False
    if any(not _flatten_lines(u.get("부칙내용")) for u in units):
        return False
    return not any(h.get("unresolved") or h.get("settled_unresolved") for h in hits)


def unit_key(unit: dict) -> tuple:
    """(공포일자, 공포번호) identifying the 부칙 unit of one amendment."""
    return (str(unit.get("부칙공포일자", "") or ""), str(_int(unit.get("부칙공포번호")) or unit.get("부칙공포번호", "") or ""))


def transitional_provisions(units: list[dict], article: int, branch: int, own_keys: Optional[set] = None,
                            max_chars: int = 700) -> list[dict]:
    """적용례·경과조치 passages of the 부칙 of later amendments that name ``제N조[의B]``, newest first.

    ``units`` are the 부칙 of the law's latest version; units whose ``unit_key`` is in ``own_keys``
    (already part of the chosen version's own 부칙) are skipped, so an amendment promulgated on or
    before D but effective after D is kept. Reuses the article matching of ``scan_bupchik``
    (가지조문, "제A조부터 제C조까지", 각 호 lists; not another law's article, not the 부칙's own 제N조 number).
    Pure 시행일 clauses and "다음과 같이 개정한다" passages are left out (``partial_effect.article_scan``'s job).
    A passage is one 항-sized chunk under the nearest 제N조(제목) heading. No cap: the caller bounds the list.
    """
    items: list[dict] = []
    for unit in units:
        announced = str(unit.get("부칙공포일자", "") or "")
        if own_keys is not None and unit_key(unit) in own_keys:
            continue
        lines = _flatten_lines(unit.get("부칙내용"))
        header = lines[0].strip() if lines and lines[0].lstrip().startswith("부칙") else ""
        chunks: list[list[str]] = []
        for ln in lines:
            if not chunks or _NEW_CHUNK_RE.match(ln):
                chunks.append([ln])
            else:
                chunks[-1].append(ln)
        section = ""
        for chunk in chunks:
            m = _SECTION_TITLE_RE.match(chunk[0])
            if m:
                section = f"{m.group(1)}({m.group(2)})"
            text = "\n".join(s.strip() for s in chunk)
            if "다음과 같이 개정한다" in text:
                continue
            kind = _transitional_kind(section, text)
            if not kind:
                continue
            named = any(_names_article(sent, article, branch, at_chunk_start=(li == 0 and si == 0))
                        for li, line in enumerate(chunk)
                        for si, sent in enumerate([seg for sent_ in _SENT_SPLIT_RE.split(line.strip())
                                                   for seg in _CLAUSE_SPLIT_RE.split(sent_)]))
            if not named:
                continue
            items.append({"bupchik": header or str(unit.get("부칙공포번호", "") or ""),
                          "announced_date": announced,
                          "announcement_no": str(unit.get("부칙공포번호", "") or ""),
                          "section": section, "kind": kind,
                          "text": text[:max_chars], "text_truncated": len(text) > max_chars})
    items.sort(key=lambda x: x["announced_date"], reverse=True)  # stable: document order within an amendment
    return items


def expired_unknown(cands: list[dict]) -> bool:
    """True when upstream lists no 현행 / 시행예정 row and the last version is not a repeal.

    Such a law (한시법 expiry, partial data, ...) is not known to be in force today.
    """
    if not cands:
        return False
    statuses = {c["row"].get("현행연혁코드", "") for c in cands}
    return not (statuses & {"현행", "시행예정"}) and not is_repeal(cands[-1]["row"])


# ---------------------------------------------------------------------------
# data_warnings: upstream snapshots that look stale (공포 order != 시행 order)
# ---------------------------------------------------------------------------

def _announce_key(c: dict) -> tuple:
    row = c["row"]
    return (row.get("공포일자", "") or "", _int(row.get("공포번호")))


def announcement_inversion(cands: list[dict], chosen: dict) -> Optional[dict]:
    """The earlier-in-force candidate that was *promulgated later* than ``chosen``, or ``None``.

    law.go.kr builds each (MST, 시행일자) body from that amendment's own chain. When an amendment
    promulgated first takes effect after one promulgated later (공포 A < 공포 B but 시행 A > 시행 B),
    the body served for A can lack B's changes (measured: 민법 MST 60400 / 79107). The returned
    candidate is the one whose changes the chosen body may be missing (latest 공포 among them).
    An empty 공포일자 on either side means unknown, never "earliest": no inversion is reported.
    """
    mine = _announce_key(chosen)
    if not re.fullmatch(r"\d{8}", mine[0]):
        return None
    earlier = [c for c in cands if c["effective_date"] < chosen["effective_date"]
               and re.fullmatch(r"\d{8}", _announce_key(c)[0]) and _announce_key(c) > mine]
    return max(earlier, key=_announce_key) if earlier else None


def _norm(text: Optional[str]) -> str:
    """Comparison form: no whitespace, 〈〉 as <>, tag dates as Y.M.D whatever the separator (. ㆍ ·)."""
    t = (text or "").replace("〈", "<").replace("〉", ">")
    t = re.sub(r"(\d{4})\s*[.ㆍ·]\s*(\d{1,2})\s*[.ㆍ·]\s*(\d{1,2})", r"\1.\2.\3", t)
    return re.sub(r"\s+", "", t)


def same_text(a: Optional[str], b: Optional[str]) -> bool:
    return _norm(a) == _norm(b)


def paragraph_count(text: Optional[str]) -> int:
    """Number of distinct circled-number 항 markers (①..⑳); they only appear as paragraph numbers."""
    return len({ch for ch in (text or "") if ch in _CIRCLED})


_TAG_RE = re.compile(r"<[^<>]*?(?:개정|신설|삭제|제정)[^<>]*>|<\s*\d{4}\s*[.ㆍ·]\s*\d{1,2}\s*[.ㆍ·]\s*\d{1,2}[^<>]*>")
_TAG_DATE_RE = re.compile(r"(\d{4})\s*[.ㆍ·]\s*(\d{1,2})\s*[.ㆍ·]\s*(\d{1,2})")


def latest_tag_date(text: Optional[str]) -> Optional[str]:
    """Latest YYYYMMDD in the text's own amendment tags (<개정 2002.1.14>, <신설 ...>, <삭제 ...>), or None."""
    found = []
    for tag in _TAG_RE.findall((text or "").replace("〈", "<").replace("〉", ">")):
        for y, m, d in _TAG_DATE_RE.findall(tag):
            try:
                found.append(date(int(y), int(m), int(d)).strftime("%Y%m%d"))
            except ValueError:
                pass
    return max(found) if found else None


def lacks_later_amendment(chosen_text: Optional[str], other_text: Optional[str]) -> bool:
    """True when ``other_text`` carries an amendment tag dated later than anything in ``chosen_text``.

    This is the signature of a stale snapshot: the chosen body does not show an amendment that the
    neighbour shows. A difference explained by the chosen text's own (equal or later) tag is a
    legitimate amendment, and a neighbour without any tag gives no evidence.
    """
    other = latest_tag_date(other_text)
    if other is None:
        return False
    mine = latest_tag_date(chosen_text)
    return mine is None or other > mine


def assess_snapshot(chosen_text: Optional[str], inverted_text: Optional[str],
                    next_text: Optional[str] = None) -> Optional[str]:
    """Why ``chosen_text`` (None = article absent) looks like a stale snapshot, or ``None``.

    ``inverted_text`` is the article in the version of ``announcement_inversion``;
    ``next_text`` the article in the following version (``None`` when unknown / absent).
    A warning needs evidence that the chosen text LACKS an amendment tag the comparison text carries
    (``lacks_later_amendment``); a drop or deletion explained by the text's own tag is legitimate.
    Returns ``"ARTICLE_MISSING"``, ``"DELETED_PLACEHOLDER"``, ``"PARAGRAPHS_DROPPED"`` or
    ``"REVERTS_TO_EARLIER_WORDING"``.
    """
    if inverted_text is None:
        return None
    if chosen_text is None:
        return "ARTICLE_MISSING" if lacks_later_amendment(None, inverted_text) else None
    if _norm(chosen_text) == _norm(inverted_text) or not lacks_later_amendment(chosen_text, inverted_text):
        return None
    if is_deleted_article(chosen_text):
        return "DELETED_PLACEHOLDER"
    if paragraph_count(chosen_text) < paragraph_count(inverted_text):
        return "PARAGRAPHS_DROPPED"
    if next_text is not None and _norm(next_text) == _norm(inverted_text):
        return "REVERTS_TO_EARLIER_WORDING"
    return None


def flip_back_rows(texts: list) -> list[tuple[int, str]]:
    """Indexes ``i`` whose article differs from ``i-1`` while ``i+1`` equals ``i-1`` again.

    ``texts`` holds one entry per consecutive version (``None`` = article absent in that version).
    Returns ``(i, kind)`` with kind ``ARTICLE_MISSING`` (absent between two identical versions),
    ``DELETED_PLACEHOLDER``, ``PARAGRAPHS_DROPPED`` or ``REVERTS_TO_EARLIER_WORDING``. The caller decides
    which of the three rows is to blame (the one promulgated out of order).
    """
    out = []
    for i in range(1, len(texts) - 1):
        a, b, c = texts[i - 1], texts[i], texts[i + 1]
        if a is None or c is None or _norm(a) != _norm(c) or (b is not None and _norm(b) == _norm(a)):
            continue
        if b is None:
            out.append((i, "ARTICLE_MISSING"))
        elif is_deleted_article(b):
            out.append((i, "DELETED_PLACEHOLDER"))
        elif paragraph_count(b) < paragraph_count(a):
            out.append((i, "PARAGRAPHS_DROPPED"))
        else:
            out.append((i, "REVERTS_TO_EARLIER_WORDING"))
    return out


def strip_amendment_tags(text: Optional[str]) -> str:
    """Comparison form (``_norm``) without amendment tags (<개정 2026.6.10>, <신설 …>, <삭제 …>, <2026.6.10>)."""
    t = (text or "").replace("〈", "<").replace("〉", ">")
    return _norm(_TAG_RE.sub("", t))


def article_diff_kind(base: Optional[str], later: Optional[str]) -> Optional[str]:
    """How one article differs between the chosen 시행일 body and a later 시행일 body of the same MST
    (issue #91), or None when it does not.

    ``None`` text = the article is absent from that body. Whitespace never counts (``_norm``).
    Amendment tags DO count: a tag-only difference ("tags_only") means 법제처 marked the article as
    amended on that date, so it is reported as a change (conservative). Kinds: "appears" (absent or a
    삭제 placeholder before, a real article later), "disappears" (absent later), "deleted" (a 삭제
    placeholder later), "text" (wording differs without tags), "tags_only".
    """
    b_gone = base is None or is_deleted_article(base)
    l_gone = later is None or is_deleted_article(later)
    if b_gone and not l_gone:
        return "appears"
    if not b_gone and later is None:
        return "disappears"
    if not b_gone and l_gone:
        return "deleted"
    if base is None and later is None:
        return None
    if base is None or later is None:      # a 삭제 placeholder on one side, nothing on the other
        return "disappears" if later is None else "appears"
    if strip_amendment_tags(base) != strip_amendment_tags(later):
        return "text"
    if _norm(base) != _norm(later):
        return "tags_only"
    return None
