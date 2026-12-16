"""article_penalties (issue #96): which 벌칙·과태료 provisions of the same law point at one article, and
the matching rows of the 시행령 별표 "과태료의 부과기준".

Pure functions over parsed lawService bodies (no network). Everything here is conservative:

* an article reference matches only the very same 조 and 가지조문 (제14조 != 제14조의2); a
  "제A조부터 제B조까지" range includes the 가지조문 between its ends; 「다른 법」 quotes are masked;
* penalty kinds and maxima are read from the clause wording and are LexLink-computed fields next to the
  untouched clause text;
* a 별표 table is turned into rows only when every data line has the same number of cells as the table's
  columns; otherwise the caller gets no rows (never guessed ones) and links the 별표 instead.
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterator, Optional

from .article_text import _as_list, article_label, find_article_units
from .as_of import _mask_quoted_laws

LAW_GO_KR = "https://www.law.go.kr"

# ---------------------------------------------------------------------------
# article references
# ---------------------------------------------------------------------------

_TOKEN_RE = re.compile(r"제(\d+)조(?:의(\d+))?")
# the part after a 제N조: 항/호/목 qualifiers ("제52조제2항제1호")
_QUAL_RE = re.compile(r"(?:제\d+항(?:의\d+)?)?(?:제\d+호(?:의\d+)?)?(?:제\d+목)?")
_RANGE_TAIL_RE = re.compile(r"\s*(?:부터|내지|~)\s*제(\d+)조(?:의(\d+))?")
_OTHER_LAW_PREFIX_RE = re.compile(r"(?:시행령|시행규칙|같은\s*법|같은\s*영|같은\s*규칙|대통령령)\s*$")
_AMEND_TAG_RE = re.compile(r"<[^<>]*\d{4}\s*\.\s*\d{1,2}\s*\.\s*\d{1,2}[^<>]*>")


def _iter_refs(text: str) -> Iterator[dict]:
    """Article references of ``text`` (already masked): {start, end, lo, hi, ref, other_law}. ``lo``/``hi``
    are (조, 가지) tuples; a single reference has lo == hi, a range covers lo..hi inclusive (so the
    가지조문 in between belong to it)."""
    pos = 0
    for m in _TOKEN_RE.finditer(text):
        if m.start() < pos:
            continue   # the end of a range, already consumed
        lo = (int(m.group(1)), int(m.group(2) or 0))
        q = _QUAL_RE.match(text, m.end())
        end = q.end() if q else m.end()
        hi = lo
        rt = _RANGE_TAIL_RE.match(text, end)
        if rt:
            hi = max(lo, (int(rt.group(1)), int(rt.group(2) or 0)))
            end = rt.end()
        pos = end
        yield {"start": m.start(), "end": end, "lo": lo, "hi": hi, "ref": text[m.start():end],
               "other_law": bool(_OTHER_LAW_PREFIX_RE.search(text[max(0, m.start() - 12):m.start()]))}


def _prep(text: str) -> str:
    return _mask_quoted_laws(_AMEND_TAG_RE.sub(" ", text))


def _role(masked: str, start: int) -> str:
    """How a reference stands in its sentence: "direct" (the duty or act the clause punishes), or, inside a
    parenthesis, "applied_mutatis_mutandis" (…준용되는 경우를 포함한다), "exception" (…제외한다) or "descriptor"
    (a parenthesis that describes the person or act)."""
    i, depth = start - 1, 0
    while i >= 0:
        ch = masked[i]
        if ch == ")":
            depth += 1
        elif ch == "(":
            if depth == 0:
                break
            depth -= 1
        i -= 1
    if i < 0:
        return "direct"
    j, depth = start, 0
    while j < len(masked):
        if masked[j] == "(":
            depth += 1
        elif masked[j] == ")":
            if depth == 0:
                break
            depth -= 1
        j += 1
    group = masked[i:j + 1]
    if "준용" in group:
        return "applied_mutatis_mutandis"
    return "exception" if "제외" in group else "descriptor"


_ACCORDING_RE = re.compile(r"\s*(?:각\s*호)?\s*(?:에\s*따른|에\s*따라|에\s*의한|에\s*해당하는|에\s*규정된|에서\s*정한|으로\s*정한)")
_LIST_TAIL_RE = re.compile(r"(?:\s*(?:,|ㆍ|·|및|또는|와|과)\s*제\d+[조항호](?:의\d+)?(?:제\d+[항호목])*)*")
_DUTY_RE = re.compile(
    r"위반|이행하지|응하지|따르지|하지\s*(?:아니|않|못)|아니한|않은|않고|못한|거부|불응|준수|지키지|누설|거짓|"
    r"받지\s*(?:아니|않)|(?:직무\s*)?정지\s*기간|갖추지|게을리|행위를\s*한|부정한\s*방법|취소된|정지기간|넘어서|목적\s*외|위조|변조|조작|침해|"
    r"방해|기피|계속한|은폐|부실한|허위|속여|속이|손상|훼손|제거|누락|발급|유포|영위|계속\s*그|함부로|기재")
# before the reference: wording that already makes the whole clause an act ("부정한 방법으로 제12조에 따른 인가를 받은 자")
_DUTY_BEFORE_RE = re.compile(r"부정한\s*방법|거짓이나|거짓으로|거짓의\s*기재|속임|위계|정당한\s*(?:사유|이유)\s*없이|무단으로|허위")
# "제N조에 따른 가정보호사건으로서 …", "…에 따른 X인 자": the reference only describes who or what the clause is about
_DESCRIBING_RE = re.compile(r"\s*[^\s,()]*(?:으로서|로서)|\s*[^\s,()]+\s+(?:인|이며)\s")
_PERSON_SUBJECT_RE = re.compile(r"\s*(?:[^\s,()]*(?:자|사람))로서")      # "선임된 자로서 …": the offender itself, not a thing described
_LIST_MARK_RE = re.compile(r"(?:^|\s)(?:[가-힣]|\d{1,2}(?:의\d+)?)\.\s")
_PAREN_RE = re.compile(r"\([^()]*\)")
_MOK_ORDER = "가나다라마바사아자차카타파하거너더러머버서어저처커터퍼허고노도로모보소오조초코토포호"


def _list_marks(text: str) -> list:
    """The 목록 markers of ``text`` ("3. ", "가. ", "나. " …). A hangul letter counts only as the next one in
    가-나-다 order (or as 가): "…신고한 자. 제20조" has a sentence end, not 목 자."""
    out, prev = [], None
    for m in _LIST_MARK_RE.finditer(text):
        tok = m.group().strip()
        if tok[:1].isdigit():
            out.append(m)
            continue
        i = _MOK_ORDER.find(tok[0])
        if i == 0 or (prev is not None and i == prev + 1):
            out.append(m)
            prev = i
    return out


def _strip_marks(text: str) -> str:
    out, last = [], 0
    for m in _list_marks(text):
        out.append(text[last:m.start()] + " ")
        last = m.end()
    return "".join(out) + text[last:]


def _forward_window(text: str, limit: int = 90) -> str:
    """The next ~80 characters of the clause sentence after a reference: parenthesized text neither counts nor ends
    the sentence ("…중요한 사항(이하 이 호에서 …라 한다)에 관하여 거짓의 기재"), a 목록 marker is not a sentence end."""
    while _PAREN_RE.search(text):
        text = _PAREN_RE.sub("", text)
    text = _strip_marks(text)
    return text.split(".")[0][:limit]


def _lookback(raw: str) -> str:
    """The wording before a reference that counts for it: its own 목/호 (back to the last sentence end) and the clause's
    lead-in (the text before the first 목 marker). The other 목 in between do not count, and neither does an earlier
    sentence."""
    marks = _list_marks(raw)
    parts, last = [], 0
    for m in marks:
        parts.append(raw[last:m.start()])
        last = m.end()
    parts.append(raw[last:])
    if marks and marks[0].start() == 0 and marks[0].group().strip()[:1].isdigit():
        parts = parts[1:]          # "13. " is the 호 number, not a 목
    if len(parts) == 1:
        return parts[0].split(". ")[-1]
    return parts[0].split(". ")[-1] + " " + parts[-1].split(". ")[-1]


def _outside_role(masked: str, start: int, end: int) -> tuple[str, Optional[str]]:
    """(role, confidence) of a reference outside parentheses. It is always "direct": missing a penalty is worse than
    listing a doubtful one, and a mention outside parentheses is how every penal clause names what it punishes.
    "제N조를 위반한 자" carries no doubt. After "제N조에 따른 …" the confidence is "low" only when the reference sits
    in a describing position ("…에 따른 가정보호사건으로서 …", "…인 자") or no duty verb (위반, 받지 아니하고, 거부,
    변조 …) follows within 90 characters of the sentence (parentheses not counted), and no fraud/무단 wording precedes it. "…선임된 자로서 …
    제공하지 아니한 자" names the offender: a duty verb after it settles the matter."""
    tail = _LIST_TAIL_RE.match(masked, end)
    pos = tail.end() if tail else end
    m_acc = _ACCORDING_RE.match(masked, pos)
    if not m_acc:
        return "direct", None
    window = _forward_window(masked[pos:pos + 400])
    has_duty = bool(_DUTY_RE.search(window))
    if _PERSON_SUBJECT_RE.match(masked, m_acc.end()):      # "…선임된 자로서 …": look further for the duty verb
        has_duty = has_duty or bool(_DUTY_RE.search(_forward_window(masked[pos:pos + 600], 200)))
    if _DESCRIBING_RE.match(masked, m_acc.end()) and not (has_duty and _PERSON_SUBJECT_RE.match(masked, m_acc.end())):
        return "direct", "low"
    if has_duty:
        return "direct", None
    if _DUTY_BEFORE_RE.search(_lookback(masked[max(0, start - 700):start])):
        return "direct", None
    return "direct", "low"


def find_refs_detailed(text: Any, article: int, branch: int = 0) -> list[dict]:
    """[{ref, role, confidence?}] for the references to 제``article``조[의``branch``] inside ``text`` (this law only)."""
    if not isinstance(text, str) or not text:
        return []
    masked = _prep(text)
    out = []
    for r in _iter_refs(masked):
        if not r["other_law"] and r["lo"] <= (article, branch) <= r["hi"]:
            role, conf = _role(masked, r["start"]), None
            if role == "direct":
                role, conf = _outside_role(masked, r["start"], r["end"])
            d = {"ref": re.sub(r"\s+", " ", r["ref"]).strip(), "role": role}
            if conf:
                d["confidence"] = conf
            out.append(d)
    return out


def find_refs(text: Any, article: int, branch: int = 0) -> list[str]:
    """References to 제``article``조[의``branch``] inside ``text`` (this law only)."""
    return [d["ref"] for d in find_refs_detailed(text, article, branch)]


_LAW_WORD_RE = re.compile(r"(이\s*법|이\s*영|시행령|시행규칙|규칙|법|영)\s*$")
_CONNECTOR_RE = re.compile(r"\s*(?:,|ㆍ|·|및|또는|과|와|이나|나)?\s*")


def find_law_refs_detailed(text: Any, article: int, branch: int = 0) -> list[dict]:
    """[{ref, role}] for a 시행령 별표 cell: only references to the 법 ("법 제14조", "법 제14조 또는
    제39조", "법 제23조제2항ㆍ제24조제3항ㆍ제29조") count, never "영 제14조" or a bare number. A reference
    inside parentheses ("(법 제26조제8항에 따라 준용되는 경우를 포함한다)") needs its own 법 and does not change
    the law of the list around it. Spaces do not matter ("제25조의 2" reads as 제25조의2)."""
    if not isinstance(text, str) or not text:
        return []
    masked = _prep(text)
    outer: Optional[str] = None
    inner: Optional[str] = None
    prev_end = 0
    out = []
    for r in _iter_refs(masked):
        before = masked[prev_end:r["start"]]
        prev_end = r["end"]
        depth = masked.count("(", 0, r["start"]) - masked.count(")", 0, r["start"])
        if depth > 0:
            m = _LAW_WORD_RE.search(before)
            if m:
                inner = "법" if m.group(1).replace(" ", "") in ("법", "이법") else "other"
            elif not _CONNECTOR_RE.fullmatch(before):
                inner = None
            who = inner
        else:
            inner = None
            if before.count(")") > before.count("("):
                before = before[before.rfind(")") + 1:]
            m = _LAW_WORD_RE.search(before)
            if m:
                outer = "법" if m.group(1).replace(" ", "") in ("법", "이법") else "other"
            elif not _CONNECTOR_RE.fullmatch(before):
                outer = None
            who = outer
        if who == "법" and r["lo"] <= (article, branch) <= r["hi"]:
            out.append({"ref": re.sub(r"\s+", " ", r["ref"]).strip(), "role": _role(masked, r["start"])})
    return out


def find_law_refs(text: Any, article: int, branch: int = 0) -> list[str]:
    return [d["ref"] for d in find_law_refs_detailed(text, article, branch)]


# ---------------------------------------------------------------------------
# penalty kinds
# ---------------------------------------------------------------------------

_KINDS = ("사형", "징역", "금고", "자격정지", "벌금", "과태료", "과료", "구류")
_KIND_ALT = "징역|금고|자격정지|벌금|과태료|과료|구류"
_AMOUNT = r"\d[\d,]*(?:\s*[억천백만]\s*\d*)*\s*원"
_MAX_RE = re.compile(
    r"(?P<max>\d[\d,]*\s*년|" + _AMOUNT + r")\s*(?:이하의|이하로)\s*"
    r"(?P<kind>" + _KIND_ALT + r")(?P<also>\s*(?:또는|이나|,)\s*(?:징역|금고))?")
# "5년 이상의 징역", "3년 이상 10년 이하의 징역", "500만원 이상의 벌금", "무기 또는 5년 이상의 징역", "유기징역"
_MIN_RE = re.compile(
    r"(?<![\d,])(?P<min>\d[\d,]*\s*년|" + _AMOUNT + r")\s*이상(?:의|\s*(?:\d[\d,]*\s*년|" + _AMOUNT + r")\s*이하의)\s*(?:유기\s*)?(?P<kind>"
    + _KIND_ALT + r")")
# a kind word is a sanction kind unless it names a class of sentence ("벌금형", "금고 이상의 형")
_KIND_RE = re.compile("(?:사형|" + _KIND_ALT + r")(?!형|\s*이상의\s*형)")
# a clause only imposes a sanction when it says so: "…에 처한다" or "과태료를 부과한다" (not "부과ㆍ징수",
# "부과할 수 없다", "과태료 재판")
_SANCTION_RE = re.compile(r"에\s*처(?:한다|함|하고|하며)|(?:과태료|과료)(?:를|을)\s*부과(?:한다|함)")
# an actual 병과 ("징역과 벌금을 병과할 수 있다"), not the 이수명령 context "벌금형과 병과된 경우"
_CONCURRENT_RE = re.compile(r"병과\s*(?:할\s*수\s*있다|한다|함)")
_LIFE_RE = re.compile(r"(?<![가-힣])무기(?:\s*또는|\s*,|\s*징역|\s*금고)")


def parse_amount_won(text: str) -> Optional[int]:
    """Won of '3천만원', '500만원', '1억원', '2억 5천만원', '30,000원', '만원'; None when unreadable."""
    t = text.replace(",", "").replace(" ", "")
    if not t.endswith("원"):
        return None
    t = t[:-1]

    def small(s: str) -> Optional[int]:      # below 만: "3천5백", "500", "천"
        if not s:
            return 0
        m = re.fullmatch(r"(?:(\d*)천)?(?:(\d*)백)?(\d+)?", s)
        if not m:
            return None
        total = 0
        if "천" in s:
            total += int(m.group(1) or 1) * 1000
        if "백" in s:
            total += int(m.group(2) or 1) * 100
        return total + int(m.group(3) or 0)

    total = 0
    if "억" in t:
        head, t = t.split("억", 1)
        if not head.isdigit():
            return None
        total += int(head) * 10 ** 8
    if "만" in t:
        head, t = t.split("만", 1)
        v = small(head) if head else 1
        if v is None:
            return None
        total += (v or 1) * 10 ** 4
    v = small(t)
    if v is None:
        return None
    total += v
    return total or None


def penalty_flags(text: Any) -> dict:
    """{life_imprisonment, concurrent} of a clause: 무기(징역·금고) is named; 병과 is mentioned."""
    t = _prep(text) if isinstance(text, str) else ""
    return {"life_imprisonment": bool(_LIFE_RE.search(t)), "concurrent": bool(_CONCURRENT_RE.search(t))}


