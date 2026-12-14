"""Structured view of one article (issue #64): statement / article / deleted_units / source_url.

Pure functions over a lawService body (law, eflaw, lawjosub, eflawjosub; JSON or XML). The
upstream shapes are inconsistent (dict-or-list for 항/호/목, an unnumbered single 항, 가지조문,
"삭제" placeholders); this module normalizes them once so other tools (e.g. citation_verdicts,
issue #65) can reuse it. Nothing here raises on odd input: `build_article_struct` returns None
when no article can be read, and callers keep the existing response untouched.
"""

from __future__ import annotations

import json
import re
from typing import Any, Optional
from urllib.parse import quote

from .validation import (
    _CIRCLED, _as_list, _find_units, _number_label, _xml_to_obj, fold_fullwidth_digits,
)

LAW_GO_KR = "https://www.law.go.kr"

# "삭제", "삭제 <2024.9.20>", "삭제<2024. 9. 20.>" and the like, after the unit's own number
_DELETED_RE = re.compile(r"^삭제\s*(?:<\s*(\d{4})\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})\s*\.?\s*>)?\s*$")
_LEAD_LABEL_RE = re.compile(r"^(?:[" + "".join(_CIRCLED) + r"]|[0-9]+(?:의[0-9]+)?\.|[가-힣]\.|[0-9]+\)|제[0-9]+조(?:의[0-9]+)?(?:\([^)]*\))?)\s*")


def _text(v: Any) -> str:
    """Flatten a text node (str, or list of str/dicts upstream sometimes sends) to one string."""
    if v is None:
        return ""
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, list):
        return "\n".join(t for t in (_text(x) for x in v) if t)
    if isinstance(v, dict):
        return _text(v.get("content", ""))
    return str(v).strip()


def _deleted_info(text: str):
    """(deleted, 'YYYY-MM-DD' | None) for a unit text such as '4. 삭제 <2024.9.20>'."""
    body = text.strip()
    for _ in range(2):   # strip a leading number once (after '제N조(제목)' a 삭제 may follow)
        m = _LEAD_LABEL_RE.match(body)
        if m and m.end() > 0:
            body = body[m.end():].strip()
        if _DELETED_RE.match(body):
            break
    m = _DELETED_RE.match(body)
    if not m:
        return False, None
    if m.group(1):
        return True, f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return True, None


def _branch_label(n: int, b: int, suffix: str) -> str:
    return f"제{n}{suffix}" + (f"의{b}" if b else "")


def _hang_label(h: dict) -> Optional[str]:
    num = _number_label(h.get("항번호"), h.get("항가지번호"))
    return _branch_label(num[0], num[1], "항") if num else None


def _ho_label(x: dict) -> Optional[str]:
    num = _number_label(x.get("호번호"), x.get("호가지번호"))
    if num:
        return _branch_label(num[0], num[1], "호")
    raw = _text(x.get("호번호")).rstrip(".").strip()
    return raw or None


def _mok_label(m: dict) -> Optional[str]:
    raw = fold_fullwidth_digits(_text(m.get("목번호"))).strip().rstrip(".").strip()
    if not raw:
        return None
    m = re.fullmatch(r"([가-힣])(?:의([0-9]+))?", raw)
    return raw if not m else m.group(1) + "목" + (f"의{m.group(2)}" if m.group(2) else "")


def _unit(label: Optional[str], text: str) -> dict:
    deleted, on = _deleted_info(text)
    d = {"label": label, "text": text, "deleted": deleted}
    if deleted:
        d["deleted_on"] = on
    return d


def _normalize_article(unit: dict) -> dict:
    paragraphs = []
    for h in _as_list(unit.get("항")):
        if not isinstance(h, dict):
            continue
        p = _unit(_hang_label(h), _text(h.get("항내용")))
        rev = {k: v for k, v in (("type", _text(h.get("항제개정유형"))), ("date_text", _text(h.get("항제개정일자문자열")))) if v}
        if rev:
            p["revision"] = rev
        items = []
        for x in _as_list(h.get("호")):
            if not isinstance(x, dict):
                continue
            it = _unit(_ho_label(x), _text(x.get("호내용")))
            subs = [_unit(_mok_label(m), _text(m.get("목내용"))) for m in _as_list(x.get("목")) if isinstance(m, dict)]
            it["subitems"] = subs
            items.append(it)
        p["items"] = items
        paragraphs.append(p)
    if not paragraphs:   # 호 hanging directly on the article (no 항 wrapper)
        direct = [x for x in _as_list(unit.get("호")) if isinstance(x, dict)]
        if direct:
            wrapper = {"호": direct}
            return _normalize_article({**{k: v for k, v in unit.items() if k != "호"}, "항": wrapper})
    return {"paragraphs": paragraphs}


