"""Parsing for ``law_hierarchy`` (#97): the short 법령 체계도 from ``lawService.do?target=lsStmd``.

Observed upstream shape (2026-12-13, 근로기준법/민법/형법/건축법/시행령·시행규칙 inputs)::

    {"법령체계도": {"기본정보": {법령일련번호, 법령ID, 법령명, 법종구분{content}, 시행일자, 공포번호, 공포일자, 제개정구분},
                   "관련법령": "" | {"conlaw": <law dict> | [<law dict>...]},
                   "상하위법": "" | {"법률": <node>}}}

    <node> = {"기본정보": <law or 행정규칙 or 자치법규 header>,
              "시행령": <node> | [<node>...], "시행규칙": <node> | [<node>...],
              "행정규칙": {"훈령"|"예규"|"고시"|"공고"|"기타": <node> | [<node>...]},
              "자치법규": {"조례"|"규칙": <node> | [<node>...]}}

A single child is a dict, several are a list. Child slots nest (시행령 -> 시행규칙 -> 행정규칙 ...).
The slot (시행령/시행규칙) is the role; the 법종구분 is only the item's ``kind``. A 시행령 slot directly under
the 법률 also holds 대법원규칙·국회규칙·헌법재판소규칙·선거관리위원회규칙 (가사소송법, 국회법, ...). The same
tree (the top 법률's whole system) comes back whether a 법률, its 시행령 or its 시행규칙 is asked for.
lsStmd ignores MST and always answers with the current system.
Links in the upstream (본문상세링크) carry an OC value; they are never copied: item URLs are built
from the serial numbers on OC-free www.law.go.kr pages.
"""

from __future__ import annotations

from typing import Any, Optional

DEFAULT_MAX_ITEMS = 30
MAX_ITEMS_CAP = 200
ORDIN_DEFAULT_MAX_ITEMS = 10
DEFAULT_MAX_TOTAL = 100
MAX_TOTAL_CAP = 500

_LAW_SLOTS = ("시행령", "시행규칙")
_ADMRUL_KINDS_ORDER = ("훈령", "예규", "고시", "공고", "기타")
_ORDIN_KINDS_ORDER = ("조례", "규칙")


def law_url(mst: str) -> str:
    return f"https://www.law.go.kr/lsInfoP.do?lsiSeq={mst}" if mst else ""


def admrul_url(seq: str) -> str:
    return f"https://www.law.go.kr/admRulInfoP.do?admRulSeq={seq}" if seq else ""


def ordin_url(seq: str) -> str:
    return f"https://www.law.go.kr/ordinInfoP.do?ordinSeq={seq}" if seq else ""


URL_TEMPLATES = {
    "law": {"template": "https://www.law.go.kr/lsInfoP.do?lsiSeq={mst}", "key": "mst"},
    "admrul": {"template": "https://www.law.go.kr/admRulInfoP.do?admRulSeq={admrul_seq}", "key": "admrul_seq"},
    "ordin": {"template": "https://www.law.go.kr/ordinInfoP.do?ordinSeq={ordin_seq}", "key": "ordin_seq"},
}
URL_NOTE = ("tree 항목의 링크는 url_templates로 만든다: 법령(시행령·시행규칙 등)은 law/mst, 행정규칙은 admrul/admrul_seq, "
            "자치법규는 ordin/ordin_seq. 해당 키가 비어 있는 항목은 링크를 만들 수 없다. related_laws·system_top_law는 개별 url을 그대로 둔다.")


def source_url(mst: str) -> str:
    """OC-free page of the same 체계도 (the API URL needs OC and is never returned)."""
    return f"https://www.law.go.kr/lsStmdInfoP.do?lsiSeq={mst}" if mst else ""


def _s(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, (dict, list)):
        return ""
    s = str(v).strip()
    return "" if s.lower() == "null" else s


def _content(v: Any) -> str:
    """법종구분 style field: {"content": "법률", "법종구분코드": ".."} (or a plain string)."""
    if isinstance(v, dict):
        return _s(v.get("content"))
    return _s(v)


def _as_list(v: Any) -> list:
    if v is None or v == "":
        return []
    return v if isinstance(v, list) else [v]


def law_item(h: dict) -> dict:
    mst = _s(h.get("법령일련번호"))
    kind = _content(h.get("법종구분"))
    out = {"name": _s(h.get("법령명")), "id": _s(h.get("법령ID")), "mst": mst}
    if kind:
        out["kind"] = kind
    out["effective_date"] = _s(h.get("시행일자"))
    out["url"] = law_url(mst)
    return out


