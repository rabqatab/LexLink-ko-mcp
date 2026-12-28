"""citation_verdicts (issue #65): data verdicts for statute and precedent citations.

The app (LexAgent) sends structured citation keys (no sentence text: confidential mode) and gets one
verdict per citation. This module only judges the data: does the cited law/article/unit or case
exist, do the quoted numbers / title / court / date / judgment type match the source, is the unit
deleted, was the article struck down (헌재 단서), was the precedent overruled, is the article under
staged enforcement on the reference date. Where a claim came from (provenance) is the app's job.

Output keys are English only (the app searches Korean keys recursively in other tools' answers).

Verdicts: verified / mismatch / not_found / deleted / overruled / unconstitutional / ambiguous /
unverifiable. ``unverifiable.reason`` is upstream_error / timeout / rate_limited / not_provided /
unsupported; an upstream failure is never reported as not_found.

The orchestration (:func:`run_citation_verdicts`) takes its upstream access as callables so that
it reuses law_as_of, run_service, run_prec_status and run_constitutional_check unchanged.
"""

from __future__ import annotations

import json
import re
from fractions import Fraction
from typing import Any, Callable, Optional

from .article_struct import build_article_struct, law_page_url, parse_body
from .as_of import latest_tag_date, normalize_as_of
from .errors import ErrorCode
from .validation import (
    UnitFormatError, describe_unit, fold_fullwidth_digits, normalize_hang, normalize_ho, normalize_mok,
)

MAX_CITATIONS = 50
SOURCE_TEXT_MAX = 1500

VERDICTS = ("verified", "mismatch", "not_found", "deleted", "overruled", "unconstitutional",
            "ambiguous", "unverifiable")
UNVERIFIABLE_REASONS = ("upstream_error", "timeout", "rate_limited", "not_provided", "unsupported")

PREC_URL = "https://www.law.go.kr/LSW/precInfoP.do?precSeq={}"

# ---------------------------------------------------------------------------
# numbers: "2년" / "이년", "20분의 1" / "1/20" / "5%", full-width digits, commas
# ---------------------------------------------------------------------------