# Keys of a 조문단위 / 항 / 호 / 목 object that the structured article carries (text, labels, notes,
# revision) or that only hold bookkeeping (키, 변경여부, 이동). A non-empty key outside these means
# raw_content holds something the structured fields do not (#102 safeguard).
_UNIT_KEYS = {"조문번호", "조문가지번호", "조문시행일자", "조문변경여부", "조문이동이전", "조문이동이후", "조문키", "조문내용",
              "조문제목", "조문여부", "항", "호", "조문참고자료", "조문제개정유형", "조문제개정일자문자열"}
_HANG_KEYS = {"항번호", "항가지번호", "항내용", "호", "항제개정유형", "항제개정일자문자열"}
_HO_KEYS = {"호번호", "호가지번호", "호내용", "목"}
_MOK_KEYS = {"목번호", "목가지번호", "목내용"}
_TOP_KEYS = {"법령키", "기본정보", "조문"}


def _filled(v: Any) -> bool:
    return not (v is None or v == "" or v == [] or v == {} or (isinstance(v, str) and not v.strip()))


def _has_extra(v: Any) -> bool:
    if isinstance(v, dict):
        return any(k != "content" and _filled(x) for k, x in v.items()) or _has_extra(v.get("content"))
    if isinstance(v, list):
        return any(_has_extra(x) for x in v)
    return False


def unmapped_keys(data: Optional[dict]) -> list:
    """Non-empty keys of the article payload that article/law do not carry (empty list: nothing is lost
    by dropping raw_content). Looks at the top level, 조문, every 조문단위 and its 항/호/목."""
    if not isinstance(data, dict) or len(data) != 1:
        return ["<root>"]
    root = next(iter(data.values()))
    if not isinstance(root, dict):
        return ["<root>"]
    out = [f"법령.{k}" for k, v in root.items() if k not in _TOP_KEYS and _filled(v)]
    jo = root.get("조문")
    if isinstance(jo, dict):
        out += [f"조문.{k}" for k, v in jo.items() if k != "조문단위" and _filled(v)]

    def walk(node, allowed, path, nxt):
        for x in _as_list(node):
            if not isinstance(x, dict):
                if _filled(x):
                    out.append(path)
                continue
            out.extend(f"{path}.{k}" for k, v in x.items() if k not in allowed and _filled(v))
            # a known text key whose value is a dict/list holding more than text (_text keeps only `content`)
            out.extend(f"{path}.{k}" for k, v in x.items() if k in allowed and k not in ("항", "호", "목") and _has_extra(v))
            for key, (a, nx) in nxt.items():
                if key in x:
                    walk(x[key], a, f"{path}.{key}", nx)

    mok = {}
    ho = {"목": (_MOK_KEYS, mok)}
    hang = {"호": (_HO_KEYS, ho)}
    walk(_find_units(data), _UNIT_KEYS, "조문단위", {"항": (_HANG_KEYS, hang), "호": (_HO_KEYS, ho)})
    return out


_NOTICE_RE = re.compile(r"\[\s*(단순\s*위헌|한정\s*위헌|한정\s*합헌|헌법\s*불합치|위헌)(?:\s*결정)?\s*[,，]\s*([^\]]*)")
_NOTICE_DATE_RE = re.compile(r"\d{4}\.\s*\d{1,2}\.\s*\d{1,2}")
_CASE_NO_RE = re.compile(r"\d{2,4}\s*헌[가-힣A-Za-z]+\s*\d+")


_CASE_CHAIN_RE = re.compile(r"(?:\s*" + _CASE_NO_RE.pattern + r"(?:\s*\(병합\))?\s*[,，]?)*")


