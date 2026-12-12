"""
Parameter validation functions for law.go.kr API parameters.

This module provides validation for date ranges to ensure they meet
the API's format requirements before sending requests upstream.
"""

import json
import re
from typing import Optional, Union


_FULLWIDTH_DIGITS = {ord("０") + i: str(i) for i in range(10)}


def fold_fullwidth_digits(value) -> str:
    """Trimmed text with the full-width digits ０-９ folded to ASCII (nothing else is folded).

    Shared by normalize_jo, normalize_jo_code and validate_date_range; Arabic-Indic and other
    Unicode digits stay as they are and fail the [0-9] checks."""
    return ("" if value is None else str(value)).translate(_FULLWIDTH_DIGITS).strip()


def validate_date_range(date_range: str, param_name: str) -> str:
    """
    Validate date range format (YYYYMMDD~YYYYMMDD).

    The law.go.kr API expects date ranges in the format YYYYMMDD~YYYYMMDD
    with no spaces and a tilde separator.

    Args:
        date_range: Date range string (e.g., "20240101~20241231")
        param_name: Parameter name for error message (e.g., "ef_yd")

    Raises:
        ValueError: If format is invalid

    Examples:
        >>> validate_date_range("20240101~20241231", "ef_yd")  # Valid
        >>> validate_date_range("2024-01-01~2024-12-31", "ef_yd")  # Invalid
        ValueError: ef_yd must be in format YYYYMMDD~YYYYMMDD, got: 2024-01-01~2024-12-31
    """
    pattern = r"^[0-9]{8}~[0-9]{8}$"
    original = date_range
    date_range = fold_fullwidth_digits(date_range)

    if not re.match(pattern, date_range):
        raise ValueError(
            f"{param_name} must be in format YYYYMMDD~YYYYMMDD "
            f"(e.g., '20240101~20241231'), got: {original}"
        )

    # Additional validation: check start <= end
    start_str, end_str = date_range.split("~")
    start_date = int(start_str)
    end_date = int(end_str)

    if start_date > end_date:
        raise ValueError(
            f"{param_name} start date must be <= end date, "
            f"got: {start_str} > {end_str}"
        )
    return date_range


def require_text(value, param_name: str) -> str:
    """Return ``value`` stripped; raise ValueError when it is None, not text or blank.

    The upstream answers an empty query with an arbitrary default hit (or a huge
    unfiltered result), which a caller would read as a real answer, so tools whose
    query is required refuse it before any upstream call.
    """
    if value is None or not isinstance(value, str) or not value.strip():
        raise ValueError(
            f"{param_name} must be a non-empty string (got {value!r}). "
            f"{param_name}은(는) 비어 있지 않은 문자열이어야 합니다."
        )
    return value.strip()


def reject_blank(value, param_name: str):
    """Pass ``value`` through; raise ValueError when it is a blank string (None stays None).

    For list tools whose query defaults to "*": an explicitly empty query is not "list
    everything", it is a missing search term.
    """
    if value is not None:
        return require_text(value, param_name)
    return value


def format_article_number(article: int, branch: int = 0) -> str:
    """
    Format article number for law.go.kr API (XXXXXX format).

    Korean legal document structure:
    - 조 (Jo) = Article (main structural unit)
    - 가지조문 = Branch article (e.g., 제15조의2 = Article 15-2)

    The API uses 6-digit format XXXXXX where:
    - First 4 digits = Main article number (zero-padded, 0001-9999)
    - Last 2 digits = Branch article suffix (00 for main, 01-99 for branches)

    Args:
        article: Main article number (1-9999)
        branch: Branch article number (0-99), where:
                - 0 = Main article (조)
                - 1+ = Branch articles (조의1, 조의2, etc.)

    Returns:
        Formatted 6-digit string for the jo parameter

    Raises:
        ValueError: If article or branch number is out of valid range

    Examples:
        >>> format_article_number(2)      # 제2조 (Article 2)
        '000200'
        >>> format_article_number(20)     # 제20조 (Article 20)
        '002000'
        >>> format_article_number(15, 2)  # 제15조의2 (Article 15-2, branch)
        '001502'
        >>> format_article_number(15, 3)  # 제15조의3 (Article 15-3, branch)
        '001503'
        >>> format_article_number(100)    # 제100조 (Article 100)
        '010000'
    """
    if not (1 <= article <= 9999):
        raise ValueError(f"Article number must be 1-9999, got: {article}")
    if not (0 <= branch <= 99):
        raise ValueError(f"Branch number must be 0-99, got: {branch}")

    return f"{article:04d}{branch:02d}"


