"""raw_content is opt-in on the four article tools (#102).

One fixed set of calls runs against a fake upstream with and without include_raw (same process state).
A default article answer must equal the include_raw=true answer minus `raw_content`; everything else
(whole law, TOC/paged views, search, errors) must not depend on include_raw at all. With
LEXLINK_PARITY_REF set, the answers are also compared with that commit's (`git archive` export):
include_raw=true must equal its answer, apart from the additive #102 fields."""
import json
import re
import os
import subprocess
import sys
import tarfile
import io
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
# Optional: compare with a `git archive` export of another commit (e.g. main before #102) when
# LEXLINK_PARITY_REF is set (e.g. LEXLINK_PARITY_REF=5d165c9). The default test needs no other commit.
BASE = os.getenv("LEXLINK_PARITY_REF", "").strip()
DRIVER = ROOT / "tests" / "_raw_parity_driver.py"
ARTICLE_TOOLS = ("law_josub", "eflaw_josub", "law_service", "eflaw_service")

pytestmark = pytest.mark.unit


def _run(src: Path, mode: str) -> dict:
    env = {**os.environ, "PYTHONPATH": str(src), "LEXLINK_LOG_DIR": os.devnull}
    p = subprocess.run([sys.executable, str(DRIVER), mode], capture_output=True, text=True, env=env, cwd=ROOT)
    assert p.returncode == 0, p.stderr[-2000:]
    return json.loads(p.stdout.strip().splitlines()[-1])


ADDED_ARTICLE = ("reference_notes", "context", "revision")
ADDED_LAW = ("ministry", "amendment_type", "law_kind")


@pytest.fixture(scope="module")
def new():
    return _run(ROOT / "src", "branch")


def _article_keys(res):
    return [k for k in res if k.split("|")[0] in ARTICLE_TOOLS and k.split("|")[1] in ("JSON", "XML")]


def _strip_added(r):
    """The include_raw=true answer without the fields #102 added, to compare with an older commit."""
    r = json.loads(json.dumps(r))
    if isinstance(r.get("statement"), str):
        r["statement"] = re.sub(r" \[조문참고자료: .*\]$", "", r["statement"])
    for k in ADDED_ARTICLE:
        (r.get("article") or {}).pop(k, None)
    for k in ADDED_LAW:
        (r.get("law") or {}).pop(k, None)
    return r


def test_default_article_answers_have_no_raw_but_keep_everything_else(new):
    keys = _article_keys(new["default"])
    assert len(keys) == 4 * 2 * 3 + 4
    for k in keys:
        d, r = new["default"][k], new["raw"][k]
        assert r["status"] == "ok" and "raw_content" in r
        assert "raw_content" not in d, k
        for f in ("statement", "article", "source_url", "law", "deleted_units"):
            assert f in d, (k, f)
        assert d == {x: v for x, v in r.items() if x != "raw_content"}, k
        assert list(d) == [x for x in r if x != "raw_content"], k   # same key order


def test_non_article_and_error_answers_do_not_depend_on_include_raw(new):
    others = [k for k in new["default"] if k not in _article_keys(new["default"])]
    assert {"law_service|whole", "law_service|brief_jo", "law_service|paged", "eflaw_service|whole", "eflaw_search",
            "law_search", "law_josub|missing_article", "law_service|missing_article", "eflaw_josub|missing_unit"} <= set(others)
    for k in others:
        assert json.dumps(new["default"][k], ensure_ascii=False, sort_keys=True) == \
            json.dumps(new["raw"][k], ensure_ascii=False, sort_keys=True), k
    for k in ("law_josub|missing_article", "law_service|missing_article", "eflaw_josub|missing_unit"):
        assert new["default"][k]["status"] == "error"
    assert "raw_content" in new["default"]["law_service|brief_jo"] and "raw_content" in new["default"]["law_service|whole"]


def test_internal_consumers_still_read_the_full_raw(new):
    cv = new["replay"]["citation_verdicts"]
    assert cv["status"] == "ok" and any(c.get("verdict") == "verified" for c in cv["citations"])
    assert all(v.get("status") == "ok" for k, v in new["replay"].items() if k.startswith("law_as_of"))


@pytest.mark.skipif(not BASE, reason="set LEXLINK_PARITY_REF=<commit> to compare with an older commit")
def test_matches_reference_commit(new, tmp_path):
    tar = subprocess.run(["git", "archive", BASE, "src"], capture_output=True, cwd=ROOT)
    assert tar.returncode == 0, f"commit {BASE} not available"
    tarfile.open(fileobj=io.BytesIO(tar.stdout)).extractall(tmp_path, filter="data")
    base = _run(tmp_path / "src", "main")
    assert str(tmp_path) in base["_lexlink_file"] and str(ROOT / "src") in new["_lexlink_file"]
    for k in _article_keys(base["default"]):
        assert json.dumps(_strip_added(new["raw"][k]), ensure_ascii=False) == json.dumps(base["default"][k], ensure_ascii=False), k
    for k in base["default"]:
        if k not in _article_keys(base["default"]):
            assert json.dumps(_strip_added(new["default"][k]), ensure_ascii=False, sort_keys=True) == \
                json.dumps(base["default"][k], ensure_ascii=False, sort_keys=True), k
    assert new["replay"] == base["replay"]


def test_slim_guard_measures_the_answer_without_raw(monkeypatch):
    """#102: the raw drop comes before the SLIM size guard, so a mid-size article is not cut for bytes
    that are no longer sent; include_raw=true keeps the old SLIM behaviour."""
    import asyncio
    import lexlink.server as server_mod
    from lexlink.cache import get_cache

    hangs = [{"항번호": chr(0x2460 + i), "항내용": chr(0x2460 + i) + ("가나다라마바사아자차" * 12) + f" 제{i}항",
              "호": [{"호번호": f"{j}.", "호내용": f"{j}. " + "카타파하" * 6} for j in range(1, 4)]} for i in range(12)]
    body = {"법령": {"기본정보": {"법령명_한글": "합성법", "시행일자": "20260101"},
                   "조문": {"조문단위": {"조문번호": "9", "조문내용": "제9조(합성)", "조문제목": "합성", "항": hangs}}}}
    raw = json.dumps(body, ensure_ascii=False, indent=4)

    class C:
        def __init__(self, *a, **k):
            pass

        def get(self, endpoint, params, response_type="JSON"):
            return {"status": "ok", "request_id": "fake", "upstream_type": "JSON", "raw_content": raw}
    get_cache().invalidate()
    monkeypatch.setattr(server_mod, "LawAPIClient", C)
    monkeypatch.setenv("OC", "unit-test-oc")
    monkeypatch.setenv("SLIM_RESPONSE", "true")
    fn = server_mod.create_server()._tool_manager.get_tool("law_service").fn
    default, with_raw = fn(id="009999", jo=9), fn(id="009999", jo=9, include_raw=True)
    size = lambda r: len(json.dumps(r, ensure_ascii=False).encode())
    assert "raw_content" not in default and not default.get("truncated") and size(default) < 20000
    assert with_raw.get("truncated") is True
    get_cache().invalidate()


def test_notes_fixture_keeps_notices_by_default(new):
    for name in ARTICLE_TOOLS:
        d = new["default"][f"{name}|JSON|7|None"]
        assert "raw_content" not in d
        assert d["statement"].endswith("[조문참고자료: 헌법불합치 2099헌바1(2099.1.2) 고지]")
        assert d["article"]["reference_notes"] and d["article"]["context"] == ["제2장 합성의 죄", "제1절 총칙"]