def _decision_tags(notes: list) -> list:
    """One item per 헌재 결정 고지 written in the bracket form `[<결정유형>, <사건번호>, <날짜>, ...]` in a 조문참고자료,
    e.g. "헌법불합치 2017헌바127(2019.4.11)". A note that only says an amendment followed a decision
    ("...헌법재판소에서 위헌결정된 이 조를 개정함") has no such bracket and yields nothing. The decision
    type is copied as written (한정합헌 stays 한정합헌); no verdict is added."""
    items = []
    for n in notes:
        for m in _NOTICE_RE.finditer(n):
            kind, body = re.sub(r"\s+", "", m.group(1)), m.group(2)
            lead = _CASE_CHAIN_RE.match(body)   # only the case numbers right after the type, not ones cited later
            cases = [re.sub(r"\s+", "", c) for c in _CASE_NO_RE.findall(lead.group(0) if lead else "")]
            d = _NOTICE_DATE_RE.search(body)
            date = re.sub(r"\s+", "", d.group(0)) if d else ""
            if not cases and not date:
                continue
            item = kind + (f" {cases[0]}" if cases else "")
            if len(cases) > 1:
                item += f" 외 {len(cases) - 1}건 병합"
            items.append(item + (f"({date})" if date else ""))
    return items


def _decision_statement_tail(items: list) -> str:
    if not items:
        return ""
    shown = "; ".join(items[:2]) + (f" 외 {len(items) - 2}건" if len(items) > 2 else "")
    return f" [조문참고자료: {shown} 고지]"


def _article_label(unit: dict) -> Optional[str]:
    try:
        n = int(str(unit.get("조문번호", "")).strip())
    except ValueError:
        return None
    branch = str(unit.get("조문가지번호") or "").strip()
    return _branch_label(n, int(branch) if branch.isdigit() else 0, "조")


def _article_code(unit: dict) -> Optional[str]:
    try:
        n = int(str(unit.get("조문번호", "")).strip())
    except ValueError:
        return None
    b = str(unit.get("조문가지번호") or "").strip()
    return f"{n:04d}{int(b) if b.isdigit() else 0:02d}"


def _fmt_date(raw: Any) -> Optional[str]:
    s = str(raw or "").strip()
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if re.fullmatch(r"\d{8}", s) else None


def today_kst() -> str:
    """Today's date in KST as YYYY-MM-DD (the default clock of build_article_struct)."""
    import datetime
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%Y-%m-%d")


def _parse(raw_content: Optional[str], response_type: str):
    rtype = (response_type or "").upper()
    if not raw_content or not raw_content.strip():
        return None
    try:
        if rtype == "JSON":
            data = json.loads(raw_content)
        elif rtype == "XML":
            import xml.etree.ElementTree as ET
            root = ET.fromstring(raw_content)
            data = {root.tag: _xml_to_obj(root)}
        else:
            return None
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _find_key(node, key: str, depth: int = 0):
    if depth > 4 or not isinstance(node, dict):
        return None
    if isinstance(node.get(key), dict):
        return node[key]
    for v in node.values():
        if isinstance(v, dict):
            hit = _find_key(v, key, depth + 1)
            if hit is not None:
                return hit
    return None


def _raw_date(v: Any) -> Optional[str]:
    t = str(v or "").strip()
    return t if re.fullmatch(r"\d{8}", t) else None


def _source_url(law_name: Optional[str], label: Optional[str], mst: Optional[str], ef_yd: Optional[str]) -> Optional[str]:
    """A named revision (mst) links to its own page, https://www.law.go.kr/lsInfoP.do?lsiSeq=<mst>&efYd=<efYd>
    (renders that 시행일; no article jump). A current-version call keeps the 한글주소 article link."""
    if mst and str(mst).isdigit() and ef_yd:
        return f"{LAW_GO_KR}/lsInfoP.do?lsiSeq={mst}&efYd={ef_yd}"
    return law_page_url(law_name, label)


def law_page_url(law_name: Optional[str], article_label: Optional[str] = None) -> Optional[str]:
    """Human-readable law.go.kr 한글주소 link, e.g. https://www.law.go.kr/법령/민법/제840조 (each
    path segment percent-encoded). Checked live 2026-12-13: it opens the law page at that article
    (also for 가지조문 such as 제4조의2); an unknown law name gives law.go.kr's 한글주소 error page.
    """
    if not law_name:
        return None
    parts = ["법령", law_name.strip()] + ([article_label] if article_label else [])
    return LAW_GO_KR + "/" + "/".join(quote(p, safe="") for p in parts)