def parse_penalty_kinds(text: Any) -> list[dict]:
    """[{kind, max_text, max_value, unit, min_text, min_value}] of the sanction the text imposes, [] when it only
    mentions a penalty kind ("과태료를 부과할 수 없다", "과태료 부과ㆍ징수", "벌금형과 병과"). A kind named
    without a maximum ("징역에 처한다", "무기 또는 5년 이상의 징역") has max_text None. Fixed kind order."""
    if not isinstance(text, str) or not text:
        return []
    t = _prep(text)
    found: dict[str, dict] = {}
    spans = []

    def new(kind: str) -> dict:
        return found.setdefault(kind, {"kind": kind, "max_text": None, "max_value": None, "unit": None,
                                       "min_text": None, "min_value": None})

    for m in _MAX_RE.finditer(t):
        spans.append(m.span())
        also = m.group("also") or ""
        mx = m.group("max")
        if mx.rstrip().endswith("년"):
            value, unit = int(re.sub(r"\D", "", mx)), "년"
        else:
            value, unit = parse_amount_won(mx), "원"
        for kind in {m.group("kind")} | {k for k in ("징역", "금고") if k in also}:
            d = new(kind)
            if not d["max_text"]:
                d.update(max_text=re.sub(r"\s+", "", mx) + " 이하", max_value=value, unit=unit)
    for m in _MIN_RE.finditer(t):
        spans.append(m.span())
        d = new(m.group("kind"))
        mn = m.group("min")
        if mn.rstrip().endswith("년"):
            d.update(min_value=int(re.sub(r"\D", "", mn)))
            d["unit"] = d["unit"] or "년"
        else:
            d.update(min_value=parse_amount_won(mn))
            d["unit"] = d["unit"] or "원"
        d["min_text"] = re.sub(r"\s+", "", mn) + " 이상"
    if _SANCTION_RE.search(t):
        for m in _KIND_RE.finditer(t):
            if not any(a <= m.start() < b for a, b in spans):
                new(m.group(0))
    elif not found:
        return []
    order = {k: i for i, k in enumerate(_KINDS)}
    return sorted(found.values(), key=lambda d: order[d["kind"]])


_TIER_SPLIT_RE = re.compile(r"(?<=다)\.\s+|(?<=처하고)\s*,?\s*|(?<=처하며)\s*,?\s*")


def parse_penalty_tiers(text: Any) -> list[dict]:
    """Tiers of a graded clause ("상해에 이르게 한 때에는 3년 이상의 유기징역에 처한다. 사망에 이르게 한 때에는 무기 또는
    5년 이상의 징역에 처한다."): [{condition, penalty_kinds, life_imprisonment, concurrent}] when the text holds two or more
    sanction sentences, else []. Merging them into one range would state a penalty that does not exist."""
    if not isinstance(text, str) or not text:
        return []
    tiers = []
    for seg in (x.strip() for x in _TIER_SPLIT_RE.split(_prep(text)) if x and x.strip()):
        if re.match(r"다만\b|다만,", seg):
            continue    # a proviso restricts the sanction, it is not another tier
        if _CONCURRENT_RE.search(seg) and not _SANCTION_RE.search(seg):
            continue    # "이 경우 징역과 벌금을 병과할 수 있다": an addition (concurrent), not another tier
        kinds = parse_penalty_kinds(seg)
        if kinds:
            tiers.append({"condition": seg if len(seg) <= 300 else seg[:300] + "…", "penalty_kinds": kinds, **penalty_flags(seg)})
    return tiers if len(tiers) >= 2 else []


def tier_summary(tiers: list[dict]) -> str:
    """"단계별(최고 무기)" / "단계별(최고 징역 10년 이하)" for a tiered hit."""
    if any(k["kind"] == "사형" for t in tiers for k in t["penalty_kinds"]):
        return "단계별(최고 사형)"
    if any(t["life_imprisonment"] for t in tiers):
        return "단계별(최고 무기)"
    best = None
    for t in tiers:
        for k in t["penalty_kinds"]:
            if k["kind"] == "징역" and k["max_value"] is not None and (best is None or k["max_value"] > best["max_value"]):
                best = k
    return f"단계별(최고 징역 {best['max_text']})" if best else "단계별"


# ---------------------------------------------------------------------------
# the 벌칙 provisions of a lawService body
# ---------------------------------------------------------------------------

_HEADING_RE = re.compile(r"^제(\d+)(편|장|절|관)(?:의\d+)?\s*(.*)$", re.S)
_LEVEL = {"편": 1, "장": 2, "절": 3, "관": 4}
_CIRC = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
_HEAD_BODY_RE = re.compile(r"^제\d+조(?:의\d+)?\s*(?:\([^)]*\))?\s*")
_DELETED_RE = re.compile(r"^(?:[" + _CIRC + r"]|\d+(?:의\d+)?\.|[가-힣]\.)?\s*삭제\s*(?:<[^>]*>)?\s*$")


def _text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, list):
        return "\n".join(t for t in (_text(x) for x in v) if t)
    if isinstance(v, dict):
        return _text(v.get("content", ""))
    return str(v).strip()


def _int(v: Any) -> int:
    s = _text(v)
    return int(s) if s.isdigit() else 0


def _para_label(raw: Any) -> Optional[str]:
    raw = _text(raw)
    if raw and raw[0] in _CIRC:
        return f"제{_CIRC.index(raw[0]) + 1}항"
    m = re.match(r"(\d+)(?:의(\d+))?", raw)
    return (f"제{m.group(1)}항" + (f"의{m.group(2)}" if m.group(2) else "")) if m else None


def _item_label(raw: Any) -> Optional[str]:
    m = re.match(r"\s*(\d+)(?:의(\d+))?\s*\.?", _text(raw))
    return (f"제{m.group(1)}호" + (f"의{m.group(2)}" if m.group(2) else "")) if m else None


def penal_articles(data: dict, extra_title_re: Optional["re.Pattern"] = None,
                   extra_text_re: Optional["re.Pattern"] = None) -> list[dict]:
    """The articles that may carry a 벌칙/과태료 provision, in body order:
    [{number, branch, label, title, scope, units, text}]. ``scope`` is "chapter" (inside a 편/장/절/관
    whose title contains 벌칙) or "title" (outside one, but titled 벌칙/과태료/양벌...) or, only with ``extra_title_re``,
    "condition_title" (an article outside both whose title matches it, e.g. "고발", or, with ``extra_text_re``, whose
    text matches it, e.g. "죄의 고발에 관하여는 … 준용"). A clause in ``units`` is
    {paragraph, item, text, header, article_header}: ``text`` the clause itself, ``header`` the 항 text above an 호
    (None for a 항), ``article_header`` the article's own line after "제N조(제목)"."""
    law = data.get("법령") if isinstance(data.get("법령"), dict) else data
    root = law.get("조문") if isinstance(law, dict) and isinstance(law.get("조문"), dict) else None
    units = (find_article_units(root) if root else []) or find_article_units(data)
    titles: dict[int, str] = {}
    heads: dict[int, str] = {}      # the headings with their numbers ("제11장"), to tell two 벌칙 chapters apart
    out = []
    for u in units:
        if not isinstance(u, dict):
            continue
        kind = _text(u.get("조문여부"))
        body = _text(u.get("조문내용"))
        if kind == "전문":
            m = _HEADING_RE.match(body)
            if m:
                lvl = _LEVEL[m.group(2)]
                titles = {k: v for k, v in titles.items() if k < lvl}
                titles[lvl] = m.group(3).strip() or body
                heads = {k: v for k, v in heads.items() if k < lvl}
                heads[lvl] = f"제{m.group(1)}{m.group(2)}"
            continue
        if kind != "조문":
            continue
        n, b = _int(u.get("조문번호")), _int(u.get("조문가지번호"))
        if not n:
            continue
        title = _text(u.get("조문제목")) or (re.match(r"^제\d+조(?:의\d+)?\s*\(([^)]*)\)", body) or [None, ""])[1]
        in_chapter = any("벌칙" in t for t in titles.values())
        by_title = bool(re.search(r"벌칙|과태료|양벌|벌금|과료", title))
        extra = bool(extra_title_re and extra_title_re.search(title)) or bool(
            extra_text_re and not (in_chapter or by_title) and extra_text_re.search(_article_text(u)))
        if not (in_chapter or by_title or extra):
            continue
        out.append({"number": n, "branch": b, "label": article_label(n, b), "title": title,
                    "scope": "chapter" if in_chapter else "title" if by_title else "condition_title",
                    "headings": dict(heads),
                    "units": _clauses(u, body), "text": _article_text(u)})
    return out


def _article_text(u: dict) -> str:
    parts = [_HEAD_BODY_RE.sub("", _text(u.get("조문내용")), count=1)]   # without "제N조(제목)"
    for h in _as_list(u.get("항")):
        if isinstance(h, dict):
            parts.append(_text(h.get("항내용")))
            for x in _as_list(h.get("호")):
                parts.append(_text(x.get("호내용")) if isinstance(x, dict) else _text(x))
        else:
            parts.append(_text(h))
    for x in _as_list(u.get("호")):
        parts.append(_text(x.get("호내용")) if isinstance(x, dict) else _text(x))
    return "\n".join(p for p in parts if p)


def _clauses(u: dict, body: str) -> list[dict]:
    head = _HEAD_BODY_RE.sub("", body).strip()
    res: list[dict] = []
    if head:
        res.append({"paragraph": None, "item": None, "text": head, "header": None, "article_header": None})

    def items(parent: dict, para: Optional[str], header: Optional[str]) -> None:
        for x in _as_list(parent.get("호")):
            if isinstance(x, dict):
                txt = _text(x.get("호내용"))
                for mk in _as_list(x.get("목")):
                    txt += "\n" + (_text(mk.get("목내용")) if isinstance(mk, dict) else _text(mk))
                lab = _item_label(x.get("호번호") or txt)
            else:
                txt, lab = _text(x), None
            if txt.strip() and not _DELETED_RE.match(txt.strip()):
                res.append({"paragraph": para, "item": lab, "text": txt, "header": header,
                            "article_header": head or None, "is_item": True})

    for h in _as_list(u.get("항")):
        if isinstance(h, dict):
            txt = _text(h.get("항내용"))
            para = _para_label(h.get("항번호") or txt)
            if txt and not _DELETED_RE.match(txt):
                res.append({"paragraph": para, "item": None, "text": txt, "header": None,
                            "article_header": head or None})
            items(h, para, txt or head or None)
        elif _text(h):
            res.append({"paragraph": None, "item": None, "text": _text(h), "header": None,
                        "article_header": head or None})
    items(u, None, head or None)
    return res


def _hit_kinds(clause: dict) -> tuple[list[dict], str]:
    """(penalty kinds, the text they were read from): the clause's own wording, else (for an 호) the 항 above it,
    else the article's own line. A 항 without a sanction of its own (a 고발·소추 condition, 부과ㆍ징수, a
    준용) carries none."""
    texts = [clause["text"]]
    if clause.get("is_item"):
        texts += [clause.get("header"), clause.get("article_header")]
    for text in texts:
        kinds = parse_penalty_kinds(text)
        if kinds:
            return kinds, text
    return [], ""


def joint_liability(articles: list[dict], penal_number: int, penal_branch: int) -> dict:
    """The law's 양벌규정 (an article titled 양벌...) and whether it names a given penal article."""
    arts = [a for a in articles if "양벌" in a["title"]]
    if not arts:
        return {"present": False, "articles": [], "covers": None,
                "note": "이 법에서 제목에 '양벌'이 든 조문을 찾지 못했습니다."}
    named = [a for a in arts if find_refs(a["text"], penal_number, penal_branch)]
    if named:
        return {"present": True, "articles": [a["label"] for a in named], "covers": True,
                "note": f"{named[0]['label']}({named[0]['title']})가 이 조문을 번호로 가리킵니다. 적용 요건(주의·감독 의무 등)은 조문을 직접 확인하세요."}
    if any(_TOKEN_RE.search(_prep(a["text"])) for a in arts):
        return {"present": True, "articles": [a["label"] for a in arts], "covers": False,
                "note": f"{arts[0]['label']}({arts[0]['title']})가 있으나 이 조문을 번호로 가리키지 않습니다. 확인이 필요합니다."}
    return {"present": True, "articles": [a["label"] for a in arts], "covers": None,
            "note": f"{arts[0]['label']}({arts[0]['title']})가 있으나 조문 번호 없이 정해져 있어 이 조문에 적용되는지 확인이 필요합니다."}


_NOT_A_SANCTION_TITLE_RE = re.compile(r"재판|부과[ㆍ·]?징수|특례|면제|감면|징수")
CLAUSE_TEXT_MAX = 800
_ROLE_ORDER = {"direct": 0, "applied_mutatis_mutandis": 1, "descriptor": 2, "exception": 3}


def _hit(art: dict, cl: dict, refs: list[dict], kinds: list[dict], src: str, arts: list[dict], via: Optional[str] = None,
         target: Optional[tuple] = None) -> dict:
    best_ref = min(refs, key=lambda r: _ROLE_ORDER[r["role"]])
    role = best_ref["role"]
    tiers = parse_penalty_tiers(src)
    if tiers:   # one clause with several sanction sentences: never one merged range
        kinds = [{"kind": k, "max_text": None, "max_value": None, "unit": None, "min_text": None, "min_value": None}
                 for k in _KINDS if any(k == x["kind"] for t in tiers for x in t["penalty_kinds"])]
    is_fine = any(k["kind"] == "과태료" for k in kinds)
    text = cl["text"]
    hit = {
        "article": art["label"], "article_title": art["title"],
        "paragraph": cl["paragraph"], "item": cl["item"],
        "penalty_kinds": kinds, "is_fine": is_fine, **penalty_flags(src),
        "reference": ", ".join(dict.fromkeys(r["ref"] for r in refs)),
        "reference_role": role,
        "clause_text": text if len(text) <= CLAUSE_TEXT_MAX else text[:CLAUSE_TEXT_MAX] + "…",
        "scope": art["scope"],
    }
    if best_ref.get("confidence"):
        hit["role_confidence"] = best_ref["confidence"]
    pm = re.search(r"다만[,\s].*", _prep(src), re.S)
    if pm and not tiers:
        hit["proviso"] = pm.group(0).strip()[:300]    # the 단서 restricts or excepts the sanction
    if tiers:
        hit["tiered"] = True
        hit["tiers"] = tiers
        hit["life_imprisonment"] = any(t["life_imprisonment"] for t in tiers)
    if len(text) > CLAUSE_TEXT_MAX:
        hit["clause_text_truncated"] = True
    header = via or cl.get("header")
    if header and header != text:
        hit["clause_header"] = header if len(header) <= CLAUSE_TEXT_MAX else header[:CLAUSE_TEXT_MAX] + "…"
    if via:
        hit["via_paragraph"] = True    # the 항 names the article, the sanction is in this 호
    if not is_fine:
        hit["joint_liability"] = joint_liability(arts, art["number"], art["branch"])
    if target is not None:      # #139: every 항·호 the clause names, not only the first ("제60조제1항ㆍ제2항ㆍ제4항 및 제5항")
        labels, scope, ref_text = ref_coverage(via or text, *target)
        if labels:
            hit["reference"] = ref_text
        if scope:
            hit["article_scope"] = scope
    return hit


# "제53조제4항 본문ㆍ제7항": 본문/단서/전단/후단 after a 항·호 does not end the reference list
_PART_TAIL_RE = re.compile(r"(?<=[항호])(\s*(?:본문|단서|전단|후단))")
_SAME_PARA_RE = re.compile(r"같은\s*항\s*(?=제\d+호)")       # "제2항제1호, 같은 항 제3호": the 항 named last
_SAME_ART_RE = re.compile(r"같은\s*조")


def _blank(text: str, a: int, b: int) -> str:
    return text[:a] + " " * (b - a) + text[b:]


_SPACED_ART_RE = re.compile(r"(제\d+조(?:의\d+)?)\s+(?=제\d+[항호])")      # "제13조 제1항" -> "제13조제1항"
_SPACED_PARA_RE = re.compile(r"(제\d+항(?:의\d+)?)\s+(?=제\d+호)")       # "제1항 제2호" -> "제1항제2호"


def _coverage_text(text: str) -> str:
    """The masked clause prepared for ref_coverage: "제13조 제1항" and "제1항 제2호" are closed up; 본문/단서 after a
    항·호 is blanked so that the list goes on; a "같은 조" right after another law (masked to §) is broken so that it is
    never read as this law's article; "같은 항 제2호" becomes the 항 named last ("같은 조 제11항제1호를 위반하여 … 자,
    같은 항 제2호를 위반하여": 제11항제2호)."""
    masked = _SPACED_PARA_RE.sub(r"\1", _SPACED_ART_RE.sub(r"\1", _prep(text)))
    masked = _PART_TAIL_RE.sub(lambda m: " " * len(m.group(1)), masked)
    for m in list(_SAME_ART_RE.finditer(masked)):
        before = masked[:m.start()]
        last_tok = max((t.end() for t in _TOKEN_RE.finditer(before)), default=-1)
        if before.rfind("§") > last_tok:
            masked = masked[:m.start()] + "§" * (m.end() - m.start()) + masked[m.end():]
    while True:
        m = _SAME_PARA_RE.search(masked)
        if not m:
            return masked
        prev = [r for r in parse_ref_list(masked[:m.start()]) if r["조"] and r["항"] and not r["other_law"]]
        rep = (_ref_label({"조": prev[-1]["조"], "항": (prev[-1]["항"][1], prev[-1]["항"][1]), "호": None})
               if prev else " " * len(m.group(0)))
        masked = masked[:m.start()] + rep + masked[m.end():]