def admrul_item(h: dict, slot_kind: str) -> dict:
    seq = _s(h.get("행정규칙일련번호"))
    return {"name": _s(h.get("행정규칙명")), "id": _s(h.get("행정규칙ID")), "admrul_seq": seq,
            "kind": _content(h.get("법종구분")) or slot_kind,
            "effective_date": _s(h.get("시행일자")), "url": admrul_url(seq)}


def ordin_item(h: dict, slot_kind: str) -> dict:
    seq = _s(h.get("자치법규일련번호"))
    return {"name": _s(h.get("자치법규명")), "id": _s(h.get("자치법규ID")), "ordin_seq": seq,
            "kind": _content(h.get("법종구분")) or slot_kind,
            "effective_date": _s(h.get("시행일자")), "url": ordin_url(seq)}


def parse(raw: Any) -> Optional[dict]:
    """Return {"root", "levels", "related"} or None when there is no 체계도 at all.

    root: law_item of the queried law ({} fields empty when upstream sent a blank header).
    levels: ordered dict path -> list of items (each carries ``parent`` = name of the node it hangs under
            and ``category``), in upstream order. path example: "시행령/시행규칙/행정규칙/훈령".
    related: list of law_item for 관련법령.
    """
    if not isinstance(raw, dict):
        return None
    body = raw.get("법령체계도")
    if not isinstance(body, dict):
        return None
    head = body.get("기본정보") if isinstance(body.get("기본정보"), dict) else {}
    root = law_item(head)
    root_kind = root.get("kind", "")
    levels: dict = {}

    def add(path: str, item: dict, parent: str, category: str) -> None:
        item["parent"] = parent
        item["category"] = category
        levels.setdefault(path, []).append(item)

    def walk(node: Any, path: str, parent_name: str) -> None:
        for n in _as_list(node):
            if not isinstance(n, dict):
                continue
            h = n.get("기본정보") if isinstance(n.get("기본정보"), dict) else {}
            name = _s(h.get("법령명")) or _s(h.get("행정규칙명")) or _s(h.get("자치법규명")) or parent_name
            for slot in _LAW_SLOTS:
                for child in _as_list(n.get(slot)):
                    if not isinstance(child, dict):
                        continue
                    ch = child.get("기본정보") if isinstance(child.get("기본정보"), dict) else {}
                    role = slot
                    cpath = f"{path}/{role}" if path else role
                    add(cpath, law_item(ch), name, role)
                    walk(child, cpath, _s(ch.get("법령명")))
            _walk_group(n.get("행정규칙"), "행정규칙", _ADMRUL_KINDS_ORDER, admrul_item, path, name)
            _walk_group(n.get("자치법규"), "자치법규", _ORDIN_KINDS_ORDER, ordin_item, path, name)

    def _walk_group(group: Any, label: str, order: tuple, make, path: str, parent: str) -> None:
        if not isinstance(group, dict):
            return
        for kind in list(order) + [k for k in group if k not in order]:
            for entry in _as_list(group.get(kind)):
                if not isinstance(entry, dict):
                    continue
                h = entry.get("기본정보") if isinstance(entry.get("기본정보"), dict) else {}
                gpath = f"{path}/{label}/{kind}" if path else f"{label}/{kind}"
                add(gpath, make(h, kind), parent, label)

    tree = body.get("상하위법")
    top = {}
    top_count = 0
    if isinstance(tree, dict):
        # The only top key is "법률": the top law of the whole system (for a 시행령 input that is its 법률).
        for branch in tree.values():
            for n in _as_list(branch):
                if isinstance(n, dict):
                    th = n.get("기본정보") if isinstance(n.get("기본정보"), dict) else {}
                    top_count += 1
                    if not top and th:
                        top = law_item(th)
                    walk({k: v for k, v in n.items()}, "", _s(th.get("법령명")) or root["name"])
    related = []
    rel = body.get("관련법령")
    if isinstance(rel, dict):
        for v in rel.values():
            for r in _as_list(v):
                if isinstance(r, dict) and _s(r.get("법령명")):
                    related.append(law_item(r))
    return {"root": root, "root_kind": root_kind, "top": top, "top_count": top_count, "levels": levels, "related": related}


_EXPECTED_KIND = {
    "시행령": lambda k: k == "대통령령",
    "시행규칙": lambda k: k == "총리령" or k.endswith("부령"),
}


