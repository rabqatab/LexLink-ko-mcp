"""Tool description quality guard (issue #69): offline, no OC, no network."""

import asyncio
import json
import re

import pytest

from lexlink.server import create_server
from lexlink.tool_policy import META_KEY

pytestmark = pytest.mark.unit

# Current tools/list JSON size is ~206 KB (205,672 bytes, 68 tools); the ceiling catches accidental growth.
TOOLS_LIST_CEILING_BYTES = 215_000
FIRST_SENTENCE_MAX = 200

_TOOLS = asyncio.run(create_server().list_tools())
_DUMPS = {t.name: t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in _TOOLS}


def _first_sentence(desc: str) -> str:
    line = desc.strip().splitlines()[0]
    m = re.search(r"(?<=[.!?。])\s", line)
    return line[: m.start()] if m else line


def test_tools_registered():
    assert len(_TOOLS) >= 60


@pytest.mark.parametrize("name", sorted(_DUMPS))
def test_tool_description_quality(name):
    d = _DUMPS[name]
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


def test_no_secrets_in_descriptions():
    pat = re.compile(r"\bOC=[A-Za-z0-9_\-]{3,}|Bearer\s+\S+|api[_-]?key\s*[=:]\s*\S+|token\s*[=:]\s*[A-Za-z0-9]{8,}", re.I)
    for name, d in _DUMPS.items():
        blob = json.dumps(d, ensure_ascii=False)
        assert not pat.search(blob), f"{name}: looks like a credential value"


def test_jo_args_mention_plain_numbers():
    """The jo docs lead with the plain number form (568, "35의5"), not the 6-digit code."""
    checked = 0
    for name, d in _DUMPS.items():
        if "jo" not in ((d.get("inputSchema") or {}).get("properties") or {}):
            continue
        args = d["description"].split("Args:", 1)[-1]
        m = re.search(r"^\s*jo\s*:(.*?)(?=^\s{0,14}\w+\s*:|\Z)", args, re.M | re.S)
        assert m, f"{name}: jo not documented"
        text = m.group(1)
        if "law name" in text:  # prec_search.jo is a referenced law name, not an article number
            continue
        checked += 1
        assert re.search(r"\d", text), f"{name}: jo doc has no numeric example"
        code = re.search(r"6-digit|6자리|\d{6}", text)
        plain = re.search(r"\b\d{1,4}\b|\d+의\d+", text)
        if code and plain:
            assert plain.start() < code.start(), f"{name}: 6-digit code mentioned before plain number"
    assert checked >= 5


def test_tools_list_size_ceiling():
    size = len(json.dumps(list(_DUMPS.values()), ensure_ascii=False).encode())
    assert size < TOOLS_LIST_CEILING_BYTES, f"tools/list is {size} bytes"