# ---------------------------------------------------------------------------
# jo (article number) input normalization
# ---------------------------------------------------------------------------

JO_FORMAT_HINTS = [
    "조문 번호는 6자리 코드(앞 4자리 조번호 + 뒤 2자리 가지번호)로 전달됩니다. 예: 제35조 → 003500, 제35조의5 → 003505",
    "다음 형식은 자동 변환됩니다: 35, '35', '35의5', '제35조의5', '35-5', '(35,5)', '003505'",
    "Article codes are 6 digits: 4-digit article + 2-digit branch (제35조의5 → 003505)",
]


class JoFormatError(ValueError):
    """Raised when a jo (article number) value cannot be normalized."""

    def __init__(self, message: str, hints: Optional[list[str]] = None):
        super().__init__(message)
        self.hints = hints if hints is not None else list(JO_FORMAT_HINTS)


# 제35조의5 / 35조의5 / 35의5 / 35조 / 35 (optional whitespace, full-width-free)
_JO_KOREAN_RE = re.compile(
    r"^제?\s*([0-9]{1,4})\s*조?\s*(?:의\s*([0-9]{1,2}))?$"
)
# 35-5, 35_5, 35.5, 35/5, 35:5, 35,5, (35,5), [35, 5]
_JO_SEPARATED_RE = re.compile(
    r"^[\(\[]?\s*([0-9]{1,4})\s*[-_./:,]\s*([0-9]{1,2})\s*[\)\]]?$"
)


def normalize_jo(value: Union[str, int, None]) -> Optional[str]:
    """
    Normalize a user-supplied article number to the 6-digit law.go.kr JO code.

    Accepted forms (all → "003505" unless noted):
        35              → "003500"   (int or str: main article)
        "35의5"         → "003505"
        "제35조의5"     → "003505"
        "제35조"        → "003500"
        "35-5", "35,5", "(35,5)", "35.5" → "003505"
        "003505"        → "003505"   (already a 6-digit code: passed through)
        "0035"          → "003500"   (1-4 digit string: treated as article number)

    Returns None for None / empty input (meaning "no jo filter").

    Raises:
        JoFormatError: if the value is not a recognizable article reference
                       (carries `.hints` for the structured error response).
    """
    if value is None:
        return None

    text = fold_fullwidth_digits(value)
    if text == "":
        return None

    # Normalize full-width digits (above) and punctuation that LLMs or copy-paste may produce
    text = text.translate(str.maketrans("（）～－", "()~-"))
    text = re.sub(r"\s+", " ", text)

    # Exactly 6 digits: already the upstream code
    if re.fullmatch(r"[0-9]{6}", text):
        article, branch = int(text[:4]), int(text[4:])
        if article < 1:
            raise JoFormatError(
                f"jo 6자리 코드의 조번호(앞 4자리)가 0입니다: {text}"
            )
        return text

    # 5 digits is ambiguous (e.g. "35505" could be 355의5 or 35의50) — reject
    if re.fullmatch(r"[0-9]{5}", text):
        raise JoFormatError(
            f"jo 값 '{text}'은(는) 5자리여서 해석이 모호합니다. 6자리 코드(예: 003505) 또는 '35의5' 형식으로 전달하세요."
        )

    m = _JO_KOREAN_RE.fullmatch(text) or _JO_SEPARATED_RE.fullmatch(text)
    if not m:
        raise JoFormatError(
            f"jo 값 '{text}'을(를) 조문 번호로 해석할 수 없습니다. "
            f"Could not parse '{text}' as an article number."
        )

    article = int(m.group(1))
    branch = int(m.group(2)) if m.group(2) is not None else 0

    try:
        return format_article_number(article, branch)
    except ValueError as e:
        raise JoFormatError(f"jo 값 '{text}' 범위 오류: {e}") from e


def describe_jo(code: str) -> str:
    """Render a 6-digit JO code as human-readable Korean (003505 → 제35조의5)."""
    if not code or not re.fullmatch(r"[0-9]{6}", code):
        return str(code)
    article, branch = int(code[:4]), int(code[4:])
    return f"제{article}조의{branch}" if branch else f"제{article}조"