def ref_coverage(text: Any, article: int, branch: int = 0) -> tuple[list[str], Optional[list[str]], str]:
    """(labels, scope, text) of the references to 제``article``조[의``branch``] in a penal clause, read with list carry-over
    (parse_ref_list). The references outside parentheses are read with every parenthesis blanked, so a list goes on
    after one ("제79조제2항(제3호는 제외한다)ㆍ제7항": 제2항 and 제7항, never 제2항제3호). ``labels`` every reference
    (outside and inside parentheses), ``scope`` the outside ones when each names a 항 or 호 (the clause covers only that
    part of the article), else None (the whole article, or nothing read); ``text`` the outside labels (the inside ones
    only when there is none outside), each list compacted on its own ("제60조제1항ㆍ제2항")."""
    if not isinstance(text, str) or not text:
        return [], None, ""
    masked = _coverage_text(text)
    outside = masked
    for a, b in _paren_spans(masked):
        outside = _blank(outside, a, b)
    out_refs = [r for r in parse_ref_list(outside) if _covers_article(r, article, branch)]
    all_refs = [r for r in parse_ref_list(masked) if _covers_article(r, article, branch)]
    scope = (list(dict.fromkeys(_ref_label(r) for r in out_refs))
             if out_refs and all(r["항"] or r["호"] for r in out_refs) else None)
    groups: dict = {}
    seen: set = set()
    for r in out_refs or all_refs:
        lab = _ref_label(r)
        if lab not in seen:          # "제75조제1항, 같은 조 제1항 및 제2항": each label once
            seen.add(lab)
            groups.setdefault(r["group"], []).append(lab)
    text_ = ", ".join(dict.fromkeys(scope_text(g) for g in groups.values()))
    labels = list(dict.fromkeys([_ref_label(r) for r in out_refs] + [_ref_label(r) for r in all_refs]))
    return labels, scope, text_


def scope_text(labels: list[str]) -> str:
    """"제60조제1항ㆍ제2항ㆍ제4항ㆍ제5항", "제10조제1항제2호ㆍ제3호" for consecutive labels of one article (of one 항);
    other articles after ", "."""
    out: list[str] = []
    prev = prev2 = None
    for lab in labels:
        m = re.match(r"(제\d+조(?:의\d+)?)(제\d+항(?:의\d+)?)?(?=제\d+호)?", lab)
        head = m.group(1) if m else None
        head2 = m.group(0) if m and m.group(2) and re.fullmatch(re.escape(m.group(0)) + r"제\d+호(?:의\d+)?(?:부터 제\d+호(?:의\d+)?까지)?", lab) else None
        if out and head2 and head2 == prev2:
            out[-1] += "ㆍ" + lab[len(head2):]
        elif out and head and head == prev and lab != head and out[-1] != head:
            out[-1] += "ㆍ" + lab[len(head):]
        else:
            out.append(lab)
        prev, prev2 = head, head2
    return ", ".join(out)


def _labels_cover(labels: list[str], para: tuple) -> bool:
    for lab in labels:
        for r in parse_ref_list(lab):
            if r["항"] is None or r["항"][0] <= para <= r["항"][1]:
                return True
    return False


def covers_paragraph(hit: dict, para: tuple) -> bool:
    """Does a penalty hit name 항 ``para`` = (number, 가지) of the article directly (outside parentheses)? A hit without
    article_scope covers it all."""
    return not hit.get("article_scope") or _labels_cover(hit["article_scope"], para)


def mentions_paragraph(hit: dict, para: tuple) -> bool:
    """Does a penalty hit name 항 ``para`` anywhere, a parenthesis (준용 등) included (its ``reference``)?"""
    return _labels_cover([hit.get("reference") or ""], para)


def find_penalties(data: dict, article: int, branch: int = 0) -> dict:
    """{penalties, scanned, chapter_found, warnings}: one dict per clause of the law's 벌칙 provisions that
    points at the article and imposes a sanction. A 항 that names the article while the sanctions sit in its
    호 ("…한 경우 다음 각 호에 따른다") yields those 호, each with its own kinds."""
    arts = penal_articles(data)
    warnings: list[str] = []
    penalties = []
    for art in arts:
        if "양벌" in art["title"] or (art["number"], art["branch"]) == (article, branch):
            continue   # the 양벌 article is reported through joint_liability
        if _NOT_A_SANCTION_TITLE_RE.search(art["title"]):
            continue   # 부과ㆍ징수, 재판, 특례 ...: procedure and exceptions, not a sanction
        seen = set()
        for cl in art["units"]:
            refs = find_refs_detailed(cl["text"], article, branch)
            if not refs:
                continue
            kinds, src = _hit_kinds(cl)
            if kinds:
                key = (cl["paragraph"], cl["item"])
                if key not in seen:
                    seen.add(key)
                    penalties.append(_hit(art, cl, refs, kinds, src, arts, target=(article, branch)))
            elif not cl.get("is_item"):
                for it in art["units"]:
                    if it.get("is_item") and it["paragraph"] == cl["paragraph"] and it.get("header") == cl["text"]:
                        ik = parse_penalty_kinds(it["text"])
                        key = (it["paragraph"], it["item"])
                        if ik and key not in seen:
                            seen.add(key)
                            penalties.append(_hit(art, it, refs, ik, it["text"], arts, via=cl["text"], target=(article, branch)))
    chapter_found = any(a["scope"] == "chapter" for a in arts)
    if not chapter_found:
        warnings.append("제목에 '벌칙'이 든 장·절을 찾지 못해 제목에 벌칙·과태료 등이 든 조문만 살폈습니다.")
    # conditions: the 벌칙 provisions plus articles titled 고발/고소/공소 elsewhere in the law (same body, no call)
    # (and articles that say "죄의 고발에 관하여는 … 준용"); a penal article queried itself brings its own sanction clauses
    # (and, #112, articles worded as a condition whatever their title, or applying one by 준용)
    all_arts = penal_articles(data, _ANY_RE)
    sources = condition_sources(all_arts)
    cond_arts = arts + condition_articles(all_arts, arts, sources)
    own = own_penal_clauses(arts, article, branch)
    if not any((a["number"], a["branch"]) == (article, branch) for a in arts):
        # a penal article outside the 벌칙 chapter and titles (조세범 처벌법 제3조 "조세 포탈 등", 교통사고처리 특례법 제3조)
        self_art = [a for a in all_arts if (a["number"], a["branch"]) == (article, branch)]
        own = own_penal_clauses(self_art, article, branch)
        if own:       # its own condition paragraph ("② … 제1항의 죄 중 …는 … 공소를 제기할 수 없다") is read too
            cond_arts = cond_arts + [a for a in self_art if a["label"] not in {c["label"] for c in cond_arts}]
    conditions = find_prosecution_conditions(cond_arts, article, branch,
                                             [h for h in penalties if h["reference_role"] == "direct"] + own, sources,
                                             next((a for a in all_arts if (a["number"], a["branch"]) == (article, branch)), None))
    return {"penalties": penalties, "prosecution_conditions": conditions, "scanned": [a["label"] for a in arts],
            "chapter_found": chapter_found, "warnings": warnings,
            "own_penal": [_hit_label(h) for h in own if not h["is_fine"]],
            **paragraph_coverage(all_arts, arts, penalties, article, branch)}


# a sanction word anywhere in an article: the loose safety net of #139 reads every such article of the law
SANCTION_WORD_RE = re.compile(r"징역|벌금|과태료|금고|구류|과료|처벌|처한다|형에 처|부과|죄")
_OWN_SANCTION_RE = re.compile(_SANCTION_RE.pattern + r"|(?:과징금|이행강제금)(?:을|를)\s*부과(?:한다|할\s*수\s*있다|함)")
_LOOSE_RE = re.compile(r"제(\d+)조(?:의(\d+))?|제(\d+)항(?:의\d+)?(?:\s*(?:부터|내지|~)\s*제(\d+)항(?:의\d+)?)?")


def loose_mentions(all_arts: list[dict], article: int, branch: int) -> list[dict]:
    """#139 safety net, deliberately loose: every article of the law (the queried one aside) whose text holds a sanction
    word (SANCTION_WORD_RE) and writes 제``article``조[의``branch``], read line by line with no parenthesis or 「」 handling:
    the 항 written after it until the next 제N조 (ranges expanded), or the whole article when it is written without a
    제N항 right after it. [{clause, article_title, reference, labels, text_match: True}]."""
    out = []
    for a in all_arts:
        if (a["number"], a["branch"]) == (article, branch):
            continue
        lines = [a["title"]] + [u["text"] for u in a["units"]]
        if not any(SANCTION_WORD_RE.search(t) for t in lines):
            continue
        bare, paras = False, set()
        for text in lines:
            for line in text.split("\n"):
                cur = None
                for m in _LOOSE_RE.finditer(line):
                    if m.group(1):
                        cur = (int(m.group(1)), int(m.group(2) or 0))
                        if cur == (article, branch) and not re.match(r"\s*제\d+항", line[m.end():m.end() + 8]):
                            bare = True
                    elif cur == (article, branch):
                        p1 = int(m.group(3))
                        paras.update(range(p1, int(m.group(4) or p1) + 1))
        if not (bare or paras):
            continue
        own = article_label(article, branch)
        labels = [own] if bare else [f"{own}제{p}항" for p in sorted(paras)]
        out.append({"clause": a["label"], "article_title": a["title"], "reference": scope_text(labels), "labels": labels,
                    "text_match": True})
    return out


def paragraph_coverage(all_arts: list[dict], arts: list[dict], penalties: list[dict], article: int, branch: int) -> dict:
    """#139: {article_found, paragraphs, self_penal, uncovered_paragraphs, mentions, scanned_span}. ``paragraphs`` the
    numbered 항 of the article (삭제 left out); ``self_penal`` the article is itself one of the 벌칙 provisions;
    ``mentions`` the clauses of the 벌칙 provisions that name the article but are no penalty hit (a sanction the parser
    does not read, "제1항과 같은 형", 과태료의 부과ㆍ징수, 공무원 의제, 가중 ...), then the loose text matches
    (loose_mentions) of articles not listed yet: {clause, article_title, reference, labels, text_match?};
    ``uncovered_paragraphs`` the 항 that neither a clause of the 벌칙 provisions nor the loose search names, only when
    every direct hit names some 항·호 of it (article_scope), the article is no sanction itself and some 항 are left
    (false "uncovered" is worse than a missing one); ``scanned_span`` "제107조~제116조" plus the titled articles."""
    q = next((a for a in all_arts if (a["number"], a["branch"]) == (article, branch)), None)
    paras = list(dict.fromkeys(u["paragraph"] for u in (q or {}).get("units", [])
                               if u["paragraph"] and not u.get("is_item")))
    self_penal = any((a["number"], a["branch"]) == (article, branch) for a in arts)
    hit_keys = {(h["article"], h["paragraph"], h["item"]) for h in penalties}
    via = {(h["article"], h["paragraph"]) for h in penalties if h.get("via_paragraph")}
    mentions, named = [], []
    for a in arts:
        if "양벌" in a["title"] or (a["number"], a["branch"]) == (article, branch):
            continue
        for u in a["units"]:
            labels = ref_coverage(u["text"], article, branch)[0]
            if not labels:
                continue
            named.append(labels)
            key = (a["label"], u["paragraph"], u["item"])
            if key in hit_keys or (u["item"] is None and (a["label"], u["paragraph"]) in via):
                continue
            mentions.append({"clause": a["label"] + (u["paragraph"] or "") + (u["item"] or ""), "article_title": a["title"],
                             "reference": scope_text(labels), "labels": labels})
    loose = loose_mentions(all_arts, article, branch)
    listed = {m["clause"] for m in mentions}
    mentions += [m for m in loose if m["clause"] not in listed and not any(x["clause"].startswith(m["clause"] + "제")
                                                                         for x in mentions)]
    named += [m["labels"] for m in loose]
    direct = [h for h in penalties if h["reference_role"] == "direct"]
    unc = []
    # the article itself imposes a sanction (…에 처한다, 과태료를 부과한다, 과징금을 부과할 수 있다), judged on the whole
    # article; a duty article that only mentions 부과·죄·과태료 keeps its uncovered 항
    own_sanction = q is not None and any(_OWN_SANCTION_RE.search(_prep(u["text"])) for u in q["units"])
    if paras and direct and all(h.get("article_scope") for h in direct) and not self_penal and not own_sanction:
        # a 항 named anywhere in the 벌칙 provisions (a "(제33조제2항에서 준용하는 경우를 포함한다)", a 과태료 clause under a
        # 부과ㆍ징수 title, "…제74조제1항을 위반하여 … 제1항과 같은 형에 처한다") or by the loose search is not listed
        unc = [p for p in paras if _num(p, "항") and not any(covers_paragraph(h, _num(p, "항")) for h in direct)
               and not any(mentions_paragraph(h, _num(p, "항")) for h in penalties)
               and not any(_labels_cover(lb, _num(p, "항")) for lb in named)]
    ch = [a["label"] for a in arts if a["scope"] == "chapter"]
    span = ([ch[0] if len(ch) == 1 else f"{ch[0]}~{ch[-1]}"] if ch else []) + [a["label"] for a in arts if a["scope"] != "chapter"]
    return {"article_found": q is not None, "paragraphs": paras, "self_penal": self_penal, "uncovered_paragraphs": unc,
            "mentions": mentions, "scanned_span": ", ".join(span)}


def mention_covers(m: dict, para: Optional[tuple]) -> bool:
    """Does a non-hit mention (paragraph_coverage) name 항 ``para`` (any 항 when None)?"""
    return para is None or _labels_cover(m["labels"], para)


# ---------------------------------------------------------------------------
# prosecution conditions (#109): 반의사불벌, 친고(고소), 고발 필요
# ---------------------------------------------------------------------------

# "이 법 제17조에 따른 죄의 고발에 관하여는 「독점규제 및 공정거래에 관한 법률」 제129조를 준용한다" (표시광고법 제16조③)
_MUT_RE = re.compile(r"죄의\s*고발에\s*관하여는[^.]*?준용")
_MUT_SEG_RE = re.compile(r"(?:^|며\s*,|고\s*,|\.\s)\s*([^.]*?죄의\s*고발에\s*관하여는[^.]*?준용)")
_MUT_RAW_RE = re.compile(r"죄의\s*고발에\s*관하여는\s*(「[^」]+」)\s*(제\d+조(?:의\d+)?)")
COND_TEXT_SCAN_RE = re.compile(r"죄의\s*고발에\s*관하여는")
_COND_KINDS = (
    ("반의사불벌", re.compile(r"의사(?:와|에)\s*(?:다르게|반하여|반해서|반해|반하는\s*경우(?:에는)?)\s*(?:공소를\s*제기할\s*수\s*없|공소를\s*제기하지\s*못|"
                          r"처벌하지\s*(?:못|아니)|처벌할\s*수\s*없|논할\s*수\s*없|논하지\s*못)")),
    ("친고", re.compile(r"고소가\s*(?:있어야|없으면|있을\s*때에만)|고소를\s*기다려|"
                        r"고소(?:가\s*있는|하는|한)\s*(?:경우|때)에(?:만|\s*한하여|\s*한정하여)\s*공소를\s*제기할\s*수\s*있")),
    ("고발필요", re.compile(r"고발이\s*(?:있어야|없으면|있을\s*때에만)|고발을\s*기다려|"     # "…가 고발하는 경우에만 공소를
                          r"고발(?:이\s*있는|하는|한)\s*(?:경우|때)에(?:만|\s*한하여|\s*한정하여)\s*공소를\s*제기할\s*수\s*있")),
    ("고발필요", _MUT_RE),
    ("other", re.compile(r"공소를\s*제기할\s*수\s*없|공소를\s*제기하지\s*못")),
)
_ATTEMPT_RE = re.compile(r"미수범은\s*처벌한다")
# a 호 단서 that narrows or excepts: a subject before the condition, another law, 전호/전항, a second clause
# (the text is masked by _prep, so another law 「…」 shows as § or ¶)
_ITEM_SCOPE_RE = re.compile(r"자는|사람은|자에\s*대하여는|자에\s*대해서는|죄는|\S\s+중\s|§|¶|전호|전항|으나|경우에만|"
                            r"그러하지\s*아니하다|예외로\s*한다|제외한다|적용하지\s*아니한다")