_KO_DIGIT = {"영": 0, "공": 0, "일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "륙": 6, "칠": 7, "팔": 8, "구": 9}
_KO_SMALL = {"십": 10, "백": 100, "천": 1000}
_KO_BIG = {"만": 10 ** 4, "억": 10 ** 8, "조": 10 ** 12}

# (surface, canonical unit), longest first. Korean-numeral-only values are trusted only before
# the units in _KO_SAFE_UNITS (many Hangul words start with 이/사/구/일 ...).
_UNITS = [
    ("개월", "month"), ("퍼센트", "percent"), ("프로", "percent"), ("%", "percent"),
    ("시간", "hour"), ("제곱미터", "m2"), ("㎡", "m2"), ("미터", "m"), ("킬로그램", "kg"),
    ("년", "year"), ("주", "week"), ("일", "day"), ("분", "minute"), ("초", "second"), ("세", "age"),
    ("명", "person"), ("인", "person"), ("원", "won"), ("배", "times"), ("회", "count"), ("개", "piece"),
    ("건", "case"), ("층", "floor"),
]
_UNIT_MAP = dict(_UNITS)
_UNIT_RX = "|".join(re.escape(u) for u, _ in _UNITS)
_KO_SAFE_UNITS = {"year", "month", "hour", "age"}
# a unit syllable that starts a longer word is not a unit: 1세대, 1분기, 2주택, 3인가, 1회계연도 ...
_UNIT_WORD_TAIL = {
    # never 의/부/을...: "2명의 위원", "1회의", "1주의 기간", "30일부터" are quantities
    "세": "대기금", "분": "기야할류담배리", "주": "식택소체주민권", "일": "반정체방련단치시", "회": "사계원기",
    "개": "정시인월선별발", "인": "정가하수지원도상권", "건": "축강설물전", "원": "고인칙래장심본", "배": "상우제당분정치",
    "명": "령시칭확백", "초": "과본안등", "층": "간", "년": "도",
}

_DIGITS = r"[0-9][0-9,]*(?:\.[0-9]+)?"
_KO_NUM = r"[영공일이삼사오육륙칠팔구십백천만억]+"
_NUM = rf"(?:{_DIGITS}(?:[십백천만억조]+(?:{_DIGITS}|[일이삼사오육칠팔구십백천만억])*)?|{_KO_NUM})"
_FRACTION_RE = re.compile(rf"({_NUM})\s*분\s*의\s*({_NUM})")
_SLASH_RE = re.compile(r"(?<![0-9.])([0-9]+)\s*/\s*([0-9]+)(?![0-9])")
_QTY_RE = re.compile(rf"(?<![0-9.,])({_NUM})\s*(?:({_UNIT_RX}))")
# old statutes write months as "N월" ("3월내", "6월이 경과"); dates were stripped before this runs
_OLD_MONTH_RE = re.compile(r"(?<![0-9.,])([0-9]+)\s*월(?!\s*[0-9]{1,2}\s*일)"
                           r"(?=\s*(?:이내|내|이상|이하|간|미만|초과|의|을|이|동안|마다|후|전|경과|까지|를|가|로|에|[,)]))")
_CALENDAR_BEFORE_RE = re.compile(r"(?:매년|매월|매해|해마다|올해|금년|다음\s*해|이듬해|전년)\s*$")
# "N년 M개월" is one quantity (18개월), never 1년 and 6개월 separately
_COMPOUND_RE = re.compile(rf"(?<![0-9.,])({_DIGITS}|{_KO_NUM})\s*년\s*({_DIGITS}|{_KO_NUM})\s*개월")
_BOUND_WORDS = {"이상": "ge", "초과": "gt", "이하": "le", "이내": "le", "내": "le", "미만": "lt"}
_BOUND_AFTER_RE = re.compile(r"^\s*(?:(?:을|를|이|가)\s*)?(이상|이하|이내|미만|초과|넘지\s*(?:아니하는|않는|아니한|않은)|넘는|넘은|넘을)"
                             r"|^\s*(내)(?:(?![가-힣])|(?=에|의|로))")
_QUOTE_HEAD_RE = re.compile(r"^(?:징역|벌금|금고|구류|자격정지|과태료)\s*")
_QUOTE_BOUND_RE = re.compile(r"\s*(이상|이하|이내|미만|초과)(?=\s*(?:의)?\s*(?:징역|벌금|금고|구류|자격정지|과태료)?\s*$)")
_QUOTE_TAIL_RE = re.compile(r"(?:\s*의)?(?:\s*(?:징역|벌금|금고|구류|자격정지|과태료))?\s*$")
# canonical comparison: 1년 = 12개월, 1주 = 7일
_CANON = {"year": ("month", 12), "week": ("day", 7)}

# text that holds numbers but no quantity: amendment tags, dates, statute references, unit labels
_NOISE_RES = [
    re.compile(r"[<〈][^<>〈〉]*[>〉]"),
    re.compile(r"\[[^\[\]]*(?:개정|신설|삭제|시행일|본조|전문|제목)[^\[\]]*\]"),
    re.compile(r"\d{4}\s*년\s*\d{1,2}\s*월\s*\d{1,2}\s*일"),
    re.compile(r"\d{4}\s*년\s*\d{1,2}\s*월"),
    re.compile(r"\d{4}\s*\.\s*\d{1,2}\s*\.\s*\d{1,2}\s*\.?"),
    re.compile(r"(?<![0-9])\d{1,2}\s*월\s*\d{1,2}\s*일"),
    re.compile(r"(?<![0-9])\d{4}\s*년(?=\s*(?:도|부터|까지|이후|이전|\s|$|[.,)]))"),
    re.compile(r"제\s*\d+\s*(?:조|항|호|목|편|장|절|관)(?:\s*의\s*\d+)?"),
    re.compile(r"(?m)^\s*\d+(?:의\d+)?\s*\."),
    re.compile(r"(?m)^\s*[가-힣]\s*\."),
]


def parse_korean_number(text: str) -> Optional[Fraction]:
    """'1,000' / '2' / '이' / '이십' / '1천' / '3천만' / '1억2천만' / '0.5' -> value, else None."""
    s = fold_fullwidth_digits(text).replace(",", "").replace(" ", "")
    if not s:
        return None
    total, section, current = Fraction(0), Fraction(0), None
    i = 0
    seen = False
    while i < len(s):
        ch = s[i]
        if ch.isdigit():
            j = i
            while j < len(s) and (s[j].isdigit() or s[j] == "."):
                j += 1
            try:
                current = Fraction(s[i:j])
            except (ValueError, ZeroDivisionError):
                return None
            i, seen = j, True
            continue
        if ch in _KO_DIGIT:
            current, seen = Fraction(_KO_DIGIT[ch]), True
        elif ch in _KO_SMALL:
            section += (current if current is not None else 1) * _KO_SMALL[ch]
            current, seen = None, True
        elif ch in _KO_BIG:
            section += current or 0
            total += (section or 1) * _KO_BIG[ch]
            section, current, seen = Fraction(0), None, True
        else:
            return None
        i += 1
    if not seen:
        return None
    return total + section + (current or 0)


def _fmt_value(v: Fraction) -> str:
    return str(v.numerator) if v.denominator == 1 else f"{v.numerator}/{v.denominator}"


def _qty(value: Fraction, unit: Optional[str], surface: str, bound: Optional[str] = None) -> dict:
    q = {"value": _fmt_value(value), "unit": unit, "text": surface.strip()}
    if bound:
        q["bound"] = bound   # ge (이상) / gt (초과) / le (이하·이내·내) / lt (미만)
    return q


def _bound_after(s: str, end: int) -> Optional[str]:
    m = _BOUND_AFTER_RE.match(s[end:end + 12])
    word = (m.group(1) or m.group(2)) if m else None
    if word and word.startswith("넘지"):
        return "le"        # 넘지 아니하는 = 이하
    if word and word.startswith("넘"):
        return "gt"        # 넘는 = 초과
    return _BOUND_WORDS.get(word) if word else None


def normalize_quoted_number(text: Any) -> Optional[dict]:
    """One quoted number ('3년', '이년', '20분의 1', '1/20', '5%', '１,０００만원', '1년 6개월') -> {value, unit,
    text[, bound]}. Ratios (분의, /, %) get unit 'ratio'. A qualifier is kept as ``bound`` ('5년 이상의 징역'
    -> ge, '3년 이하' -> le); penalty words are dropped ('징역 3년'). None if it cannot be read."""
    raw = fold_fullwidth_digits(text)
    s = _QUOTE_HEAD_RE.sub("", raw.strip())
    bound = None
    mb = _QUOTE_BOUND_RE.search(s)
    if mb:
        bound = _BOUND_WORDS[mb.group(1)]
        s = s[:mb.start()]
    s = _QUOTE_TAIL_RE.sub("", s).strip()
    if not s:
        return None
    m = re.fullmatch(rf"({_DIGITS}|{_KO_NUM})\s*년\s*({_DIGITS}|{_KO_NUM})\s*개월", s)
    if m:
        y, mo = parse_korean_number(m.group(1)), parse_korean_number(m.group(2))
        return _qty(y * 12 + mo, "month", raw, bound) if y is not None and mo is not None else None
    m = re.fullmatch(r"([0-9]+)\s*월(\s*(?:이내|내))?(?:\s*간)?", s)
    if m:
        return _qty(Fraction(int(m.group(1))), "month", raw, bound or ("le" if m.group(2) else None))
    m = re.fullmatch(rf"({_NUM})\s*분\s*의\s*({_NUM})", s)
    if m:
        den, num = parse_korean_number(m.group(1)), parse_korean_number(m.group(2))
        return _qty(num / den, "ratio", raw, bound) if den and num is not None else None
    m = re.fullmatch(r"([0-9]+)\s*/\s*([0-9]+)", s)
    if m and int(m.group(2)):
        return _qty(Fraction(int(m.group(1)), int(m.group(2))), "ratio", raw, bound)
    # a unit is preferred when the text can end in one ("이십일" = 20일, not 21)
    m = (re.fullmatch(rf"({_NUM})\s*({_UNIT_RX})(?:\s*간)?", s)
         or re.fullmatch(rf"({_NUM})(?:\s*간)?", s))
    if not m:
        return None
    v = parse_korean_number(m.group(1))
    if v is None:
        return None
    unit = _UNIT_MAP.get(m.group(2)) if m.lastindex and m.lastindex >= 2 and m.group(2) else None
    if unit == "percent":
        return _qty(v / 100, "ratio", raw, bound)
    return _qty(v, unit, raw, bound)


def strip_number_noise(text: str) -> str:
    out = fold_fullwidth_digits(text or "")
    for rx in _NOISE_RES:
        out = rx.sub(" ", out)
    return out


def extract_quantities(text: str) -> list[dict]:
    """Quantities in a unit's text (after removing tags, dates and 제N조/항/호 references)."""
    s = strip_number_noise(text)
    found: list[dict] = []
    taken: list[tuple[int, int]] = []
    for m in _COMPOUND_RE.finditer(s):
        y, mo = parse_korean_number(m.group(1)), parse_korean_number(m.group(2))
        if y is not None and mo is not None:
            found.append(_qty(y * 12 + mo, "month", m.group(0), _bound_after(s, m.end())))
            taken.append(m.span())
    for m in _FRACTION_RE.finditer(s):
        if any(a <= m.start() < b for a, b in taken):
            continue
        den, num = parse_korean_number(m.group(1)), parse_korean_number(m.group(2))
        if den and num is not None:
            found.append(_qty(num / den, "ratio", m.group(0), _bound_after(s, m.end())))
            taken.append(m.span())
    for m in _SLASH_RE.finditer(s):
        if any(a <= m.start() < b for a, b in taken) or not int(m.group(2)):
            continue
        found.append(_qty(Fraction(int(m.group(1)), int(m.group(2))), "ratio", m.group(0), _bound_after(s, m.end())))
        taken.append(m.span())
    for m in _QTY_RE.finditer(s):
        if any(a <= m.start() < b for a, b in taken):
            continue
        num_txt, unit_txt = m.group(1), m.group(2)
        unit = _UNIT_MAP[unit_txt]
        tail = s[m.end():m.end() + 1]
        if tail and tail in _UNIT_WORD_TAIL.get(unit_txt, ""):
            continue
        if unit == "minute" and s[m.end():m.end() + 2].lstrip().startswith("의"):
            continue   # "N분의" is a fraction head
        if not re.search(r"[0-9]", num_txt):
            # Korean numerals only before safe units, and not inside a word
            if unit not in _KO_SAFE_UNITS or (m.start() > 0 and re.match(r"[가-힣]", s[m.start() - 1])):
                continue
        v = parse_korean_number(num_txt)
        if v is None:
            continue
        bound = _bound_after(s, m.end())
        if unit == "percent":
            found.append(_qty(v / 100, "ratio", m.group(0), bound))
        else:
            found.append(_qty(v, unit, m.group(0), bound))
        taken.append(m.span())
    for m in _OLD_MONTH_RE.finditer(s):
        if any(a <= m.start() < b for a, b in taken):
            continue
        if _CALENDAR_BEFORE_RE.search(s[max(0, m.start() - 8):m.start()]):
            continue   # 매년 3월 ..., 다음 해 1월 ...: a calendar month, not a period
        found.append(_qty(Fraction(int(m.group(1))), "month", m.group(0), _bound_after(s, m.end())))
    return found


def _canon(q: dict) -> tuple:
    """(value, unit) on a common scale: years as months, weeks as days."""
    v = Fraction(q["value"])
    base, factor = _CANON.get(q["unit"], (q["unit"], 1))
    return v * factor, base


def compare_numbers(quoted: list, unit_text: str) -> list[dict]:
    """Per quoted number: status match / mismatch (the unit has a number of the same kind but not this
    value; kinds compared on a common scale, 2년 = 24개월, 1주 = 7일) / bound_mismatch (same number,
    other qualifier: 이상 vs 이하) / bound_not_in_unit (same number, the unit has no qualifier) /
    not_in_unit (no number of that kind in the cited unit) / unparsed."""
    have = extract_quantities(unit_text)
    out = []
    for q in quoted or []:
        n = normalize_quoted_number(q)
        rec: dict = {"quoted": str(q), "normalized": n}
        if n is None:
            rec["status"] = "unparsed"
        else:
            qv, qu = _canon(n)
            same_kind = [h for h in have if n["unit"] is None or _canon(h)[1] == qu]
            same_value = [h for h in same_kind if _canon(h)[0] == qv]
            qb = n.get("bound")
            if same_value and (qb is None or any(h.get("bound") == qb for h in same_value)):
                rec["status"] = "match"
            elif same_value and any(h.get("bound") for h in same_value):
                rec["status"] = "bound_mismatch"     # 5년 이하 quoted, the unit says 5년 이상
                rec["unit_numbers"] = [h["text"] + (" " + h["bound"] if h.get("bound") else "") for h in same_value][:10]
            elif same_value:
                rec["status"] = "bound_not_in_unit"  # the unit has the number but no qualifier
            elif same_kind:
                rec["status"] = "mismatch"
                rec["unit_numbers"] = [h["text"] for h in same_kind][:10]
            else:
                rec["status"] = "not_in_unit"
        out.append(rec)
    return out


# ---------------------------------------------------------------------------
# small normalizers
# ---------------------------------------------------------------------------

def squash(s: Any) -> str:
    return re.sub(r"[\s「」『』]+", "", str(s or ""))


def norm_title(s: Any) -> str:
    return re.sub(r"[\s()（）\[\]「」『』·ㆍ,]+", "", str(s or ""))


def norm_court(s: Any) -> str:
    """'서울고법' -> '서울고등법원', '대법' -> '대법원' (spaces dropped)."""
    t = squash(s)
    for a, b in (("고법", "고등법원"), ("지법", "지방법원"), ("행법", "행정법원"), ("가법", "가정법원")):
        if t.endswith(a):
            t = t[: -len(a)] + b
    return "대법원" if t == "대법" else t


def norm_date(value: Any) -> Optional[str]:
    """YYYYMMDD or None (also for an unreadable date)."""
    if value in (None, ""):
        return None
    text = str(value).strip().rstrip(".").strip()
    try:
        return normalize_as_of(text)
    except ValueError:
        try:
            return normalize_as_of(text + ".")
        except ValueError:
            return None


def norm_article(value: Any) -> Optional[tuple[int, int]]:
    """'839의2' / '제839조의2' / 839 / '839-2' -> (839, 2)."""
    if value is None or isinstance(value, bool):
        return None
    t = re.sub(r"\s+", "", fold_fullwidth_digits(value))
    m = re.fullmatch(r"제?(\d{1,4})조?(?:(?:의|-|_)(\d{1,3}))?", t)
    if not m:
        return None
    n, b = int(m.group(1)), int(m.group(2) or 0)
    return (n, b) if n >= 1 else None


def article_label(num: int, branch: int) -> str:
    return f"제{num}조" + (f"의{branch}" if branch else "")


# ---------------------------------------------------------------------------
# upstream failure -> unverifiable reason
# ---------------------------------------------------------------------------

def _find_status(obj: Any, depth: int = 0) -> Optional[int]:
    if depth > 3:
        return None
    if isinstance(obj, dict):
        st = obj.get("upstream_status")
        if isinstance(st, int):
            return st
        for v in obj.values():
            if isinstance(v, (dict, list)):
                r = _find_status(v, depth + 1)
                if r is not None:
                    return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find_status(v, depth + 1)
            if r is not None:
                return r
    return None


def unverifiable_reason(resp: dict) -> str:
    """Map an upstream error response to timeout / rate_limited / not_provided / upstream_error."""
    codes = {resp.get("error_code")} | {f.get("error_code") for f in resp.get("failed_sources") or [] if isinstance(f, dict)}
    if ErrorCode.TIMEOUT in codes:
        return "timeout"
    if _find_status(resp) == 429:
        return "rate_limited"
    return "upstream_error"


def _unverifiable(reason: str, resp: Optional[dict] = None, message: Optional[str] = None) -> dict:
    u = {"reason": reason}
    if resp:
        if resp.get("error_code"):
            u["error_code"] = resp.get("error_code")
        st = _find_status(resp)
        if st is not None:
            u["upstream_status"] = st
    if message:
        u["message"] = message
    return u


def _bounded(text: Optional[str], limit: int = SOURCE_TEXT_MAX) -> Optional[str]:
    if text is None:
        return None
    text = text.strip()
    return text if len(text) <= limit else text[:limit] + "…"


# ---------------------------------------------------------------------------
# input
# ---------------------------------------------------------------------------

_STATUTE_TEXT_RE = re.compile(
    r"(?:「\s*([^」\n]{1,60}?)\s*」|(?<![가-힣])([가-힣ㆍ·]{1,40}(?:법률|법)(?:\s*시행(?:령|규칙))?))"
    r"\s*제\s*(\d{1,4})\s*조(?:\s*의\s*(\d{1,3}))?"
    r"(?:\s*제\s*(\d{1,3})\s*항)?(?:\s*제\s*(\d{1,3})\s*호(?:\s*의\s*(\d{1,2}))?)?(?:\s*([가-하])\s*목)?"
)
_BACKREF_RE = re.compile(r"^(?:같은|동|이|그|위|해당|본|구)\s*법")
_COURT_DATE_BEFORE_RE = re.compile(
    r"(대법원|[가-힣]{1,12}(?:고등법원|지방법원|가정법원|행정법원|회생법원|법원)(?:\s*[가-힣]{1,8}지원)?)?\s*"
    r"(\d{4})\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})\s*\.?\s*(?:자\s*)?(?:선고\s*)?$")


_OLD_LAW_BEFORE_RE = re.compile(r"(?:(?:^|[\s「])(?:구|舊)(?:\s*[(（]舊[)）])?|[(（]\s*(?:구|舊)\s*[)）]|개정\s*전(?:의)?)\s*$")


def extract_citations_from_text(text: str, known_law_names: Optional[set] = None) -> list[dict]:
    """Conservative extraction: '「민법」 제839조의2 제3항', '민법 제840조 제6호', and case numbers
    ('대법원 2014. 7. 16. 선고 2013므2250 전원합의체 판결'). A law name outside 「」 must be a known
    name or registered abbreviation (``known_law_names``, squashed); with the previous word it may form a
    multi-word known name ('개인정보 보호법'). Unknown names, back-references ('같은 법', '동법'), old-law
    citations ('구 민법') and article numbers without a law name are not extracted."""
    from .precedent_status import CASE_RE
    known = {squash(n) for n in (known_law_names or set())}
    text = text or ""
    out: list[dict] = []
    for m in _STATUTE_TEXT_RE.finditer(text):
        start = m.start()
        if m.group(1):
            name = m.group(1).strip()
        else:
            name = (m.group(2) or "").strip()
            if not name or _BACKREF_RE.match(name):
                continue
            prev = re.search(r"([가-힣ㆍ·]{1,20})\s+$", text[max(0, m.start() - 22):m.start()])
            if prev and squash(prev.group(1) + name) in known:
                name = prev.group(1) + " " + name
                start = m.start() - len(prev.group(0))
            elif squash(name) not in known:
                continue          # not a known name: may be the tail of a longer name (가축보호법 / 개인정보 보호법)
        if not name or _BACKREF_RE.match(name):
            continue
        if _OLD_LAW_BEFORE_RE.search(text[max(0, start - 8):start]):
            continue              # 구 민법 ...: an old version, not judged here
        c: dict = {"kind": "statute", "law_name": name,
                   "article": m.group(3) + (f"의{m.group(4)}" if m.group(4) else ""), "span": [start, m.end()]}
        if m.group(5):
            c["paragraph"] = int(m.group(5))
        if m.group(6):
            c["item"] = m.group(6) + (f"의{m.group(7)}" if m.group(7) else "")
        if m.group(8):
            c["subitem"] = m.group(8)
        out.append(c)
    for m in CASE_RE.finditer(text):
        c = {"kind": "precedent", "case_number": m.group(0).strip(), "span": [m.start(), m.end()]}
        before = text[max(0, m.start() - 60):m.start()]
        b = _COURT_DATE_BEFORE_RE.search(before)
        if b:
            if b.group(1):
                c["court"] = b.group(1)
            c["decision_date"] = f"{int(b.group(2)):04d}{int(b.group(3)):02d}{int(b.group(4)):02d}"
        after = text[m.end():m.end() + 16]
        a = re.match(r"\s*(전원합의체\s*)?(판결|결정)", after)
        if a:
            c["judgment_type"] = ("전원합의체 " if a.group(1) else "") + a.group(2)
        out.append(c)
    out.sort(key=lambda c: c["span"][0])
    return out


class CitationInputError(ValueError):
    pass


def classify(c: dict) -> str:
    kind = str(c.get("kind") or "").strip().lower()
    if kind in ("statute", "law"):
        return "statute"
    if kind in ("precedent", "case", "prec"):
        return "precedent"
    if c.get("case_number"):
        return "precedent"
    if c.get("law_name") or c.get("law_id"):
        return "statute"
    raise CitationInputError("kind를 알 수 없습니다: statute는 law_name/law_id, precedent는 case_number가 필요합니다.")


def parse_statute_input(c: dict) -> dict:
    law_id = str(c.get("law_id") or "").strip()
    if law_id and not re.fullmatch(r"\d{1,6}", law_id):
        raise CitationInputError(f"law_id는 숫자(법령ID)여야 합니다: {law_id!r}")
    law_name = re.sub(r"[「」『』]", "", str(c.get("law_name") or "")).strip()
    if not law_id and not law_name:
        raise CitationInputError("law_name 또는 law_id가 필요합니다.")
    art = norm_article(c.get("article"))
    if art is None:
        raise CitationInputError(f"article을 해석할 수 없습니다: {c.get('article')!r} (예: '839의2', 840)")
    try:
        hang = normalize_hang(c.get("paragraph"))
        ho = normalize_ho(c.get("item"))
        mok = normalize_mok(c.get("subitem")) if c.get("subitem") not in (None, "") else None
    except UnitFormatError as e:
        raise CitationInputError(str(e)) from None
    if mok and not ho:
        raise CitationInputError("subitem(목)은 item(호)과 함께 써야 합니다.")
    q = c.get("quoted_numbers")
    if q is not None and not isinstance(q, list):
        q = [q]
    return {"law_id": law_id.zfill(6) if law_id else "", "law_name": law_name, "article": art,
            "hang": hang, "ho": ho, "mok": mok, "quoted_numbers": [str(x) for x in (q or [])],
            "quoted_title": (str(c["quoted_title"]).strip() if c.get("quoted_title") not in (None, "") else None)}


def parse_precedent_input(c: dict) -> dict:
    from .precedent_status import parse_target
    raw = str(c.get("case_number") or "").strip()
    if not raw:
        raise CitationInputError("case_number가 필요합니다.")
    try:
        key, co = parse_target(raw)
    except ValueError as e:
        raise CitationInputError(str(e)) from None
    date_in = c.get("decision_date")
    d = norm_date(date_in) if date_in not in (None, "") else None
    if date_in not in (None, "") and d is None:
        raise CitationInputError(f"decision_date를 해석할 수 없습니다: {date_in!r}")
    return {"case_number": raw, "key": key, "co_keys": co, "court": (str(c.get("court") or "").strip() or None),
            "decision_date": d, "judgment_type": (str(c.get("judgment_type") or "").strip() or None)}


# ---------------------------------------------------------------------------
# statute unit lookup
# ---------------------------------------------------------------------------

def _unit_text(node: dict, kind: str) -> str:
    parts = [node.get("text") or ""]
    if kind == "paragraph":
        for it in node.get("items") or []:
            parts.append(_unit_text(it, "item"))
    elif kind == "item":
        for s in node.get("subitems") or []:
            parts.append(s.get("text") or "")
    return "\n".join(p for p in parts if p)


def article_full_text(article: dict) -> str:
    parts = [article.get("text") or ""]
    for p in article.get("paragraphs") or []:
        parts.append(_unit_text(p, "paragraph"))
    return "\n".join(p for p in parts if p)


def _code_label(code: Optional[str], suffix: str) -> Optional[str]:
    if not code:
        return None
    n, b = int(code[:4]), int(code[4:])
    return f"제{n}{suffix}" + (f"의{b}" if b else "")


def locate_unit(article: dict, hang: Optional[str], ho: Optional[str], mok: Optional[str]) -> dict:
    """{state: ok|missing|ambiguous, node, kind, text, label, candidates?, missing_level?}."""
    paragraphs = article.get("paragraphs") or []
    hl, il, ml = _code_label(hang, "항"), _code_label(ho, "호"), (f"{mok}목" if mok else None)
    label = describe_unit(hang, ho, mok)
    if not (hang or ho or mok):
        return {"state": "ok", "node": article, "kind": "article", "text": article_full_text(article), "label": None}
    if hl:
        ps = [p for p in paragraphs if p.get("label") == hl]
        if not ps and hl == "제1항" and len(paragraphs) == 1 and paragraphs[0].get("label") is None:
            ps = paragraphs       # a single unnumbered paragraph cited as 제1항
        if not ps:
            return {"state": "missing", "missing_level": "paragraph", "label": label}
        p = ps[0]
        if not il:
            return {"state": "ok", "node": p, "kind": "paragraph", "text": _unit_text(p, "paragraph"), "label": label}
        cands = [(p, it) for it in p.get("items") or [] if it.get("label") == il]
    else:
        cands = [(p, it) for p in paragraphs for it in p.get("items") or [] if it.get("label") == il]
    if not cands:
        return {"state": "missing", "missing_level": "item", "label": label}
    if len(cands) > 1:
        return {"state": "ambiguous", "label": label,
                "candidates": [p.get("label") for p, _ in cands]}
    p, it = cands[0]
    if not ml:
        return {"state": "ok", "node": it, "kind": "item", "text": _unit_text(it, "item"), "label": label}
    subs = [s for s in it.get("subitems") or [] if s.get("label") == ml]
    if not subs:
        return {"state": "missing", "missing_level": "subitem", "label": label}
    return {"state": "ok", "node": subs[0], "kind": "subitem", "text": subs[0].get("text") or "", "label": label}


# ---------------------------------------------------------------------------
# verdict
# ---------------------------------------------------------------------------

_STATUTE_ORDER = ("not_found", "deleted", "unconstitutional", "mismatch", "ambiguous")
_PREC_ORDER = ("not_found", "overruled", "mismatch", "ambiguous")


def decide(flags: set, order: tuple) -> str:
    for v in order:
        if v in flags:
            return v
    return "verified"


def _add(reasons: list, code: str) -> None:
    if code not in reasons:
        reasons.append(code)


# ---------------------------------------------------------------------------
# orchestration
# ---------------------------------------------------------------------------

class _RateLimited(Exception):
    pass


class _BudgetExhausted(Exception):
    pass


BUDGET_S = 45.0   # per-call time budget (seconds) checked before each upstream lookup


def run_citation_verdicts(
    *,
    citations: Optional[list],
    text: Optional[str],
    as_of: Any,
    today: str,
    law_as_of: Callable[..., dict],
    fetch_article_body: Callable[[str, str, str], dict],
    prec_lookup: Callable[[str], dict],
    prec_body: Callable[[str], dict],
    prec_status: Callable[[str], dict],
    constitutional_check: Callable[[str, int, int], dict],
    check_constitutional: bool = True,
    check_overruling: bool = True,
    clock: Optional[Callable[[], float]] = None,
    budget_s: float = BUDGET_S,
    resolve_alias: Optional[Callable[[str], str]] = None,
    known_law_names: Optional[set] = None,
) -> dict:
    """Judge each citation. Callables (all return LexLink-style dicts with ``status``):

    law_as_of(law_name_or_id, as_of_yyyymmdd, article_str) -> law_as_of tool result
    fetch_article_body(mst, effective_date, jo_code) -> lawService eflaw body (cached)
    prec_lookup(case_form) -> {"status", "rows": [...]} (prec nb search, cached)
    prec_body(prec_id) -> prec_service result (sections full)
    prec_status(prec_id) -> run_prec_status result
    constitutional_check(official_law_name, article, branch) -> run_constitutional_check result
    resolve_alias(name) -> registered official name for an abbreviation (else the name)
    known_law_names: names text extraction accepts without 「」
    """
    import time
    from .validation import format_article_number

    clock = clock or time.monotonic
    resolve_alias = resolve_alias or (lambda n: n)
    if citations is None and not (text or "").strip():
        raise CitationInputError("citations(구조화된 인용 목록) 또는 text 중 하나가 필요합니다.")
    if citations is not None and not isinstance(citations, list):
        raise CitationInputError("citations는 목록이어야 합니다.")
    global_as_of = None
    if as_of not in (None, ""):
        try:
            global_as_of = normalize_as_of(as_of)
        except ValueError as e:
            raise CitationInputError(str(e)) from None
    items: list[dict] = list(citations or [])
    extracted = 0
    if (text or "").strip():
        found = extract_citations_from_text(text, known_law_names)
        extracted = len(found)
        items += found
    if len(items) > MAX_CITATIONS:
        raise CitationInputError(
            f"한 번에 최대 {MAX_CITATIONS}건까지 판정합니다(받은 인용 {len(items)}건). 나누어 호출하세요. "
            f"At most {MAX_CITATIONS} citations per call.")

    memo: dict = {}
    start = clock()
    state = {"rate_limited": False, "cc_timeout": False, "budget": False}

    def once(key, fn):
        """Same law/article/case is looked up once per call. A rate limit stops further upstream use;
        so does the time budget."""
        if key in memo:
            return memo[key]
        if state["rate_limited"]:
            raise _RateLimited()
        if clock() - start > budget_s:
            state["budget"] = True
            raise _BudgetExhausted()
        r = fn()
        if isinstance(r, dict) and r.get("status") == "error" and unverifiable_reason(r) == "rate_limited":
            state["rate_limited"] = True
        memo[key] = r
        return r

    ctx = {"once": once, "state": state, "resolve_alias": resolve_alias, "law_as_of": law_as_of,
           "fetch_article_body": fetch_article_body, "constitutional_check": constitutional_check,
           "check_constitutional": check_constitutional, "prec_lookup": prec_lookup, "prec_body": prec_body,
           "prec_status": prec_status, "check_overruling": check_overruling,
           "format_article_number": format_article_number}

    def guarded(fn) -> dict:
        try:
            return fn()
        except CitationInputError as e:
            return {"verdict": "unverifiable", "reasons": ["invalid_input"],
                    "unverifiable": _unverifiable("unsupported", message=str(e)), "checks": {}}
        except _RateLimited:
            return {"verdict": "unverifiable", "reasons": [],
                    "unverifiable": _unverifiable("rate_limited", message="앞선 조회가 요청 한도(429)에 걸려 이 인용은 조회하지 않았습니다."),
                    "checks": {}}
        except _BudgetExhausted:
            return {"verdict": "unverifiable", "reasons": ["budget_exhausted"],
                    "unverifiable": _unverifiable("timeout", message=f"호출당 시간 예산({budget_s:g}초)을 다 써서 조회하지 않았습니다."),
                    "checks": {}}
        except Exception as e:  # never let one citation fail the batch
            return {"verdict": "unverifiable", "reasons": [],
                    "unverifiable": {"reason": "upstream_error", "error_code": ErrorCode.INTERNAL_ERROR,
                                     "message": f"{type(e).__name__}"},
                    "checks": {}}

    def _one(idx: int, c: Any) -> tuple[dict, dict]:
        base: dict = {"index": idx}
        if isinstance(c, dict) and c.get("id") not in (None, ""):
            base["id"] = str(c.get("id"))

        def judge() -> dict:
            if not isinstance(c, dict):
                raise CitationInputError("각 인용은 객체(dict)여야 합니다.")
            kind = classify(c)
            base["kind"] = kind
            if "span" in c:
                base["span"] = c["span"]
                base["extracted_from_text"] = True
            c_as_of = c.get("as_of")
            if c_as_of not in (None, ""):
                try:
                    d = normalize_as_of(c_as_of)
                except ValueError as e:
                    raise CitationInputError(str(e)) from None
            else:
                d = global_as_of or today
            if kind == "statute":
                si = parse_statute_input(c)
                base["input"] = _echo_statute(si, c)
                res = _judge_statute(si, d, ctx)
                res["as_of"] = d
            else:
                pi = parse_precedent_input(c)
                base["input"] = {k: v for k, v in {"case_number": pi["case_number"], "court": pi["court"],
                                                   "decision_date": pi["decision_date"],
                                                   "judgment_type": pi["judgment_type"]}.items() if v}
                res = _judge_precedent(pi, ctx)
                res["checked_on"] = today
            return res

        return base, guarded(judge)

    # Phase 1: core verdicts, precedents first (an index lookup is cheap), then statutes, so one slow
    # statute cannot starve the rest. Phase 2: the deferred 헌재 / overruling checks, in input order.
    order = sorted(range(len(items)), key=lambda i: 0 if isinstance(items[i], dict) and items[i].get("case_number") else 1)
    def mark_budget(res: dict) -> dict:
        """A timeout once the budget is spent is budget exhaustion, not a slow upstream: say so."""
        timed_out = ((res.get("unverifiable") or {}).get("reason") == "timeout"
                     or (res.get("constitutional") or {}).get("unverifiable_reason") == "timeout"
                     or (res.get("overruled") or {}).get("unverifiable_reason") == "timeout")
        if timed_out and clock() - start >= budget_s - 0.5:
            state["budget"] = True
            if "budget_exhausted" not in res.get("reasons", []):
                res["reasons"] = list(res.get("reasons") or []) + ["budget_exhausted"]
        return res

    slots: dict = {}
    for idx in order:
        base, res = _one(idx, items[idx])
        slots[idx] = (base, mark_budget(res) if "_deferred" not in res else res)
    results = []
    for idx in range(len(items)):
        base, res = slots[idx]
        pending = res.pop("_deferred", None)
        if pending is not None:
            stamp = {k: res[k] for k in ("as_of", "checked_on") if k in res}
            res = mark_budget({**guarded(pending), **stamp})
        results.append({**base, **res})
    by_verdict: dict = {}
    for r in results:
        by_verdict[r["verdict"]] = by_verdict.get(r["verdict"], 0) + 1
    out = {"status": "ok", "as_of": global_as_of, "today": today, "count": len(results),
           "by_verdict": by_verdict, "citations": results}
    if text is not None:
        out["extracted_from_text"] = extracted
    if state["rate_limited"]:
        out["rate_limited"] = True
    if state["budget"]:
        out["budget_exhausted"] = True
    return out


def _echo_statute(si: dict, c: dict) -> dict:
    e = {"law_name": si["law_name"] or None, "law_id": si["law_id"] or None,
         "article": article_label(*si["article"]),
         "unit": describe_unit(si["hang"], si["ho"], si["mok"]) or None}
    if si["quoted_numbers"]:
        e["quoted_numbers"] = si["quoted_numbers"]
    if si["quoted_title"]:
        e["quoted_title"] = si["quoted_title"]
    return {k: v for k, v in e.items() if v is not None}


def _name_matches(input_name: str, official: Optional[str], resolve_alias, name_match: Optional[str] = None) -> bool:
    """The cited name is the official name or a registered abbreviation of it (never a partial match)."""
    if not input_name:
        return True
    if not official:
        return False
    if squash(input_name) == squash(official):
        return True
    if name_match == "exact":       # law_as_of: the input equals this law's 법령명한글 or 법령약칭명
        return True
    return squash(resolve_alias(input_name)) == squash(official)


def _body_has_law_header(body: dict) -> bool:
    """A lawService body that really answered (기본정보 with a law name), as opposed to {} / truncated."""
    if not isinstance(body, dict) or body.get("status") != "ok":
        return False
    data = parse_body(body.get("raw_content", ""), "JSON")
    if not isinstance(data, dict):
        return False
    root = next(iter(data.values()), None)
    info = root.get("기본정보") if isinstance(root, dict) else None
    return isinstance(info, dict) and bool(str(info.get("법령명_한글") or "").strip())


def _unverif_result(reasons: list, reason: str, resp: Optional[dict] = None, message: Optional[str] = None,
                    checks: Optional[dict] = None) -> dict:
    return {"verdict": "unverifiable", "reasons": reasons, "unverifiable": _unverifiable(reason, resp, message),
            "checks": checks or {}}


def _judge_statute(si, d, ctx) -> dict:
    once = ctx["once"]
    num, branch = si["article"]
    art_str = f"{num}의{branch}" if branch else str(num)
    who = si["law_id"] or si["law_name"]
    reasons: list = []
    flags: set = set()
    checks: dict = {}
    jo = ctx["format_article_number"](num, branch)
    r = once(("as_of", who, d, num, branch), lambda: ctx["law_as_of"](who, d, art_str))
    if r.get("status") != "ok":
        code = r.get("error_code")
        if code == ErrorCode.ARTICLE_NOT_FOUND:
            v = r.get("version") or {}
            law_name = r.get("law_name")
            checks["law"] = {"law_name": law_name, "found": True}
            checks["version"] = {"mst": v.get("mst"), "effective_date": v.get("effective_date")}
            checks["article"] = {"label": article_label(num, branch), "found": False}
            # not_found only when the body really answered for this law (기본정보 without the article)
            body = (once(("body", v.get("mst"), v.get("effective_date"), jo),
                         lambda: ctx["fetch_article_body"](v.get("mst"), v.get("effective_date"), jo))
                    if v.get("mst") and v.get("effective_date") else {})
            if not _body_has_law_header(body):
                return _unverif_result([], unverifiable_reason(body) if body.get("status") == "error" else "upstream_error",
                                       body if body.get("status") == "error" else None,
                                       "조문 없음 응답의 본문을 해석하지 못했습니다(빈 응답 등).", checks)
            # law_as_of resolves names strictly (#78: exact name, 법령약칭명 or registered alias, else
            # LAW_NOT_FOUND), so the law named in ARTICLE_NOT_FOUND is the cited law
            return {"verdict": "not_found", "reasons": ["article_not_found"], "checks": checks,
                    "source_text": None, "source_url": law_page_url(law_name)}
        if code == ErrorCode.VALIDATION_ERROR and r.get("reason") == "LAW_NOT_FOUND":
            # the name as written does not exist; near matches are information only ("did you mean ...")
            cands = [c for c in (r.get("candidates") or []) if isinstance(c, dict)]
            checks["law"] = {"input": who, "found": False}
            out = {"verdict": "not_found", "reasons": ["law_not_found"], "checks": checks,
                   "source_text": None, "source_url": None}
            if cands:
                out["closest_law_candidates"] = [{k: c.get(k) for k in ("law_name", "law_id", "law_type")}
                                                 for c in cands[:3]]
            return out
        if code == ErrorCode.VALIDATION_ERROR:
            # inputs were validated before the call, so this is a body law_as_of could not read
            # (a JSON/ValueError surfaces as VALIDATION_ERROR): an upstream failure
            return _unverif_result([], "upstream_error", r, r.get("message"), checks)
        return _unverif_result([], unverifiable_reason(r), r, None, checks)

    law = r.get("law") or {}
    law_name = law.get("law_name")
    checks["law"] = {"law_name": law_name, "law_id": law.get("law_id"), "name_match": r.get("name_match"), "found": True}
    name_partial = False
    if si["law_id"]:
        if si["law_name"] and not _name_matches(si["law_name"], law_name, ctx["resolve_alias"]):
            flags.add("mismatch")
            _add(reasons, "law_name_mismatch")
            checks["law"]["quoted_name"] = si["law_name"]
    elif r.get("name_match") not in ("exact", "id"):
        # guard only: since #78 law_as_of answers exact/id or LAW_NOT_FOUND, never a partial match
        name_partial = True
        _add(reasons, "name_partial")
    if r.get("name_resolved_from"):
        checks["law"]["name_resolved_from"] = r["name_resolved_from"]
    if r.get("same_name_predecessor"):
        _add(reasons, "predecessor")
        checks["law"]["predecessor"] = {k: r["same_name_predecessor"].get(k) for k in ("law_id", "replaced_law_id", "law_name")}

    def finish(out: dict) -> dict:
        if name_partial and out["verdict"] != "unverifiable":
            out["verdict"] = "ambiguous"
        return out

    if r.get("in_force") is False:
        reason = r.get("reason")
        checks["in_force"] = {"in_force": False, "reason": reason}
        if reason == "AFTER_REPEAL":
            return finish({"verdict": "deleted", "reasons": reasons + ["repealed"], "checks": checks,
                           "source_text": None, "source_url": law_page_url(law_name)})
        if reason == "BEFORE_FIRST_ENFORCEMENT":
            return finish({"verdict": "not_found", "reasons": reasons + ["not_in_force_on_as_of"], "checks": checks,
                           "source_text": None, "source_url": law_page_url(law_name)})
        return _unverif_result(reasons, "not_provided", None,
                               f"기준일에 해당하는 버전을 업스트림이 제공하지 않습니다({reason}).", checks)
    if r.get("in_force") is None and r.get("reason") == "NOT_CURRENT_UPSTREAM":
        return _unverif_result(reasons, "not_provided", None,
                               "업스트림이 이 법령의 현행 버전을 제공하지 않습니다(NOT_CURRENT_UPSTREAM).", checks)

    v = r.get("version") or {}
    mst, eff = v.get("mst"), v.get("effective_date")
    checks["version"] = {"mst": mst, "effective_date": eff, "announced_date": v.get("announced_date"),
                         "status": v.get("status")}
    if not r.get("article"):
        return _unverif_result(reasons, "upstream_error", None, "law_as_of가 조문 본문 없이 응답했습니다.", checks)

    # staged enforcement (app feedback; #91): "staged" unless the article is proven unaffected. Proof for a
    # law-level staged revision = law_as_of's effective_date_diff compared the article at EVERY later 시행일
    # of the selected MST with no change and no error, AND the 부칙 scan is complete (the diff cannot see
    # dates without a 시행일 row, e.g. "대통령령으로 정하는 날"). Anything less stays "staged".
    staged_view = staged_checks(r)
    checks["staged"] = staged_view
    staged_reason_ = staged_reason(staged_view)
    if staged_reason_:
        _add(reasons, staged_reason_)
    if staged_reason_ == "staged_law_level_only":
        staged_view["note"] = STAGED_LAW_LEVEL_ONLY_NOTE

    body = once(("body", mst, eff, jo), lambda: ctx["fetch_article_body"](mst, eff, jo))
    struct = None
    if body.get("status") == "ok":
        struct = build_article_struct(None, "JSON", data=parse_body(body.get("raw_content", ""), "JSON"), jo_code=jo)
    if not struct:
        if body.get("status") != "ok":
            return _unverif_result(reasons, unverifiable_reason(body), body, None, checks)
        return _unverif_result(reasons, "upstream_error", None, "조문 본문을 구조로 읽지 못했습니다.", checks)
    art = struct["article"]
    url = struct.get("source_url") or law_page_url(law_name, art.get("label"))
    art_deleted = bool(art.get("deleted") or r.get("article_deleted"))
    checks["article"] = {"label": art.get("label"), "title": art.get("title"), "found": True, "deleted": art_deleted}
    if art.get("deleted_on"):
        checks["article"]["deleted_on"] = art["deleted_on"]

    loc = locate_unit(art, si["hang"], si["ho"], si["mok"])
    if loc.get("label"):
        checks["unit"] = {"label": loc["label"], "found": loc["state"] == "ok"}
    if art_deleted:
        flags.add("deleted")
        _add(reasons, "deleted")
    unit_text = None
    if loc["state"] == "missing":
        checks["unit"]["missing_level"] = loc["missing_level"]
        if not art_deleted:      # a deleted article has no units: deleted, not not_found
            flags.add("not_found")
            _add(reasons, "unit_not_found")
        src = article_full_text(art)
    elif loc["state"] == "ambiguous":
        checks["unit"]["candidate_paragraphs"] = loc["candidates"]
        flags.add("ambiguous")
        _add(reasons, "unit_ambiguous")
        src = article_full_text(art)
    else:
        src = loc["text"]
        node = loc["node"]
        if loc["kind"] != "article":
            unit_text = src
            if node.get("deleted"):
                checks["unit"]["deleted"] = True
                if node.get("deleted_on"):
                    checks["unit"]["deleted_on"] = node["deleted_on"]
                flags.add("deleted")
                _add(reasons, "deleted")

    if si["quoted_title"] is not None:
        ok = norm_title(si["quoted_title"]) == norm_title(art.get("title"))
        checks["title"] = {"quoted": si["quoted_title"], "actual": art.get("title"), "match": ok}
        if not ok:
            flags.add("mismatch")
            _add(reasons, "title_mismatch")
    if si["quoted_numbers"]:
        if loc["state"] == "ok":
            nums = compare_numbers(si["quoted_numbers"], src)
            checks["numbers"] = nums
            if any(n["status"] == "mismatch" for n in nums):
                flags.add("mismatch")
                _add(reasons, "number_mismatch")
            if any(n["status"] == "bound_mismatch" for n in nums):
                flags.add("mismatch")
                _add(reasons, "bound_mismatch")
            if any(n["status"] == "bound_not_in_unit" for n in nums):
                flags.add("ambiguous")
                _add(reasons, "bound_not_in_unit")
            if any(n["status"] == "not_in_unit" for n in nums):
                flags.add("ambiguous")      # absent from the unit: not proven wrong (parser limits), not verified
                _add(reasons, "number_not_in_unit")
            if any(n["status"] == "unparsed" for n in nums):
                flags.add("ambiguous")
                _add(reasons, "number_unparsed")
        else:
            checks["numbers"] = [{"quoted": q, "status": "unchecked"} for q in si["quoted_numbers"]]

    def complete(run_cc: bool) -> dict:
        """Runs the (expensive) 헌재 check, deferred to phase 2 so every citation first gets its core verdict."""
        failed_check = None
        constitutional = None
        if run_cc:
            state = ctx["state"]
            try:
                if state["cc_timeout"]:
                    cr = {"status": "error", "error_code": ErrorCode.TIMEOUT,
                          "message": "앞선 헌재 단서 조회가 시간 초과되어 건너뛰었습니다."}
                else:
                    cr = once(("cc", law_name, num, branch), lambda: ctx["constitutional_check"](law_name, num, branch))
                    if cr.get("status") != "ok" and unverifiable_reason(cr) == "timeout":
                        state["cc_timeout"] = True
            except _RateLimited:
                cr = {"status": "error", "error_code": ErrorCode.UPSTREAM_ERROR, "upstream_status": 429}
            except _BudgetExhausted:
                cr = {"status": "error", "error_code": ErrorCode.TIMEOUT, "message": "budget_exhausted"}
            constitutional = _summarize_constitutional(cr, art, unit_text, d, law_name)
            for code in constitutional.pop("reason_codes", []):
                _add(reasons, code)
            if constitutional.get("status") == "error":
                _add(reasons, "constitutional_unchecked")
                failed_check = constitutional.get("unverifiable_reason") or "upstream_error"
            elif constitutional.get("applies"):
                flags.add("unconstitutional")
                _add(reasons, "unconstitutional")
            elif constitutional.get("ambiguous"):
                flags.add("ambiguous")

        out = {"verdict": decide(flags, _STATUTE_ORDER), "reasons": reasons, "checks": checks,
               "source_text": _bounded(src), "source_url": url}
        if constitutional is not None:
            out["constitutional"] = constitutional
        out = finish(out)
        if out["verdict"] == "verified" and failed_check:
            out["verdict"] = "unverifiable"
            out["unverifiable"] = _unverifiable(failed_check, message="요청한 헌재 단서 확인이 실패해 판정할 수 없습니다.")
        return out

    if ctx["check_constitutional"] and law_name and not name_partial:
        return {"_deferred": lambda: complete(True)}
    return complete(False)


STAGED_LAW_LEVEL_ONLY_NOTE = ("이 개정에는 시행일이 여럿이나, 이 조문을 기준일 이후의 시행일 본문 전부와 비교한 결과 "
                              "바뀌지 않았고(이후 시행일이 없으면 비교할 날짜 없음) 부칙 검사도 이 조문을 따로 정한 "
                              "규정을 찾지 못함")


def staged_reason(v: dict) -> Optional[str]:
    """"staged", "staged_law_level_only" or None for a ``staged_checks`` view (#91).

    "staged": an article hit (부칙 regex or an uncomputable date), unresolved 부칙 scopes, a change found
    by effective_date_diff, or a law-level staged revision without proof that this article is unaffected.
    "staged_law_level_only": law-level only AND proof = a fully checked diff (every later 시행일 compared,
    no change, no error) AND a complete 부칙 scan (the diff cannot see dates without a 시행일 row)."""
    if v["article"] or v["unresolved_scopes"] or v["diff_changes_on"] or v.get("state_unverifiable"):
        return "staged"
    if v["law_level"]:
        return "staged_law_level_only" if (v["diff_clear"] and v["scan_complete"]) else "staged"
    return None


def staged_checks(r: dict) -> dict:
    """checks.staged from a law_as_of result: article (부칙 ties this article to a later or uncomputable
    date), law_level (the selected revision has several 시행일: mst_effective_dates, NOT
    partial_effect.possible, which law_as_of also sets on an article hit), scan_complete (law_as_of's
    partial_effect.article_scan.scan_complete, the single source; false when absent or when SLIM cut
    the match list).

    Machine-readable fields (#91, always present): possible (partial_effect.possible), found
    (article_scan.article_staged_enforcement_found), scan_complete, unresolved_scopes_count,
    effective_date_diff (law_as_of's field passed through, None when absent), diff_changes_on and diff_clear
    (the diff is checked, every later 시행일 was compared, no change and no error)."""
    pe = r.get("partial_effect") or {}
    # #91 re-review: partial_effect missing or cut by SLIM -> the staged state cannot be read: "staged"
    state_unverifiable = not isinstance(r.get("partial_effect"), dict) or any(
        str(f).startswith("partial_effect") for f in (r.get("truncated_fields") or []))
    scan = pe.get("article_scan") or {}
    date_unresolved = r.get("reason") == "ARTICLE_STAGED_DATE_UNRESOLVED"
    truncated = any(str(f).startswith("partial_effect.article_scan.") for f in (r.get("truncated_fields") or []))
    diff = pe.get("effective_date_diff")
    diff = diff if isinstance(diff, dict) else None
    changes_on = list((diff or {}).get("changes_on") or [])
    diff_truncated = any(str(f).startswith("partial_effect.effective_date_diff")
                         for f in (r.get("truncated_fields") or []))
    # clean only when every key is there as a list (a missing changes_on/errors is never "empty")
    lists_ok = diff is not None and all(isinstance(diff.get(k), list) for k in
                                        ("changes_on", "errors", "compared_dates", "later_dates", "not_compared"))
    diff_clear = bool(
        lists_ok and not diff_truncated and diff.get("checked") is True and not diff["changes_on"]
        and not diff["errors"] and not diff["not_compared"]
        and set(diff["compared_dates"]) == set(diff["later_dates"]))
    unresolved = scan.get("unresolved_scopes") or []
    return {
        "state_unverifiable": state_unverifiable,
        "possible": bool(pe.get("possible")),
        "found": bool(scan.get("article_staged_enforcement_found")),
        "unresolved_scopes_count": len(unresolved),
        "effective_date_diff": diff,
        "diff_changes_on": changes_on,
        "diff_clear": diff_clear,
        "article": bool(scan.get("article_staged_enforcement_found") or date_unresolved),
        "law_level": len(pe.get("mst_effective_dates") or []) > 1,
        "unresolved_scopes": unresolved,
        "scan_complete": (not truncated) and scan.get("scan_complete") is True,
        "date_unresolved": date_unresolved,
        "mst_effective_dates": pe.get("mst_effective_dates") or [],
        "later_dates": sorted({x for m in scan.get("matches") or [] for x in m.get("later_dates") or []}),
    }


_PENAL_RE = re.compile(r"징역|금고|벌금|구류|과료|사형|처한다")


def _summarize_constitutional(cr: dict, art: dict, unit_text: Optional[str], d: str, law_name: str) -> dict:
    """law_constitutional_check -> {status, decision_status, applies, ambiguous, adverse_decisions, ...}.

    An adverse decision applies to the cited text unless (a) it is dated after as_of (then only a
    penal 위헌 decision, retroactive, makes the citation ambiguous), or (b) the cited 항/호/목 itself
    carries a later amendment tag. A later tag elsewhere in the article (a sibling unit) cannot tell
    whether the cited text was cured: ambiguous."""
    if cr.get("status") != "ok":
        reason = "unsupported" if cr.get("error_code") == ErrorCode.VALIDATION_ERROR else unverifiable_reason(cr)
        return {"status": "error", "unverifiable_reason": reason, "error_code": cr.get("error_code")}
    full = article_full_text(art)
    unit_tag = latest_tag_date(unit_text) if unit_text else None
    art_tag = latest_tag_date(full)
    penal = law_name in ("형법", "군형법") or bool(_PENAL_RE.search(unit_text or full))
    rows, codes = [], []
    applies = ambiguous = False
    for a in cr.get("adverse_decisions") or []:
        dd = str(a.get("decision_date") or "")
        outcome = str(a.get("outcome") or "")
        # limited_only (#107): every adverse outcome is 한정위헌, the cited article is not wholly void
        row = {"case_number": a.get("case_number"), "decision_date": dd, "outcome": outcome,
               "limited_only": a.get("limited_only")}
        if dd and dd > d:
            if penal and "위헌" in outcome.replace("헌법불합치", "").replace("한정위헌", ""):
                ambiguous = True
                row["note"] = "penal_decision_after_as_of_retroactive"
                codes.append("constitutional_penal_retroactive")
            else:
                row["note"] = "decision_after_as_of"
                codes.append("constitutional_decision_after_as_of")
            row["applies_to_cited_text"] = False
        elif unit_tag and dd and dd < unit_tag:
            row.update(applies_to_cited_text=False, note="decision_before_unit_amendment")
            codes.append("constitutional_decision_before_amendment")
        elif art_tag and dd and dd < art_tag:
            ambiguous = True
            row.update(applies_to_cited_text=None, note="decision_before_article_amendment")
            codes.append("constitutional_decision_before_amendment")
        else:
            applies = True
            row["applies_to_cited_text"] = True
            if "헌법불합치" in outcome:
                codes.append("constitutional_nonconformity")
            if "한정위헌" in outcome:   # not 한정합헌 (never adverse, but an outcome string may carry it)
                codes.append("constitutional_limited")
        rows.append(row)
    status = cr.get("decision_status")
    # #107: an adverse status whose adverse decisions do not apply (e.g. decided after as_of) can still
    # carry needs_review decisions (an adverse 주문 not tied to the article); those dated on or before
    # as_of make the citation ambiguous, as they would under a needs_review status
    review_before = [r for r in cr.get("needs_review_decisions") or []
                     if not r.get("decision_date") or str(r.get("decision_date")) <= d]
    if status == "needs_review" or (status == "adverse_decision_found" and not applies and review_before):
        ambiguous = True
        codes.append("constitutional_needs_review")
    elif status == "incomplete_search":
        ambiguous = True
        codes.append("constitutional_incomplete")
        if (cr.get("searched_scope") or {}).get("incomplete_only_other_titles"):
            # #110: the only unread candidates are rows titled for another law (or no law); same verdict, the
            # app may display it apart
            codes.append("constitutional_incomplete_other_titles")
    return {"status": "ok", "decision_status": status, "applies": applies, "ambiguous": ambiguous and not applies,
            "adverse_decisions": rows, "article_last_amended": art_tag, "unit_last_amended": unit_tag,
            "statement": cr.get("statement"), "reason_codes": list(dict.fromkeys(codes))}


_DASHED_CASE_RE = re.compile(r"^\s*(.+?)-(\d{4}|\d{2})-([가-힣]+)-(\d+)\s*$")


def row_case(row: dict) -> tuple[list, Optional[str]]:
    """(case keys, court) of an index row. Besides '94므1713, 1720' the index writes some rows as
    '서울중앙지방법원-2020-가합-1757' (court in the prefix, 법원명 empty), also with a two-digit year
    ('대법원-85-누-565', seen in nb lists past the first page, #153)."""
    from .precedent_status import norm_year, parse_case_numbers
    no = str(row.get("사건번호") or "")
    keys = parse_case_numbers(no)
    court = str(row.get("법원명") or "").strip() or None
    if not keys:
        m = _DASHED_CASE_RE.match(no)
        if m:
            keys = [(norm_year(m.group(2)), m.group(3), int(m.group(4)))]
            court = court or m.group(1).strip()
    return keys, court


def judgment_kind(s: Any) -> tuple[Optional[str], bool]:
    """('판결'|'결정'|'명령'|None, en_banc) from '전원합의체 판결', '판결 : 확정', '결정'."""
    t = re.sub(r"\s*[:：].*$", "", str(s or ""))
    t = squash(t)
    base = next((k for k in ("판결", "결정", "명령") if t.endswith(k)), None)
    return base, "전원합의체" in t


class _LookupFailed(Exception):
    def __init__(self, resp: dict):
        super().__init__("prec lookup failed")
        self.resp = resp


def _judge_precedent(pi, ctx) -> dict:
    from .precedent_status import case_number_forms, lookup_scope_sentence, resolve_target
    once = ctx["once"]
    key = pi["key"]
    reasons: list = []
    flags: set = set()
    checks: dict = {}
    if key[1].startswith("헌"):
        return _unverif_result(["constitutional_court_case"], "unsupported", None,
                               "헌법재판소 사건번호는 이 도구가 판정하지 않습니다(detc_search 사용).", checks)
    unparsed: set = set()

    def match(row: dict) -> bool:
        keys, _ = row_case(row)
        if not keys:
            unparsed.add(str(row.get("판례일련번호") or "") or json.dumps(row, ensure_ascii=False, sort_keys=True))
        return key in keys

    def search(params: dict) -> dict:
        form = params["nb"]
        if set(params) == {"nb", "display"}:   # the first page: same memo key and request as before #153
            res = once(("nb", form), lambda: ctx["prec_lookup"](form))
        else:
            res = once(("nb", form, params["page"], params["sort"]),
                       lambda: ctx["prec_lookup"](form, display=params["display"], page=params["page"],
                                                  sort=params["sort"]))
        if res.get("status") != "ok":
            raise _LookupFailed(res)
        rows_ = res.get("rows") or []
        try:
            total = int(res.get("total"))
        except (TypeError, ValueError):
            total = len(rows_)            # no count given: the page is the whole list (as before #153)
        return {"total": total, "rows": rows_}

    # the nb search is a prefix match: past the first 20 rows the lookup reads up to 2 pages of 100 (#153),
    # each through once() (the call's time budget and rate-limit stop apply)
    try:
        _, lookup, exact = resolve_target(key, search, match, court=lambda r: row_case(r)[1] or "")
    except _LookupFailed as e:
        return _unverif_result([], unverifiable_reason(e.resp), e.resp, None, checks)
    rows = [(r, row_case(r)[1]) for r in exact] or None
    if rows is None:
        if unparsed:
            return _unverif_result([], "upstream_error", None,
                                   f"판례 색인 행 {len(unparsed)}건의 사건번호 형식을 해석하지 못했습니다.", checks)
        checks["index"] = {"found": False, "searched": case_number_forms(key)}
        scope = lookup_scope_sentence(lookup)
        if scope:
            # part of the prefix-matched list was not read: never a definitive not_found (#153)
            checks["index"].update(complete=False, lookup=lookup["forms"])
            return _unverif_result(["case_lookup_incomplete"], "unsupported", None,
                                   scope + ". 읽지 않은 행에 있을 수 있어 없다고 판정하지 않았습니다.", checks)
        return {"verdict": "not_found", "reasons": ["case_not_found"], "checks": checks, "source_text": None,
                "source_url": None, "hit": None}

    # several courts share one case number format (lower courts): use the cited court, else ambiguous
    courts = {norm_court(c) for _, c in rows}
    chosen = rows
    if pi["court"]:
        same = [(r, c) for r, c in rows if norm_court(c) == norm_court(pi["court"])]
        chosen = same or rows
    if len({norm_court(c) for _, c in chosen}) > 1:
        flags.add("ambiguous")
        _add(reasons, "multiple_courts")
        checks["candidates"] = [_hit(r, c) for r, c in chosen[:10]]
    row, court = sorted(chosen, key=lambda rc: (0 if rc[0].get("데이터출처명") in ("대법원", "법원도서관") else 1))[0]
    hit = _hit(row, court)
    checks["index"] = {"found": True, "same_case_rows": len(rows), "courts": sorted(x for x in courts if x)}

    if pi["court"]:
        ok = norm_court(pi["court"]) == norm_court(hit["court"])
        checks["court"] = {"quoted": pi["court"], "actual": hit["court"], "match": ok}
        if not ok:
            flags.add("mismatch")
            _add(reasons, "court_mismatch")
    if pi["decision_date"]:
        ok = pi["decision_date"] == hit["decision_date"]
        checks["decision_date"] = {"quoted": pi["decision_date"], "actual": hit["decision_date"], "match": ok}
        if not ok:
            flags.add("mismatch")
            _add(reasons, "date_mismatch")
    if pi["judgment_type"]:
        qb, qe = judgment_kind(pi["judgment_type"])
        ab, ae = judgment_kind(hit["judgment_type"])
        if ab is None and not ae:
            checks["judgment_type"] = {"quoted": pi["judgment_type"], "actual": hit["judgment_type"], "match": None}
            _add(reasons, "type_not_provided")
        else:
            ok = (qb is None or qb == ab) and (not qe or ae)
            checks["judgment_type"] = {"quoted": pi["judgment_type"], "actual": hit["judgment_type"], "match": ok}
            if not ok:
                flags.add("mismatch")
                _add(reasons, "type_mismatch")
            elif ae and not qe:
                _add(reasons, "en_banc_not_stated")   # info only: "판결" cited for a 전원합의체 판결
    if pi["co_keys"]:
        checks["joined_case_numbers"] = [f"{k[0] % 100:02d}{k[1]}{k[2]}" if k[0] < 2000 else f"{k[0]}{k[1]}{k[2]}"
                                         for k in pi["co_keys"]]

    source_text = None
    pid = hit["precedent_id"]
    if pid:
        try:
            body = once(("prec_body", pid), lambda: ctx["prec_body"](pid))
        except _RateLimited:
            body = {"status": "error", "error_code": ErrorCode.UPSTREAM_ERROR, "upstream_status": 429}
        except _BudgetExhausted:
            body = {"status": "error", "error_code": ErrorCode.TIMEOUT}
        if body.get("status") == "ok":
            fields = _prec_fields(body.get("raw_content", ""))
            txt = fields.get("판결요지") or fields.get("판시사항") or ""
            txt = re.sub(r"<br\s*/?>", "\n", txt)
            txt = re.sub(r"<[^>]+>", "", txt)
            source_text = _bounded(txt) or None
            checks["body"] = {"available": bool(fields), "field": "holding_summary" if fields.get("판결요지") else "holding_points"}
        elif body.get("error_code") == ErrorCode.NOT_FOUND:
            checks["body"] = {"available": False, "unverifiable_reason": "not_provided"}
        else:
            checks["body"] = {"available": None, "unverifiable_reason": unverifiable_reason(body)}

    def complete(run_check: bool) -> dict:
        """Runs prec_status, deferred to phase 2 like the 헌재 check."""
        failed_check = None
        overruled = None
        if run_check:
            if norm_court(hit["court"]) != "대법원":
                overruled = {"status": "not_applicable", "note": "판례 변경(전원합의체)은 대법원 판결만 확인합니다."}
            else:
                try:
                    st = once(("prec_status", pid), lambda: ctx["prec_status"](pid))
                except _RateLimited:
                    st = {"status": "error", "error_code": ErrorCode.UPSTREAM_ERROR, "upstream_status": 429}
                except _BudgetExhausted:
                    st = {"status": "error", "error_code": ErrorCode.TIMEOUT}
                except ValueError as e:   # run_prec_status could not read the case number
                    st = {"status": "error", "error_code": ErrorCode.UPSTREAM_ERROR, "message": str(e)}
                overruled = _summarize_overruling(st)
                if s_err := (overruled.get("status") == "error"):
                    # a live failure must not hide a dataset edge (#98): local lookup by the hit's case number
                    from . import overrule_graph
                    from .precedent_status import parse_target
                    try:
                        _k, _co = parse_target(hit["case_number"])
                        _ds = overrule_graph.dataset_check([_k, *_co], None)
                    except ValueError:
                        _ds = None
                    if _ds is not None:
                        overruled["dataset_check"] = _ds
                s = overruled.get("status")
                if s == "overruled_found":
                    flags.add("overruled")
                    _add(reasons, "overruled")
                elif s == "possible_overruling_needs_review":
                    flags.add("ambiguous")
                    _add(reasons, "overruling_possible")
                elif s == "incomplete_search":
                    flags.add("ambiguous")
                    _add(reasons, "overruling_incomplete")
                elif s == "error":
                    _add(reasons, "overruling_unchecked")
                    failed_check = overruled.get("unverifiable_reason") or "upstream_error"
                if s != "error" and any((c or {}).get("generic_change")
                                        for c in st.get("cited_without_change_marker") or ()):
                    # #146: a read 전원합의체 decision declares "…판결들은 … 변경하기로 한다" without naming a case;
                    # the prec_status statement asks to check it. Reason only: the verdict is unchanged.
                    _add(reasons, "overruling_generic_declaration")
                ds_status = (overruled.get("dataset_check") or {}).get("status")
                if ds_status == "dataset_only" and s != "overruled_found":
                    # the dataset alone never concludes "overruled": it only turns a clean/unfinished scan into 확인 필요
                    # (a failed live check stays "unverifiable": the reason and edge are added, nothing is weakened)
                    if not s_err:
                        flags.add("ambiguous")
                    _add(reasons, "dataset_overruled_live_unconfirmed")
                elif (s != "overruled_found" and (_dsc := overruled.get("dataset_check") or {}).get("needs_check_edges")
                      and not any(e.get("status") == "verified" for e in _dsc.get("edges") or ())):
                    # single_source/manual edges and no verified one (#132), also next to a conflict edge (review M2):
                    # 확인 필요 at most, never "overruled"
                    if not s_err:
                        flags.add("ambiguous")
                    _add(reasons, "dataset_unverified_edge")
                elif ds_status == "agrees" and s == "overruled_found":
                    _add(reasons, "dataset_corroborates_overruling")
                elif ds_status == "agrees_different_overruling" and s == "overruled_found":
                    _add(reasons, "dataset_names_different_overruling")   # verdict stays overruled (live evidence)

        out = {"verdict": decide(flags, _PREC_ORDER), "reasons": reasons, "checks": checks,
               "source_text": source_text, "source_url": PREC_URL.format(pid) if pid else None, "hit": hit}
        if overruled is not None:
            out["overruled"] = overruled
        if out["verdict"] == "verified" and failed_check:
            out["verdict"] = "unverifiable"
            out["unverifiable"] = _unverifiable(failed_check, message="요청한 판례 변경 확인이 실패해 판정할 수 없습니다.")
        return out

    if ctx["check_overruling"] and pid and norm_court(hit["court"]) == "대법원":
        return {"_deferred": lambda: complete(True)}
    return complete(bool(ctx["check_overruling"] and pid))


def _hit(row: dict, court: Optional[str] = None) -> dict:
    from .precedent_status import normalize_date
    return {"case_number": row.get("사건번호", ""), "court": court or row.get("법원명", "") or "",
            "decision_date": normalize_date(row.get("선고일자")), "judgment_type": row.get("판결유형", ""),
            "precedent_id": str(row.get("판례일련번호", "") or ""), "case_name": row.get("사건명", "")}


def _prec_fields(raw: str) -> dict:
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    root = next(iter(data.values())) if isinstance(data, dict) and data else None
    return root if isinstance(root, dict) else {}


def _summarize_overruling(st: dict) -> dict:
    if st.get("status") != "ok":
        return {"status": "error", "unverifiable_reason": unverifiable_reason(st), "error_code": st.get("error_code")}
    out = {"status": st.get("overruling_status"), "statement": st.get("statement")}
    ev = st.get("evidence") or []
    if ev:
        src = ev[0].get("source") or {}
        out["overruled_by"] = {"case_number": src.get("case_number"), "decision_date": src.get("decision_date"),
                               "court": src.get("court"), "precedent_id": str(src.get("id") or ""),
                               "judgment_type": src.get("decision_type")}
        out["evidence"] = {"kind": ev[0].get("evidence"), "quote": ev[0].get("quote"),
                           "confidence": ev[0].get("confidence")}
    if st.get("dataset_check") is not None:   # secondary local evidence (#98); key absent unless LEXLINK_OVERRULE_GRAPH is usable
        out["dataset_check"] = st["dataset_check"]
    leads = st.get("leads") or []
    if leads and not ev:
        src = leads[0].get("source") or {}
        out["lead"] = {"case_number": src.get("case_number"), "decision_date": src.get("decision_date"),
                       "precedent_id": str(src.get("id") or "")}
    return out