def summarize(parsed: dict, max_items: int, ordin_max: int, max_total: int) -> dict:
    """Counts (unique per id within a role), statement, tree levels (capped) and truncation info.

    Caps: ``max_items`` per level (자치법규 levels ``ordin_max``) and ``max_total`` items over the whole
    tree; 자치법규 levels are cut first when the total cap binds."""
    root = parsed["root"]
    levels = parsed["levels"]
    uniq: dict = {}   # (category, kind) -> set of ids/names
    for items in levels.values():
        for it in items:
            uniq.setdefault((it["category"], it.get("kind") or "미상"), set()).add(it["id"] or it["name"])

    def n(cat: str) -> int:
        return len({x for (c, _k), ids in uniq.items() if c == cat for x in ids})

    parts = []
    by_kind: dict = {}
    for cat, order in (("시행령", ()), ("시행규칙", ()), ("행정규칙", _ADMRUL_KINDS_ORDER), ("자치법규", _ORDIN_KINDS_ORDER)):
        total = n(cat)
        if not total:
            continue
        kinds = [k for (c, k) in uniq if c == cat]
        ordered = [k for k in order if k in kinds] + [k for k in kinds if k not in order]
        by_kind[cat] = {k: len(uniq[(cat, k)]) for k in ordered}
        if cat in _EXPECTED_KIND:   # kinds are named only when some are not the slot's usual kind
            show = any(not _EXPECTED_KIND[cat](k) for k in ordered)
        else:
            show = True
        if show:
            # stable: ties keep upstream order; 대통령령 always leads the 시행령 layer
            ranked = sorted(ordered, key=lambda k: (0 if (cat == "시행령" and k == "대통령령") else 1, -len(uniq[(cat, k)])))
            sub = [f"{k} {len(uniq[(cat, k)])}" for k in ranked[:3]]
            if len(ranked) > 3:
                sub.append(f"외 {len(ranked) - 3}종")
            parts.append(f"{cat} {total}({'·'.join(sub)})")
        else:
            parts.append(f"{cat} {total}")
    label = f"{root['name']}({parsed['root_kind'] or '법종구분 미상'})"
    top = parsed.get("top") or {}
    if top and top.get("id") and top["id"] != root["id"]:
        label += f", 체계 최상위 {top['name']}"
    statement = f"{label}: " + (", ".join(parts) if parts else "하위 법령 없음")

    # allocation by layer (시행령 -> 시행규칙 -> 행정규칙 -> 자치법규), so 자치법규 is cut first and a layer
    # that comes first in upstream order cannot starve the law layers after it
    remaining = max_total
    alloc: dict = {}
    total_cap_hit = False
    rank = {"시행령": 0, "시행규칙": 1, "행정규칙": 2, "자치법규": 3}
    for path, items in sorted(levels.items(), key=lambda kv: rank.get(kv[1][0]["category"], 9)):
        want = min(len(items), ordin_max if items[0]["category"] == "자치법규" else max_items)
        take = max(0, min(want, remaining))
        total_cap_hit = total_cap_hit or take < want
        alloc[path] = take
        remaining -= take
    tree = []
    truncated = []
    shown_total = 0
    for path, items in levels.items():
        take = alloc[path]
        # the queried law is always listed: it takes the place of the last allotted item when it falls outside
        pinned = [i for i, it in enumerate(items) if root["id"] and it.get("id") == root["id"]]
        idx = list(range(min(take, len(items))))
        for i in pinned:
            if i not in idx:
                if idx and len(idx) >= take:
                    idx.pop()
                idx.append(i)
        idx.sort()
        shown = []
        for i in idx:
            it = {k: v for k, v in items[i].items() if k not in ("category", "url")}
            if i in pinned:
                it["queried"] = True
            shown.append(it)
        entry = {"level": path, "total": len(items)}
        parents = {it.get("parent") for it in items}   # ALL items of the level, not only the shown ones
        if len(parents) == 1 and len(shown) > 1:   # one parent for the whole level: say it once
            entry["parent"] = parents.pop()
            for it in shown:
                it.pop("parent", None)
        entry["items"] = shown
        shown_total += len(shown)
        if len(items) > len(shown):
            entry["truncated"] = True
            entry["omitted"] = len(items) - len(shown)
            truncated.append({"level": path, "total": len(items), "shown": len(shown), "omitted": entry["omitted"]})
        tree.append(entry)
    truncated.sort(key=lambda t: -t["omitted"])
    return {"statement": statement, "tree": tree, "truncated_levels": truncated, "shown_total": shown_total, "total_cap_hit": total_cap_hit,
            "counts": {c: n(c) for c in ("시행령", "시행규칙", "행정규칙", "자치법규") if n(c)},
            "counts_by_kind": by_kind}