# an exception the parser cannot tie to a reference, in the condition or its 단서 ("상습범은 제외한다", "그러하지 아니하다")
_EXC_MARK_RE = re.compile(r"그러하지\s*아니하다|예외로\s*한다|제외한다|적용하지\s*아니한다")
# "고소가 있는 경우에만 공소를 제기할 수 있다", "공정거래위원회가 고발하는 경우에만 …": the 경우에만 of the condition's
# own trigger, not a narrowing (#122); any other 경우에만 stays a scope mark
_OWN_ONLY_RE = re.compile(r"(?:고소|고발|고발을\s*요청|청구)[^.,]{0,20}(?:있는|하는|한)\s*(?P<only>경우에만)\s*"
                          r"공소를\s*제기할\s*수\s*있다")


def _item_scoped(masked: str) -> bool:
    """Does an 호 단서 hold a narrowing or exception mark (_ITEM_SCOPE_RE), the trigger's own 경우에만 aside?"""
    own = {m.start("only") for m in _OWN_ONLY_RE.finditer(masked)}
    return any(m.start() not in own for m in _ITEM_SCOPE_RE.finditer(masked))


_REFILING_RE = re.compile(r"다시\s*공소를\s*제기|같은\s*범죄사실로")
_PROVISO_RE = re.compile(r"다만\s*[,，]?\s")
_ANY_RE = re.compile(r"")
_HANJA_RE = re.compile(r"\([\u4e00-\u9fff]+\)")
# "이 장의 죄", "이 절에 따른 범칙행위", "이 법에 규정된 죄": a condition worded for the whole 벌칙 chapter or law
_WIDE_RE = re.compile(r"(?:(?P<this>이|본)\s*(?P<unit>장|절|법)|제(?P<no>\d+)(?P<nunit>장|절))"
                      r"(?:에\s*규정된|에서\s*규정한|에\s*따른|의)?\s*(?:죄|범칙행위)")
_PART_WORD_RE = re.compile(r"(?:이|본)\s*(?:장|절)|제\d+(?:장|절)")
# a factual prerequisite in the condition wording ("피해자의 친족인 경우에는", "회수한 경우 또는 …"): only a candidate
_PREREQ_RE = re.compile(r"친족|배우자|동거|직계|가족|(?:인|한)\s*경우|경우에는|때에는|에\s*한하여|에\s*한정하여")
# "…도 제1항의 형과 같다", "…경우에도 제1항과 같다": a sanction clause by reference to another 항 of the article
_SAME_PENALTY_RE = re.compile(r"(?:제(\d+)항|(전항))(?:의\s*형)?과\s*같다")      # "…때에도 전항의 형과 같다" (형법 제317조②)
# articles outside the 벌칙 chapter that are read for conditions only (하도급법 제32조 "고발", 관세법 제284조 ...)
COND_TITLE_RE = re.compile(r"고발|고소|공소|친고|반의사")
COND_TEXT_MAX = 600
EXC_TEXT_MAX = 300
# a condition article applied by 준용: "제328조(와 제346조)의 규정은 <대상>에 준용한다" and "<대상>(인) 경우에는 제328조를
# 준용한다" (형법 제344조, 제354조, 제361조, 제365조①) (#112)
_MUT_SRC = r"제\d+조(?:의\d+)?(?:제\d+항(?:의\d+)?)?"
_MUT_SRC_LIST = _MUT_SRC + r"(?:\s*(?:와|과|및|,|ㆍ|·)\s*" + _MUT_SRC + r")*"
_MUTREF_A_RE = re.compile(r"(?P<src>" + _MUT_SRC_LIST + r")\s*(?:의\s*규정|규정)?\s*(?:은|는)\s+(?P<tgt>[^.]*?)에\s*(?:이를\s*)?준용한다")
_MUTREF_B_RE = re.compile(r"(?P<tgt>[^.]*?)(?:경우에는|때에는|에\s*관하여는|에\s*대하여는|에는)\s*(?P<src>" + _MUT_SRC_LIST
                          + r")\s*(?:의\s*규정)?\s*(?:을|를)\s*준용한다")

_LTOKEN_RE = re.compile(r"제(\d+)(조|항|호|목)(?:의(\d+))?")
_LRANGE_GAP_RE = re.compile(r"\s*(?:부터|내지|~)\s*")
_LLIST_GAP_RE = re.compile(r"\s*(?:까지)?\s*(?:,|ㆍ|·|및|또는|와|과|이나|나)\s*")
_LPAREN_GAP_RE = re.compile(r"\s*\(\s*")                 # "제2항(제1호는 제외한다)": the 호 is that 항's
_LNARROW_GAP_RE = re.compile(r"\s*의\s*죄\s*중\s*")      # "제1항의 죄 중 제3호에 해당하는 죄": narrowed to that 호
_LSUBSET_RE = re.compile(r"\s*의\s*죄\s*중\s*(?!제\d)")   # "제1항의 죄 중 업무상과실치상죄": only some of them
_LSAME_ART_RE = re.compile(r"같은\s*조\s*$")              # "같은 조 제2항": the article named last
# a list without an article ("제1항의 죄", "제1호 및 제2호의 경우") is a reference only when it is followed by 의 죄/경우
_LREL_TAIL_RE = re.compile(r"\s*(?:까지)?\s*(?:(?:의|에\s*(?:따른|규정된|해당하는))\s*(?:죄|경우|행위|미수범)|(?:은|는)\s*제외)")
# what makes a reference in a 단서 the subject of the exception ("…를 위반한 경우", "…의 경우", "…는 제외한다"), not a
# qualifier ("제43조의2에 따라 명단 공개된 체불사업주가 …")
_EXC_TAIL_RE = re.compile(r"\s*(?:까지)?\s*(?:의\s*(?:경우|죄|행위|미수범)|(?:을|를)\s*위반|에\s*해당하는|(?:은|는|을|를)\s*제외|"
                          r"에\s*(?:따른|규정된)\s*죄)")
_REF_LEVEL = {"조": 0, "항": 1, "호": 2}
_UNIT = ("조", "항", "호")


def condition_kind(text: Any) -> Optional[str]:
    """반의사불벌 / 친고 / 고발필요 / other for a clause that limits prosecution; None otherwise. "고발을 요청할 수
    있다" or "공소를 제기한 경우" is not a condition; "죄의 고발에 관하여는 「…」 제129조를 준용한다" is 고발필요."""
    t = _HANJA_RE.sub("", _prep(text)) if isinstance(text, str) else ""     # "공소(公訴)를"
    for kind, rx in _COND_KINDS:
        if rx.search(t):
            if kind == "other" and ("공소시효" in t or _REFILING_RE.search(t)):
                # "공소시효가 완성되어 공소를 제기할 수 없는" (a time bar) and "보호처분이 확정된 경우에는 … 같은 범죄사실로
                # 다시 공소를 제기할 수 없다" (재소 금지, 가정폭력처벌법 제16조) are no conditions (#112)
                return None
            return kind
    return None


def _num(label: Optional[str], unit: str) -> Optional[tuple]:
    m = re.match(r"제(\d+)" + unit + r"(?:의(\d+))?", label or "")
    return (int(m.group(1)), int(m.group(2) or 0)) if m else None


def _after_parens(masked: str, pos: int) -> int:
    """The position after any parenthesis blocks that start at ``pos`` ("제4호(…)에 해당하는": after the ")")."""
    while True:
        j = pos
        while j < len(masked) and masked[j] == " ":
            j += 1
        if j >= len(masked) or masked[j] != "(":
            return pos
        depth = 0
        while j < len(masked):
            if masked[j] == "(":
                depth += 1
            elif masked[j] == ")":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        pos = j + 1


def parse_ref_list(masked: str) -> list[dict]:
    """The references of a (masked) clause with list carry-over: in "제41조제1항, 제2항제1호ㆍ제2호 및 제3항" every 항
    and 호 belongs to 제41조 and "제1호ㆍ제2호" to its 제2항; "제137조제1항제1호부터 제4호까지, 제6호" is 제137조제1항
    제1호~제4호 and 제6호; "제3호의2부터 제3호의7까지" includes the 가지 numbers between. "같은 조 제2항" is the article
    named last, "제2항(제1호는 제외한다)" puts the 호 under that 항, "제1항의 죄 중 제3호" narrows to 제1항제3호, and a
    range across articles ("제3조제1항제1호부터 제4조제2항까지") covers those articles whole. Each reference is
    {조, 항, 호: (lo, hi) or None, start, end, group, group_start, group_end, other_law}; 조 None is a reference into the same
    article ("제1항의 죄"), kept only when the list is followed by 의 죄/경우 or "는 제외". A list ends at other wording."""
    refs: list[dict] = []
    cur: Optional[dict] = None
    prev_end: Optional[int] = None
    last_art = None
    gid = -1
    for m in _LTOKEN_RE.finditer(masked):
        unit = m.group(2)
        gap = masked[prev_end:m.start()] if prev_end is not None else None
        if unit == "목":       # a 목 narrows below the 호: coverage is kept at the 호
            if cur is not None and gap == "":
                cur["end"] = prev_end = m.end()
            continue
        val = (int(m.group(1)), int(m.group(3) or 0))
        lvl = _REF_LEVEL[unit]
        if cur is not None and gap == "" and (cur.get("_lock") or lvl > cur["_last"]):
            if not cur.get("_lock"):
                cur[unit] = (val, val)
                cur["_last"] = lvl
            cur["end"] = prev_end = m.end()
            continue
        if cur is not None and gap is not None and _LRANGE_GAP_RE.fullmatch(gap) and lvl <= cur["_last"] and cur[unit]:
            lo = cur[unit][0]
            cur[unit] = (lo, max(lo, val))
            for u in _UNIT[lvl + 1:]:
                cur[u] = None
            if lvl == 0 and cur["_last"] > 0:
                cur["_lock"] = True      # "제3조제1항제1호부터 제4조제2항까지": the articles whole
            cur["_last"] = lvl
            cur["end"] = prev_end = m.end()
            continue
        narrow = cur is not None and gap is not None and lvl > 0 and _LNARROW_GAP_RE.fullmatch(gap)
        inherit = narrow or (cur is not None and gap is not None and lvl > 0 and _LPAREN_GAP_RE.fullmatch(gap))
        if cur is not None and gap is not None and not inherit and _LLIST_GAP_RE.fullmatch(gap) \
                and (lvl == 0 or cur["조"] is not None or cur["_rel"]):
            new = {"조": cur["조"] if lvl > 0 else (val, val), "항": cur["항"] if lvl > 1 else None, "호": None,
                   "_rel": cur["_rel"] if lvl > 0 else False, "group": cur["group"], "group_start": cur["group_start"],
                   "other_law": cur["other_law"] if lvl > 0 else bool(_OTHER_LAW_PREFIX_RE.search(masked[max(0, m.start() - 12):m.start()]))}
            if lvl > 0:
                new[unit] = (val, val)
        elif inherit:
            if narrow:     # "제1항의 죄 중 제3호": the 제1항 reference becomes 제1항제3호
                refs = [r for r in refs if r["group"] != cur["group"]]
            new = {"조": cur["조"], "항": cur["항"] if lvl > 1 else None, "호": None, "_rel": cur["_rel"],
                   "group": cur["group"] if narrow else gid + 1, "group_start": cur["group_start"] if narrow else m.start(),
                   "other_law": cur["other_law"]}
            new[unit] = (val, val)
            if not narrow:
                gid += 1
        else:
            gid += 1
            same = lvl > 0 and last_art is not None and _LSAME_ART_RE.search(masked[max(0, m.start() - 8):m.start()])
            new = {"조": (val, val) if lvl == 0 else (last_art if same else None),
                   "항": (val, val) if lvl == 1 else None,
                   "호": (val, val) if lvl == 2 else None, "_rel": lvl > 0 and not same, "group": gid, "group_start": m.start(),
                   "other_law": bool(_OTHER_LAW_PREFIX_RE.search(masked[max(0, m.start() - 12):m.start()]))}
        new.update(start=m.start(), end=m.end(), _last=lvl)
        refs.append(new)
        cur = new
        if new["조"] is not None and not new["other_law"]:
            last_art = new["조"]
        prev_end = m.end()
    ends: dict = {}
    for r in refs:
        ends[r["group"]] = max(ends.get(r["group"], 0), r["end"])
    out = []
    for r in refs:
        if r["_rel"] and not _LREL_TAIL_RE.match(masked, _after_parens(masked, ends[r["group"]])):
            continue
        r["group_end"] = ends[r["group"]]
        r["subset"] = bool(_LSUBSET_RE.match(masked, _after_parens(masked, r["group_end"])))
        out.append({k: v for k, v in r.items() if not k.startswith("_")})
    return out


def _ref_label(ref: dict, own: str = "") -> str:
    def one(rng: tuple, unit: str) -> str:
        def s(t: tuple) -> str:
            return f"제{t[0]}{unit}" + (f"의{t[1]}" if t[1] else "")
        return s(rng[0]) if rng[0] == rng[1] else f"{s(rng[0])}부터 {s(rng[1])}까지"
    return ((one(ref["조"], "조") if ref["조"] else own) + (one(ref["항"], "항") if ref["항"] else "")
            + (one(ref["호"], "호") if ref["호"] else ""))


def _covers_article(ref: dict, article: int, branch: int) -> bool:
    return ref["조"] is not None and not ref["other_law"] and ref["조"][0] <= (article, branch) <= ref["조"][1]


def _ref_quals(ref: dict, own_para: Optional[tuple]) -> tuple:
    rp = ref["항"]
    if rp is None and ref["조"] is None and ref["호"] is not None and own_para is not None:
        rp = (own_para, own_para)     # a bare "제1호" in a 항 is that 항's 호
    return rp, ref["호"]


def _art_matches(ref: dict, art: tuple, own: tuple) -> bool:
    if ref["other_law"]:
        return False
    if ref["조"] is None:
        return art == own
    return ref["조"][0] <= art <= ref["조"][1]


def _covers_hit(ref: dict, key: tuple, own: tuple, own_para: Optional[tuple]) -> bool:
    """Whether a reference covers the whole penal clause ``key`` = (조, 항, 호). A reference without 항 covers every 항
    (and one without 호 every 호); one with a 항 or 호 covers only those."""
    art, para, item = key
    if not _art_matches(ref, art, own):
        return False
    rp, ri = _ref_quals(ref, own_para)
    if rp is not None and (para is None or not rp[0] <= para <= rp[1]):
        return False
    if ri is not None and (item is None or not ri[0] <= item <= ri[1]):
        return False
    return True


def _overlaps_hit(ref: dict, key: tuple, own: tuple, own_para: Optional[tuple]) -> bool:
    """Whether a reference names a part of the penal clause ``key`` (제136조제3항제2호 is part of 제136조제3항)."""
    art, para, item = key
    if not _art_matches(ref, art, own):
        return False
    rp, ri = _ref_quals(ref, own_para)
    if rp is not None and para is not None and not rp[0] <= para <= rp[1]:
        return False
    if ri is not None and item is not None and not ri[0] <= item <= ri[1]:
        return False
    return True


def _exception_subject(masked: str, ref: dict) -> bool:
    return bool(_EXC_TAIL_RE.match(masked, _after_parens(masked, ref["group_end"])))


def _exception_type(masked: str, ref: dict) -> str:
    """"full" when the 단서 (or the "(… 제외한다)" parenthesis) names the reference list with nothing in front of it
    ("2. 제136조제3항제2호 …의 경우", "다만, 제36조를 위반한 경우에는 그러하지 아니하다"); "conditional" when it is
    qualified ("영리를 목적으로 …", "명단 공개된 체불사업주가 …")."""
    gs = ref["group_start"]
    i, depth, seg = gs - 1, 0, 0
    while i >= 0:
        ch = masked[i]
        if ch == ")":
            depth += 1
        elif ch == "(":
            if depth == 0:
                seg = i + 1
                break
            depth -= 1
        elif ch == "\n" and depth == 0:
            seg = i + 1
            break
        i -= 1
    prefix = re.sub(r"^\s*(?:다만\s*[,，]?)?\s*(?:\d+(?:의\d+)?\.)?\s*", "", masked[seg:gs])
    return "full" if not prefix.strip() else "conditional"


def _paren_spans(masked: str) -> list[tuple[int, int]]:
    spans, stack = [], []
    for i, ch in enumerate(masked):
        if ch == "(":
            stack.append(i)
        elif ch == ")" and stack:
            spans.append((stack.pop(), i + 1))
    return spans