def jo_alternative_codes(code: str) -> list:
    """Plausible intended 6-digit codes when a 6-digit jo decoded to a missing article.

    Conservative: only the "article number mis-padded" mistakes seen in practice.
    "005680" decodes to 제56조의80 but was meant as 제568조 (056800). Candidates
    differ from the decoded reading and have at most 2 entries; the caller must
    check that a candidate article actually exists before suggesting it.
    """
    if not code or not re.fullmatch(r"[0-9]{6}", code):
        return []
    article, branch = int(code[:4]), int(code[4:])
    out: list = []

    def add(art: int) -> None:
        if 1 <= art <= 9999:
            cand = f"{art:04d}00"
            if cand != code and cand not in out:
                out.append(cand)

    if branch and code[5] == "0":        # 005680 -> 00568 -> 568
        add(int(code[:5]))
    return out[:2]


# Matches a real article element (<조문>, <조문 id=...>, <조문단위>), but NOT
# 기본정보 fields such as <조문시행일자문자열> / <조문별시행일자>.
_XML_ARTICLE_RE = re.compile(r"<조문(?:단위)?(?:\s[^>]*)?>")


def response_has_article(raw_content: Optional[str], response_type: str) -> bool:
    """
    Check whether a lawService (law/eflaw/lawjosub/eflawjosub) body contains
    article content.

    law.go.kr returns HTTP 200 and only `기본정보` (or `{}`) when the requested
    JO does not exist, so a successful HTTP call does not imply the article exists.

    Args:
        raw_content: Response body
        response_type: "JSON", "XML" or "HTML" (HTML is assumed to be present)
    """
    if not raw_content or not raw_content.strip():
        return False

    rtype = (response_type or "").upper()

    if rtype == "JSON":
        try:
            data = json.loads(raw_content)
        except ValueError:
            return False
        return _json_has_article(data)

    if rtype == "XML":
        return bool(_XML_ARTICLE_RE.search(raw_content))

    # HTML (or unknown): cannot judge structurally — treat as present
    return True


def _json_has_article(node, depth: int = 0) -> bool:
    """Recursively look for a non-empty 조문 / 조문단위 key (max depth 3)."""
    if depth > 3 or not isinstance(node, dict):
        return False
    for key in ("조문", "조문단위"):
        val = node.get(key)
        if val not in (None, "", [], {}):
            return True
    return any(_json_has_article(v, depth + 1) for v in node.values() if isinstance(v, dict))


def extract_law_name(raw_content: Optional[str], response_type: str) -> Optional[str]:
    """Best-effort extraction of 법령명_한글 from a lawService body (for error context)."""
    if not raw_content:
        return None
    m = re.search(r"법령명_한글[\"']?\s*[:>]\s*(?:<!\[CDATA\[)?\s*[\"']?([^\"'<\]]+)", raw_content)
    return m.group(1).strip() if m else None


# ==================== 항 / 호 / 목 (paragraph / item / sub-item) ====================
#
# Measured live against lawService.do (target=lawjosub / eflawjosub, 2026-12-12):
#   * HANG / HO are 6 digits like JO: 4-digit number + 2-digit branch (HO=000600 = 제6호,
#     HO=000202 = 제2호의2, HANG=000200 = 제2항). Anything else (HO=6, "2의2", 8-digit, "②")
#     is NOT an error upstream: the filter is silently ignored and the WHOLE article comes back
#     (or {} for "②"), so a wrongly formatted filter looks like a success.
#   * A unit that does not exist (제840조 제9호, 제7조 제9항) is also ignored the same way.
#   * MOK is one Hangul syllable ("나"), sent once-percent-encoded; "나목" or a double-encoded
#     value is ignored. MOK only works together with the 호 (and 항 when the article has 항).
#   * HO without HANG is ignored when the article has numbered 항 (whole article returned).

UNIT_FORMAT_HINTS = [
    "항·호·목은 번호 그대로 전달하세요: hang=2 (또는 '2', '2항', '제2항', '②'), ho=6 (또는 '6호', '제6호', '2의2', '제2호의2'), mok='가' (또는 '가목', '가.')",
    "6자리 코드(예: 000200 = 제2항, 000202 = 제2호의2)도 받지만 번호 그대로 쓰는 것을 권합니다",
    "Pass paragraph/item/sub-item as plain numbers: hang=2 / '제2항' / '②', ho=6 / '제6호' / '2의2', mok='가' / '가목'; the 6-digit code (000200) is also accepted",
]

