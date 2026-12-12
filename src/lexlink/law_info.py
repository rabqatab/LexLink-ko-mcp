"""Extraction for ``law_info`` (제개정이유, 소관부처, 연락부서) and ``upcoming_changes``.

``lawService.do`` (target=law / eflaw) carries these only on a whole-law request: the
top-level ``제개정이유`` block is absent once ``JO`` is given, and ``기본정보`` holds 소관부처,
연락부서 and 전화번호. Pure functions; no network access.
"""

import json
from typing import Any, Optional

REASON_DEFAULT_CHARS = 3000
REASON_MIN_CHARS = 200
REASON_MAX_CHARS = 20000


def _flatten_text(node: Any) -> list[str]:
    """Flatten the nested lists/strings upstream uses for text blocks into stripped lines."""
    if node is None:
        return []
    if isinstance(node, str):
        return [node.rstrip()]
    if isinstance(node, (list, tuple)):
        out: list[str] = []
        for item in node:
            out.extend(_flatten_text(item))
        return out
    if isinstance(node, dict):
        out = []
        for value in node.values():
            out.extend(_flatten_text(value))
        return out
    return [str(node)]


def reason_text(law: dict) -> str:
    """The 제개정이유 body of a parsed ``법령`` object ('' when upstream has none)."""
    block = law.get("제개정이유")
    if isinstance(block, dict):
        block = block.get("제개정이유내용", block)
    lines = _flatten_text(block)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines).strip()


def _content(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("content", "") or "")
    return str(value or "")


def _departments(info: dict) -> list[dict]:
    node = info.get("연락부서")
    if isinstance(node, dict):
        node = node.get("부서단위", node)
    if isinstance(node, dict):
        node = [node]
    out = []
    for d in node if isinstance(node, list) else []:
        if not isinstance(d, dict):
            continue
        out.append({
            "dept": d.get("부서명", "") or "",
            "phone": d.get("부서연락처", "") or "",
            "ministry": d.get("소관부처명", "") or "",
            "ministry_code": d.get("소관부처코드", "") or "",
        })
    return out


def parse_law_info(raw: Any) -> Optional[dict]:
    """Parse a lawService JSON body into ``{"info": ..., "reason": str}``; None if not a law body."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return None
    if not isinstance(raw, dict):
        return None
    law = raw.get("법령") if isinstance(raw.get("법령"), dict) else None
    if law is None or not isinstance(law.get("기본정보"), dict):
        return None
    base = law["기본정보"]
    ministry = base.get("소관부처")
    depts = _departments(base)
    info = {
        "law_id": base.get("법령ID", "") or "",
        "law_name": base.get("법령명_한글", "") or "",
        "law_type": _content(base.get("법종구분")),
        "ministry": _content(ministry),
        "ministry_code": ministry.get("소관부처코드", "") if isinstance(ministry, dict) else "",
        "contact_dept": depts[0]["dept"] if depts else "",
        "phone": (depts[0]["phone"] if depts else "") or base.get("전화번호", "") or "",
        "contact_depts": depts,
        "amendment_type": base.get("제개정구분", "") or "",
        "promulgation_no": base.get("공포번호", "") or "",
        "promulgation_date": base.get("공포일자", "") or "",
        "effective_date": base.get("시행일자", "") or "",
    }
    return {"info": info, "reason": reason_text(law)}


def page_reason(reason: str, offset: int, max_chars: int) -> dict:
    """Bounded slice of the reason text with paging fields (characters, not bytes)."""
    total = len(reason)
    excerpt = reason[offset:offset + max_chars]
    end = offset + len(excerpt)
    out = {"reason_excerpt": excerpt, "reason_chars": total,
           "reason_offset": offset, "reason_truncated": end < total}
    if end < total:
        out["reason_next_offset"] = end
    return out