def _line(raw: str, masked: str, pos: int) -> str:
    """The raw line (a 단서 or one of its 호) holding masked position ``pos`` (masking keeps the line breaks)."""
    lines = raw.split("\n")
    idx = min(masked.count("\n", 0, pos), len(lines) - 1)
    t = lines[idx].strip()
    return t if len(t) <= EXC_TEXT_MAX else t[:EXC_TEXT_MAX] + "…"


def _split_proviso(text: str) -> tuple[str, str]:
    """(main, proviso) of a clause: the proviso starts at "다만," (raw text, not masked)."""
    m = _PROVISO_RE.search(text)
    return (text[:m.start()], text[m.start():]) if m else (text, "")


def _hit_key(h: dict) -> tuple:
    m = re.match(r"제(\d+)조(?:의(\d+))?", h["article"])
    art = (int(m.group(1)), int(m.group(2) or 0)) if m else (0, 0)
    return art, _num(h["paragraph"], "항"), _num(h["item"], "호")


def _hit_label(h: dict) -> str:
    return h["article"] + (h["paragraph"] or "") + (h["item"] or "")


def own_penal_clauses(arts: list[dict], article: int, branch: int) -> list[dict]:
    """The sanction clauses of 제``article``조 itself when it is a penal article (특허법 제225조①): pseudo penalties
    {article, paragraph, item, scope, is_fine, text} that the article's own condition paragraph ("제1항의 죄는 …",
    "제1항제3호의 죄는 …") refers to. A sanction clause that lists 호 gives one per 호; "…도 제1항의 형과 같다" and
    "…경우에도 제1항과 같다" are sanction clauses too."""
    out = []
    for art in arts:
        if (art["number"], art["branch"]) != (article, branch):
            continue
        para_kinds: dict = {}
        for cl in art["units"]:
            if cl.get("is_item"):
                continue
            kinds = parse_penalty_kinds(cl["text"])
            if not kinds:
                m = _SAME_PENALTY_RE.search(_prep(cl["text"]))
                prev = _num(cl["paragraph"], "항")
                if m and (m.group(1) or (prev and prev[0] > 1)):
                    kinds = para_kinds.get(f"제{m.group(1) or prev[0] - 1}항") or []
            if not kinds:
                continue
            para_kinds[cl["paragraph"]] = kinds
            fine = any(k["kind"] == "과태료" for k in kinds)
            # the 호 are the offences only when the main sentence lists them ("다음 각 호의 어느 하나에 해당하는 자는");
            # "다만, 다음 각 호의 경우에는 …에 처한다" (지방세기본법 제102조①) keeps the clause whole
            items = [it for it in art["units"] if it.get("is_item") and it["paragraph"] == cl["paragraph"]
                     and it.get("header") == cl["text"]] if "각 호" in _split_proviso(cl["text"])[0] else []
            for u in items or [cl]:
                out.append({"article": art["label"], "paragraph": u["paragraph"], "item": u["item"], "scope": art["scope"],
                            "is_fine": fine, "own": True, "text": u["text"] + ("\n" + cl["text"] if items else "")})
    return out


def condition_sources(arts: list[dict]) -> dict:
    """{label: {kind, text, pre}} for the articles of a law with a condition clause of their own (형법 제328조), the
    sources that a "제328조의 규정은 …에 준용한다" article may apply elsewhere (#112)."""
    out = {}
    for a in arts:
        for cl in a["units"]:
            if cl.get("is_item"):
                continue
            kind = condition_kind(cl["text"])
            if kind and not _MUT_RE.search(_prep(cl["text"])):
                masked = _prep(cl["text"])
                refs = [r for r in parse_ref_list(masked) if not r["other_law"]]
                line = cl["text"].strip().split("\n")[0]
                out[a["label"]] = {"kind": kind, "text": line if len(line) <= EXC_TEXT_MAX else line[:EXC_TEXT_MAX] + "…",
                                   "pre": _prerequisite(masked, refs)}
                break
    return out


def condition_articles(all_arts: list[dict], penal: list[dict], sources: Optional[dict] = None) -> list[dict]:
    """The articles outside ``penal`` (the 벌칙 provisions) read for conditions, in body order: titled 고발/고소/공소/…,
    "죄의 고발에 관하여는 … 준용", worded as a condition whatever the title ("…의 죄는 그 외국정부의 명시한 의사에 반하여
    공소를 제기할 수 없다", 형법 제110조 피해자의 의사) (#112), or applying such an article by 준용 (형법 제344조)."""
    sources = condition_sources(all_arts) if sources is None else sources
    labels = {a["label"] for a in penal}
    out = []
    for a in all_arts:
        if a["label"] in labels or a["scope"] != "condition_title":
            continue
        if COND_TITLE_RE.search(a["title"]) or COND_TEXT_SCAN_RE.search(a["text"]):
            out.append(a)
        elif a["label"] in sources:
            out.append(dict(a, by_wording=True))      # found by its wording only: see find_prosecution_conditions
        elif (("준용" in a["text"] and any(
                    m.group(0) in sources and m.group(0) != a["label"]
                    for rx in (_MUTREF_A_RE, _MUTREF_B_RE) for mm in rx.finditer(_prep(a["text"]))
                    for m in _TOKEN_RE.finditer(mm.group("src"))))):
            out.append(a)
    return out


