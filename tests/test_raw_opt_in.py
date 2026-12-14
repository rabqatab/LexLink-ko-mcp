"""raw_content is opt-in on the four article tools (#102).

The same fixed calls run against a fake upstream in two subprocesses: the base commit (a `git archive`
export of it, put first on PYTHONPATH) and the working tree. Default article answers must equal the base
answer minus `raw_content`; include_raw=true must equal the base answer byte for byte; everything else
(whole law, TOC/paged views, search, errors, citation_verdicts, law_as_of) must not change at all."""
import json
import os
import subprocess
import sys
import tarfile
import io
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BASE = "5d165c9"   # main before #102
DRIVER = ROOT / "tests" / "_raw_parity_driver.py"
ARTICLE_TOOLS = ("law_josub", "eflaw_josub", "law_service", "eflaw_service")

pytestmark = pytest.mark.unit


def _run(src: Path, mode: str) -> dict:
    env = {**os.environ, "PYTHONPATH": str(src), "LEXLINK_LOG_DIR": os.devnull}
    p = subprocess.run([sys.executable, str(DRIVER), mode], capture_output=True, text=True, env=env, cwd=ROOT)
    assert p.returncode == 0, p.stderr[-2000:]
    return json.loads(p.stdout.strip().splitlines()[-1])


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    tar = subprocess.run(["git", "archive", BASE, "src"], capture_output=True, cwd=ROOT)
    if tar.returncode != 0:
        pytest.skip(f"base commit {BASE} not available (shallow clone?)")
    base_dir = tmp_path_factory.mktemp("base")
    tarfile.open(fileobj=io.BytesIO(tar.stdout)).extractall(base_dir, filter="data")
    base = _run(base_dir / "src", "main")
    new = _run(ROOT / "src", "branch")
    assert str(base_dir) in base["_lexlink_file"] and str(ROOT / "src") in new["_lexlink_file"]
    return base, new


def _article_keys(res):
    return [k for k in res if k.split("|")[0] in ARTICLE_TOOLS and k.split("|")[1] in ("JSON", "XML")]


def test_default_article_answers_have_no_raw_but_keep_everything_else(runs):
    base, new = runs
    keys = _article_keys(base["default"])
    assert len(keys) == 4 * 2 * 3
    for k in keys:
        d, b = new["default"][k], base["default"][k]
        assert b["status"] == "ok" and "raw_content" in b
        assert "raw_content" not in d, k
        for f in ("statement", "article", "source_url", "law"):
            assert f in d, (k, f)
        assert d == {x: v for x, v in b.items() if x != "raw_content"}, k
        assert list(d) == [x for x in b if x != "raw_content"], k   # same key order


def test_include_raw_true_is_byte_identical_to_base(runs):
    base, new = runs
    for k in _article_keys(base["default"]):
        assert json.dumps(new["raw"][k], ensure_ascii=False) == json.dumps(base["default"][k], ensure_ascii=False), k


def test_non_article_and_error_answers_are_unchanged(runs):
    base, new = runs
    others = [k for k in base["default"] if k not in _article_keys(base["default"])]
    assert {"law_service|whole", "law_service|brief_jo", "law_service|paged", "eflaw_service|whole", "eflaw_search",
            "law_search", "law_josub|missing_article", "law_service|missing_article", "eflaw_josub|missing_unit"} <= set(others)
    for k in others:
        for mode in ("default", "raw"):
            assert json.dumps(new[mode][k], ensure_ascii=False, sort_keys=True) == \
                json.dumps(base["default"][k], ensure_ascii=False, sort_keys=True), (k, mode)
    for k in ("law_josub|missing_article", "law_service|missing_article", "eflaw_josub|missing_unit"):
        assert base["default"][k]["status"] == "error"
    assert "raw_content" in new["default"]["law_service|brief_jo"] and "raw_content" in new["default"]["law_service|whole"]


def test_internal_consumers_still_read_the_full_raw(runs):
    base, new = runs
    assert new["replay"] == base["replay"]
    cv = new["replay"]["citation_verdicts"]
    assert cv["status"] == "ok" and any(c.get("verdict") == "verified" for c in cv["citations"])