_CIRCLED = {}
for _i in range(20):
    _CIRCLED[chr(0x2460 + _i)] = _i + 1            # ①-⑳
for _i in range(15):
    _CIRCLED[chr(0x3251 + _i)] = 21 + _i           # ㉑-㉟
for _i in range(15):
    _CIRCLED[chr(0x32B1 + _i)] = 36 + _i           # ㊱-㊿


class UnitFormatError(ValueError):
    """Raised when a hang / ho / mok value cannot be normalized."""

    def __init__(self, message: str, hints: Optional[list[str]] = None):
        super().__init__(message)
        self.hints = hints if hints is not None else list(UNIT_FORMAT_HINTS)


def _unit_regexes(suffix: str):
    main = re.compile(
        rf"^제?\s*([0-9]{{1,4}})\s*{suffix}?\s*(?:의\s*([0-9]{{1,2}})\s*{suffix}?)?\s*\.?$"
    )
    sep = re.compile(r"^([0-9]{1,4})\s*[-_/:,]\s*([0-9]{1,2})$")
    return main, sep


_HANG_RES = _unit_regexes("항")
_HO_RES = _unit_regexes("호")


def _normalize_numbered_unit(value, name: str, suffix: str, regexes) -> Optional[str]:
    if value is None or isinstance(value, bool):
        if isinstance(value, bool):
            raise UnitFormatError(f"{name} 값 '{value}'을(를) 번호로 해석할 수 없습니다.")
        return None
    text = fold_fullwidth_digits(value)
    text = text.translate(str.maketrans("（）－", "()-"))
    text = re.sub(r"\s+", " ", text).strip()
    if text == "":
        return None
    circ = re.sub(rf"\s*{suffix}$", "", re.sub(r"^제\s*", "", text))
    if len(circ) == 1 and circ in _CIRCLED:
        number, branch = _CIRCLED[circ], 0
    elif re.fullmatch(r"[0-9]{6}", text):
        number, branch = int(text[:4]), int(text[4:])
        if number < 1:
            raise UnitFormatError(f"{name} 6자리 코드의 번호(앞 4자리)가 0입니다: {text}")
        return text
    elif re.fullmatch(r"[0-9]{5}", text):
        raise UnitFormatError(
            f"{name} 값 '{text}'은(는) 5자리여서 해석이 모호합니다. 번호 그대로({name}=2) 또는 6자리 코드(000200)로 전달하세요."
        )
    else:
        text = text.strip("()[] ")
        m = regexes[0].fullmatch(text) or regexes[1].fullmatch(text)
        if not m:
            raise UnitFormatError(
                f"{name} 값 '{text}'을(를) {suffix} 번호로 해석할 수 없습니다. "
                f"Could not parse '{text}' as a {name} number."
            )
        number = int(m.group(1))
        branch = int(m.group(2)) if m.group(2) is not None else 0
    if number < 1 or number > 9999 or branch > 99:
        raise UnitFormatError(f"{name} 값 범위 오류: 번호 {number}, 가지번호 {branch}")
    return f"{number:04d}{branch:02d}"


def normalize_hang(value) -> Optional[str]:
    """Normalize a paragraph (항) reference to the upstream 6-digit HANG code.

    1, "1", "1항", "제1항", "①"-"㊿", "2의2", "000100" -> "000100" / "000202" ..."""
    return _normalize_numbered_unit(value, "hang", "항", _HANG_RES)


def normalize_ho(value) -> Optional[str]:
    """Normalize an item (호) reference to the upstream 6-digit HO code.

    6, "6", "6호", "제6호", "2의2", "제2호의2", "000600" -> "000600"; 제2호의2 -> "000202"."""
    return _normalize_numbered_unit(value, "ho", "호", _HO_RES)