def find_prosecution_conditions(arts: list[dict], article: int, branch: int, hits: list[dict],
                                mutatis_sources: Optional[dict] = None, query_art: Optional[dict] = None) -> list[dict]:
    """The clauses that limit prosecution (반의사불벌, 친고 = 고소가 있어야, 고발이 있어야, 전속고발의 준용, …) of the law's
    벌칙 provisions and of articles titled 고발/고소/공소 (``arts``), for the article. ``hits`` are the direct penalties
    (plus, when the article is itself penal, its own sanction clauses); 과태료 clauses are not prosecuted and are left out.

    A clause attaches when its condition wording names 제``article``조 (same reference rules, roles and confidence as
    the penalties; ``article_scope`` when it names only some 항/호 of it), names one of the penal clauses ("제111조의 죄",
    "제41조제1항, 제2항제1호ㆍ제2호 및 제3항의 죄" with list carry-over, "제1항의 죄" in the same article), says "이 장의 죄"
    while the penal clause is in that 벌칙 chapter, or (an article titled 고발/고소 that names no article) speaks for the
    whole law (``law_wide``, low confidence). Its 단서 or a "(… 제외한다)" parenthesis whose subject ("…를 위반한 경우",
    "…의 경우", "…는 제외") is the same article or penal clause is an exception: ``full`` (nothing else in front) or
    ``conditional`` (only for some cases); a reference that only qualifies ("제43조의2에 따라 명단 공개된 …") is not.
    A full exception of the whole clause makes ``applies`` false; of a part of it, the part goes to ``excepted_parts``.
    A condition written inside the 단서 is its own entry (``nested_in_proviso``). Never mixed into the penalties."""
    hits = [h for h in hits if not h.get("is_fine")]
    keys = [(h, _hit_key(h)) for h in hits]
    headings = {a["label"]: a.get("headings") or {} for a in arts}

    def same_part(h: dict, art: dict, level: int, number: Optional[str] = None) -> bool:
        """"이 장"/"본장": the 편·장 (절 for 절) of the condition article; "제N장": that numbered 장 of the same 편."""
        a = headings.get(h["article"]) or h.get("headings") or {}
        b = art.get("headings") or {}
        if level not in a:
            return False
        if number is not None:
            return a.get(level) == number and all(a.get(k) == b.get(k) for k in a if k < level)
        return {k: v for k, v in a.items() if k <= level} == {k: v for k, v in b.items() if k <= level}

    out: list[dict] = []
    seen = set()
    attempt_refs = []
    if query_art is not None and _ATTEMPT_RE.search(_prep(query_art["text"])):
        attempt_refs = [r for r in parse_ref_list(_prep(query_art["text"])) if r["조"] and not r["other_law"]]

    def mutatis_entries(art: dict, cl: dict, own: tuple) -> list[dict]:
        """"제328조의 규정은 제329조 내지 제332조의 죄 … 에 준용한다", "…본장의 죄에 준용한다", "…피해자의 친족인 경우에는
        제328조를 준용한다": a condition article of this law applied by 준용 to the article's offences. Always a
        candidate (the 준용 may change the condition), with the source condition and its prerequisite (#112)."""
        res = []
        masked = _prep(cl["text"])
        own_para = _num(cl["paragraph"], "항")
        for rx in (_MUTREF_A_RE, _MUTREF_B_RE):
            for mm in rx.finditer(masked):
                if _OTHER_LAW_PREFIX_RE.search(masked[max(0, mm.start("src") - 12):mm.start("src")]):
                    continue           # "같은 법 제N조를 준용한다": another law's article
                srcs = [lab for lab in dict.fromkeys(f"제{t.group(1)}조" + (f"의{t.group(3)}" if t.group(3) else "")
                                                     for t in _LTOKEN_RE.finditer(mm.group("src")) if t.group(2) == "조")
                        if lab in mutatis_sources and lab != art["label"]]
                if not srcs:
                    continue
                tgt, t0 = mm.group("tgt"), mm.start("tgt")
                trefs = [r for r in parse_ref_list(tgt) if not r["other_law"]]
                art_refs = [r for r in trefs if _covers_article(r, article, branch)]
                tied = [h for h, k in keys if any(_covers_hit(r, k, own, own_para) for r in trefs)]
                ref_text = ", ".join(dict.fromkeys(_ref_label(r) for r in (art_refs or trefs)))
                wm = _WIDE_RE.search(tgt)
                if wm and (wm.group("unit") or wm.group("nunit")) in ("장", "절"):
                    unit = wm.group("unit") or wm.group("nunit")
                    number = f"제{wm.group('no')}{unit}" if wm.group("no") else None
                    tied += [h for h, _ in keys if same_part(h, art, 2 if unit == "장" else 3, number)
                             and not any(h is x for x in tied)]
                    ref_text = ref_text or re.sub(r"\s+", " ", wm.group(0))
                attempt = False
                if not (art_refs or tied) and attempt_refs:
                    # the queried article punishes attempts ("제329조 내지 제341조의 미수범은 처벌한다", 형법 제342조): the
                    # 준용 reaches it when it names 미수범 of those offences, or speaks for the whole chapter (형법 제352조)
                    attempt = ("미수범" in tgt and any(r["조"] and a["조"][0] <= r["조"][1] and r["조"][0] <= a["조"][1]
                                                    for r in trefs for a in attempt_refs)) or bool(
                        wm and (wm.group("unit") or wm.group("nunit")) in ("장", "절") and query_art is not None
                        and same_part({"article": query_art["label"], "headings": query_art.get("headings")}, art,
                                      2 if (wm.group("unit") or wm.group("nunit")) == "장" else 3,
                                      f"제{wm.group('no')}{wm.group('nunit')}" if wm.group("no") else None))
                if not (art_refs or tied or attempt):
                    continue
                key = (art["label"], cl["paragraph"], cl["item"], "mutatis", mm.start())
                if key in seen:
                    continue
                seen.add(key)
                src = mutatis_sources[srcs[0]]
                e = {"article": art["label"], "article_title": art["title"], "paragraph": cl["paragraph"],
                     "item": cl["item"], "kind": src["kind"], "applies": True,
                     "names_article": bool(art_refs) or any(h.get("own") for h in tied),
                     "matched_via": "mutatis_reference", "reference": ref_text, "reference_role": "direct",
                     "via_mutatis_mutandis": {"article": srcs[0], "same_law": True},
                     "condition_text": src["text"]}
                if tied and not art_refs:
                    e["applies_to"] = [_hit_label(h) for h in tied]
                if attempt:
                    e["applies_to"] = [query_art["label"]]
                    e["attempt"] = True          # the 미수범 of the offences the 준용 names
                    if "미수범" in tgt and trefs:
                        e["reference"] = ref_text + "의 미수범"
                pre = _prerequisite(tgt, trefs)
                if rx is _MUTREF_B_RE:     # "…지은 사람이 피해자의 친족인 경우에는 제328조를": read through "경우"
                    lead = masked[:mm.start("src")]
                    pre = _prerequisite(lead, [r for r in parse_ref_list(lead) if not r["other_law"]]) or pre
                if pre:
                    line = _line(cl["text"], masked, t0)
                    e["prerequisite"], e["_pre"] = line, pre
                elif src.get("pre"):
                    e["prerequisite"], e["_pre"] = src["text"], src["pre"]
                e["clause_text"] = cl["text"] if len(cl["text"]) <= CLAUSE_TEXT_MAX else cl["text"][:CLAUSE_TEXT_MAX] + "…"
                _assess(e)
                res.append(e)
        return res
    for art in arts:
        if "양벌" in art["title"]:
            continue
        own = (art["number"], art["branch"])
        for cl in art["units"]:
            in_item = bool(cl.get("is_item"))
            if in_item and not parse_penalty_kinds(cl.get("header") or ""):
                continue      # an 호 under a condition or other clause is read with that clause (below)
            head = cl["text"]
            main, proviso = _split_proviso(head)
            # the 호 under a clause that is itself a sanction are the offences, not part of the condition
            items = [] if in_item or parse_penalty_kinds(head) else [
                it["text"] for it in art["units"]
                if it.get("is_item") and it["paragraph"] == cl["paragraph"] and it.get("header") == head]
            if items:
                block = "\n" + "\n".join(items)
                if proviso and "각 호" in proviso:
                    proviso += block       # "다만, 다음 각 호의 경우에는 그러하지 아니하다": the 호 are the exceptions
                else:
                    main += block
            # an offence 호 under a sanction clause counts only through its own 단서 ("1. 제19조 …를 위반한 자. 다만,
            # 제19조 …를 위반한 자에 대한 공소는 고소가 있어야 한다", 의료법 제88조제1호) (#112)
            kind = None if in_item else condition_kind(main)
            in_proviso = False
            if kind:
                cond, exc = main, proviso
            else:
                kind = condition_kind(proviso)
                if not kind:
                    if mutatis_sources and not in_item and "준용" in head:
                        out.extend(mutatis_entries(art, cl, own))
                    continue
                in_proviso = True
                cond, exc = proviso, ""
            own_para = _num(cl["paragraph"], "항")
            me = (own, own_para, _num(cl["item"], "호"))
            ckeys = [(h, k) for h, k in keys if k == me] if in_item else keys     # an 호 단서: that 호 only
            m_c, m_e = _prep(cond), _prep(exc) if exc else ""
            mutatis = None
            mm = _MUT_SEG_RE.search(m_c)
            if mm and kind == "고발필요" and not re.search(r"고발이\s*(?:있어야|없으면)|고발을\s*기다려", m_c):
                m_c = mm.group(1)          # only the "…에 따른 죄의 고발에 관하여는 …를 준용한다" part counts
                rm = _MUT_RAW_RE.search(cond)
                mutatis = {"law": rm.group(1), "article": rm.group(2)} if rm else {}
            refs_c = [r for r in parse_ref_list(m_c) if not r["other_law"]]
            excl_c = [r for r in refs_c if _role(m_c, r["start"]) == "exception"]
            pos_c = [r for r in refs_c if r not in excl_c]
            nested = [s for s in _paren_spans(m_e) if condition_kind(m_e[s[0]:s[1]])]
            refs_e = [r for r in parse_ref_list(m_e)
                      if not r["other_law"] and not any(a <= r["start"] < b for a, b in nested)]
            # exception subjects only: "…를 위반한 경우", "…의 경우", "(…는 제외한다)"; a qualifier is not one
            exc_refs = [(m_c, cond, r) for r in excl_c if _exception_subject(m_c, r)] + \
                       [(m_e, exc, r) for r in refs_e if _exception_subject(m_e, r)]

            def x_of(mt, raw, r):
                return {"type": _exception_type(mt, r), "reference": _ref_label(r, art["label"]), "text": _line(raw, mt, r["start"])}

            entry: Optional[dict] = None
            tied: list[dict] = []
            target_art = False
            subset = False
            art_refs = [r for r in pos_c if _covers_article(r, article, branch)]
            # a named penal clause is the precise tie ("제1항제1호의 죄는 제35조의3제1항에 따른 명령을 신청한 자의 고소가 …")
            cov = [(h, r) for h, k in ckeys for r in pos_c if _covers_hit(r, k, own, own_para)]
            if art_refs and not cov:
                det = find_refs_detailed(cond, article, branch)
                best = min(det, key=lambda r: _ROLE_ORDER[r["role"]]) if det else {"role": "direct"}
                labels = list(dict.fromkeys(_ref_label(r) for r in art_refs))
                entry = {"matched_via": "article", "names_article": True, "reference": ", ".join(labels),
                         "reference_role": best["role"]}
                if best.get("confidence"):
                    entry["role_confidence"] = best["confidence"]
                if all(r["항"] or r["호"] for r in art_refs):
                    entry["article_scope"] = labels      # "제52조제2항제2호": only that part of the article
                target_art = True
            elif cov:
                tied = list({id(h): h for h, _ in cov}.values())
                if any(r["subset"] for _, r in cov):
                    subset = True
                entry = {"matched_via": "penal_article", "names_article": bool(art_refs) or any(h.get("own") for h in tied),
                         "reference": ", ".join(dict.fromkeys(_ref_label(r, art["label"] if r["조"] is None else "") for _, r in cov)),
                         "reference_role": min((_role(m_c, r["start"]) for _, r in cov), key=lambda x: _ROLE_ORDER[x])}
            elif in_item and not refs_c and ckeys:
                # an 호 단서 naming nothing ("…폭행ㆍ협박한 자. 다만, 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다",
                # 약사법 제93조제1항제2호의3) speaks for that 호 itself (#112)
                tied = [h for h, _ in ckeys]
                entry = {"matched_via": "penal_article", "names_article": any(h.get("own") for h in tied),
                         "reference": _hit_label(tied[0]), "reference_role": "direct"}
                if kind == "other" or _item_scoped(m_c):
                    # "다만, 협박한 자는 …", "과실로 위반한 자에 대하여는 …", "이 호의 죄 중 …", "「형법」 …", "전호의 죄는 …",
                    # "…없으나, 상습적으로 범한 자는 그러하지 아니하다", "자수한 자 … 공소를 제기할 수 없다": only a part
                    # of the 호, or an exception: a candidate (#112 review)
                    entry["_scope_marked"] = True
            else:
                wm = _WIDE_RE.search(m_c)
                if wm:
                    unit = wm.group("unit") or wm.group("nunit")
                    if unit == "법":
                        # "이 법에 따른 범칙행위", "본법의 죄": law-wide, only for 고발 (조세범 처벌법 제21조)
                        tied = [h for h, _ in ckeys] if kind == "고발필요" else []
                        via = "law_wording"
                    else:
                        lvl = 2 if unit == "장" else 3
                        number = f"제{wm.group('no')}{unit}" if wm.group("no") else None
                        tied = [h for h, _ in ckeys if same_part(h, art, lvl, number)]
                        via = "chapter_wording"
                    if tied:
                        entry = {"matched_via": via, "names_article": any(h.get("own") for h in tied),
                                 "reference": re.sub(r"\s+", " ", wm.group(0)), "reference_role": "direct"}
                elif (not refs_c and kind == "고발필요" and hits and not _PART_WORD_RE.search(m_c)
                      and COND_TITLE_RE.search(art["title"])):
                    tied = [h for h, _ in ckeys]       # "관세범에 관하여는 … 고발이 없으면": the law's own offences
                    entry = {"matched_via": "law_wide", "names_article": False, "reference": "",
                             "reference_role": "direct", "role_confidence": "low"}
                elif own == (article, branch) and refs_c:
                    # the penal article's own condition paragraph naming duty articles (근로기준법 제107조② for 제107조):
                    # it covers the own sanction clauses only as far as they punish those articles
                    def arts_of(text):
                        return {r["조"] for r in parse_ref_list(_prep(text)) if r["조"] and not r["other_law"]}
                    named = {r["조"] for r in pos_c if r["조"]}
                    tied = [h for h, _ in ckeys if h.get("own") and named & arts_of(h.get("text", ""))]
                    if tied:
                        # the scope lists the duty articles named outside parentheses ("제21조제2항(제40조의2제4항에서
                        # 준용하는 경우를 포함한다)": 제21조제2항 only)
                        direct = [r for r in pos_c if r["조"] and _role(m_c, r["start"]) == "direct"]
                        labels = list(dict.fromkeys(_ref_label(r) for r in (direct or [r for r in pos_c if r["조"]])))
                        entry = {"matched_via": "own_article_duties", "names_article": True, "reference": ", ".join(labels),
                                 "reference_role": "direct", "article_scope": labels}

            if entry is None:
                # named only as the subject of an exception: a whole-article exception means the condition does not apply;
                # one that names only some 항/호 implies the condition otherwise covers the article
                xa = [(mt, raw, r) for mt, raw, r in exc_refs if _covers_article(r, article, branch)]
                xh = [(h, [(mt, raw, r) for mt, raw, r in exc_refs if _overlaps_hit(r, k, own, own_para)]) for h, k in ckeys]
                xh = [(h, x) for h, x in xh if x]
                if xa:
                    whole = [t for t in xa if not (t[2]["항"] or t[2]["호"])]
                    xs = [x_of(*t) for t in xa]
                    entry = {"matched_via": "exception_only", "names_article": True,
                             "reference": ", ".join(dict.fromkeys(x["reference"] for x in xs)),
                             "reference_role": "exception", "exceptions": xs}
                    if whole and any(x_of(*t)["type"] == "full" for t in whole):
                        entry["applies"] = False
                    else:
                        entry["applies"] = None
                        entry["role_confidence"] = "low"      # read from the exception only
                        parts = [x["reference"] for x, t in zip(xs, xa) if x["type"] == "full" and (t[2]["항"] or t[2]["호"])]
                        if parts:
                            entry["excepted_parts"] = list(dict.fromkeys(parts))
                elif xh:
                    xs = [x_of(*t) for _, ts in xh for t in ts]
                    full_cover = [h for h, ts in xh if any(x_of(*t)["type"] == "full" and
                                                           _covers_hit(t[2], _hit_key(h), own, own_para) for t in ts)]
                    entry = {"matched_via": "exception_only", "names_article": False,
                             "reference": ", ".join(dict.fromkeys(x["reference"] for x in xs)),
                             "reference_role": "exception", "exceptions": xs,
                             "applies": False if len(full_cover) == len(xh) else None,
                             "applies_to": [_hit_label(h) for h, _ in xh]}
            else:
                if target_art:
                    xa = [(mt, raw, r) for mt, raw, r in exc_refs if _covers_article(r, article, branch)]
                    xs = [x_of(*t) for t in xa]
                    whole_full = any(x["type"] == "full" and not (t[2]["항"] or t[2]["호"]) for x, t in zip(xs, xa))
                    entry["applies"] = not whole_full
                    parts = [x["reference"] for x, t in zip(xs, xa) if x["type"] == "full" and (t[2]["항"] or t[2]["호"])]
                    if parts and not whole_full:
                        entry["excepted_parts"] = list(dict.fromkeys(parts))
                else:
                    xs, excepted, parts = [], [], []
                    for h in tied:
                        k = _hit_key(h)
                        for mt, raw, r in exc_refs:
                            if _covers_hit(r, k, own, own_para):
                                x = x_of(mt, raw, r)
                                xs.append(x)
                                if x["type"] == "full":
                                    excepted.append(h)
                            elif _overlaps_hit(r, k, own, own_para):
                                x = dict(x_of(mt, raw, r), partial=True)
                                xs.append(x)
                                if x["type"] == "full":
                                    parts.append(x["reference"])
                    still = [h for h in tied if not any(h is e for e in excepted)]
                    entry["applies"] = bool(still)
                    entry["applies_to"] = [_hit_label(h) for h in (still or tied)]
                    if excepted and still:
                        entry["excepted"] = [_hit_label(h) for h in excepted]   # the 단서 takes these out
                    if parts and still:
                        entry["excepted_parts"] = list(dict.fromkeys(parts))
                    if any(h.get("role_confidence") for h in still or tied):
                        entry["role_confidence"] = "low"    # the penal clause itself may only describe the article
                if xs:
                    entry["exceptions"] = list({(x["type"], x["reference"], x["text"]): x for x in xs}.values())
            if (entry is not None and art.get("by_wording") and kind == "other" and entry["matched_via"] != "penal_article"
                    and not (entry["matched_via"] == "article" and any(h.get("own") for h, _ in keys))):
                # a bare "공소를 제기할 수 없다" in an article found by its wording only counts when it names a penal clause
                # of the answer or the penal article queried itself; naming a duty or procedure article is not enough
                # (가정폭력처벌법 제16조 for 제40조) (#112 review)
                entry = None
            if (entry is not None and not exc_refs and entry.get("applies") is not False
                    and (_EXC_MARK_RE.search(m_e) or _EXC_MARK_RE.search(m_c))):
                # "…공소를 제기할 수 없다. 다만, 상습적으로 범한 자는 그러하지 아니하다": an exception the parser cannot tie
                # to a reference, so the condition may not hold for every offender (#112 review). A mark in the
                # condition text itself is not in a 단서: the reason says so (#122)
                if not entry.get("_scope_marked"):
                    entry["_scope_marked"] = True if _EXC_MARK_RE.search(m_e) or in_item or in_proviso else "text"
            if entry is not None and subset:
                entry["offence_subset"] = True      # "제1항의 죄 중 …": only some offences of the clause
                entry["role_confidence"] = "low"
            if entry is not None and mutatis is not None:
                entry["via_mutatis_mutandis"] = mutatis     # 전속고발 by 준용: read the referenced article
                entry["role_confidence"] = "low"
            if entry is not None:
                pre = _prerequisite(m_c, refs_c)
                if pre:
                    first = cond.strip().split("\n")[0]
                    entry["prerequisite"] = first if len(first) <= EXC_TEXT_MAX else first[:EXC_TEXT_MAX] + "…"
                    entry["_pre"] = pre

            # conditions written inside the 단서 ("(제124조제1항제3호의 경우에는 … 처벌하지 못한다)")
            for a, b in nested:
                sub = m_e[a:b]
                srefs = [dict(r, start=r["start"] + a, group_start=r["group_start"] + a) for r in parse_ref_list(sub)
                         if not r["other_law"]]
                n_art = [r for r in srefs if _covers_article(r, article, branch)]
                # the reference the parenthesis hangs on ("제136조제3항제3호 및 제4호(제124조제1항제3호의 경우에는 …)"):
                # the condition is about that penal clause too (저작권법 제140조 단서 제1호 for 제136조제3항제4호) (#112)
                anchor = [r for r in refs_e if r["end"] <= a and not m_e[r["end"]:a].strip()]
                n_hits = [h for h, k in ckeys if any(_covers_hit(r, k, own, own_para) for r in srefs + anchor)]
                if not (n_art or n_hits):
                    continue
                nkey = (art["label"], cl["paragraph"], cl["item"], "nested", a)
                if nkey in seen:
                    continue
                seen.add(nkey)
                ne = {"article": art["label"], "article_title": art["title"], "paragraph": cl["paragraph"],
                      "item": cl["item"], "kind": condition_kind(sub), "applies": True,
                      "names_article": bool(n_art),
                      "matched_via": "article" if n_art else "penal_article",
                      "reference": ", ".join(dict.fromkeys(_ref_label(r, art["label"]) for r in (n_art or srefs))),
                      "reference_role": "direct", "nested_in_proviso": True,
                      "condition_text": _line(exc, m_e, a)}
                if n_art and all(r["항"] or r["호"] for r in n_art):
                    ne["article_scope"] = [_ref_label(r) for r in n_art]
                if not n_art:
                    ne["applies_to"] = [_hit_label(h) for h in n_hits]
                ne["clause_text"] = head if len(head) <= CLAUSE_TEXT_MAX else head[:CLAUSE_TEXT_MAX] + "…"
                _assess(ne)
                out.append(ne)

            if entry is None:
                continue
            key = (art["label"], cl["paragraph"], cl["item"])
            if key in seen:
                continue
            seen.add(key)
            res = {"article": art["label"], "article_title": art["title"], "paragraph": cl["paragraph"],
                   "item": cl["item"], "kind": kind, "applies": entry.pop("applies"), **entry}
            res["clause_text"] = head if len(head) <= CLAUSE_TEXT_MAX else head[:CLAUSE_TEXT_MAX] + "…"
            if len(head) > CLAUSE_TEXT_MAX:
                res["clause_text_truncated"] = True
            if proviso:
                p = proviso.strip()
                res["proviso"] = p if len(p) <= COND_TEXT_MAX else p[:COND_TEXT_MAX] + "…"
            if in_proviso:
                res["condition_in_proviso"] = True   # "…에 처한다. 다만, 제1호의 경우 … 공소를 제기할 수 없다"
            if in_item:
                # the 단서 of an offence 호 speaks only for that 호's offences: asserted only when that 호 is one of the
                # answer's penal clauses
                res["item_proviso"] = True
                if ckeys:
                    res.setdefault("applies_to", [art["label"] + (cl["paragraph"] or "") + (cl["item"] or "")])
                else:
                    res["_item_outside"] = True
            _assess(res)
            out.append(res)
    order = {"article": 0, "penal_article": 1, "chapter_wording": 2, "own_article_duties": 3, "law_wording": 4,
             "mutatis_reference": 5, "law_wide": 6, "exception_only": 7}
    out.sort(key=lambda d: (d["assertion"] != "asserted", d["applies"] is not True, order[d["matched_via"]],
                            _ROLE_ORDER[d["reference_role"]]))
    return out


def _prerequisite(masked: str, refs: list[dict]) -> Optional[str]:
    """The factual prerequisite the condition wording carries besides the references ("제323조의 죄를 지은 사람이
    피해자의 친족인 경우에는" -> "피해자의 친족인 경우", "그 수표를 회수한 경우 또는 …" -> "그 수표를 회수한 경우"), or
    None: the references, their tails and parentheses are removed first. The wording is a few words up to the match
    (through a "경우"/"때" right after it) so that the candidate reason names the real prerequisite."""
    t = list(masked)
    for r in refs:
        end = _after_parens(masked, r["group_end"])
        m = _EXC_TAIL_RE.match(masked, end) or _LREL_TAIL_RE.match(masked, end)
        stop = m.end() if m else r["group_end"]
        for i in range(r["group_start"], min(stop, len(t))):
            t[i] = " "
    text = "".join(t)
    while _PAREN_RE.search(text):
        text = _PAREN_RE.sub(" ", text)
    cut = min((m.start() for _, rx in _COND_KINDS for m in [rx.search(text)] if m), default=len(text))
    m = _PREREQ_RE.search(text[:cut])
    if not m:
        return None
    end = m.end()
    kin = re.match(r"친족|배우자|동거|직계|가족", m.group(0))
    # "친족" -> "친족인 경우"; "직계" -> "직계혈족ㆍ배우자ㆍ동거친족 또는 그 배우자 간"
    tail = re.match(r"[^.,]{0,40}?(?:\s간|사이|경우|때)" if kin else r"[^\s,.]{0,4}\s*(?:경우|때)", text[end:cut])
    if tail and not m.group(0).endswith(("경우", "때")):
        end += tail.end()
    head = text[:m.start()]
    k = len(head) - len(head.rstrip())
    word_start = len(head.rstrip()) if k else len(head) - len(re.search(r"\S*$", head).group(0))   # "회수한 경우": from "회수"
    words = text[:word_start].split()[-4:]
    # start after the subject or a masked reference: "…지은 사람이 | 피해자의 친족인 경우", "…작성한 자가 | 그 수표를
    # 회수한 경우", "「…」 §에 따른 | 보험 또는 공제에 가입된 경우"
    for i in range(len(words) - 1, -1, -1):
        w = words[i]
        if (len(w) >= 2 and w[-1] in "이가" and w not in ("같이",)) or re.search(r"[§¶\d()]|따른$|의한$|^다만", w):
            words = words[i + 1:]
            break
    while words and words[0] in ("는", "은", "이", "가", "을", "를", "의", "에", "도", "와", "과"):
        words = words[1:]           # a particle left over from a masked reference ("제2항의 죄는 …")
    wording = " ".join(words + [text[word_start:end]])
    return re.sub(r"(?<=경우)에는$|(?<=때)에는$", "", re.sub(r"\s+", " ", wording).strip()) or None


