"""Tool description quality guard (issue #69): offline, no OC, no network."""

import asyncio
import json
import re

import pytest

from lexlink.server import create_server
from lexlink.tool_policy import META_KEY

pytestmark = pytest.mark.unit

# tools/list JSON size guard against accidental growth (68 tools, 205,672 bytes today = ~3,025 B/tool).
# If a change legitimately needs more, raise the constant below with a one-line justification.
BYTES_PER_TOOL_CEILING = 3_310  # #153: +2 short lines (prec_search exact nb rows, prec_status lookup_complete)
BYTES_PER_SINGLE_TOOL_CAP = 10_000  # largest tool today: 8,333 bytes
FIRST_SENTENCE_MAX = 200


_NAMES = sorted(t.name for t in asyncio.run(create_server().list_tools()))


@pytest.fixture(scope="session")
def dumps():
    tools = asyncio.run(create_server().list_tools())
    return {t.name: t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in tools}


def _first_sentence(desc: str) -> str:
    line = desc.strip().splitlines()[0]
    m = re.search(r"(?<=[.!?。])\s", line)
    return line[: m.start()] if m else line


def test_tools_registered(dumps):
    assert len(dumps) >= 60


@pytest.mark.parametrize("name", sorted(_NAMES))
def test_tool_description_quality(name, dumps):
    d = dumps[name]
    assert META_KEY in (d.get("_meta") or {}), f"{name}: missing {META_KEY}"
    desc = (d.get("description") or "").strip()
    assert desc, f"{name}: empty description"
    first = _first_sentence(desc)
    assert 10 <= len(first) <= FIRST_SENTENCE_MAX, f"{name}: first sentence {len(first)} chars"
    # Parameters are documented in the docstring's "Args:" block (schemas carry no per-property text).
    props = (d.get("inputSchema") or {}).get("properties") or {}
    assert "Args:" in desc or not props, f"{name}: no Args block"
    args = desc.split("Args:", 1)[-1]
    missing = [p for p in props if not re.search(rf"^\s*{re.escape(p)}\s*:", args, re.M)]
    assert not missing, f"{name}: parameters not documented in Args: {missing}"


def test_no_secrets_in_descriptions(dumps):
    pat = re.compile(r"\bOC=[A-Za-z0-9_\-]{3,}|Bearer\s+\S+|api[_-]?key\s*[=:]\s*\S+|token\s*[=:]\s*[A-Za-z0-9]{8,}", re.I)
    for name, d in dumps.items():
        blob = json.dumps(d, ensure_ascii=False)
        assert not pat.search(blob), f"{name}: looks like a credential value"


def test_jo_args_mention_plain_numbers(dumps):
    """The jo docs lead with the plain number form (568, "35의5"), not the 6-digit code."""
    checked = 0
    for name, d in dumps.items():
        if "jo" not in ((d.get("inputSchema") or {}).get("properties") or {}):
            continue
        args = d["description"].split("Args:", 1)[-1]
        m = re.search(r"^\s*jo\s*:(.*?)(?=^\s{0,14}\w+\s*:|\Z)", args, re.M | re.S)
        assert m, f"{name}: jo not documented"
        text = m.group(1)
        # Exclusion: prec_search.jo is a referenced law name (e.g. 형법), not an article number.
        if "law name" in text:
            continue
        checked += 1
        assert re.search(r"\d", text), f"{name}: jo doc has no numeric example"
        code = re.search(r"6-digit|6자리|\d{6}", text)
        plain = re.search(r"\b\d{1,4}\b|\d+의\d+", text)
        if code and plain:
            assert plain.start() < code.start(), f"{name}: 6-digit code mentioned before plain number"
    # Floor: guards against the loop silently checking nothing (e.g. docs reformatted); ~10 tools qualify today.
    assert checked >= 5


def test_tools_list_size_ceiling(dumps):
    sizes = {n: len(json.dumps(d, ensure_ascii=False).encode()) for n, d in dumps.items()}
    total = sum(sizes.values())
    assert total <= len(sizes) * BYTES_PER_TOOL_CEILING, (
        f"tools/list is {total} bytes for {len(sizes)} tools (> {BYTES_PER_TOOL_CEILING}/tool). "
        "Trim the new descriptions, or raise BYTES_PER_TOOL_CEILING in this file with a one-line justification.")
    big = {n: b for n, b in sizes.items() if b > BYTES_PER_SINGLE_TOOL_CAP}
    assert not big, (
        f"tools over {BYTES_PER_SINGLE_TOOL_CAP} bytes: {big}. Trim them, or raise "
        "BYTES_PER_SINGLE_TOOL_CAP in this file with a one-line justification.")