def parse_body(raw_content: Optional[str], response_type: str) -> Optional[dict]:
    """Parsed JSON/XML payload of a lawService body (XML converted to the JSON shape), or None."""
    return _parse(raw_content, response_type)


def build_article_struct(raw_content: Optional[str], response_type: str,
                         unit_label: Optional[str] = None, data: Optional[dict] = None,
                         jo_code: Optional[str] = None, mst: Optional[str] = None,
                         ef_yd: Optional[str] = None, today: Optional[str] = None,
                         law_target: bool = False) -> Optional[dict]:
    """Return {statement, article, deleted_units, source_url, law[, warnings]} for the article in a lawService
    body, or None when it cannot be read (HTML, no article, unparsable).

    unit_label: description of the requested 항/호/목 (validation.describe_unit); when given the
    body is already narrowed to it and the statement says so.
    data: an already parsed payload (skips parsing raw_content).
    mst / ef_yd: the requested revision (when the caller named one); source_url then links to that
    exact version instead of the current law page.
    today: YYYY-MM-DD used for the "시행 전" tests (default: today in KST); other formats raise ValueError.
    law_target: True for the 공포 기준 tools (law_service / law_josub), False for eflaw.

    Date semantics (#93):
    * article.effective_date keeps its meaning: the version's 시행일자 (기본정보), else the unit's 조문시행일자.
    * article.text_effective_date is the unit's 조문시행일자 as law.go.kr reports it. It is NOT proof of
      when this text took effect: law.go.kr sets it to the version date for an unchanged article.
    * The statement names text_effective_date, else effective_date.
    * "시행 전" marks the VERSION: on a law tool, when the 기본정보 시행일자 is after today the statement says
      it is a not-yet-in-force version and that this article's difference from the current text is unknown.
      On an eflaw tool "(시행 전)" follows the date only when the date shown is after today.
    * `warnings` (mismatch of 조문시행일자 vs 기본정보 시행일자) is emitted only when ef_yd was passed.
    * law = {law_name, law_id, mst, effective_date, text_effective_date, promulgation_date,
      promulgation_no} from 기본정보. mst is 기본정보 법령일련번호 or the mst of the call; it is None
      for an id-based call (use promulgation_date/no then). Keys are always present.
    jo_code: 6-digit article code; when given, the article read must be that one (a paged or brief
    body may hold other articles first), else None."""
    if data is None:
        data = _parse(raw_content, response_type)
    if not data:
        return None
    units = [u for u in _find_units(data) if isinstance(u, dict)]
    arts = [u for u in units if str(u.get("조문여부") or "조문").strip() == "조문" and (u.get("조문내용") or u.get("항") or u.get("호"))]
    if not arts:
        return None
    if jo_code and re.fullmatch(r"\d{6}", str(jo_code)):
        arts = [u for u in arts if _article_code(u) == str(jo_code)]
        if not arts:
            return None
    unit = arts[0]
    info = _find_key(data, "기본정보") or {}
    law_name = _text(info.get("법령명_한글")) or None
    label = _article_label(unit)
    title = _text(unit.get("조문제목")) or None
    # version 시행일자 (기본정보); the article's own 조문시행일자 can differ and is kept separately
    effective = _fmt_date(info.get("시행일자")) or _fmt_date(unit.get("조문시행일자"))
    text_effective = _fmt_date(unit.get("조문시행일자"))
    text = _text(unit.get("조문내용"))
    structure = _normalize_article(unit)
    paragraphs = structure["paragraphs"]
    art_deleted, art_deleted_on = _deleted_info(text) if text else (False, None)

    deleted_units: list = []
    n_para = n_item = n_sub = 0
    for p in paragraphs:
        if p["label"]:
            n_para += 1
        plabel = p["label"]
        if p["deleted"]:
            deleted_units.append(plabel or "항")
        for it in p["items"]:
            n_item += 1
            ilabel = " ".join(x for x in (plabel, it["label"]) if x)
            if it["deleted"]:
                deleted_units.append(ilabel)
            for s in it["subitems"]:
                n_sub += 1
                if s["deleted"]:
                    deleted_units.append(" ".join(x for x in (ilabel, s["label"]) if x))
    if art_deleted:
        deleted_units.insert(0, label or "조문")

    article = {"label": label, "title": title, "text": text, "effective_date": effective,
               "deleted": art_deleted, "paragraphs": paragraphs}
    if text_effective:
        article["text_effective_date"] = text_effective
    if art_deleted and art_deleted_on:
        article["deleted_on"] = art_deleted_on
    if unit_label:
        article["unit"] = unit_label
    # #102: what only raw_content carried for this article
    notes = [t for t in (_text(x) for x in _as_list(unit.get("조문참고자료"))) if t]
    if notes:
        article["reference_notes"] = notes
    idx = next((i for i, u in enumerate(units) if u is unit), 0)
    ctx = []
    for u in reversed(units[:idx]):   # the 편/장/절/관 heading units right before the article
        if str(u.get("조문여부") or "조문").strip() == "조문":
            break
        if _text(u.get("조문내용")):
            ctx.insert(0, _text(u.get("조문내용")))
    if ctx:
        article["context"] = ctx
    rev = {k: v for k, v in (("type", _text(unit.get("조문제개정유형"))),
                             ("date_text", _text(unit.get("조문제개정일자문자열")))) if v}
    if rev:
        article["revision"] = rev

    head = " ".join(x for x in (law_name, label) if x)
    if title:
        head += f"({title})"
    if unit_label:
        head += f" {unit_label}"
    bits = [head]
    now = today or today_kst()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", now):
        raise ValueError(f"today must be YYYY-MM-DD, got {now!r}")
    stmt_date = text_effective or effective
    version_date = _fmt_date(info.get("시행일자"))
    if law_target and version_date and version_date > now:
        bits.append(f"{version_date} 시행 판(오늘 기준 시행 전 판이며, 이 조문이 현행과 다른지는 알 수 없음; "
                    "현행 본문은 eflaw_josub 또는 law_as_of)")
    elif stmt_date:
        pre = " (시행 전)" if (not law_target and stmt_date > now) else ""
        bits.append(f"{stmt_date} 시행{pre}")
    counts = f"항 {n_para}개, 호 {n_item}개" + (f", 목 {n_sub}개" if n_sub else "")
    if n_para == 0 and paragraphs:
        counts = counts.replace("항 0개", "항 0개(번호 없는 본문)", 1)
    if deleted_units:
        counts += f", 삭제 {len(deleted_units)}개"
    bits.append(counts)
    statement = ", ".join(bits)
    statement += _decision_statement_tail(_decision_tags(notes))

    out = {"statement": statement, "article": article, "deleted_units": deleted_units,
           "source_url": _source_url(law_name, label, mst, ef_yd or _raw_date(info.get("시행일자")))}
    law_mst = _text(info.get("법령일련번호")) or (str(mst) if mst and str(mst).isdigit() else None)
    out["law"] = {"law_name": law_name, "law_id": _text(info.get("법령ID")) or None, "mst": law_mst or None,
                  "effective_date": version_date, "text_effective_date": text_effective,
                  "promulgation_date": _fmt_date(info.get("공포일자")), "promulgation_no": _text(info.get("공포번호")) or None,
                  "ministry": _text(info.get("소관부처")) or None, "amendment_type": _text(info.get("제개정구분")) or None,
                  "law_kind": _text(info.get("법종구분")) or None}
    if ef_yd and not law_target and text_effective and version_date and text_effective != version_date:
        want = _fmt_date(ef_yd) or version_date
        call = f"eflaw_service({'mst=' + law_mst + ', ' if law_mst else ''}ef_yd={_raw_date(ef_yd) or ef_yd})"
        out["warnings"] = [(
            f"조문 단위 조회가 요청한 시행일 {want}이 아니라 조문시행일자 {text_effective}의 조문을 돌려줬습니다; "
            f"{want} 시행본의 조문은 {call}의 전체 본문으로 확인하세요 "
            f"(article-level lookup returned the text of 조문시행일자 {text_effective}, not of the requested 시행일 {want})")]
    if mst and str(mst).isdigit() and not ef_yd and "lsInfoP.do" in (out["source_url"] or ""):
        # no explicit ef_yd: law.go.kr may open another 시행일 of the same MST than the one read here
        out["source_url_note"] = ("law.go.kr이 이 판(MST)의 시행일 중 하나를 골라 열 수 있음 — 기준 시행일은 article.effective_date "
                                  "(law.go.kr may open another 시행일 of this MST; the date read here is article.effective_date)")
    return out