def _assess(c: dict) -> None:
    """``assertion``: "asserted" only when the clause names the article or one of the answer's penal clauses in full
    (the exact numbered 장/절 for chapter wording), every exception is full (or there is none) and no prerequisite or
    other doubt is present; otherwise "candidate" with ``candidate_reasons`` (the statement then only says to check
    the text). An exception-only entry is asserted only when a full exception covers the whole clause."""
    reasons = []
    xs = c.get("exceptions") or []
    if c["matched_via"] in ("law_wide", "law_wording"):
        reasons.append("법 전체 문구")
    if c["matched_via"] == "own_article_duties":
        reasons.append("이 조문 중 일부 위반행위만")
    if c["matched_via"] == "exception_only" and c.get("applies") is not False:
        reasons.append("예외(단서)에서만 언급")
    if any(x["type"] == "conditional" for x in xs):
        reasons.append("단서·괄호에 조건부 예외")
    if c.get("excepted_parts") or any(x.get("partial") for x in xs):
        reasons.append("일부 항·호만 예외")
    if c.get("offence_subset"):
        reasons.append("그 항의 죄 중 일부만")
    vm = c.get("via_mutatis_mutandis")
    if vm is not None:
        reasons.append(f"{vm.get('article', '')} 준용" if vm.get("same_law") else "다른 법 준용")
    pre = c.pop("_pre", None)
    if c.get("prerequisite"):
        # the reason names the real prerequisite ("전제 요건(그 수표를 회수한 경우)", not always 친족) (#112)
        reasons.append(f"전제 요건({pre})" if pre else "전제 요건(원문 확인)")
    if c.get("nested_in_proviso"):
        reasons.append("단서 안의 조건")
    sm = c.pop("_scope_marked", False)
    if sm:
        reasons.append("대상 한정·예외 문구" if sm == "text" else "단서에 대상 한정·예외 문구")
    if c.pop("_item_outside", False):
        reasons.append("호 단서의 조건(그 호가 응답의 벌칙 항·호가 아님)")
    if c.get("role_confidence") or c["reference_role"] not in ("direct", "exception"):
        reasons.append("참조가 설명·준용일 수 있음")
    if c.get("applies") is None:
        reasons.append("적용 여부 판단 불가")
    c["assertion"] = "candidate" if reasons else "asserted"
    if reasons:
        c["candidate_reasons"] = list(dict.fromkeys(reasons))


# ---------------------------------------------------------------------------
# 별표 tables
# ---------------------------------------------------------------------------

_BOX = "┌┬┐│├┼┤└┴┘─"
_TOP_RE = re.compile(r"^\s*(?:[가-힣](?:의\d+)?|\d{1,2}(?:의\d+)?)\.\s")     # "가.", "가의2.", "1.", "1의2."
_AMOUNT_DONE_RE = re.compile(r"\d{1,3}(?:,\d{3})*(?:만?원)?")       # a whole amount: "300", "1,000", "200만원"
_BASIS_DONE_RE = re.compile(r"(?:이)?(?:법|영)제\d+조(?:의\d+)?(?:제\d+항)?(?:제\d+호(?:의\d+)?)?(?:[가-힣]목)?")
# an "N) " item of a list written in an amount cell ("1) 승합자동차등: 8만원2) 승용…"), not "가목1)부터3)까지"
_LIST_NO_RE = re.compile(r"(?:^|(?<=[원\s)]))(\d{1,2})\)(?=\s|[가-힣])")      # also "1)승합"
_SUB_RE = re.compile(r"^\s*(?:\d{1,2}\)|\(\d{1,2}\)|[가-힣]\))\s")
_BASIS_START_RE = re.compile(r"^(?:이\s*법|이\s*영|법|영|시행령|시행규칙)(?:\s|제|$)")   # "법" alone starts one too


def byeolpyo_units(data: dict) -> list[dict]:
    law = data.get("법령") if isinstance(data.get("법령"), dict) else data
    b = law.get("별표") if isinstance(law, dict) else None
    units = b.get("별표단위") if isinstance(b, dict) else None
    return [u for u in _as_list(units) if isinstance(u, dict)]


def byeolpyo_text(unit: dict) -> str:
    def flat(x: Any) -> list[str]:
        if isinstance(x, str):
            return x.splitlines()
        if isinstance(x, (list, tuple)):
            return [ln for i in x for ln in flat(i)]
        return []
    return "\n".join(flat(unit.get("별표내용")))


def byeolpyo_label(unit: dict) -> str:
    no, br = _int(unit.get("별표번호")), _int(unit.get("별표가지번호"))
    if not no and not br:      # upstream sometimes sends 0000: name it by its title
        return "별표(" + _text(unit.get("별표제목"))[:30] + ")"
    return f"별표 {no}" + (f"의{br}" if br else "")


def byeolpyo_link(unit: dict) -> Optional[str]:
    for key in ("별표서식PDF파일링크", "별표서식파일링크"):
        link = _text(unit.get(key))
        if link:
            return link if link.startswith("http") else LAW_GO_KR + (link if link.startswith("/") else "/" + link)
    return None


def _raw_cells(line: str) -> Optional[list[str]]:
    """Raw cell strings of a table line (a piece of only box characters is empty), None for a border line."""
    s = line.strip()
    if not s.startswith("│"):
        return None
    parts = s.split("│")
    parts = parts[1:-1] if s.endswith("│") else parts[1:]
    return ["" if all(c in _BOX + " " for c in p) else re.sub("[" + _BOX + "]", "", p) for p in parts]


def box_table_spans(text: str) -> list[tuple[int, int]]:
    """(first, last) line index of each run from a '┌' line to the next '└' line."""
    spans, start = [], None
    for i, ln in enumerate(text.splitlines()):
        s = ln.strip()
        if s.startswith("┌"):
            start = i
        elif start is not None and s.startswith("└"):
            spans.append((start, i))
            start = None
    return spans


def box_tables(text: str) -> list[list[str]]:
    """Runs of lines from a '┌' line to the next '└' line (stripped)."""
    lines = text.splitlines()
    return [[ln.strip() for ln in lines[a:b + 1]] for a, b in box_table_spans(text)]


def _box_map() -> dict:
    """Every box-drawing character (U+2500..U+257F) to its light single-line equivalent (one character each)."""
    groups = {
        "─": "─━┄┅┈┉╌╍═╴╶╸╺╼╾", "│": "│┃┆┇┊┋╎╏║╵╷╹╻╽╿",
        "┌": "┌┍┎┏╒╓╔╭", "┐": "┐┑┒┓╕╖╗╮", "└": "└┕┖┗╘╙╚╰", "┘": "┘┙┚┛╛╜╝╯",
        "├": "├┝┞┟┠┡┢┣╞╟╠", "┤": "┤┥┦┧┨┩┪┫╡╢╣", "┬": "┬┭┮┯┰┱┲┳╤╥╦", "┴": "┴┵┶┷┸┹┺┻╧╨╩",
        "┼": "┼┽┾┿╀╁╂╃╄╅╆╇╈╉╊╋╪╫╬",
    }
    return {ord(c): light for light, cs in groups.items() for c in cs}


_BOX_TRANS = _box_map()


def normalize_box(text: str) -> str:
    """Older 별표 (measured: 근로기준법 시행령 별표 7 as in force 2012-2018) draw their tables with heavy and mixed
    lines (┏━┯┓ ┃ ┠─┼┨ ┗━┷┛). Map them to the light set the table reader knows. One character for one, so line
    numbers and lengths stay those of the published text."""
    return text.translate(_BOX_TRANS)


_WORD_END = "는은을를에의며,)"


def _join(pieces: list[str]) -> str:
    """Join the wrapped lines of one cell for reading. The wrap can fall inside a word or at a space and the table
    does not say which, so a space is put back only after a particle-like ending (는 은 을 를 에 의 며 , )) and never
    before a digit or 조·항·호 (제25조의|2 stays 제25조의2). Not the published wording: matching uses the pieces
    with all spaces removed."""
    out = ""
    for t in pieces:
        if out and out[-1] in _WORD_END and not re.match(r"[\d조항호목]", t):
            out += " "
        out += t
    return out


def _depth(label: str) -> int:
    if re.match(r"\d+\)", label):
        return 1
    if re.match(r"[가-힣]\)", label):
        return 2
    if label.startswith("("):
        return 3
    return 1       # "가." under a numbered row


def _kind_of(label: str) -> str:
    return "digit" if label[:1].isdigit() else "hangul"


_HANGUL_LEADS = "ㄱㄴㄷㄹㅁㅂㅅㅇㅈㅊㅋㅌㅍㅎ"   # 가 나 다 … 하, then 거 너 … 허, 고 … 호, 구 … 후, 그 … 흐, 기 … 히
_LEAD_INDEX = {0: 0, 2: 1, 3: 2, 5: 3, 6: 4, 7: 5, 9: 6, 11: 7, 12: 8, 14: 9, 15: 10, 16: 11, 17: 12, 18: 13}
_VOWELS = (0, 4, 8, 13, 18, 20)     # ㅏ ㅓ ㅗ ㅜ ㅡ ㅣ


def next_hangul_label(label: Optional[str]) -> Optional[str]:
    """The 목-style label after ``label`` ("투." -> "푸", "하." -> "거"), None when ``label`` is not one."""
    m = re.fullmatch(r"([가-힣])\.", label or "")
    if not m:
        return None
    code = ord(m.group(1)) - 0xAC00
    lead, vowel, tail = code // 588, (code % 588) // 28, code % 28
    if tail or lead not in _LEAD_INDEX or vowel not in _VOWELS:
        return None
    li, vi = _LEAD_INDEX[lead] + 1, _VOWELS.index(vowel)
    if li == len(_LEAD_INDEX):
        li, vi = 0, vi + 1
        if vi == len(_VOWELS):
            return None
    lead_code = sorted(_LEAD_INDEX, key=_LEAD_INDEX.get)[li]
    return chr(0xAC00 + lead_code * 588 + _VOWELS[vi] * 28)


def parse_fine_table(lines: list[str], wide_basis: bool = False) -> Optional[dict]:
    """Parse one box table of 위반행위 | 근거 법조문 | 차수별 금액... into
    {columns: {violation, basis, amounts: [labels]}, unit, rows}, or None when the layout is not recognised
    with certainty (no 위반행위 column, a data line whose cell count differs, a row that cannot be started).
    ``wide_basis`` (#124, #126): a column titled "해당 법조문"/"법조문"/"해당 법규정" (older tables) is the 근거 column too."""
    body = lines[1:]
    sep_idx = next((i for i, s in enumerate(body) if s.startswith("├")), None)
    if sep_idx is None:
        return None
    header, data = body[:sep_idx], body[sep_idx:]
    hrows = [c for c in (_raw_cells(s) for s in header) if c is not None]
    drows = [(s, _raw_cells(s)) for s in data]
    n = max(len(c) for c in hrows) if hrows else 0     # the deepest header line has one cell per column
    if n < 3 or not any(len(c) == n for _, c in drows if c is not None):
        return None
    # the top header line (위반행위 | 근거 법조문 | <group of 차수 columns>) is also the layout of a row whose amount
    # is one merged cell spanning every 차수 column ("2,000" for 1회·2회·3회)
    first = next((c for c in hrows), None)
    top_n = len(first) if first is not None and 3 <= len(first) < n else None
    if any(len(c) not in (n, top_n) for _, c in drows if c is not None):
        return None
    labels = [""] * n
    group = ""
    for c in hrows:
        c = [x.strip() for x in c]
        if len(c) == n:
            for i, t in enumerate(c):
                if t:
                    labels[i] = (labels[i] + " " + t).strip()
        elif 2 <= len(c) < n:
            for i in (0, 1):
                if c[i]:
                    labels[i] = (labels[i] + " " + c[i]).strip()
            group = (group + " " + " ".join(c[2:])).strip()
        else:
            return None
    labels = [re.sub(r"\s+", "", t) for t in labels]      # header cells wrap anywhere: "1차 위반" -> "1차위반"
    squash = [re.sub(r"\s+", "", t) for t in labels]
    vi = next((i for i, t in enumerate(squash) if "위반행위" in t), None)
    if vi is None:
        return None
    bi = next((i for i, t in enumerate(squash) if ("근거" in t or (wide_basis and ("법조문" in t or "법규정" in t))) and i != vi), None)
    amt = [i for i in range(n) if i not in (vi, bi)]
    if not amt or any(not labels[i] for i in amt):
        return None
    if top_n is not None and not (vi == 0 and bi == 1 and amt == list(range(2, n)) and top_n == 3):
        return None
    um = re.search(r"[(（]\s*(?:단위\s*[:：]?\s*)?([가-힣]*원)\s*[)）]|단위\s*[:：]\s*([^)\s]+)", group + " " + " ".join(labels))
    unit = (um.group(1) or um.group(2)) if um else None

    rows: list[dict] = []
    parent: Optional[dict] = None
    sub: Optional[dict] = None
    need_new = True
    later_sep = False
    top_kind: Optional[str] = None
    basis_to: Optional[dict] = None

    unsure = False      # a join that cannot be told from two cells set one under the other (then not read)

    def add_amounts(tgt: dict, c: list[str]) -> None:
        nonlocal unsure
        for i in amt:
            if c[i].strip():
                have = tgt["amounts"].get(labels[i], "")
                if have and _AMOUNT_DONE_RE.fullmatch(have) and c[i].strip()[:1].isdigit():
                    unsure = True       # "100" + "150": another row's amount, not a wrapped one ("1,0" + "00" is)
                tgt["amounts"][labels[i]] = have + c[i].strip()

    def add_basis(piece: str, starts_sub: bool) -> None:
        """The 근거 cell wraps like any other: its pieces join the parent until a piece that opens with 법/영 while a
        하위 행 is open (that sub-row's own 근거); a continuation such as "의2" on a 하위 행's first line is the
        parent's."""
        nonlocal basis_to, unsure
        piece = piece.strip()
        if not piece:
            return

        def done(b: str) -> bool:      # a whole citation already ("법 제33조제1항제1호"), so "법 제…" is another one
            return bool(_BASIS_START_RE.match(piece)) and bool(_BASIS_DONE_RE.fullmatch(re.sub(r"\s+", "", b or "")))
        if sub is not None and _BASIS_START_RE.match(piece):
            if "basis" in sub and basis_to is sub:
                unsure = unsure or done(sub["basis"])
                sub["basis"] += piece
            else:
                sub["basis"] = piece
            basis_to = sub
            return
        tgt = basis_to if basis_to is not None else parent
        cur = tgt.get("basis", "")
        unsure = unsure or done(cur)
        tgt["basis"] = cur + (" " if cur in ("법", "영", "이 법", "이 영") else "") + piece

    data_off = 1 + sep_idx      # index of data[0] inside ``lines`` (lines[0] is the top border)
    gap = False     # an all-blank line since the last line with text (rows of heavy-line tables are set apart so)
    for idx, (s, c) in enumerate(drows):
        abs_i = data_off + idx
        if c is None:
            if s.startswith("├"):
                need_new, sub = True, None
                later_sep = later_sep or idx > 0
            gap = False
            continue
        if not any(x.strip() for x in c):
            gap = parent is not None
            continue
        after_gap, gap = gap, False
        if len(c) != n:   # merged amount cell: the one amount applies to every 차수 column
            c = c[:2] + [c[2]] * (n - 2)
        v = c[vi].strip()
        is_top = bool(v and _TOP_RE.match(v))
        lab = re.match(r"^\s*((?:[가-힣](?:의\d+)?|\d{1,2}(?:의\d+)?)\.|\d{1,2}\)|\(\d{1,2}\)|[가-힣]\))", v) if v else None
        label = lab.group(1) if lab else None
        if after_gap and not lab and parent is not None and v and (nxt := next_hangul_label(parent["label"])) \
                and re.match(nxt + r"\s", v) and all(c[i].strip() for i in amt) and bi is not None and c[bi].strip() \
                and not any(c2 is not None and re.match(r"^\s*" + nxt + r"\.", c2[vi]) for _, c2 in drows[idx + 1:]):
            # #126: a row whose label lost its "." (정보통신망법 시행령 별표 9: "푸 법 제64조…" after "투."): set apart by a
            # blank line, the very next label in order, its own amounts and 근거 on that very line, and no "푸." later in
            # the table. The label is kept as printed ("푸").
            label, is_top = nxt, True
        # a "가." under a numbered row is that row's sub-row, not a new top-level row
        as_sub = parent is not None and top_kind is not None and is_top and _kind_of(label) != top_kind
        # wide_basis: a table continued from the previous page starts with a 하위 행 ("1)"); the next
        # "2)" is its sibling, not its 하위 행
        sib = bool(wide_basis and parent is not None and label and parent["label"]
                   and _SUB_RE.match(parent["label"] + " ") and _SUB_RE.match(v) and _depth(label) == _depth(parent["label"]))
        if parent is not None and v and (_SUB_RE.match(v) or as_sub) and not sib:
            sub = {"label": label, "depth": _depth(label), "_p": [c[vi].strip()], "amounts": {}}
            parent["sub_rows"].append(sub)
            parent["_span"][1] = abs_i
            add_amounts(sub, c)
            need_new = False
            basis_to = parent
            if bi is not None:
                add_basis(c[bi], True)
            continue
        if need_new or is_top or sib:
            if not v:
                return None
            parent = {"label": label, "_p": [c[vi].strip()], "basis": "", "amounts": {}, "sub_rows": [],
                      "_span": [abs_i, abs_i]}
            top_kind = top_kind or (_kind_of(label) if label else None)
            rows.append(parent)
            sub, need_new, basis_to = None, False, parent
            if bi is not None:
                parent["basis"] = c[bi].strip()
            add_amounts(parent, c)
            continue
        tgt = sub if sub is not None else parent       # a wrapped continuation of the open cell
        if tgt is None:
            return None
        # #126: after a blank line, a line without a row label that brings another amount or 근거 to a cell that
        # already has one is a row of its own whose label is misprinted (정보통신망법 시행령 별표 9: "푸 법 제64조…"
        # without its "."); joining it would give "300300". Not read with certainty.
        if after_gap and (any(c[i].strip() and tgt["amounts"].get(labels[i]) for i in amt)
                          or (bi is not None and c[bi].strip() and (tgt.get("basis") or parent.get("basis")))):
            return None
        parent["_span"][1] = abs_i
        if v:
            tgt["_p"].append(v)
        if bi is not None:
            add_basis(c[bi], False)
        add_amounts(tgt, c)
    if unsure or not rows or (not later_sep and any(r["label"] is None for r in rows)):
        return None
    for r in rows:
        r["_raw"] = re.sub(r"\s+", "", "".join(r["_p"]))
        r["violation"] = _join(r.pop("_p"))
        for sr in r["sub_rows"]:
            sr["_raw"] = re.sub(r"\s+", "", "".join(sr["_p"]))
            sr["violation"] = _join(sr.pop("_p"))
        if not r["sub_rows"]:
            del r["sub_rows"]
    if not all(_amounts_placed(r) for r in rows):
        return None
    return {"merged_amount_rows": any(len(c) == top_n for _, c in drows if c is not None and top_n and any(x.strip() for x in c)),
            "columns": {"violation": labels[vi], "basis": labels[bi] if bi is not None else None,
                        "amounts": [labels[i] for i in amt]},
            "unit": unit, "rows": rows, "header_end": data_off}


