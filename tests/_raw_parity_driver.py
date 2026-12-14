"""Driver for tests/test_raw_opt_in.py (#102): runs a fixed set of tool calls against a fake upstream
and prints the results as JSON. Run once with the working tree's src and once with a `git archive`
export of the base commit on PYTHONPATH; the test compares the two outputs.

    python tests/_raw_parity_driver.py main|branch
"""
import asyncio
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
FIX = HERE / "fixtures"

import lexlink.server as server_mod  # noqa: E402
from lexlink.cache import get_cache  # noqa: E402

ARTICLES = {"084000": "law_001706_jo084000", "111200": "law_001706_jo111200", "000400": "law_001565_jo000400",
            "000700": "law_service_jo_notes"}


def _fx(name, t):
    return (FIX / f"{name}.{t.lower()}").read_text(encoding="utf-8")


class FixClient:
    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        t = "XML" if response_type == "XML" else "JSON"
        if "JO" in params:
            if params["JO"] in ARTICLES:
                raw = _fx(ARTICLES[params["JO"]], t)
            else:   # an article that does not exist: a body without 조문 -> the error path
                raw = json.dumps({"법령": {"기본정보": {"법령명_한글": "민법"}}}, ensure_ascii=False)
        elif endpoint.endswith("lawSearch.do"):
            raw = (FIX / "eflaw_search_copyright.json").read_text(encoding="utf-8")
        else:   # whole law: the three fixture articles in one body
            arts = [json.loads(_fx(n, "JSON"))["법령"]["조문"]["조문단위"] for n in ARTICLES.values()]
            raw = json.dumps({"법령": {"기본정보": {"법령명_한글": "합성법"}, "조문": {"조문단위": arts}}}, ensure_ascii=False)
        return {"status": "ok", "request_id": "fake", "upstream_type": response_type, "raw_content": raw}


def _tool(server, name):
    fn = server._tool_manager.get_tool(name).fn

    def call(**kw):
        out = fn(**kw)
        return asyncio.run(out) if asyncio.iscoroutine(out) else out
    return call


def run_fixture_cases(branch):
    server_mod.LawAPIClient = FixClient
    get_cache().invalidate()
    server = server_mod.create_server()
    out = {}
    raws = [False, True] if branch else [None]
    for raw in raws:
        extra = {} if raw is None else {"include_raw": raw}
        key = "default" if raw is None or raw is False else "raw"
        res = {}
        for name in ("law_josub", "eflaw_josub", "law_service", "eflaw_service"):
            for t in ("JSON", "XML"):
                for jo, hang in ((840, None), (1112, None), (4, 1), (7, None)):
                    if jo == 7 and t == "XML":
                        continue   # the 조문참고자료 fixture is JSON only
                    kw = {"id": "001706", "jo": jo, "type": t, **extra}
                    if name.endswith("josub") and hang:
                        kw["hang"] = hang
                    res[f"{name}|{t}|{jo}|{hang}"] = _tool(server, name)(**kw)
        # not article answers: whole law (small), TOC/paged view, search, errors
        res["law_service|whole"] = _tool(server, "law_service")(id="001706", **extra)
        res["law_service|brief_jo"] = _tool(server, "law_service")(id="001706", jo=840, sections="brief", **extra)
        res["law_service|paged"] = _tool(server, "law_service")(id="001706", sections="full", max_chars=2000, **extra)
        res["eflaw_service|whole"] = _tool(server, "eflaw_service")(id="001706", **extra)
        res["eflaw_search"] = _tool(server, "eflaw_search")(query="저작권법")
        res["law_search"] = _tool(server, "law_search")(query="저작권법")
        res["law_josub|missing_article"] = _tool(server, "law_josub")(id="001706", jo=9999, **extra)
        res["law_service|missing_article"] = _tool(server, "law_service")(id="001706", jo=9999, **extra)
        res["eflaw_josub|missing_unit"] = _tool(server, "eflaw_josub")(mst="1", jo=840, ho=99, **extra)
        out[key] = res
    return out


def run_replay_cases():
    """citation_verdicts and law_as_of read articles internally: replay of the recorded upstream."""
    import test_citation_verdicts as tcv
    server_mod.LawAPIClient = tcv.ReplayClient
    server_mod._today = lambda: tcv.TODAY
    tcv.ReplayClient.calls = []
    tcv.ReplayClient.override = tcv._unrecorded_later_body
    get_cache().invalidate()
    server = server_mod.create_server()
    res = {"citation_verdicts": _tool(server, "citation_verdicts")(citations=tcv.CITES)}
    for i, (law, art, d) in enumerate([("근로기준법", 53, "2018-08-01"), ("민법", 840, "2026-06-01"), ("형법", 241, "2015-03-01")]):
        try:
            res[f"law_as_of|{law}"] = _tool(server, "law_as_of")(law_name=law, as_of=d, article=art)
        except Exception as e:   # same exception text on both sides is still a parity result
            res[f"law_as_of|{law}"] = {"exception": type(e).__name__ + ": " + str(e)[:300]}
    return res


if __name__ == "__main__":
    import os
    os.environ["OC"] = "unit-test-oc"
    os.environ.pop("SLIM_RESPONSE", None)
    branch = sys.argv[1] == "branch"
    result = run_fixture_cases(branch)
    result["replay"] = run_replay_cases()
    result["_lexlink_file"] = server_mod.__file__
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