def normalize_mok(value) -> Optional[str]:
    """Normalize a sub-item (목) reference to the single Hangul syllable upstream expects.

    "가", "가목", "가.", "제가목", "(가)" -> "가". A once-percent-encoded value is decoded."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, str):
        raise UnitFormatError(f"mok 값 '{value}'을(를) 목으로 해석할 수 없습니다.")
    from urllib.parse import unquote
    text = unquote(value.strip()) if "%" in value else value.strip()
    text = re.sub(r"\s+", "", text)
    if text == "":
        return None
    m = re.fullmatch(r"제?[(（]?([가-힣])[)）]?(?:목)?\.?", text)
    if not m:
        raise UnitFormatError(
            f"mok 값 '{value}'을(를) 목으로 해석할 수 없습니다(가, 나, 다 ... 한 글자). "
            f"Could not parse '{value}' as a sub-item letter."
        )
    return m.group(1)


def describe_unit(hang: Optional[str], ho: Optional[str], mok: Optional[str]) -> str:
    """Korean label of the requested unit from normalized codes ('제1항 제2호의2 가목')."""
    parts = []
    if hang:
        n, b = int(hang[:4]), int(hang[4:])
        parts.append(f"제{n}항" + (f"의{b}" if b else ""))
    if ho:
        n, b = int(ho[:4]), int(ho[4:])
        parts.append(f"제{n}호" + (f"의{b}" if b else ""))
    if mok:
        parts.append(f"{mok}목")
    return " ".join(parts)


def _as_list(v) -> list:
    if v is None or v == "":
        return []
    return v if isinstance(v, list) else [v]


def _xml_to_obj(el):
    """Element -> dict like the JSON payload (repeated tags become lists, leaves become text)."""
    children = list(el)
    if not children:
        return (el.text or "").strip()
    out: dict = {}
    for ch in children:
        val = _xml_to_obj(ch)
        if ch.tag in out:
            if not isinstance(out[ch.tag], list):
                out[ch.tag] = [out[ch.tag]]
            out[ch.tag].append(val)
        else:
            out[ch.tag] = val
    return out


def _find_units(node, depth: int = 0) -> list:
    if depth > 4 or not isinstance(node, dict):
        return []
    out = []
    for key in ("조문단위", "조문"):
        for u in _as_list(node.get(key)):
            if isinstance(u, dict):
                if key == "조문" and "조문단위" in u:
                    out.extend(_find_units(u, depth + 1))
                else:
                    out.append(u)
    if out:
        return out
    for v in node.values():
        if isinstance(v, dict):
            out.extend(_find_units(v, depth + 1))
    return out


_ORDINAL_RE = re.compile(r"^\s*([0-9]+)(?:\s*의\s*([0-9]+))?")
_BRANCH_RE = re.compile(r"의\s*([0-9]+)")


def _number_label(raw, branch=None):
    """(number, branch) from a 항번호/호번호 label ('② ', '②의2', '2의2. ', '6. '), or None."""
    if raw is None:
        return None
    text = fold_fullwidth_digits(raw).strip()
    if text and text[0] in _CIRCLED:
        m = _BRANCH_RE.match(text[1:].strip())
        return (_CIRCLED[text[0]], int(m.group(1)) if m else 0)
    m = _ORDINAL_RE.match(text)
    if not m:
        return None
    b = int(m.group(2)) if m.group(2) else (int(branch) if str(branch or "").isdigit() else 0)
    return (int(m.group(1)), b)


def _code_num(code: str):
    return (int(code[:4]), int(code[4:]))


def _matches(items: list, code: str, label_key: str, branch_key: Optional[str] = None) -> list:
    want = _code_num(code)
    return [i for i in items if isinstance(i, dict)
            and _number_label(i.get(label_key), i.get(branch_key) if branch_key else None) == want]


def select_article_unit(raw_content: Optional[str], response_type: str,
                        hang: Optional[str], ho: Optional[str], mok: Optional[str]):
    """Check (and if needed narrow) a josub body to the requested 항 / 호 / 목.

    law.go.kr sometimes ignores HANG/HO/MOK (unknown value, 항 ②-④ with a 목, ...) and returns
    the whole article with status ok. The requested unit is therefore located in the returned
    structure and, when upstream did not narrow it, the body is narrowed here.

    Returns (state, new_raw, missing_level):
        ("ok", None, None)         upstream already returned exactly the requested unit, or the
                                   body cannot be judged (HTML, unparsable, no article)
        ("filtered", raw, None)    unit found in a wider body; raw = JSON narrowed to it
        ("unfiltered", None, None) unit found but the body is XML (not narrowed locally)
        ("missing", None, level)   level ("hang" | "ho" | "mok") is absent from the article
        ("ambiguous", [항 labels], "ho")  the 호 exists under several 항 and no hang was given
    """
    if not (hang or ho or mok):
        return ("ok", None, None)
    rtype = (response_type or "").upper()
    is_xml = rtype == "XML"
    try:
        if rtype == "JSON":
            data = json.loads(raw_content or "")
        elif is_xml:
            import xml.etree.ElementTree as ET
            root = ET.fromstring(raw_content or "")
            data = {root.tag: _xml_to_obj(root)}
        else:
            return ("ok", None, None)
    except Exception:
        return ("ok", None, None)
    units = _find_units(data) if isinstance(data, dict) else []
    if not units:
        return ("ok", None, None)  # no article at all: the ARTICLE_NOT_FOUND check owns that

    # (unit, 항) pairs; 호 sitting directly on a 조문단위 get a None 항
    pairs = [(u, h) for u in units for h in _as_list(u.get("항")) if isinstance(h, dict)]
    direct = [(u, None) for u in units if _as_list(u.get("호"))]
    narrowed = True  # becomes False when any level held more than the requested element

    sel_pairs = pairs
    if hang:
        hit = [p for p in pairs if p[1] in _matches([p[1]], hang, "항번호")]
        if not hit and len(pairs) == 1 and _number_label(pairs[0][1].get("항번호")) is None and _code_num(hang) == (1, 0):
            hit = pairs   # a lone unnumbered 항 is the article's 제1항
        if not hit and not pairs and _code_num(hang) == (1, 0):
            # an article without any 항 (제750조 ...) is its own 제1항
            body = [u for u in units if str(u.get("조문내용") or "").strip() and "항" not in u]
            if len(body) == 1:
                hit = [(body[0], None)]
        if not hit:
            return ("missing", None, "hang")
        narrowed = narrowed and len(pairs) <= 1
        sel_pairs = hit[:1]
    elif ho:
        sel_pairs = pairs + direct
        narrowed = narrowed and len(pairs) <= 1

    sel = None  # (unit, 항|None, 호|None)
    if ho:
        cands = []
        for u, h in sel_pairs:
            holder = h if h is not None else u
            hos = _as_list(holder.get("호"))
            for x in _matches(hos, ho, "호번호", "호가지번호"):
                cands.append((u, h, x, len(hos)))
        if len(cands) > 1 and not hang:
            labels = []
            for _u, h, _x, _n in cands:
                lab = str((h or {}).get("항번호") or "").strip()
                labels.append(lab or "(번호 없음)")
            return ("ambiguous", labels, "ho")   # same 호 under several 항: caller must pass hang
        if len(cands) != 1:
            return ("missing", None, "ho")
        u, h, x, n = cands[0]
        narrowed = narrowed and n == 1
        sel = (u, h, x)
        if mok:
            moks = _as_list(x.get("목"))
            hit = [m for m in moks if isinstance(m, dict)
                   and fold_fullwidth_digits(m.get("목번호")).strip().rstrip(".").strip() == mok]
            if not hit:
                return ("missing", None, "mok")
            narrowed = narrowed and len(moks) == 1
            sel = (u, h, {**x, "목": hit[0]})
    elif hang:
        sel = (sel_pairs[0][0], sel_pairs[0][1], None)

    if narrowed:
        return ("ok", None, None)
    if is_xml:
        return ("unfiltered", None, None)

    u, h, x = sel
    new_u = dict(u)
    if h is not None:
        new_h = dict(h)
        if x is not None:
            new_h["호"] = x
        new_u["항"] = new_h
    elif x is not None:
        new_u["호"] = x
    keep = [dict(k) for k in units if "항" not in k and "호" not in k]
    new_units = keep + [new_u]
    out = _replace_units(data, new_units)
    return ("filtered", json.dumps(out, ensure_ascii=False), None)


def _replace_units(node, new_units, depth: int = 0):
    """Copy of the payload with its 조문단위 list replaced (same nesting as the original)."""
    if depth > 4 or not isinstance(node, dict):
        return node
    out = {}
    for k, v in node.items():
        if k == "조문단위":
            out[k] = new_units if len(new_units) > 1 else new_units[0]
        elif isinstance(v, dict):
            out[k] = _replace_units(v, new_units, depth + 1)
        else:
            out[k] = v
    return out