def _amounts_placed(r: dict) -> bool:
    """False when the amounts of a row and its 하위 행 cannot be placed with certainty (도로교통법 시행령 별표 6: one
    "1) 승합 … 2) 승용 … 3) 이륜" list in the amount cell is shared by every 목, but sits on the lines of the first
    목s): the row and a 하위 행 both carry amounts, some 하위 행 (leaves) do and others do not, a 하위 행 carries amounts
    while one under it does too, or an amount cell holds an "N)" list that does not run 1), 2), 3) …"""
    subs = r.get("sub_rows") or []
    for who in [r] + subs:
        for v in who["amounts"].values():
            nums = [int(x) for x in _LIST_NO_RE.findall(v)]
            if nums and nums != list(range(1, len(nums) + 1)):
                return False
    if not subs:
        return True
    has = [bool(sr["amounts"]) for sr in subs]
    if r["amounts"] and any(has):
        return False
    # nesting by label style, not the stored depth (a "가." and a "1)" under "2." are two levels: 식품위생법 시행령 별표 2)
    rk = [_label_rank(sr.get("label")) for sr in subs]
    leaf = [i + 1 == len(subs) or rk[i + 1] <= rk[i] for i in range(len(subs))]
    if any(has):
        for i, sr in enumerate(subs):
            if not leaf[i] or has[i] or re.match(r"^\s*\S+\s*삭\s*제\s*(?:<|$)", sr.get("violation") or ""):
                continue        # a deleted 하위 행 ("3) 삭제 <2023. 2. 28.>") has no amount; "삭제 요청을 …" is not one
            # a leaf without amounts is fine only under a 하위 행 that has them (소방시설법 시행령 별표 10: 2) and its 가)~다))
            j, covered = i - 1, False
            depth = rk[i]
            while j >= 0:
                if rk[j] < depth:
                    if has[j]:
                        covered = True
                        break
                    depth = rk[j]
                j -= 1
            if not covered:
                return False
    for i in range(len(subs)):      # a 하위 행 with amounts and a deeper one under it with amounts
        if has[i] and not leaf[i]:
            j = i + 1
            while j < len(subs) and rk[j] > rk[i]:
                if has[j]:
                    return False
                j += 1
    return True


def _label_rank(label: Optional[str]) -> int:
    """Nesting level of a 하위 행 label: "가." (under a numbered row) 1, "1)" 2, "가)" 3, "(1)" 4, else 5."""
    lb = label or ""
    if re.fullmatch(r"[가-힣](?:의\d+)?\.", lb):
        return 1
    if re.fullmatch(r"\d{1,2}\)", lb):
        return 2
    if re.fullmatch(r"[가-힣]\)", lb):
        return 3
    if re.fullmatch(r"\(\d{1,2}\)", lb):
        return 4
    return 5


_BASIS_OK_RE = re.compile(r"제\d+조(?:의\d+)?(?:.*(?:[항호목]|[항호목]의\d+))?$")


def _public(row: dict) -> dict:
    out = {k: v for k, v in row.items() if k not in ("_raw", "_span")}
    if "sub_rows" in out:
        out["sub_rows"] = [{k: v for k, v in sr.items() if k not in ("_raw", "_span")} for sr in out["sub_rows"]]
    return out


SOURCE_ROW_LINES_MAX = 40
SOURCE_ROW_CHARS_MAX = 4000
SOURCE_TOTAL_CHARS_MAX = 20000


def cap_lines(lines: list[str], max_lines: int = SOURCE_ROW_LINES_MAX,
              max_chars: int = SOURCE_ROW_CHARS_MAX, overhead: int = 0) -> tuple[list[str], bool]:
    """The leading lines that fit both caps (whole lines only, never cut inside a line) and whether any were left out."""
    out: list[str] = []
    n = 0
    for ln in lines:
        if len(out) >= max_lines or n + len(ln) + overhead > max_chars:
            return out, True
        out.append(ln)
        n += len(ln) + overhead
    return out, False


_LINE_OVERHEAD = 3      # quotes and comma around a line in the serialized answer


def limit_source_lines(rows: list[dict], sources: list[dict], total: int = SOURCE_TOTAL_CHARS_MAX,
                       overhead: int = _LINE_OVERHEAD) -> None:
    """In place: keep the 별표 lines of the response (each source's header_lines, then every row's source_lines)
    within ``total`` characters (``total`` is what is left of the whole answer's size budget); what is cut is flagged (source_lines_truncated / header_lines_truncated)."""
    left = total
    for src in sources:
        hl = src.get("header_lines")
        if hl is None:
            continue
        kept, cut = cap_lines(hl, SOURCE_ROW_LINES_MAX, min(SOURCE_ROW_CHARS_MAX, max(left, 0)), overhead)
        src["header_lines"] = kept
        if cut or src.get("header_lines_truncated"):
            src["header_lines_truncated"] = True
        left -= sum(len(x) + overhead for x in kept)
    for r in rows:
        sl = r.get("source_lines")
        if sl is None:
            continue
        kept, cut = cap_lines(sl, SOURCE_ROW_LINES_MAX, min(SOURCE_ROW_CHARS_MAX, max(left, 0)), overhead)
        r["source_lines"] = kept
        if cut or r.get("source_lines_truncated"):
            r["source_lines_truncated"] = True
        left -= sum(len(x) + overhead for x in kept)


def _tables_of(text: str, normalize: bool) -> tuple[list[Optional[dict]], list[list[str]]]:
    """(parsed tables, published lines of each table). With ``normalize`` heavy/mixed box lines are read as light
    ones (normalize_box); the lines handed back are always the published ones."""
    lines = text.splitlines()
    ptext = normalize_box(text) if normalize else text
    plines = ptext.splitlines()
    spans = box_table_spans(ptext)
    parsed = [parse_fine_table([ln.strip() for ln in plines[a:b + 1]], wide_basis=normalize) for a, b in spans]
    return parsed, [[ln.strip() for ln in lines[a:b + 1]] for a, b in spans]


def fine_rows_for(unit: dict, article: int, branch: int = 0, normalize: bool = True) -> dict:
    """{parsed, tables, parsed_tables, rows, unit, columns, warnings} for one 별표: its rows whose 위반행위 names
    법 제N조 (the row's own wording; when only a 하위 행 names it, that 하위 행 alone is returned under its parent).
    ``parsed`` is false unless every box table of the 별표 was read with certainty (and there is one).
    ``normalize`` (#124 for as_of reads; #126 for current reads too): heavy/mixed box lines, a "법조문" 근거 column
    and a table continued from the previous page are read. False is the reader before #126 (tests only)."""
    text = byeolpyo_text(unit)
    tables, raw_tables = _tables_of(text, normalize)
    parsed = [t for t in tables if t]
    out: dict = {"tables": len(tables), "parsed_tables": len(parsed), "rows": [], "unit": None, "columns": None,
                 "parsed": bool(tables) and len(parsed) == len(tables), "warnings": [],
                 "has_remarks": bool(re.search(r"비고|일반기준", text)), "header_lines": []}
    if not out["parsed"]:
        return out
    for t in parsed:
        out["unit"] = out["unit"] or t["unit"]
        out["merged_amount_rows"] = out.get("merged_amount_rows", False) or t["merged_amount_rows"]
    if not out["unit"]:
        um = re.search(r"단위\s*[:：]\s*([^)\s]+)", text)
        out["unit"] = um.group(1) if um else None
    if not out["unit"] and any("원" in v for t in parsed for r in t["rows"]
                               for v in [*r["amounts"].values(), *(x for sr in r.get("sub_rows", []) for x in sr["amounts"].values())]):
        out["unit"] = "각 금액 칸에 표기"     # "200만원": the unit is written in the cells
    seen_headers: set = set()
    for t, tl in ((t, tl) for t, tl in zip(tables, raw_tables) if t):
        hdr = tl[:t["header_end"]]
        if tuple(hdr) not in seen_headers:      # tables of one 별표 often repeat the same header
            seen_headers.add(tuple(hdr))
            out["header_lines"].extend(hdr)
        out["columns"] = out["columns"] or t["columns"]
        for r in t["rows"]:
            hits = find_law_refs_detailed(r["_raw"], article, branch)
            row = None
            if hits:
                row = _public(r)
            else:
                subs = [sr for sr in r.get("sub_rows", []) if find_law_refs_detailed(sr["_raw"], article, branch)]
                if subs:
                    hits = [h for sr in subs for h in find_law_refs_detailed(sr["_raw"], article, branch)]
                    row = _public({**{k: v for k, v in r.items() if k != "sub_rows"}, "sub_rows": subs, "matched_in": "sub_row"})
            if row is None:
                continue
            lo, hi = r["_span"]
            row["source_lines"], row["source_lines_truncated"] = cap_lines(tl[lo:hi + 1])
            row["matched_reference"] = hits[0]["ref"]
            row["reference_role"] = min((h["role"] for h in hits), key=lambda x: _ROLE_ORDER[x])
            has_amount = bool(row["amounts"]) or any(sr["amounts"] for sr in row.get("sub_rows", []))
            if not has_amount:
                row["amounts_missing"] = True
                out["warnings"].append(f"{(r['label'] or '')} 행에 읽은 금액이 없습니다(표 구조가 달라 읽지 못했을 수 있음).")
            bases = [b for b in [row.get("basis", "")] + [sr.get("basis", "") for sr in row.get("sub_rows", [])] if b]
            bad = not bases    # a row whose 근거 may sit on its 하위 행 is fine when every given one reads as a citation
            for b in bases:
                sq_basis = re.sub(r"\s+", "", b)
                cites = re.findall(r"제\d+조(?:의\d+)?(?:제\d+항)?(?:제\d+호(?:의\d+)?)?", sq_basis)
                if not _BASIS_OK_RE.search(sq_basis) or len(cites) != len(set(cites)):   # a repeated citation: pieces glued twice
                    bad = True
            if bad:
                row["basis_check"] = True
                out["warnings"].append(f"{(r['label'] or '')} 행의 근거 법조문('{row.get('basis', '')}')을 확실하게 읽지 못했습니다.")
            out["rows"].append(row)
    out["rows"].sort(key=lambda r: _ROLE_ORDER[r["reference_role"]])
    return out


# ---------------------------------------------------------------------------
# one 별표 as published (annex_as_of, #124)
# ---------------------------------------------------------------------------

_ANNEX_NO_RE = re.compile(r"^\s*(?:\[?\s*별표\s*)?(\d{1,4})\s*(?:(?:의|-|_)\s*(\d{1,2}))?\s*\]?\s*$")
_ANNEX_BARE_RE = re.compile(r"^\s*\[?\s*별표\s*\]?\s*$")      # a 별표 without a number ("[별표]")
ANNEX_MIN_TEXT_LINES = 3      # fewer non-empty lines (title included): no readable text (image/HWP/PDF only)


def parse_annex_no(value: Any, branch: Any = 0) -> tuple[int, int]:
    """(번호, 가지번호) from 7, "7", "별표 7", "[별표 7]", "7의2", "7-2"; ValueError otherwise."""
    if isinstance(value, bool) or value is None or str(value).strip() == "":
        raise ValueError("annex_no (별표 번호, 예: 7, '7의2', '별표 7') is required.")
    if _ANNEX_BARE_RE.match(str(value)):
        value = 0
    m = _ANNEX_NO_RE.match(str(value))
    if not m:
        raise ValueError(f"Invalid annex_no: {value!r} (예: 7, '7의2', '별표 7').")
    no = int(m.group(1))
    try:
        given = int(str(branch if branch not in (None, "") else 0).strip())
    except ValueError:
        raise ValueError(f"Invalid annex_branch: {branch!r}") from None
    br = int(m.group(2)) if m.group(2) else given
    if m.group(2) and given and given != br:
        raise ValueError("annex_no의 가지번호와 annex_branch가 다릅니다.")
    if br < 0:
        raise ValueError("annex_branch must not be negative.")
    return no, br


def annex_label(no: int, branch: int) -> str:
    if not no and not branch:
        return "별표"           # a 별표 without a number
    return f"별표 {no}" + (f"의{branch}" if branch else "")


def annex_title(unit: dict) -> str:
    """별표제목 with HTML entities resolved ("삭제 &lt;2013.6.28&gt;" -> "삭제 <2013.6.28>")."""
    import html
    return html.unescape(_text(unit.get("별표제목")))


def annex_deleted(unit: dict) -> bool:
    """A deleted 별표: its title is "삭제 <date>" (도로교통법 시행령 별표 6의2)."""
    return bool(re.match(r"^\s*삭\s*제\s*(?:<[^>]*>)?\s*$", annex_title(unit)))


def annex_units_by_no(data: dict, no: int, branch: int) -> list[dict]:
    """The 별표 units (별표구분 별표, not 서식) numbered ``no``의``branch``."""
    return [u for u in byeolpyo_units(data)
            if _int(u.get("별표번호")) == no and _int(u.get("별표가지번호")) == branch
            and str(u.get("별표구분") or "별표") == "별표"]


def annex_text_state(text: str) -> str:
    """"text" when the 별표 body carries readable text, "empty" when it has none (or only its title lines)."""
    return "text" if sum(1 for ln in text.splitlines() if ln.strip()) >= ANNEX_MIN_TEXT_LINES else "empty"


def annex_rows(unit: dict) -> dict:
    """Every row of a 별표 read as a 위반행위 | 근거 | 차수별 금액 table (heavy/mixed box lines included):
    {tables, parsed_tables, parsed, unit, columns, rows [{table, label, violation, basis, amounts, sub_rows?}],
    merged_amount_rows, has_remarks}. ``parsed`` is false unless every box table was read with certainty."""
    text = byeolpyo_text(unit)
    tables, _ = _tables_of(text, True)
    parsed = [t for t in tables if t]
    out: dict = {"tables": len(tables), "parsed_tables": len(parsed),
                 "parsed": bool(tables) and len(parsed) == len(tables),
                 "unit": None, "columns": None, "rows": [], "merged_amount_rows": False,
                 "has_remarks": bool(re.search(r"비고|일반기준", text))}
    if not out["parsed"]:
        return out
    # unit and columns are the first table's; tables_differ says when another table has other ones
    out["tables_differ"] = len({json.dumps(t["columns"], ensure_ascii=False) for t in parsed}) > 1 or \
        len({t["unit"] for t in parsed if t["unit"]}) > 1
    for i, t in enumerate(tables, 1):
        out["unit"] = out["unit"] or t["unit"]
        out["columns"] = out["columns"] or t["columns"]
        out["merged_amount_rows"] = out["merged_amount_rows"] or t["merged_amount_rows"]
        out["rows"].extend({"table": i, **_public(r)} for r in t["rows"])
    if not out["unit"]:
        um = re.search(r"단위\s*[:：]\s*([^)\s]+)", text)
        out["unit"] = um.group(1) if um else None
    if not out["unit"] and any("원" in v for r in out["rows"]
                               for v in [*r["amounts"].values(),
                                         *(x for sr in r.get("sub_rows", []) for x in sr["amounts"].values())]):
        out["unit"] = "각 금액 칸에 표기"
    return out
