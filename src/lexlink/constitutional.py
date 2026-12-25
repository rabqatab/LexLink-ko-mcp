"""Constitutional Court (헌재) decisions on one statute article, for ``law_constitutional_check``.

``law_as_of`` reads eflaw 시행일 data, which does not show an article that 헌재 struck down (e.g.
형법 제241조, 2015-02-26). This module finds the 헌재 decisions that deal with the article and reads
the outcome from the 주문. It is a lead generator: the 주문 of a decision that decides several
provisions is attributed to the article clause by clause, and the legal effect (소급효, 헌법불합치의
잠정적용 시한, later amendment) is not computed.

Pipeline (bounded):

1. resolve ``law_name`` to the official name (``law_search``; abbreviations such as 가족관계등록법
   work, an unknown name is an error, never a clean result);
2. one ``detc_search`` full-text list (quoted phrase ``"<법령명> 제N조"``, one page of 100, newest first);
3. candidates = rows whose 사건명 names the law and the article, then rows whose 사건명 names the law
   (``민법 제1112조 등 위헌제청`` can decide 제1118조), then (#110) the other rows of the quoted-phrase list:
   their 사건명 names no law or another law (2024헌바22 decides 집시법 제22조 제2항 under a 감염병예방법
   사건명). The list carries no 주문 or 심판대상조문, so the only free signals are the 사건번호 type (헌사 /
   헌나 / 헌다 / 헌라 never hold a statute 위헌 and are left out) and the 사건명 (reading order);
4. ``detc_service`` for up to ``max_scan`` candidates, classify the 주문; a candidate found only through
   the phrase search must name the article in its 주문 or 심판대상조문, otherwise it is dropped.

Anything not read (list truncated, candidates beyond ``max_scan``, body not served) makes the result
``incomplete_search``, never a clean "no adverse decision"; only a tier-3 row whose 사건명 has no statute-review
mark (기소유예처분취소, 재판취소 등) is low weight: listed, not counted (#138). An article named only inside another
provision's "중 … 부분" is ``other_provision`` (that provision's decision, not adverse); a 전문 without 주문 is read from
판시사항 when unambiguous (#138).
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Optional

ADVERSE = ("위헌", "헌법불합치", "한정위헌")
DEFAULT_MAX_SCAN = 8
MAX_SCAN_LIMIT = 12
SEARCH_PAGE_SIZE = 100

ADVERSE_FOUND = "adverse_decision_found"
NEEDS_REVIEW = "needs_review"
INCOMPLETE = "incomplete_search"
NONE_FOUND = "no_adverse_decision_in_searched_set"

_WS = re.compile(r"[\s　]+")


def _sq(text: Any) -> str:
    return _WS.sub("", str(text or ""))


_MIDDLE_DOTS = "·ㆍ・•"


def _law_rx(law_name: str) -> str:
    """Spacing-insensitive pattern of a law name; the middle dots ·/ㆍ/・ are interchangeable
    ("음반·비디오물 및 게임물에 관한 법률" is written "음반ㆍ비디오물" in 주문)."""
    return r"\s*".join(f"[{_MIDDLE_DOTS}]" if ch in _MIDDLE_DOTS else re.escape(ch) for ch in _sq(law_name))


def _article_rx(article: int, branch: int) -> str:
    return rf"제\s*{article}\s*조" + (rf"\s*의\s*{branch}(?!\d)" if branch else r"(?!\s*의\s*\d|\d)")


def law_article_pattern(law_name: str, article: int, branch: int) -> re.Pattern:
    """'<법령명>[(개정사항)] 제N조[의B]' (not inside a longer name such as 군형법; optional 구 prefix)."""
    return re.compile(rf"(?<![가-힣])(?:구\s*)?{_law_rx(law_name)}\s*(?:\([^)]*\)\s*)?{_article_rx(article, branch)}")


def title_names_article(title: str, law_name: str, article: int, branch: int) -> bool:
    """Does a 사건명 such as '민법 제847조 제1항 위헌소원' name this law's article?

    '구 형법', '구 민법(…)' prefixes are accepted; 제241조 must not match 제241조의2 or 제1241조,
    and 민법 must not match 민법 시행령.
    """
    if not _sq(law_name):
        return False
    return law_article_pattern(law_name, article, branch).search(title or "") is not None


def title_names_law(title: str, law_name: str) -> bool:
    """사건명 names the law itself (any article, e.g. '민법 제1112조 등 위헌제청'), not its 시행령/시행규칙."""
    if not _sq(law_name):
        return False
    return re.search(rf"(?<![가-힣])(?:구\s*)?{_law_rx(law_name)}(?!\s*시행|[가-힣])", title or "") is not None


_ORDER_RE = re.compile(r"[\[【]\s*주\s*문\s*[\]】](.*?)[\[【]\s*이\s*유\s*[\]】]", re.S)
# Older 전문 texts have no brackets: "주           문이 사건 심판청구를 각하한다.이           유기록에 ..."
_ORDER_SPACED_RE = re.compile(r"주\s{2,}문(.*?)이\s{2,}유", re.S)
# #138: one space, right after the parties ("…청 구 인 김○수주 문이 사건 심판청구를 각하한다.이 유1. 사건의 개요", 2009헌마468)
_ORDER_ONE_SPACE_RE = re.compile(r"주 문(.*?다\.)\s*이 유(?=\s*(?:\d+\s*\.|[가-하]\s*\.|[\[【]))", re.S)
# 한정위헌 / 한정합헌 qualifier (#107): "…로 해석하는 한", "…에 적용하는 한", "적용되는 한", "해석하는 한도(내)에서",
# "그러한 해석하에", "…하는 범위 내에서". Between it and "헌법에" only: spaces, a comma, a short filler ("이는",
# "그러한 해석은"), a restated subject that names an article ("헌법재판소법 제68조 제1항은", 96헌마172) and 각/모두.
# Anything else (another clause "…아니하고, 제2조는", a quoted "‘…범위에서’ 부분은") breaks the qualifier, and so
# does "부분" right after it ("제3조 중 대통령령으로 정하는 범위에서 부분, 제5조는" is a 부분 description).
_NO_CLAUSE = r"(?:(?!하고|하며|하나|아니하|위반되지|헌법에|[.])[^.])"
_LIMITED_QUALIFIER = (
    r"(?:(?:해석|적용)(?:하는|되는)?\s*한(?:도\s*(?:내\s*)?에서)?(?![가-힣])|해석\s*하에|범위\s*(?:내\s*)?에서)"
    r"(?![\s,，]*부분)[\s,，]*"
    r"(?:(?:이는|(?:그러한|이러한|위와\s*같은)\s*해석은)\s*)?"
    rf"(?:{_NO_CLAUSE}{{0,40}}?제\s*\d+\s*조(?:{_NO_CLAUSE}{{0,40}}?"
    r"(?:조|항|호|목|부분|본문|단서|전단|후단|[’'\"」]))?\s*[은는][\s,，]+)?"
    r"(?:(?:각|모두)\s+)?")
# the literal labels only as a holding ("…은 한정위헌이다", "한정위헌 결정"), not "한정위헌 사유에 관한 부분"
_LITERAL = r"(?=\s*(?:이다|임을|결정을\s*선고|으로\s*결정))"
_OUTCOME_RULES = (
    # (label, regex, note); on overlapping matches the earlier rule wins
    # "헌법에 위반된다고 할 것" is a holding only as "…할 것이다 / 것이므로"; any other continuation ("할 것이나 …
    # 기각", "할 것이고,", "할 것인지", "할 것은 아니다") is unclear: review for its subjects, never an outcome (#115)
    ("불명", re.compile(r"헌법에\s*위반된다고\s*할\s*것(?!이다|이므로)"), "hedged"),
    ("헌법불합치", re.compile(r"헌법에\s*합치(?:되|하)지\s*아니(?:한다|하나|하고|하며|함을\s*확인)"), None),
    # The old 한정위헌 pattern let 80 characters of anything sit between the qualifier and "헌법에 위반", so
    # "제1조는 …로 해석하는 한 헌법에 위반되지 아니하고, 제2조는 헌법에 위반된다" became one span (제1조
    # 한정위헌, 제2조 nothing) and a quoted "‘대통령령으로 정하는 범위에서’ 부분은 헌법에 위반된다" read as
    # 한정위헌, while "…에 적용하는 한 헌법에 위반된다" (2010헌가2, 2011헌가29) read as plain 위헌.
    ("한정위헌", re.compile(_LIMITED_QUALIFIER + r"헌법에\s*위반(?:된다(?!고)|된다고\s*할\s*것이(?:다|므로)|됨|되고)|"
                          r"(?:해석하는|해석한|포함시키는|포함시킨|포함하는|포함한|적용하는|적용한)\s*것[은이]\s*"
                          r"헌법에\s*위반(?:된다(?!고)|된다고\s*할\s*것이(?:다|므로)|됨|되고)|한정\s*위헌" + _LITERAL), None),
    ("한정합헌", re.compile(_LIMITED_QUALIFIER + r"헌법에\s*위반되지\s*아니(?:한다|하나|하고|하며)|한정\s*합헌" + _LITERAL),
     None),
    # 위헌 정족수(6인) 미달: "헌법에 위반된다고 선언할 수 없다" (90헌바22) is in effect 합헌, never adverse
    ("합헌", re.compile(r"헌법에\s*위반된다고\s*(?:선언|결정)?할\s*수\s*없다"), "quorum_not_met"),
    # "헌법에 위반된다고 볼 수 없다" is a plain 합헌 holding ("위반된다(?!고)" keeps it out of 위헌 / 한정위헌;
    # "위반된다고 할 것이다" is a 위헌 holding, #115)
    ("합헌", re.compile(r"헌법에\s*위반된다고\s*(?:볼|보기)\s*(?:수\s*없다|어렵다)"), None),
    # 부분합헌: "…부분 이외에는 헌법에 위반되지 아니한다" (96헌바22, 96헌마61): the excluded part is not 합헌
    ("합헌", re.compile(r"(?:이외|외)에는\s*헌법에\s*위반되지\s*아니(?:한다|하나|하고|하며)"), "except_part"),
    ("위헌", re.compile(r"헌법에\s*위반(?:된다(?!고)|된다고\s*할\s*것이(?:다|므로)|되고)|헌법에\s*위반됨을\s*확인|위헌임을\s*확인"), None),
    ("합헌", re.compile(r"헌법에\s*위반되지\s*아니(?:한다|하나|하고|하며)"), None),
    ("각하", re.compile(r"각하한다|각하\s*결정"), None),
    ("기각", re.compile(r"기각(?:한다|하고)"), None),
)
_ANY_ARTICLE_RE = re.compile(r"제\s*(\d+)\s*조(?:\s*의\s*(\d+)(?!\d))?")


def _clean(text: Any) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<br\s*/?>", " ", str(text or ""))).strip()


def extract_order(fields: dict) -> str:
    """The 주문 text of a detc_service body ('' when the 전문 has no recognizable 주문 section)."""
    text = str(fields.get("전문") or "")
    m = _ORDER_RE.search(text) or _ORDER_SPACED_RE.search(text)
    if m is None:
        m = _ORDER_ONE_SPACE_RE.search(text[:3000])
    return _clean(m.group(1)) if m else ""


def _outcome_matches(sentence: str) -> list[tuple[int, int, str, Optional[str]]]:
    found: list[tuple[int, int, str, Optional[str]]] = []
    for label, rx, note in _OUTCOME_RULES:
        for m in rx.finditer(sentence):
            if not any(m.start() < e and s < m.end() for s, e, _, _ in found):
                found.append((m.start(), m.end(), label, note))
    return sorted(found)


_OPEN = {"‘": "’", "“": "”", "「": "」", "(": ")"}
_TOGGLE = {'"', "'"}
# full-width and ASCII parentheses close each other ("(1999. 1. 21. … 개정되기 전의 것）제80조", 2010헌바307)
_PAREN = str.maketrans({"（": "(", "）": ")"})
# what follows the subject of an outcome: '부분은', '제1항은', '…목은', '(…)은'
_TOPIC_RE = re.compile(r"(?:부분|조|항|호|목|전단|후단|본문|단서|조항|규정|§)\s*[은는](?=[\s,，])")
# an object / subject particle ends a subject item too ("제5조를 제3조의 …", "제5조가 제3조에 규정된 …"), but
# only that item: like a 중-description it closes at "… 부분, / 부분 및 / 부분과" and the next article is a new
# subject ("제12조 중 제4조를 위반한 자에 관한 부분과 제13조 …", "제3조 제1항 제2호가 정하는 ‘영업’ 부분 및 제7조")
_OBJ_RE = re.compile(r"(?:부분|조|항|호|목|전단|후단|본문|단서|조항|규정|§)\s*[을를이가](?=[\s,，])")
# "제1조 중 …", "가운데 …", "제1조의 ‘…’": a reference after these describes a part of the subject. "심판청구 중
# 갑법 제5조에 관한 부분" (#115) splits the 청구, not a provision: what follows is a subject
_PART_RE = re.compile(r"(?<![가-힣])(?<!청구\s)(?<!청구\s\s)(?:중|가운데)(?![가-힣])|의\s*§")
# a new item of the subject list ("부분ㆍ제7조" too, #115)
_ITEM_RE = re.compile(r"및|[,，]|부분[과와]|부분\s*[·ㆍ・]")
_AFTER_PART_ITEM_RE = re.compile(r"부분\s*(?P<sep>[·ㆍ・,，]|및)")
_PART_ONLY_ITEM_RE = re.compile(r"\s*제\s*\d+\s*조(?:\s*의\s*\d+)?(?:\s*제\s*\d+\s*[항호목])*\s*(?:에\s*(?:관한|대한)\s*)?부분")
# #115: a description opened by 을/를/이/가 closes only at a "부분" that is the subject's own part: not "제3조의
# ‘영업’ 부분" (the part of an inner reference), not "제3조 제1항 부분"; a quote alone never closes it
# ("제5조가 ‘제3조’, 제4조를 위반한 자에게 적용되는 부분": 제4조 stays inner)
_OBJ_CLOSE_BLOCK = re.compile(r"(?:의|조|항|호|목)$")


def _masked(sentence: str) -> str:
    """The sentence with quoted and parenthesized text replaced by '§' (same length)."""
    out, stack = [], []
    for ch in sentence.translate(_PAREN):
        if stack and ch == stack[-1]:
            stack.pop()
            out.append("§")
        elif ch in _OPEN:
            stack.append(_OPEN[ch])
            out.append("§")
        elif ch in _TOGGLE:
            stack.append(ch)
            out.append("§")
        else:
            out.append("§" if stack else ch)
    return "".join(out)


def _ref_role(masked: str, seg_start: int, pos: int) -> str:
    """'subject' or 'inner' (see :func:`_is_subject`)."""
    return "subject" if _is_subject(masked, seg_start, pos) else "inner"


def _is_subject(masked: str, seg_start: int, pos: int) -> bool:
    """Is the article reference at ``pos`` a subject of the next outcome, not a reference inside it?

    Inner references (#107 review): inside quotes or parentheses ("제20조 제3호 중 ‘제10조 본문’",
    "(… 부칙 제2조에 의하여 …)"), after the subject's topic marker ("제6조는 같은 법 제2조 제1항 소정의 …"),
    or in a "중 / 가운데 / 의 ‘…’" part description until the next list item ("제1조 중 제2조의 …", but
    "제10조 본문 중 ‘시위’에 관한 부분 및 제23조 …" keeps 제23조). A list separator ends the description only
    once the description is closed by "부분" or a quote ("중 형법 제129조, 제130조에 관한 부분" keeps 제130조
    inner). Markers before the first article reference of the segment do not count ("이 사건 심판청구 중
    헌법 제29조 제2항에 대한 부분은 …")."""
    if masked[pos] == "§":
        return False
    first = _ANY_ARTICLE_RE.search(masked, seg_start, pos)
    if not first:
        return True
    # "부분ㆍ제7조는" starts a new subject, but "중 제3조에 관한 부분ㆍ제4조에 관한 부분" (also with "," / "및")
    # lists two parts of one description (#115 review): an item that is only "제N조 [제M항] [에 관한] 부분"
    # does not close the description ("부분ㆍ제7조 중 ‘B’ 부분" still does)
    for d in _AFTER_PART_ITEM_RE.finditer(masked, first.start(), pos):
        if _PART_ONLY_ITEM_RE.match(masked, d.end()):
            masked = masked[:d.start("sep")] + " " * (d.end("sep") - d.start("sep")) + masked[d.end("sep"):]
    seg = masked[first.start():pos]
    if _TOPIC_RE.search(seg):
        return False
    markers = sorted([(m.start(), m.end(), "part") for m in _PART_RE.finditer(seg)]
                     + [(m.start(), m.end(), "obj") for m in _OBJ_RE.finditer(seg)])
    if not markers:
        return True
    # the open description: "part" (중 / 가운데 / 의 ‘…’) closes at a list item after "부분" or a quote; once an
    # 을/를/이/가 particle is inside it, only at the subject's own "부분" (#115)
    kind: Optional[str] = None
    last = 0
    for st, en, mk in markers:
        if kind is not None and _desc_closes(seg, last, st, kind):
            kind = None
        kind = mk if kind is None else ("obj" if mk == "obj" else kind)
        last = en
    return _desc_closes(seg, last, len(seg), kind)


def _desc_closes(seg: str, start: int, stop: int, kind: Optional[str]) -> bool:
    """Is the description opened before ``start`` closed by a list item in ``seg[start:stop]``?"""
    for it in _ITEM_RE.finditer(seg, start, stop):
        desc = seg[start:it.end()]
        if kind == "part" and ("부분" in desc or "§" in desc):
            return True
        if kind == "obj":
            for b in re.finditer("부분", desc):
                if not _OBJ_CLOSE_BLOCK.search(re.sub(r"[\s§]+$", "", seg[:start + b.start()])):
                    return True
    return False


# A designator right before "제N조" (optionally "부칙 제N조"): a law / 시행령 name or a back-reference. Read on
# text whose parentheses are masked, so "(… 같은 법 시행령 부칙 제2조에 따라 시행된 것)" never re-scopes the
# article after it; quotes are kept ("‘게임산업진흥에 관한 법률 시행령’(…) 제19조", 2007헌마106).
_DESIG_RE = re.compile(r"(?P<name>[가-힣·ㆍ]+)(?P<inst>\s*(?:시행령|시행규칙))?[’'\"」\s§]*"
                       r"(?=(?:부칙[’'\"」\s§]*)?제\s*\d+\s*조)")
_SUPP_RE = re.compile(r"부칙[’'\"」\s§]*(?=제\s*\d)")
_SAME_WORDS = {"법", "법률", "동법", "동법률", "같은법", "같은법률", "이법", "위법"}
_REG_WORDS = {"영", "동령", "같은영", "이영"}          # "같은 영 제N조": the 시행령 named before


def _bare_back_reference(masked: str, pos: int) -> bool:
    """Is a bare "법" / "법률" at ``pos`` a back-reference ("같은 법", "이 법", "구 법", "및 법 제10조")
    rather than the last word of a longer name ("집회 및 시위에 관한 법률")?"""
    before = masked[:pos].rstrip()
    prev = re.search(r"([가-힣]+)$", before)
    return (not prev or prev.group(1) in ("같은", "이", "위", "동", "구", "본", "및", "또는", "그")
            or not before.endswith(prev.group(1)))


def _paren_masked(text: str) -> str:
    """``text`` with parenthesized text (either parenthesis style) replaced by '§' (same length)."""
    out, depth = [], 0
    for ch in text.translate(_PAREN):
        if ch == "(":
            depth += 1
            out.append("§")
        elif ch == ")" and depth:
            depth -= 1
            out.append("§")
        else:
            out.append("§" if depth else ch)
    return "".join(out)


def _this_spans(text: str, law_name: Optional[str]) -> list[tuple[int, int]]:
    if not (law_name and _sq(law_name)):
        return []
    rx = rf"(?<![가-힣])(?:구\s*)?{_law_rx(law_name)}(?!\s*시행|[가-힣])"
    return [(m.start(), m.end()) for m in re.finditer(rx, _paren_masked(text))]


def _restored(scope: str, quoted: str) -> str:
    """Scope after a quote that named an instrument: when the quote named the queried law and the scope goes
    back to something else ("갑법 시행령 제3조 중 ‘갑법 제5조’ 부분 및 제7조"), the bare article after it is
    unsure, not the other instrument's (#115 review: it was 갑법 제7조 on main)."""
    return "unsure" if quoted == "this" and scope == "other" else scope


def _pop_restore(restore: list, default: str) -> tuple[int, Optional[str]]:
    """Leave a quoted designator's scope: back to the scope before it (None when there was no designator before
    the quote, so a later back-reference still falls back to the carried scope), or unsure per :func:`_restored`."""
    qe, before, quoted = restore.pop()
    r = _restored(before or default, quoted)
    return qe, (before if r == (before or default) else r)


def _scopes(sentence: str, law_name: Optional[str], law_in_order: bool,
            carry: Optional[str] = None) -> tuple[Callable[[int], str], Optional[str]]:
    """Which instrument an article reference at a position belongs to (#107 review):

    - 'this': the queried law;
    - 'other': a 시행령 / 시행규칙 ("갑법 시행령 제4조", "같은 영 제2조");
    - 'foreign': another law named in the 주문 ("집회 및 시위에 관한 법률 제22조" when 감염병예방법 is
      queried); only when the queried law's own name appears in the 주문, otherwise 'unsure' (an
      abbreviation such as 집시법 cannot be told apart from another law). A foreign article never takes
      the outcome; under an adverse outcome it is review (``other_law``), because a renamed law (구
      공직선거및선거부정방지법 / 공직선거법) also reads as another law;
    - 'unsure': "같은 법 / 동법 / 법 제N조" right after a 시행령 provision, a 부칙 article ("부칙 제2조" is
      not 본칙 제2조).

    The last designator before the reference decides; a back-reference keeps the scope before it, also
    across sentences (#115: "1. 을법 제5조는 …. 2. 같은 법 제6조는 …" is 을법's; ``carry`` is the scope the
    previous sentence ended with). With no designator before it, a sentence that names a 시행령 and not the
    law is 'other', else 'this'. "같은 영" is the queried 시행령's own only when its name is in the 주문
    (#115), and a designator inside a quote whose article is in the same quote ("‘부칙 제3조에 따른’ 부분")
    scopes only that quote. Returns ``(scope, final scope of the sentence)``."""
    masked = _paren_masked(sentence)
    quotes = [(m.start(), m.end()) for m in re.finditer(r"[‘“「'\"][^’”」'\"]*[’”」'\"]", masked)]
    this = _this_spans(sentence, law_name)
    marks: list[tuple[int, str]] = []
    for m in _DESIG_RE.finditer(masked):
        word = re.sub(r"\s+", "", m.group("name"))
        end = m.end("inst") if m.group("inst") else m.end("name")
        if any(en == end for _, en in this):
            kind = "this"
        elif word in _REG_WORDS and law_name and _sq(law_name).endswith("시행령"):
            # the queried instrument is the 시행령: "같은 영 제3조" is its own article, but only when the 주문
            # names it ("을법 시행령 제2조 …. 같은 영 제3조" is not 갑법 시행령 제3조)
            kind = "same" if law_in_order else "unsure"
        elif m.group("inst") or word.endswith(("시행령", "시행규칙")) or word in _REG_WORDS:
            kind = "other"
        elif word in _SAME_WORDS and (word not in ("법", "법률") or _bare_back_reference(masked, m.start())):
            # "같은 법 제N조" after the queried 시행령 is the parent law's, not the 시행령's (#115 review)
            kind = "same_law" if law_name and _sq(law_name).endswith(("시행령", "시행규칙")) else "same"
        elif word.endswith(("법", "법률", "령", "규칙")):
            if not law_name:
                continue          # no queried law to compare with (old behaviour)
            kind = "foreign" if law_in_order else "unsure"
        else:
            continue
        marks.append((m.start(), kind))
    marks += [(m.start(), "supp") for m in _SUPP_RE.finditer(masked)]
    kinds = {k for _, k in marks}
    # #115 review: "갑법 제5조 중 갑법 시행령 제5조 제1항에 관한 부분ㆍ제7조": the 시행령 named inside the 중-description
    # does not scope 제7조. After such a description closes ("부분" + separator) the scope goes back to the one before
    # it when that was this law / another law, else unsure (never the other instrument)
    for d in re.finditer(r"(?<![가-힣])(?:중|가운데)(?![가-힣])", masked):
        close = re.compile(r"부분\s*(?:[,，·ㆍ・]|및)").search(masked, d.end())
        if close and "다." not in masked[d.end():close.start()] and any(
                d.end() < p < close.start() and k not in ("desc_open", "desc_close") for p, k in marks):
            marks += [(d.start(), "desc_open"), (close.end() - 1, "desc_close")]
    marks.sort()
    default = "other" if "other" in kinds and "this" not in kinds else "this"
    resolved: list[tuple[int, str]] = []
    cur: Optional[str] = None
    # (quote end, scope before the quoted designator, the quoted designator's scope)
    restore: list[tuple[int, Optional[str], str]] = []
    desc_saved: list[Optional[str]] = []
    for pos, kind in marks:
        while restore and restore[-1][0] <= pos:
            qe, cur = _pop_restore(restore, default)
            resolved.append((qe, cur or default))
        if kind == "desc_open":
            desc_saved.append(cur)
            continue
        if kind == "desc_close":
            if desc_saved:
                saved = desc_saved.pop()
                if saved is None:
                    # no designator before the description: keep "none" (a back-reference then takes the carried
                    # scope), unless the sentence default is the other instrument
                    cur = None if default != "other" else "unsure"
                    resolved.append((pos, cur or default))
                else:
                    cur = saved if saved in ("this", "foreign") else "unsure"
                    resolved.append((pos, cur))
            continue
        before = cur
        if kind == "same":
            base = cur or carry or default
            cur = base if base in ("this", "foreign") else "unsure"
        elif kind == "same_law":
            base = cur or carry or default
            cur = "foreign" if base == "foreign" else "unsure"
        elif kind == "supp":
            cur = "unsure"
        else:
            cur = kind
        resolved.append((pos, cur))
        art = re.compile(r"제\s*\d+\s*조").search(masked, pos)
        q = next(((qs, qe) for qs, qe in quotes if qs < pos < qe), None)
        if q and art and art.start() < q[1] and not (restore and restore[-1][0] == q[1]):
            restore.append((q[1], before, cur))
        elif q and restore and restore[-1][0] == q[1] and cur == "this":
            # the queried law as a later designator in the same quote ("‘을법 제6조 및 갑법 제5조’") counts too
            restore[-1] = (restore[-1][0], restore[-1][1], "this")
    while restore:
        qe, cur = _pop_restore(restore, default)
        resolved.append((qe, cur or default))

    def scope(pos: int) -> str:
        prev = [k for p, k in resolved if p < pos]
        if prev:
            return prev[-1]
        return default
    return scope, (resolved[-1][1] if resolved else carry)


# 위헌·헌법 tokens that a 주문 outcome is made of ("헌 법", "위 헌" with broken spacing too); not the procedural names
# "위헌법률심판제청", "위헌확인", "위헌소원", "헌법소원", "헌법재판소" ("이 사건 위헌법률심판제청을 각하한다", 2022헌가21)
_OUTCOME_TOKEN_RE = re.compile(
    r"헌\s*법(?!\s*(?:소\s*원|재\s*판\s*소|률))|위\s*헌(?!\s*(?:법\s*률\s*심\s*판|확\s*인(?!\s*[한함하])|소\s*원|제\s*청|심\s*판|여\s*부))"
    r"|합\s*치|효\s*력")


def _order_unparsed_tokens(order: str) -> bool:
    """Does a 주문 hold a 위헌·헌법·합치·효력 token outside every recognized outcome span? Then its outcome may be
    adverse in a wording _OUTCOME_RULES does not read ("헌법에 위배된다", "위헌이다", "헌법불합치 결정을 선고한다",
    "효력을 상실한다", "헌 법에 위반된다"). #110 review: only a 주문 that is clearly harmless may drop a row."""
    covered = [(st, en) for st, en, _, _ in _outcome_matches(order)]
    for m in _OUTCOME_TOKEN_RE.finditer(order):
        if not any(st <= m.start() < en for st, en in covered):
            return True
    return False


def _risky(o: dict) -> bool:
    """An outcome that must never read as clean for an article it touches: adverse, or a hedged "헌법에 위반된다고
    할 것이나/이고/…" (#115 final review; it is never adverse either)."""
    return o["outcome"] in ADVERSE or o.get("note") == "hedged"


# #138: "갑법 제5조의4 제1항 중 형법 제329조에 관한 부분은 헌법에 위반된다" decides 갑법 제5조의4 제1항 (its application
# to 형법 제329조), not 형법 제329조. Only this clear shape is read: a different head provision, "중 / 가운데", the article
# (or a quote / parenthesis holding it), then the description's own "부분" before any outcome or topic marker.
_PART_WORD_RE = re.compile(r"(?<![가-힣])(?:중|가운데)(?![가-힣])")
_HEAD_TAIL_RE = re.compile(r"(?:\s*(?:제\s*\d+\s*[항호목]|각\s*호|본문|단서|전단|후단))*\s*")
_DESC_BLOCK_RE = re.compile(r"헌법에|다\.|부분\s*(?:[,，·ㆍ・]|및|[과와])")
_ITEM_START_RE = re.compile(r"부분\s*(?:[,，·ㆍ・]|및|[과와])\s*|(?:^|\s)(?:\d+|[가-하])\s*\.\s*|다\.\s*"
                            r"|(?:정한|규정한|규정하고\s*있는|정하고\s*있는)\s+")


def _part_description(text: str, start: int, end: int, me: tuple[int, int],
                      masked: Optional[str] = None) -> Optional[tuple[str, int]]:
    """Is the article reference ``text[start:end]`` only inside the "중 … 부분" description of a different
    provision? Returns (the decided provision as written, end of its "부분") or None."""
    masked = masked if masked is not None else _masked(text)
    s, e = start, end
    if masked[s] == "§":              # inside a quote / parenthesis: the whole quoted span is the reference
        while s > 0 and masked[s - 1] == "§":
            s -= 1
        while e < len(masked) and masked[e] == "§":
            e += 1
    marker = None
    for m in _PART_WORD_RE.finditer(masked, 0, s):
        marker = m
    if marker is None:
        return None
    between = masked[marker.end():s]
    if _TOPIC_RE.search(between) or _OBJ_RE.search(between) or re.search(r"헌법에|다\.", between):
        return None
    for d in _AFTER_PART_ITEM_RE.finditer(masked, marker.end(), s):
        # "중 ‘A’에 관한 부분 및 ‘B’에 관한 부분" / "중 제3조에 관한 부분ㆍ제4조에 관한 부분" list parts of one description
        # (#115 review); any other item after "부분," ("부분, 제9조는") starts a new subject
        nxt = re.match(r"\s*(§+)\s*(?:에\s*(?:관한|대한)\s*)?부분", masked[d.end():])
        if not (nxt or _PART_ONLY_ITEM_RE.match(masked, d.end())):
            return None
    if re.search(r"부분\s*[과와]", between):
        return None
    head = None
    for h in _ANY_ARTICLE_RE.finditer(masked, 0, marker.start()):
        head = h
    if head is None or (int(head.group(1)), int(head.group(2) or 0)) == me:
        return None
    tail = _HEAD_TAIL_RE.match(masked, head.end())
    if tail is None or tail.end() != marker.start():
        return None
    close = re.compile(r"부분").search(masked, e)
    if close is None:
        return None
    forward = masked[e:close.start()]
    if _DESC_BLOCK_RE.search(forward) or _TOPIC_RE.search(forward):
        return None
    item = 0
    for b in _ITEM_START_RE.finditer(masked, 0, head.start()):
        item = b.end()
    # "청구인 갑의 …법 제48조 중 …": the provision starts after the 청구인 / 심판청구 lead (2021헌마1192)
    leads = list(re.finditer(r"(?:청구인|심판청구)[^‘’“”§]*?의\s+", masked[item:head.start()]))
    if leads:
        item += leads[-1].end()
    return _clean(text[item:close.end()])[:300], close.end()


def _other_provision(sentences: list[str], me: tuple[int, int]) -> Optional[list[dict]]:
    """#138: records when every mention of the article in the 주문 is inside the "중 … 부분" description of
    another provision, each followed by that sentence's outcome; None otherwise (the usual attribution)."""
    recs: list[dict] = []
    for s in sentences:
        masked = _masked(s)
        outs = _outcome_matches(s)
        for m in _ANY_ARTICLE_RE.finditer(s):
            if (int(m.group(1)), int(m.group(2) or 0)) != me:
                continue
            got = _part_description(s, m.start(), m.end(), me, masked)
            if got is None:
                return None
            provision, close = got
            out = next(((label, note) for st, _, label, note in outs if st >= close), None)
            # an unclear holding stays review (#115 final review), and so does the excluded part of a 부분합헌
            # ("제5조 중 제3조에 관한 부분 이외에는 헌법에 위반되지 아니한다": 제3조's part may be the 위헌 one)
            if out is None or out[1] in ("hedged", "except_part"):
                return None
            recs.append({"outcome": "other_provision", "decided_provision": provision,
                         "decided_provision_outcome": out[0], "sentence": s[:400]})
    return recs or None


def classify_order(order: str, article: int, branch: int, law_name: Optional[str] = None) -> dict:
    """Outcomes of the 주문 that belong to ``제N조[의B]``.

    Inside a sentence every outcome ("…은 헌법에 위반된다") belongs to the article reference(s) just
    before it, so "제1조는 합헌이나 제2조는 위헌" gives 제1조 합헌 and 제2조 위헌, and
    "제2조 및 제3조는 위헌" gives both. A subject restated inside a 한정 phrase ("…해석하는 한도내에서,
    같은 법 제5조는 헌법에 위반된다") is a subject of that outcome too. Only the subject references count:
    an article named inside the description of another ("제52조 중 '… 제50조 제5호 …'는 부분",
    "제129조 제1항의 ‘공무원’에 … 제299조 …의 위원이 포함되는 것으로 해석하는 한") is ``inner``; an adverse
    inner outcome sets ``needs_review`` (a 합헌 / 각하 / 기각 one stays clean, not article-specific). Outcomes
    with no article before them ("이 사건 심판청구를 각하한다", "위 법률조항은 …") are ``unattributed``.
    ``outcomes`` is what is attributed to this article; when it has none, the inner or unattributed
    outcomes (``article_specific`` false). ``needs_review`` (``review_reason``) is also set when an adverse
    outcome is unattributed, when the 주문 names the article as a subject (also next to a 시행령 provision)
    but no outcome could be tied to it, and for a "…부분 이외에는 헌법에 위반되지 아니한다" 합헌.
    """
    empty = {"outcomes": [], "unattributed": [], "article_specific": False, "needs_review": False,
             "review_reason": None}
    if not order:
        return empty
    # 주문 sentences end in "…다."; dates such as "1958. 2. 22. 법률 제471호" must not split a sentence, nor
    # a quoted provision ('제399조 제2항 중 "… 각하하여야 한다."는 부분은')
    order_mask = _masked(order)
    sentences, last = [], 0
    for m in re.finditer(r"(?<=다)\.\s*", order):
        if order_mask[m.start()] != "§":
            sentences.append(order[last:m.start()])
            last = m.end()
    sentences = [s.strip() for s in sentences + [order[last:]] if s.strip()]
    me = (article, branch)
    law_in_order = bool(_this_spans(order, law_name))
    mine: list[dict] = []
    inner: list[dict] = []
    unsure: list[dict] = []
    other_law: list[dict] = []
    unattributed: list[dict] = []
    named = False
    carry: Optional[str] = None       # the scope a sentence ends with, for a back-reference opening the next
    for s in sentences:
        masked = _masked(s)
        outs = _outcome_matches(s)
        events: list[tuple[int, str, Any]] = []
        span_refs: dict = {}      # outcome start -> articles restated inside its 한정 phrase
        scope, carry = _scopes(s, law_name, law_in_order, carry)
        for m in _ANY_ARTICLE_RE.finditer(s):
            ref = (int(m.group(1)), int(m.group(2) or 0))
            ref_scope = scope(m.start())
            host = next((st for st, en, _, _ in outs if st <= m.start() < en), None)
            if host is not None:
                span_refs.setdefault(host, []).append((ref, ref_scope))
                continue
            events.append((m.start(), "ref", (ref, ref_scope)))
        for st, en, label, note in outs:
            events.append((st, "out", (label, note, en)))
        events.sort(key=lambda e: (e[0], e[1] == "out"))
        subjects: list = []       # (article, scope): this | other | foreign | unsure (see _scopes)
        inners: list = []
        seg_start = 0
        for pos, kind, val in events:
            if kind == "ref":
                role = _ref_role(masked, seg_start, pos)
                (subjects if role == "subject" else inners).append(val)
                continue
            label, note, end = val
            restated = span_refs.get(pos, [])
            if restated:
                # #115 (N1): "갑법 제3조의 ‘A’를 B로 해석하는 한도내에서, 갑법 제5조는 헌법에 위반된다": the subject is
                # the one restated after the qualifier; an earlier, different article only describes the reading
                arts = {r for r, _ in restated}
                inners = inners + [x for x in subjects if x[0] not in arts]
                subjects = [x for x in subjects if x[0] in arts]
            subjects = subjects + restated
            if (me, "this") in subjects:
                named = True
            rec = {"outcome": label, "sentence": s[:400]}
            if note:
                rec["note"] = note
            if not subjects and not inners:
                unattributed.append(rec)
            elif (me, "this") in subjects:
                mine.append(rec)
            elif (me, "unsure") in subjects:
                unsure.append(rec)        # kept with its outcome; never this article's outcome
            elif (me, "foreign") in subjects or (me, "foreign") in inners:
                other_law.append(rec)
            elif (me, "this") in inners or (me, "unsure") in inners:
                inner.append(rec)
            subjects, inners, seg_start = [], [], end
        if (me, "this") in subjects or (me, "unsure") in subjects:   # subjects after the last outcome
            named = True
    adverse_unattributed = [u for u in unattributed if _risky(u)]
    if mine:
        # a same-numbered 부칙 / 시행령-back-reference / other-law article under an adverse outcome is not
        # this article's outcome, but a clean 합헌 next to it must not hide it ("제2조는 합헌. 부칙 제2조는 위헌")
        # an adverse (or hedged) inner outcome for this article next to a clean one of its own is review, never
        # clean ("1. 제7조 제1항 합헌. 2. 제5조가 정하는 ‘영업’ 및 제7조 제2항은 위헌", #115 review; also 2024헌바22 for
        # 집시법 제6조: 합헌 on its own, inside the 헌법불합치 description of 제22조 제2항)
        inner_adverse = (not any(o["outcome"] in ADVERSE for o in mine)
                         and any(_risky(o) for o in inner))
        reason = ("adverse_unattributed" if adverse_unattributed
                  else "hedged_holding" if (any(o.get("note") == "hedged" for o in mine)
                                            and not any(o["outcome"] in ADVERSE for o in mine))
                  else "except_part" if any(o.get("note") == "except_part" for o in mine)
                  else "inner_reference" if inner_adverse
                  else "instrument_unsure" if any(_risky(o) for o in unsure)
                  else "other_law" if any(_risky(o) for o in other_law) else None)
        return {"outcomes": mine, "unattributed": unattributed, "article_specific": True,
                "needs_review": reason is not None, "review_reason": reason}
    if not adverse_unattributed:
        # #138: the article is named only inside "<another provision> 중 … 부분" (2014헌가16 for 형법 제329조, 90헌마82
        # for 국가보안법 제7조): the 주문 decides that provision, not this article (outcome other_provision, not adverse)
        other = _other_provision(sentences, me)
        if other:
            return {"outcomes": other, "unattributed": unattributed, "article_specific": False,
                    "needs_review": False, "review_reason": None}
    if any(_risky(o) for o in unsure):
        return {"outcomes": unsure, "unattributed": unattributed, "article_specific": False,
                "needs_review": True, "review_reason": "instrument_unsure"}
    if any(_risky(o) for o in other_law):
        return {"outcomes": other_law, "unattributed": unattributed, "article_specific": False,
                "needs_review": True, "review_reason": "other_law"}
    if any(_risky(o) for o in inner):
        return {"outcomes": inner, "unattributed": unattributed, "article_specific": False,
                "needs_review": True, "review_reason": "inner_reference"}
    for recs in (unsure, inner):     # "제5조는 제3조에 관한 부분 이외에는 …": the excluded part may be this one
        if any(o.get("note") == "except_part" for o in recs):
            return {"outcomes": recs, "unattributed": unattributed, "article_specific": False,
                    "needs_review": True, "review_reason": "except_part"}
    reason = ("adverse_unattributed" if adverse_unattributed
              else "named_without_outcome" if named else None)
    return {"outcomes": unsure or inner or other_law or unattributed, "unattributed": unattributed,
            "article_specific": False,
            "needs_review": reason is not None, "review_reason": reason}


def names_article(text: str, law_name: str, article: int, branch: int) -> bool:
    """Does a 주문 / 심판대상조문 text name this law's article (law-aware when the law is spelled out)?"""
    if law_article_pattern(law_name, article, branch).search(text or ""):
        return True
    # bare "제1118조" in a text that spelled the law out earlier ("민법(…) 제1112조 … 제1118조")
    return bool(re.search(_article_rx(article, branch), text or "")
                and re.search(rf"(?<![가-힣])(?:구\s*)?{_law_rx(law_name)}(?!\s*시행|[가-힣])", text or ""))


LIMITED_UNCONSTITUTIONAL_NOTE = (
    "한정위헌: 주문이 정한 해석·적용 범위만 헌법에 위반된다는 결정입니다. 조문 전체가 효력을 잃은 것이 아니며(단순위헌과 "
    "다름) 그 범위 밖에서는 조문이 유효합니다. 조문이 무효라고 쓰지 말고 주문의 범위를 그대로 인용하세요.")
LIMITED_CONSTITUTIONAL_NOTE = (
    "합헌(조건부, 한정합헌): 주문이 정한 해석을 조건으로 헌법에 위반되지 않는다는 판단입니다. 그 해석 아래에서 조문은 "
    "유효합니다. 주문의 해석을 그대로 인용하세요.")
LIMITED_CONSTITUTIONAL_ONLY = " 위헌 결정이 아닙니다(adverse 아님)."
LIMITED_CONSTITUTIONAL_MIXED = " 같은 결정의 다른 주문(위헌 등)은 이 조문에 대해 adverse입니다."
EXCEPT_PART_NOTE = (
    "부분합헌: 주문이 '…부분 이외에는 헌법에 위반되지 아니한다'입니다. 제외된 부분은 합헌이 아니며(같은 결정이나 앞선 "
    "결정에서 위헌으로 판단되었을 수 있음) 이 결정만으로 조문 전체가 합헌이라고 쓰지 마세요.")
OTHER_PROVISION_NOTE = (
    "다른 조항 결정: 주문이 판단한 조항은 decided_provision이고, 이 조문은 그 조항의 '중 … 부분' 설명 안에서만 나옵니다. "
    "이 조문 자체에 대한 결정이 아닙니다(adverse 아님). decided_provision_outcome은 그 조항에 대한 결과입니다.")
HOLDING_SOURCE_NOTE = (
    "주문 미제공: 업스트림 전문에 주문이 없어 결과를 판시사항의 '(소극)' 표시로 정했습니다(결정요지의 다수의견에 위헌 취지 "
    "없음). 인용 전에 주문을 직접 확인하세요.")
QUORUM_NOTE = (
    "위헌 정족수 미달: 주문이 '헌법에 위반된다고 선언할 수 없다'입니다. 위헌 의견이 과반이어도 6인에 이르지 못해 "
    "위헌 결정이 되지 않았으므로 효과는 합헌과 같습니다.")
REVIEW_REASONS = {
    "adverse_unattributed": "조문을 지목하지 않은 위헌·헌법불합치·한정위헌 주문이 있습니다.",
    "inner_reference": "이 조문은 주문에서 다른 조문의 일부를 설명하는 문구(‘중’, 인용 부분, 괄호) 안에서만 "
                       "언급되어 결과를 이 조문에 연결하지 못했습니다.",
    "named_without_outcome": "주문이 이 조문을 언급하지만 결과 문구를 이 조문에 연결하지 못했습니다.",
    "hedged_holding": "주문이 '헌법에 위반된다고 할 것이나/이고/인지 …'처럼 결론이 아닌 형태여서 이 조문의 결과를 정하지 "
                      "못했습니다. 주문을 직접 확인하세요.",
    "except_part": "주문이 '…부분 이외에는 헌법에 위반되지 아니한다'(부분합헌)여서 제외된 부분의 판단을 확인해야 합니다.",
    "other_law": "주문의 같은 번호 조문은 다른 법률(또는 이 법률의 옛 이름)의 조문으로 보입니다. 이 법률의 조문인지 "
                 "확인하세요.",
    "instrument_unsure": "조문 귀속 불확실: 주문의 이 조문이 이 법률의 조문인지(시행령 뒤의 '같은 법 / 법 제N조', 부칙 조문, "
                         "약칭으로만 쓰인 법률) 확인하지 못했습니다. outcome은 그 문장의 결과입니다.",
}


def outcome_note(labels: list, notes: tuple = (), adverse: bool = False) -> Optional[str]:
    """Plain-language effect of 한정위헌 / 한정합헌 / 정족수 미달 / 부분합헌 for the model; None otherwise.

    ``adverse``: the record is adverse for this article (e.g. "한정합헌/위헌"), so the 한정합헌 note must not
    say "adverse 아님"."""
    out = []
    if "한정위헌" in labels:
        out.append(LIMITED_UNCONSTITUTIONAL_NOTE)
    if "한정합헌" in labels:
        out.append(LIMITED_CONSTITUTIONAL_NOTE + (LIMITED_CONSTITUTIONAL_MIXED if adverse else LIMITED_CONSTITUTIONAL_ONLY))
    if "quorum_not_met" in notes:
        out.append(QUORUM_NOTE)
    if "except_part" in notes:
        out.append(EXCEPT_PART_NOTE)
    return " ".join(out) or None


def decision_record(row: dict, fields: dict, article: int, branch: int, law_name: str,
                    cls: Optional[dict] = None, source: str = "주문") -> dict:
    """``cls``/``source``: a classification made elsewhere (#138: from 판시사항 when the 전문 has no 주문)."""
    order = extract_order(fields)
    if cls is None:
        cls = classify_order(order, article, branch, law_name)
    labels = [o["outcome"] for o in cls["outcomes"]]
    other = [o for o in cls["outcomes"] if o["outcome"] == "other_provision"]
    adverse = [o for o in labels if o in ADVERSE] if cls["article_specific"] else []
    review = bool((cls["needs_review"] or not labels) and not adverse)
    if not review:
        reason = None
    elif not labels:
        reason = "주문을 읽지 못했거나 결과를 분류하지 못했습니다(outcome 불명)"
    else:
        reason = REVIEW_REASONS.get(cls.get("review_reason") or "")
    note = outcome_note(labels, tuple(o.get("note") for o in cls["outcomes"]), bool(adverse))
    if other:
        note = " ".join(x for x in (OTHER_PROVISION_NOTE, note) if x)
    if source != "주문":
        note = " ".join(x for x in (HOLDING_SOURCE_NOTE, note) if x)
    rec = {
        "case_number": fields.get("사건번호") or row.get("사건번호", ""),
        "id": str(row.get("헌재결정례일련번호") or fields.get("헌재결정례일련번호") or ""),
        "decision_date": re.sub(r"\D", "", str(fields.get("종국일자") or row.get("종국일자") or ""))[:8],
        "case_name": _clean(fields.get("사건명") or row.get("사건명")),
        "target_provisions": _clean(fields.get("심판대상조문")),
        "outcomes": cls["outcomes"],
        "outcome": ("/".join(dict.fromkeys(labels)) if labels else "불명"),
        "article_specific": cls["article_specific"],
        "adverse": bool(adverse),
        # true when every adverse outcome for this article is 한정위헌: the article is not wholly void (#107)
        "limited_only": bool(adverse) and all(o == "한정위헌" for o in adverse),
        "outcome_note": note or None,
        # where the outcome was read: 주문, or (#138) 판시사항 when the upstream 전문 has no 주문
        "outcome_source": source,
        # a decision whose 주문 could not be read (outcome 불명) or tied to the article must never read as clean
        "needs_review": review,
        "needs_review_reason": reason,
        # machine code of the reason: adverse_unattributed | inner_reference | named_without_outcome |
        # except_part | instrument_unsure | other_law | hedged_holding | outcome_unknown
        "needs_review_code": (None if not review else "outcome_unknown" if not labels else cls.get("review_reason")),
        "order": order[:500],
        "holding_note": _clean(fields.get("판시사항"))[:300],
    }
    if other:
        # #138: the provision the 주문 decided (this article only inside its "중 … 부분") and that provision's outcome
        provs = list(dict.fromkeys(o["decided_provision"] for o in other))
        # "제14조 중 ‘A’에 관한 부분" is the start of "제14조 중 ‘A’에 관한 부분 및 ‘B’에 관한 부분": keep the whole one
        provs = [p for p in provs if not any(q != p and q.startswith(p) for q in provs)]
        rec["decided_provision"] = "; ".join(provs)[:400]
        rec["decided_provision_outcome"] = "/".join(dict.fromkeys(o["decided_provision_outcome"] for o in other))
    return rec


# #138: a 전문 without 주문 (2017헌바456, 2016헌바361: upstream 전문 length 0) is read from 판시사항 only when that is
# unambiguous: every question "…에 위반되는지 / 침해하는지 여부" is marked (소극), none (적극) or another mark, and
# the majority part of 결정요지 (before the first "재판관 …" opinion) has no 위헌·헌법불합치 wording.
_HOLDING_MARK_RE = re.compile(r"여부\s*[\(（]\s*([^)）]{1,12}?)\s*[\)）]")
# a question asked in the negative form only ("…에 위반되는지 / 침해하는지 여부"): (소극) then means "no violation"
_HOLDING_MERITS_RE = re.compile(r"(?:위반|위배|반|어긋나)(?:되|하)는지|침해(?:하|되)는지|과잉형벌에\s*해당하는지")
# review follow-up: a question asked in the positive form ("헌법에 합치되는지 여부(소극)" is 헌법불합치, 2002헌바104) or
# negated ("위반되지 않는지") flips the polarity of (소극): never read as 합헌
_HOLDING_POSITIVE_RE = re.compile(
    r"합치(?:되|하)는지|부합(?:되|하)는지|정당화|합헌인지|정당한지|허용되는지|타당한지|적합한지"
    r"|(?:위반|위배|반|어긋나|침해)(?:되|하)지\s*(?:않|아니)")
# a mention as a point of comparison only ("갑법 제5조가 형법 제311조와 비교하여 평등원칙에 위반되는지")
_HOLDING_COMPARE_RE = re.compile(r"[^,.]{0,12}?(?:와|과|에)\s*(?:비교하여|비교할\s*때|비하여|달리|견주어)")
_HOLDING_ADVERSE_RE = re.compile(
    r"헌법에\s*위반된다(?!고)|헌법에\s*(?:위반|위배)된다고\s*할\s*것이(?:다|므로)|헌법에\s*위반됨|헌법에\s*위배된다(?!고)|헌법에\s*위배됨|헌법에\s*합치(?:되|하)지\s*아니"
    r"|헌법불합치|한정위헌|위헌(?:이다|임을|이므로|으로\s*(?:결정|선언))|위헌\s*결정을\s*(?:한다|선고한다)|효력을\s*상실"
    r"|침해한다(?![고는거며면])|침해하므로|침해하여\s*(?:헌법|위헌)(?![^.]{0,20}(?:볼\s*수\s*없|아니))")
# where the majority part of 결정요지 ends: the heading of a dissent, concurrence or minority opinion ("재판관 갑, 을의
# 반대의견", "[보충의견]"; a "위헌의견" heading after the holding is a dissent too, 2016헌바361). "재판관 전원의 일치된
# 의견으로", "재판관 N인의 합헌의견" and "법정의견" are not cut (2021헌바329)
_OPINION_START_RE = re.compile(
    r"재판관\s(?![^.]{0,10}전원)[^.]{0,80}?의\s*[가-힣\s‘’']{0,30}?(?:반대|별개|보충|소수|위헌)\s*의견"
    r"|[\[【(]\s*(?:반대|별개|보충|소수)\s*의견|(?<![가-힣])(?:반대|별개|보충|소수)의견(?![이은을는과와의에도가로])")


def classify_holding(fields: dict, article: int, branch: int, law_name: str, case_number: Any) -> tuple[str, Optional[dict]]:
    """Outcome of a decision whose 전문 has no 주문, from 판시사항 / 결정요지 (#138).

    ("ok", classification): every 판시사항 question is marked (소극), and each question that names the article asks
    whether it violates the Constitution (…에 위반되는지 / 침해하는지 여부): 합헌 (헌가 / 헌바) or 기각 (헌마), or
    other_provision when the article is only inside another provision's "중 … 부분". ("adverse", None): a (적극) mark
    or 위헌·헌법불합치 wording in the majority 결정요지 (before the first "재판관 …" opinion), never read as clean.
    ("unrelated", None): every question (소극) and none names the article. ("none", None): anything else (no marks, a
    mark such as "(한정 소극)", a question on the article that is not about 위헌 such as 적법요건, another case type)."""
    held = _clean(fields.get("판시사항"))
    gist = _clean(fields.get("결정요지"))
    cut = _OPINION_START_RE.search(gist)
    majority = gist[:cut.start()] if cut else gist
    marks = list(_HOLDING_MARK_RE.finditer(held))
    labels = [re.sub(r"\s+", "", m.group(1)) for m in marks]
    # any (적극) mark, also one not after "여부" ("…이 위헌인지(적극)")
    if any("적극" in x for x in labels) or re.search(r"[\(（][^)）]{0,8}적극", held) or _HOLDING_ADVERSE_RE.search(majority):
        return "adverse", None
    if not marks or any(x != "소극" for x in labels):
        return "none", None
    named = names_article(held, law_name, article, branch)
    me = (article, branch)
    refs, compared, last = [], 0, 0
    for m in marks:
        question = held[last:m.start()]
        if _HOLDING_POSITIVE_RE.search(question):
            return "none", None     # polarity of (소극) flipped or unclear: never 합헌 (review follow-up)
        q_refs = [r for r in _ANY_ARTICLE_RE.finditer(held, last, m.start())
                  if (int(r.group(1)), int(r.group(2) or 0)) == me] if named else []
        # a comparison mention only when another article is the subject of the question (named before it):
        # "형법 제311조가 갑법 제5조와 비교하여 …" still asks about 제311조
        first = _ANY_ARTICLE_RE.search(held, last, m.start())
        own = [r for r in q_refs if not (_HOLDING_COMPARE_RE.match(held, r.end()) and first and first.start() < r.start())]
        compared += len(q_refs) - len(own)
        if own and not _HOLDING_MERITS_RE.search(question):
            return "none", None     # e.g. "…제311조에 대한 심판청구가 적법한지 여부(소극)": possibly 각하
        refs += own
        last = m.end()
    if compared and not refs:
        return "none", None         # named only as a point of comparison: not this article's holding
    if not refs:
        # every holding is (소극) and none is on this article: no adverse holding at all, nothing on this article
        # (2016헌마54 for 민법 제839조의2: 공무원연금법 제46조의4 quotes it; 참조조문 lists it)
        return "unrelated", None
    label = {"헌가": "합헌", "헌바": "합헌", "헌마": "기각"}.get(_case_type(case_number))
    if label is None:
        return "none", None
    masked = _masked(held)
    descs = [_part_description(held, m.start(), m.end(), me, masked) for m in refs]
    if all(descs):
        outs = [{"outcome": "other_provision", "decided_provision": d[0], "decided_provision_outcome": label,
                 "sentence": held[:400]} for d in descs]
        return "ok", {"outcomes": outs, "unattributed": [], "article_specific": False, "needs_review": False,
                      "review_reason": None}
    return "ok", {"outcomes": [{"outcome": label, "sentence": held[:400]}], "unattributed": [],
                  "article_specific": True, "needs_review": False, "review_reason": None}


SearchFn = Callable[[dict], dict]       # params -> {"total": int, "rows": [row, ...]}
ServiceFn = Callable[[str], Optional[dict]]  # 헌재결정례일련번호 -> fields (None = body not served)


def _date_key(row: dict) -> str:
    return re.sub(r"\D", "", str(row.get("종국일자") or ""))


# 사건번호 types that never hold a statute 위헌 / 헌법불합치 (#110): 헌사 (가처분·국선대리인 등 신청), 헌나 (탄핵),
# 헌다 (정당해산), 헌라 (권한쟁의). 헌가 / 헌바 / 헌마 / 헌아 stay candidates.
NON_STATUTE_CASE_TYPES = ("헌사", "헌나", "헌다", "헌라")


def _case_type(case_number: Any) -> str:
    m = re.search(r"헌[가-힣]", str(case_number or ""))
    return m.group(0) if m else ""


def _other_title_rank(title: str, article: int, branch: int) -> int:
    """Reading order of the #110 candidates whose 사건명 does not name the queried law (no extra call):

    0. the 사건명 names the same article number (an old law name: "공직선거및선거부정방지법 제93조", "刑法 第241條");
    1. a statute review title that names no provision or several ("… 제49조 제1항 제2호 등 위헌소원",
       2024헌바22; "인터넷 실명제 위헌확인");
    2. a statute review title that names one provision of another law;
    3. anything else (기소유예처분취소, 재판취소 …): a 위헌 holding there is possible (헌법재판소법 제75조 제5항) but rare.
    """
    t = title or ""
    if re.search(_article_rx(article, branch), t) or re.search(rf"第\s*{article}\s*條" + (rf"\s*의\s*{branch}" if branch else ""), t):
        return 0
    if not re.search(r"위헌|違憲|헌법소원", t):
        return 3
    if re.search(r"(?<![가-힣])등(?![가-힣])", t) or not _ANY_ARTICLE_RE.search(t):
        return 1
    return 2


def _found_via(tier: int) -> str:
    return ("사건명" if tier == 1 else "본문 검색 + 주문/심판대상조문" if tier == 2
            else "본문 검색(사건명에 다른 법령) + 주문/심판대상조문")


def _quoted_in_other_provision_only(target: str, article: int, branch: int) -> bool:
    """Is every mention of 제N조 in 심판대상조문 inside another provision's own text: right after that provision's
    heading ("제20조(임원의 자격제한)① … 형법 제355조", 99헌바112) or its "중 / 가운데 / ‘…’" description?"""
    found = False
    for m in re.finditer(_article_rx(article, branch), target):
        found = True
        prev = None
        for p in _ANY_ARTICLE_RE.finditer(target, 0, m.start()):
            prev = p
        if prev is None or m.start() - prev.end() > 400:
            return False
        gap = target[prev.end():m.start()]
        lead = re.match(r"(?:\s*제\s*\d+\s*[항호목])*\s*", gap)
        rest = gap[lead.end():]
        if re.match(r"(?:중|가운데)(?![가-힣])|[‘“'\"「]", rest):
            continue
        if not rest.startswith(("(", "（")):
            return False
        depth, i = 0, 0
        for i, ch in enumerate(rest):
            depth += 1 if ch in "(（" else -1 if ch in ")）" else 0
            if depth == 0:
                break
        body = rest[i + 1:]
        # a heading "(임원의 자격제한)" followed by the provision's own text (①, "1.", "…다."), not a list item
        if depth or re.match(r"\s*(?:[,，·ㆍ・]|및|또는)", body) or not re.search(
                r"[①-⑳]|다\.|(?<!\d)\d{1,2}\s*\.(?!\s*\d)\s*[가-힣]", body):
            return False
    return found


def check_article(*, law_name: str, article: int, branch: int, search: SearchFn, service: ServiceFn,
                  max_scan: int = DEFAULT_MAX_SCAN, alias: Optional[str] = None) -> dict:
    max_scan = max(1, min(int(max_scan), MAX_SCAN_LIMIT))
    label = f"제{article}조" + (f"의{branch}" if branch else "")
    phrase = f"{law_name} {label}"
    q_phrase = search({"query": f'"{phrase}"', "search": 2, "display": SEARCH_PAGE_SIZE, "page": 1, "sort": "ddes"})
    # the unquoted words list adds nothing (same 사건명 matches in 7 of 7 articles compared) and is mostly noise
    lists = [q_phrase]
    truncated = any(len(r.get("rows") or []) < int(r.get("total") or 0) for r in lists)

    def names(row_title: str, art=True) -> bool:
        ok = title_names_article(row_title, law_name, article, branch)
        if not ok and alias:
            ok = title_names_article(row_title, alias, article, branch)
        return ok

    seen: set = set()
    tier1: list[dict] = []
    tier2: list[dict] = []
    tier3: list[dict] = []
    excluded: list[dict] = []
    for r in q_phrase.get("rows") or []:
        rid = str(r.get("헌재결정례일련번호"))
        if rid in seen:
            continue
        seen.add(rid)
        title = r.get("사건명", "")
        if names(title):
            tier1.append(r)
        elif title_names_law(title, law_name) or (alias and title_names_law(title, alias)):
            tier2.append(r)
        elif _case_type(r.get("사건번호")) in NON_STATUTE_CASE_TYPES:
            # 가처분·국선대리인 신청(헌사), 탄핵(헌나), 정당해산(헌다), 권한쟁의(헌라): no 위헌 holding on a statute
            excluded.append({"case_number": r.get("사건번호", ""), "case_name": _clean(title)})
        else:
            # #110: the 사건명 names no law or only another law (2024헌바22 decides 집시법 제22조 제2항 under a
            # 감염병예방법 사건명); the quoted phrase is in its text, so it is a candidate too
            tier3.append(r)
    tier1.sort(key=_date_key, reverse=True)
    tier2.sort(key=_date_key, reverse=True)
    tier3.sort(key=_date_key, reverse=True)
    tier3.sort(key=lambda r: _other_title_rank(r.get("사건명", ""), article, branch))   # stable: newest first per rank
    cands = [(r, 1) for r in tier1] + [(r, 2) for r in tier2] + [(r, 3) for r in tier3]
    # #138: a tier-3 row whose 사건명 has no statute-review mark (기소유예처분취소, 재판취소 등; rank 3) is low weight:
    # still read within max_scan, but unread or unusable it does not make the result incomplete_search
    # a 사건명 ending in "등" ("…취소 등") may hide a statute review (2016헌마33: 헌법재판소법 제68조 제1항 한정위헌)
    low = {id(r) for r, t in cands if t == 3 and _other_title_rank(r.get("사건명", ""), article, branch) == 3
           and not re.search(r"(?<![가-힣])등\s*$", _clean(r.get("사건명")))}
    to_scan, rest = cands[:max_scan], cands[max_scan:]

    def unusable(r: dict, tier: int, reason: str) -> dict:
        u = {"case_number": r.get("사건번호", ""), "id": str(r.get("헌재결정례일련번호", "")),
             "case_name": r.get("사건명", ""), "tier": tier, "reason": reason}
        if id(r) in low:
            u["low_weight"] = True
        return u

    records, unscannable, dropped = [], [], []
    for r, tier in to_scan:
        fields = service(str(r.get("헌재결정례일련번호")))
        if fields is None:
            unscannable.append(unusable(r, tier, "본문 미제공"))
            continue
        order_text = extract_order(fields)
        # 참조조문 / 결정요지 are a signal only when the 주문 cannot place the article: no 주문 section at all
        # (2014헌바148 lists 민법 제766조 there; outcome_unknown review), or a 주문 that names no article and is not
        # clearly harmless (see _order_unparsed_tokens). A 주문 with no article that is clearly harmless
        # ("…기소유예처분은 … 이를 취소한다", 2017헌마1033; "…각하한다") is dropped.
        no_article = bool(order_text) and not _ANY_ARTICLE_RE.search(order_text)
        unparsed = no_article and _order_unparsed_tokens(order_text)
        side_ok = not order_text or (no_article and (unparsed or any(
            _risky({"outcome": label, "note": note}) for _, _, label, note in _outcome_matches(order_text))))
        side = (" ".join(str(fields.get(k) or "") for k in ("참조조문", "결정요지")) if side_ok else "")
        side_names = bool(side.strip()) and names_article(side, law_name, article, branch)
        target = str(fields.get("심판대상조문") or "")
        target_names = names_article(target, law_name, article, branch)
        if not order_text:
            # #138: no 주문 in the upstream 전문 (2017헌바456, 2016헌바361: 전문 length 0). The outcome is read from
            # 판시사항 when that is unambiguous (classify_holding); a (적극) mark or adverse wording is needs_review
            # (outcome 불명); otherwise the row is "주문 미제공" (unscannable: read, not usable), never a review of the
            # whole answer
            how, cls = classify_holding(fields, article, branch, law_name, fields.get("사건번호") or r.get("사건번호"))
            related = (tier == 1 or target_names or side_names
                       or names_article(_clean(fields.get("판시사항")), law_name, article, branch))
            if how == "unrelated" and tier >= 2:
                # every holding (소극) and none on this article (2016헌마54 for 민법 제839조의2)
                dropped.append({"case_number": r.get("사건번호", ""), "case_name": _clean(r.get("사건명")),
                                "reason": "주문 미제공, 판시사항이 모두 (소극)이고 이 조문을 다루지 않음"})
                continue
            if how == "ok":
                rec = decision_record(r, fields, article, branch, law_name, cls=cls, source="판시사항")
                rec["found_via"] = _found_via(tier)
                records.append(rec)
                continue
            if tier >= 2 and not related and _clean(target):
                dropped.append({"case_number": r.get("사건번호", ""), "case_name": _clean(r.get("사건명"))})
                continue
            if how != "adverse" or not related:
                # #110 review: never dropped as unrelated without a 심판대상조문 (2003헌마127 for 형법 제43조)
                unscannable.append(unusable(r, tier, "주문 미제공(판시사항·결정요지로 결과를 정하지 못함)" if related
                                            else "주문·심판대상조문 없음(참조조문·결정요지에도 조문 없음)"))
                continue
        elif tier >= 2 and target_names and not no_article and not side_names \
                and not re.search(_article_rx(article, branch), order_text) \
                and not re.search(r"내지|부터", order_text) and not _order_unparsed_tokens(order_text) \
                and classify_order(order_text, article, branch, law_name)["review_reason"] != "adverse_unattributed" \
                and _quoted_in_other_provision_only(target, article, branch):
            # #138: the 주문 names other articles, never this number, and 심판대상조문 names the article only inside the
            # text of another statute's provision (99헌바112: 새마을금고법 제20조 quotes 형법 제355조)
            dropped.append({"case_number": r.get("사건번호", ""), "case_name": _clean(r.get("사건명")),
                            "reason": "심판대상조문의 다른 조항 본문에서만 인용"})
            continue
        elif tier >= 2 and not (names_article(order_text, law_name, article, branch) or target_names or side_names):
            dropped.append({"case_number": r.get("사건번호", ""), "case_name": _clean(r.get("사건명"))})
            continue
        rec = decision_record(r, fields, article, branch, law_name)
        if unparsed and not rec["adverse"] and not rec["needs_review"]:
            # an article-less 주문 with an unparsed 위헌·헌법 wording ("헌법에 위배된다", "위 법률조항은 위헌이다. 나머지
            # 심판청구를 기각한다"): never a clean record, whichever tier kept the row
            rec.update(needs_review=True, needs_review_code="outcome_unknown",
                       needs_review_reason="주문의 결과 문구(헌법·위헌 등)를 분류하지 못했습니다(outcome 불명). 주문을 직접 "
                                           "확인하세요.")
        if not order_text:      # classify_holding: (적극) or adverse wording
            rec.update(needs_review_code="outcome_unknown",
                       needs_review_reason="주문 미제공: 업스트림 전문에 주문이 없고, 판시사항(적극)이나 결정요지에 위헌 취지가 "
                                           "있습니다. 주문을 직접 확인하세요.")
        rec["found_via"] = _found_via(tier)
        records.append(rec)
    adverse = [x for x in records if x["adverse"]]
    review = [x for x in records if x["needs_review"]]
    # #138: unread or unusable low-weight rows (tier 3 without a statute-review 사건명) never make it incomplete on their own
    incomplete = bool(truncated or any(id(r) not in low for r, _ in rest)
                      or any(not u.get("low_weight") for u in unscannable))
    unread_other = sum(1 for _, t in rest if t == 3)
    low_unread = [r.get("사건번호", "") for r, _ in rest if id(r) in low] + [
        u["case_number"] for u in unscannable if u.get("low_weight")]

    def tier_key(r: dict, t: int) -> str:
        if t != 3:
            return "article_in_title" if t == 1 else "law_in_title"
        if id(r) in low:
            return "no_review_title"
        if _other_title_rank(r.get("사건명", ""), article, branch) == 3:
            return "no_review_title_etc"      # no statute-review mark, but the 사건명 ends in "등": counted
        return "other_review_title"
    by_tier = {k: 0 for k in ("article_in_title", "law_in_title", "other_review_title", "no_review_title",
                              "no_review_title_etc")}
    for r, t in rest:
        by_tier[tier_key(r, t)] += 1
    # every unread candidate is a row titled for another law (or no law): the app may show this apart (#110 review)
    unread_other_only = bool(incomplete and not truncated and all(t == 3 for _, t in rest)
                             and all(u.get("tier") == 3 for u in unscannable))
    if adverse:
        status = ADVERSE_FOUND
    elif review:
        status = NEEDS_REVIEW
    elif incomplete:
        status = INCOMPLETE
    else:
        status = NONE_FOUND
    return {
        "article": f"{law_name} {label}",
        "decisions": records,
        "adverse_decisions": adverse,
        "needs_review_decisions": review,
        "decision_status": status,
        "searched_scope": {
            "query": f'"{phrase}" (detc_search search=2, quoted phrase)',
            "search_rows_total": int(q_phrase.get("total") or 0),
            "search_rows_listed": len(q_phrase.get("rows") or []),
            "title_matches": len(tier1),
            "law_title_matches_from_phrase_search": len(tier2),
            # #110: rows whose 사건명 names no law or another law (read after the two tiers above)
            "other_title_rows_from_phrase_search": len(tier3),
            "other_title_rows_not_scanned": unread_other,
            "incomplete_only_other_titles": unread_other_only,
            "excluded_non_statute_cases": excluded,
            "candidates": len(cands),
            "scanned": len(records),
            "dropped_no_article_in_order": dropped,
            "unscannable": unscannable,
            "not_scanned": [{"case_number": r.get("사건번호", ""), "id": str(r.get("헌재결정례일련번호", "")),
                             "decision_date": _date_key(r), "case_name": r.get("사건명", "")} for r, _ in rest],
            # #138: not_scanned by 사건명 tier: 법령명+조문 / 법령명만 / 다른 법령의 위헌심사 사건명 / 위헌심사 표시 없음 (low weight)
            "not_scanned_by_title": by_tier,
            # #138: case numbers of unread or unusable low-weight rows (tier 3, 사건명 without a statute-review mark such as
            # 기소유예처분취소): listed, not counted toward incomplete_search
            "low_weight_unread": low_unread,
            "list_truncated": truncated,
            "incomplete": incomplete,
            "max_scan": max_scan,
        },
    }


_SUMMARY_ORDER = ("위헌", "헌법불합치", "한정위헌", "검토 필요", "결과 불명", "합헌(조건부)", "합헌", "기각", "각하")


def _shown_outcome(d: dict) -> str:
    if d["outcome"] == "other_provision":
        return "다른 조항 결정"
    if d["needs_review"]:
        return "검토 필요"
    return "/".join("합헌(조건부)" if x == "한정합헌" else "결과 불명" if x == "불명" else x for x in d["outcome"].split("/"))


def read_summary(out: dict) -> str:
    """#138: what was read, first: "읽은 결정 8건: 합헌 2·각하 5·기각 1, 이 조문에 대한 위헌·헌법불합치·한정위헌 0건"."""
    recs = out["decisions"]
    counts: dict = {}
    for d in recs:
        k = _shown_outcome(d)
        counts[k] = counts.get(k, 0) + 1

    def order(k: str) -> tuple:
        first = k.split("/")[0]
        return (99 if k == "다른 조항 결정" else _SUMMARY_ORDER.index(first) if first in _SUMMARY_ORDER else 50, k)
    parts = "·".join(f"{k} {counts[k]}" for k in sorted(counts, key=order))
    text = (f"읽은 결정 {len(recs)}건" + (f": {parts}" if parts else "")
            + f", 이 조문에 대한 위헌·헌법불합치·한정위헌 {len(out['adverse_decisions'])}건.")
    other = counts.get("다른 조항 결정", 0)
    if other:
        hit = sum(1 for d in recs if d["outcome"] == "other_provision"
                  and set(str(d.get("decided_provision_outcome") or "").split("/")) & set(ADVERSE))
        text += (f" 다른 조항 결정 {other}건" + (f"(그중 다른 조항 위헌·헌법불합치·한정위헌 {hit}건)" if hit else "")
                 + "은 주문이 다른 조항(이 조문을 "
                 "'중 … 부분'으로 언급)을 판단한 것이며 이 조문 자체에 대한 결정이 아닙니다(decided_provision).")
    held = sum(1 for d in recs if d.get("outcome_source") == "판시사항")
    if held:
        text += f" 주문이 제공되지 않아 판시사항으로 분류한 결정 {held}건(outcome_source)."
    return text


_TITLE_TIERS = (("article_in_title", "사건명에 이 조문"), ("law_in_title", "사건명에 이 법률만"),
                ("other_review_title", "사건명에 다른 법령의 위헌심사"),
                ("no_review_title_etc", "사건명에 위헌심사 표시 없이 '등'으로 끝남"),
                ("no_review_title", "사건명에 위헌심사 표시 없음"))


def scope_summary(scope: dict) -> str:
    """#138: the searched scope in plain, positive wording (what was read, what was not, by 사건명 tier)."""
    unusable = scope["unscannable"]
    dropped = scope["dropped_no_article_in_order"]
    read = scope["scanned"] + len(dropped) + len(unusable)
    text = (f"후보 {scope['candidates']}건 중 {read}건을 읽었습니다(이 조문을 다룬 결정 {scope['scanned']}건"
            + (f", 이 조문과 관련 없는 결정 {len(dropped)}건" if dropped else "")
            + (f", 본문이나 주문을 쓸 수 없는 결정 {len(unusable)}건" if unusable else "") + ").")
    ns = scope["not_scanned"]
    if ns:
        by = scope.get("not_scanned_by_title") or {}
        tiers = ", ".join(f"{label} {by[k]}건" for k, label in _TITLE_TIERS if by.get(k))
        text += f" 읽지 않은 후보 {len(ns)}건" + (f"({tiers})" if tiers else "") + "."
    low = scope.get("low_weight_unread") or []
    if low:
        text += (f" 읽지 않았거나 쓸 수 없는 후보 중 사건명에 위헌심사 표시가 없는 {len(low)}건(기소유예처분취소 등)은 비중이 "
                 "낮아 결과 판정에 넣지 않습니다(low_weight_unread).")
    if scope["list_truncated"]:
        text += f" 검색 결과 {scope['search_rows_total']}건 중 {scope['search_rows_listed']}건만 목록으로 받았습니다."
    return text


LEAD_CAVEAT = "단서(lead)입니다. law_as_of의 in_force는 바꾸지 않습니다. 인용 전에 헌재 결정 원문(주문)과 이후 법령 개정을 확인하세요."
CAVEATS = [
    "law_as_of의 in_force는 이 결과와 별개입니다. 인용 전에 결정 원문(주문)과 이후 법령 개정을 확인하세요.",
    "현행 조문은 결정 이후 개정(헌법불합치에 따른 개선입법, 위헌 조문의 삭제 등)되었을 수 있습니다. 결정일 이후의 조문은 "
    "law_as_of / law_amendment_summary로 확인하세요(각 결정의 판단 대상은 결정 당시 조문입니다).",
    "후보는 본문 검색(\"법령명 제N조\")에서 나온 결정입니다. 사건명에 법령명과 조문이 있는 결정, 법령명만 있는 결정, 사건명에 "
    "다른 법령만 있거나 법령명이 없는 결정 순으로 읽고, 뒤의 둘은 주문·심판대상조문에 조문이 있을 때만 남깁니다. 결과 판정에 "
    "넣는 후보를 다 읽으면 결과가 확정되고, 다 읽지 못하면 incomplete_search입니다. 사건명에 위헌심사 표시가 없는 다른 사건"
    "(기소유예처분취소 등)은 비중이 낮아 결과 판정에 넣지 않고 low_weight_unread에 적습니다. 효력정지 가처분 등 신청(헌사)·"
    "탄핵(헌나)·정당해산(헌다)·권한쟁의(헌라) 사건은 후보에서 뺍니다. 구법 명칭으로만 쓰인 결정은 찾지 못할 수 있습니다.",
    "여러 조항을 함께 판단한 결정의 주문은 조문 앞 문맥으로 연결합니다. 다른 조항의 '중 … 부분' 설명 안에서만 언급된 조문은 "
    "그 조항에 대한 결정(other_provision, adverse 아님, decided_provision)으로 적습니다. 조문을 지목하지 못한 위헌·헌법불합치·"
    "한정위헌 주문, 그 밖의 설명 문구(인용 부분, 괄호) 안에서 위헌 등과 함께 언급된 조문, 주문에 이름은 있으나 결과를 연결하지 "
    "못한 조문은 needs_review로 표시하며 이 조문의 결과로 단정하지 않습니다.",
    "위헌결정의 효력 시점(소급효: 형벌조항은 직전 합헌결정 다음 날), 헌법불합치의 잠정적용·개선입법 시한은 계산하지 않습니다.",
    "결과 분류: 위헌(단순위헌: 조문 또는 '…중 … 부분'이 효력을 잃음), 헌법불합치, 한정위헌(주문이 '…로 해석하는 한' / "
    "'…에 적용하는 한 헌법에 위반된다' / '…에 적용하는 것은 헌법에 위반된다': 그 해석·적용 범위만 위헌이고 조문은 효력 유지), "
    "합헌(조건부)(한정합헌: 주문이 '…로 해석하는 한 헌법에 위반되지 아니한다'), 합헌('헌법에 위반된다고 선언할 수 없다'"
    "는 위헌 정족수 미달로 합헌), 각하, 기각, other_provision(다른 조항에 대한 결정). 위헌·헌법불합치·한정위헌만 adverse입니다.",
    "no_adverse_decision_in_searched_set은 읽은 결정에 대한 결과입니다. 검색 범위 밖의 결정은 확인하지 않았습니다.",
]


def parse_detc_service(raw: str) -> Optional[dict]:
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    root = next(iter(data.values())) if isinstance(data, dict) and data else None
    return root if isinstance(root, dict) else None


def resolve_official_name(name: str, rows: list) -> Optional[tuple]:
    """(official 법령명, how) from law_search rows: exact name first, then 법령약칭명; None if neither."""
    sq = _sq(name)
    for r in rows:
        if _sq(r.get("법령명한글")) == sq:
            return r.get("법령명한글"), "exact"
    for r in rows:
        if _sq(r.get("법령약칭명")) == sq:
            return r.get("법령명한글"), "abbreviation"
    return None


def run_constitutional_check(*, get_client, oc: str, law_name: str, article, article_branch=0,
                             max_scan: int = DEFAULT_MAX_SCAN, official: bool = False,
                             input_name: Optional[str] = None, resolved_by: Optional[str] = None) -> dict:
    """Wire :func:`check_article` to law_search / detc_search / detc_service and shape the tool response.

    official=True: ``law_name`` is already the official 법령명한글, resolved by the caller with the strict
    #78 resolver (law_constitutional_check) or taken from law_as_of (citation_verdicts), so the old
    20-row law_search containment lookup (which missed 상법) is skipped. ``input_name`` /
    ``resolved_by`` ('exact' | 'abbreviation' | 'alias') then describe how the caller's name was read."""
    from ._helpers import ToolValidationError, run_service
    from .article_text import normalize_article
    from .cache import get_cache
    from .errors import ErrorCode
    from .params import map_params_to_upstream
    from .precedent_status import UpstreamFailure
    from .upstream_count import retries_during
    from .resolver import get_resolver

    name = (law_name or "").strip()
    if not name:
        raise ToolValidationError("law_name (법령명)이 필요합니다.", hints=["예: law_name='형법', article=241"])
    if article in (None, ""):
        raise ToolValidationError("article (조문)이 필요합니다.", hints=["예: article=241 또는 '제241조'"])
    num, branch = normalize_article(article, article_branch)
    calls = {"n": 0}
    cache = get_cache()
    holder: list = []

    def client():
        if not holder:
            holder.append(get_client())
        return holder[0]

    def fetch(target: str, params: dict) -> dict:
        up = map_params_to_upstream({"oc": oc, "target": target, "type": "JSON", **params})
        resp = cache.get(target, up)
        if resp is None:
            resp, retried = retries_during(lambda: client().get("/DRF/lawSearch.do", up, "JSON"))
            calls["n"] += 1 + retried   # #141: a transient-failure retry is a request too
            cache.put(target, up, resp)
        if resp.get("status") != "ok":
            raise UpstreamFailure(resp)
        try:
            body = json.loads(resp.get("raw_content") or "{}")
        except ValueError:
            raise UpstreamFailure({"status": "error", "error_code": ErrorCode.UPSTREAM_ERROR,
                                   "message": f"{target} 검색 응답을 해석할 수 없습니다."})
        root = next(iter(body.values())) if isinstance(body, dict) and body else {}
        return root if isinstance(root, dict) else {}

    def search(params: dict) -> dict:
        root = fetch("detc", params)
        rows = root.get("Detc", [])
        rows = [rows] if isinstance(rows, dict) else rows
        return {"total": root.get("totalCnt") or 0, "rows": [r for r in rows if isinstance(r, dict)]}

    def service(detc_id: str) -> Optional[dict]:
        res, retried = retries_during(lambda: run_service(
            get_client=client, target="detc", response_type="JSON",
            snake_params={"oc": oc, "target": "detc", "id": detc_id, "type": "JSON"}, sections="full"))
        calls["n"] += 1 + retried   # #141: a transient-failure retry is a request too
        if res.get("status") != "ok":
            if res.get("error_code") == ErrorCode.NOT_FOUND:
                return None
            raise UpstreamFailure(res)
        fields = parse_detc_service(res.get("raw_content", ""))
        if fields is None:
            raise UpstreamFailure({"status": "error", "error_code": ErrorCode.UPSTREAM_ERROR,
                                   "message": f"detc_service {detc_id} 응답(200)을 결정문으로 해석하지 못했습니다."})
        return fields

    try:
        if official:
            resolved = (name, resolved_by or "official")
        else:
            aliased = get_resolver().resolve(name)
            lroot = fetch("law", {"query": aliased or name, "display": 20})
            lrows = lroot.get("law", [])
            lrows = [lrows] if isinstance(lrows, dict) else lrows
            resolved = resolve_official_name(name, [r for r in lrows if isinstance(r, dict)]) or (
                resolve_official_name(aliased, [r for r in lrows if isinstance(r, dict)]) if aliased else None)
            if not resolved:
                names = [r.get("법령명한글") for r in lrows if isinstance(r, dict)][:5]
                return {"status": "error", "error_code": ErrorCode.VALIDATION_ERROR,
                        "message": f"법령명 '{name}'을(를) 공식 법령명이나 약칭으로 확인하지 못했습니다. 위헌 결정 없음으로 처리하지 않습니다.",
                        "hints": ["정식 법령명으로 다시 조회하세요" + (f" (검색된 이름: {', '.join(names)})" if names else "")]}
        official_name, how = resolved
        given = input_name or name
        out = check_article(law_name=official_name, article=num, branch=branch, search=search, service=service,
                            max_scan=max_scan, alias=given if _sq(given) != _sq(official_name) else None)
    except UpstreamFailure as f:
        resp = dict(f.response)
        resp.setdefault("status", "error")
        resp["message"] = (f"{resp.get('message', '')} (law_constitutional_check 중단: "
                           "업스트림 오류는 '위헌 결정 없음'으로 처리하지 않습니다.)")
        return resp
    scope = out["searched_scope"]
    scope["law_name_input"] = input_name or name
    scope["law_name_official"] = official_name
    scope["law_name_resolved_by"] = how
    status = out["decision_status"]
    caveats = list(CAVEATS)
    if status in (ADVERSE_FOUND, NEEDS_REVIEW):
        caveats[0] = LEAD_CAVEAT       # #138: "단서(lead)" only when there is an adverse or unclear decision
    if how not in ("exact", "official"):
        caveats.insert(0, f"법령명 '{input_name or name}'은 약칭으로, 공식 법령명 '{official_name}'로 조회했습니다.")
    if scope["not_scanned"]:
        caveats.append(f"읽지 않은 후보 {len(scope['not_scanned'])}건은 searched_scope.not_scanned에 있습니다(사건명 단계별 건수: "
                       "not_scanned_by_title). max_scan을 늘려 다시 조회할 수 있습니다.")
    if scope["list_truncated"]:
        caveats.append(f"검색 결과 {scope['search_rows_total']}건 중 {scope['search_rows_listed']}건만 조회했습니다.")
    if scope["unscannable"]:
        caveats.append("읽었으나 쓸 수 없는 후보(본문 미제공, 주문 미제공, 또는 주문·심판대상조문이 없고 참조조문·결정요지에도 조문이 "
                       "없음): " + ", ".join(f"{c['case_number']}({c['reason']})" for c in scope["unscannable"]))
    n_lc = sum(1 for x in out["decisions"] if x["article_specific"] and "한정합헌" in x["outcome"].split("/"))
    if status == ADVERSE_FOUND:
        adv = out["adverse_decisions"]
        d = adv[0]
        counts: dict = {}
        for x in adv:   # per decision: its adverse labels for this article, e.g. "한정위헌", "위헌/헌법불합치"
            k = "/".join(o for o in x["outcome"].split("/") if o in ADVERSE)
            counts[k] = counts.get(k, 0) + 1
        present = [k for k in ADVERSE if any(k in c.split("/") for c in counts)]
        limited = "한정위헌" in present
        kinds = "·".join(present) if limited else "위헌·헌법불합치"
        breakdown = (", ".join(f"{k} {v}건" for k, v in counts.items()) + "; ") if len(counts) > 1 else ""
        statement = (f"{out['article']}: 헌재 결정 중 {kinds} 단서 {len(adv)}건 "
                     f"({breakdown}예: {d['case_number']}, {d['decision_date']}, {d['outcome']}). 단서이며 확인이 필요합니다. "
                     "결정 이후 조문이 개정되었을 수 있습니다.")
        if limited:
            statement += (" 한정위헌은 주문이 정한 해석·적용 범위만 위헌이며 조문 전체가 효력을 잃은 것이 아닙니다"
                          "(decisions[].outcome_note 참조).")
        if out["needs_review_decisions"]:
            statement += f" 검토 필요(needs_review) {len(out['needs_review_decisions'])}건."
        if n_lc:
            statement += f" 합헌(조건부, 한정합헌) {n_lc}건(outcome_note 참조)."
    else:
        # #138: lead with the decisions read; the unread part follows in neutral wording
        statement = f"{out['article']}: {read_summary(out)}"
        if status == NEEDS_REVIEW:
            d = out["needs_review_decisions"][0]
            why = d.get("needs_review_reason") or "주문을 직접 확인해야 합니다."
            more = len(out["needs_review_decisions"]) - 1
            statement += (f" 검토 필요(needs_review): {d['case_number']}({d['decision_date']})의 주문을 이 조문에 연결하지 "
                          f"못했습니다({why}) 주문을 직접 확인하세요." + (f" 그 밖의 검토 필요 {more}건." if more else ""))
        if n_lc:
            statement += " 합헌(조건부)은 주문의 해석을 조건으로 한 합헌(한정합헌)입니다(outcome_note)."
        statement += " " + scope_summary(scope)
        if scope["incomplete"]:
            statement += (" 결과 판정에 넣는 후보 중 읽지 않았거나 쓸 수 없는 것이 있습니다"
                          + ("(incomplete_search)" if status == INCOMPLETE else "") + ". 결과는 읽은 결정에 한합니다(목록: "
                          "searched_scope.not_scanned·unscannable, max_scan을 늘려 더 읽을 수 있음).")
        else:
            statement += " 검색 범위 밖의 결정은 확인하지 않았습니다."
    return {"status": "ok", **out, "statement": statement, "upstream_calls": calls["n"], "caveats": caveats}
