"""article_citation fetch path after the law.go.kr redesign (issue #83), with fake HTTP.

The page is found by mst (lsiSeq = MST) on lsInfoP.do, whose setInfoR() defaults give the
efYd; the whole pre-linked body comes from lsInfoR.do and the article is cut at J<조>:<가지>.
Failures say why, as upstream errors.
"""

import asyncio

import httpx
import pytest

import lexlink.citation as citation_mod
import lexlink.server as server_mod
from lexlink.citation import CitationExtractor
from lexlink.upstream_count import end_counter, start_counter


def _page(mst="288701", ef_yd="20261112", name="건축법"):
    return (
        f'<html><input type="hidden" id="lsiSeq" value="{mst}" />'
        f'<input type="hidden" id="lsNm" value="{name}" /><script>'
        f"function setInfoR(lsiSeq,ancYd,ancNo,efYd,nwJoYnInfo,efGubun,chrClsCd,ancYnChk){{\n"
        f"  lsPopViewAll2(lsiSeq ? lsiSeq : '{mst}', ancYd ? ancYd : '', ancNo ? ancNo : '',\n"
        f"      efYd ? efYd : '{ef_yd}', nwJoYnInfo ? nwJoYnInfo : 'Y', efGubun ? efGubun : '', "
        f"chrClsCd ? chrClsCd : '010202',ancYnChk ? ancYnChk : '0');\n}}</script></html>"
    )


def _link(cls, text, ref="1"):
    return (f'<a title="팝업으로 이동" class="link {cls}" '
            f"onclick=\"javascript:fncLsLawPop('{ref}','JO','');\" href=\"javascript:;\">{text}</a>")


ART_11 = ('<div class="pgroup"><ul class="lawico01"><li>x</li></ul><div class="lawcon"><p>'
          '<span class="bl"><label> 제11조(건축허가) </label></span> '
          f'④ 허가권자는 {_link("sfon1", "「건축기본법」")} '
          f'{_link("sfon2", "제25조")}에 따른 ... {_link("sfon2", "제21조")} '
          '<span class="sfon">&lt;개정 2014. 1. 14.&gt;</span> <span class="sfon">[제목개정 2016. 2. 3.]</span></p>'
          '</div></div><div class="pgroup babl"><p>「건축기본법」 제25조 및 제21조(시행 예정 사본)</p></div>')
ART_12 = f'<div class="pgroup"><div class="lawcon"><p>{_link("sfon2", "제99조")}</p></div></div>'


def _body(art11=ART_11, art12=ART_12):
    return ('<a name="pjuk:1" id="pjuk:1"></a><div class="pgroup"><p class="gtit">제2장</p></div>'
            f'<a name="J11:0" id="J11:0"></a>{art11}'
            f'<a name="J12:0" id="J12:0"></a>{art12}'
            '<a name="J12:2" id="J12:2"></a><div class="pgroup"><p>제12조의2(무링크)</p></div>'
            # cited internal articles exist in the source body
            '<a name="J21:0" id="J21:0"></a><p>x</p><a name="J1026:0" id="J1026:0"></a><p>x</p>'
            '<a name="arArea" id="arArea"></a>')


class Fake:
    """Routes law.go.kr URLs to canned responses; records every request."""

    def __init__(self, page=None, body=None, page_status=200, body_status=200, raise_on=None,
                 antibot=0, hop_status=200):
        self.page = _page() if page is None else page
        self.body = _body() if body is None else body
        self.page_status, self.body_status = page_status, body_status
        self.raise_on = raise_on or {}
        self.antibot = antibot  # number of anti-bot pages served before the real page
        self.hop_status = hop_status
        self.requests = []

    def install(self, monkeypatch):
        fake = self

        class Resp:
            def __init__(self, status, text):
                self.status_code, self.text = status, text

        class Client:
            def __init__(self, *a, **k):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def get(self, url, **k):
                return await self.request("GET", url, **k)

            async def request(self, method, url, params=None, data=None, **k):
                fake.requests.append((method, url, dict(params or {}), dict(data or {})))
                for key, exc in fake.raise_on.items():
                    if key in url:
                        raise exc
                if "/antibot-hop" in url:
                    return Resp(fake.hop_status, fake.page)
                if url.endswith("/LSW/lsInfoP.do"):
                    if fake.antibot:
                        fake.antibot -= 1
                        return Resp(200, "<script>function f(){var x={o:'/antibot-hopXXXX',c:12},z=4;"
                                         "return x.o.substr(0,x.c)+x.o.substr(x.c+z)};"
                                         "location.assign(f())</script>")
                    return Resp(fake.page_status, fake.page)
                if url.endswith("/LSW/lsInfoR.do"):
                    return Resp(fake.body_status, fake.body)
                return Resp(404, "")

        monkeypatch.setattr(citation_mod.httpx, "AsyncClient", Client)
        return self


def _run(ex, *args):
    token = start_counter()
    result = asyncio.run(ex.extract_citations(*args)).to_dict()
    return result, end_counter(token)


@pytest.fixture
def ex():
    return CitationExtractor(request_delay=0)


@pytest.mark.unit
def test_fixed_path_uses_mst_as_lsiseq_and_page_efyd(monkeypatch, ex):
    fake = Fake().install(monkeypatch)
    out, calls = _run(ex, "288701", "건축법", 11)
    assert out["success"] is True and out["errors"] == []
    assert (out["lsi_seq"], out["ef_yd"]) == ("288701", "20261112")
    assert [(c["type"], c.get("target_law_name"), c.get("target_article")) for c in out["citations"]] == [
        ("external", "건축기본법", 25), ("internal", None, 21)]
    # only this article: 제12조's link is not included
    assert all(c.get("target_article") != 99 for c in out["citations"])
    assert calls == 2
    (m1, u1, p1, _), (m2, u2, _, d2) = fake.requests
    assert (m1, u1, p1) == ("GET", "https://www.law.go.kr/LSW/lsInfoP.do", {"lsiSeq": "288701"})
    assert (m2, u2) == ("POST", "https://www.law.go.kr/LSW/lsInfoR.do")
    assert d2 == {"lsiSeq": "288701", "ancYd": "", "ancNo": "", "efYd": "20261112", "nwJoYnInfo": "Y",
                  "efGubun": "", "chrClsCd": "010202", "ancYnChk": "0"}
    # the name never selects the page (#78): no 한글주소 /법령/<name> request
    assert not any("법령" in u or "%EB%B2%95%EB%A0%B9" in u for _, u, _, _ in fake.requests)
    # old keys keep their names
    assert {"success", "law_id", "law_name", "article", "citation_count", "citations", "internal_count",
            "external_count", "extraction_method", "processing_time_ms", "errors"} <= set(out)
    assert "warnings" not in out and "error_code" not in out


@pytest.mark.unit
def test_second_article_of_same_mst_is_cached(monkeypatch, ex):
    Fake().install(monkeypatch)
    _run(ex, "288701", "건축법", 11)
    out, calls = _run(ex, "288701", "건축법", 12)
    assert calls == 0
    assert [c.get("target_article") for c in out["citations"]] == [99]


@pytest.mark.unit
def test_branch_article_and_last_article(monkeypatch, ex):
    Fake().install(monkeypatch)
    out, _ = _run(ex, "288701", "건축법", 12, 2)
    assert out["success"] is True and out["article"] == "제12조의2" and out["citation_count"] == 0


@pytest.mark.unit
def test_missing_article_is_article_not_found(monkeypatch, ex):
    Fake().install(monkeypatch)
    out, _ = _run(ex, "288701", "건축법", 9999)
    assert out["success"] is False and out["error_code"] == "ARTICLE_NOT_FOUND"
    assert "제9999조" in out["errors"][0] and "20261112" in out["errors"][0]


@pytest.mark.unit
def test_page_without_law_defaults_is_upstream_error(monkeypatch, ex):
    Fake(page="<html><title>국가법령정보센터</title></html>").install(monkeypatch)
    out, calls = _run(ex, "999999999", "민법", 1)
    assert out["success"] is False and out["error_code"] == "UPSTREAM_ERROR"
    assert "lsInfoP.do?lsiSeq=999999999" in out["errors"][0]
    assert "Law may not exist" not in out["errors"][0] and "lsiSeq for" not in out["errors"][0]
    assert calls == 1


@pytest.mark.unit
def test_page_showing_another_lsiseq_is_upstream_error(monkeypatch, ex):
    Fake(page=_page(mst="111")).install(monkeypatch)
    out, _ = _run(ex, "222", "민법", 1)
    assert out["error_code"] == "UPSTREAM_ERROR" and "lsiSeq=111" in out["errors"][0]


@pytest.mark.unit
def test_body_lookup_failure_page_is_upstream_error(monkeypatch, ex):
    failed = ('<html><script>alert("기본정보 조회 실패");history.back();</script>'
              "<title>Error</title></html>")
    Fake(body=failed).install(monkeypatch)
    out, _ = _run(ex, "288701", "건축법", 11)
    assert out["error_code"] == "UPSTREAM_ERROR"
    assert "기본정보 조회 실패" in out["errors"][0] and "efYd=20261112" in out["errors"][0]
    assert (out["lsi_seq"], out["ef_yd"]) == ("288701", "20261112")


@pytest.mark.unit
def test_http_status_and_timeout_are_reported(monkeypatch, ex):
    Fake(body_status=404).install(monkeypatch)
    out, _ = _run(ex, "288701", "건축법", 11)
    assert out["error_code"] == "UPSTREAM_ERROR" and "HTTP 404" in out["errors"][0]

    ex2 = CitationExtractor(request_delay=0)
    Fake(raise_on={"lsInfoP.do": httpx.ReadTimeout("slow")}).install(monkeypatch)
    out, _ = _run(ex2, "288701", "건축법", 11)
    assert out["error_code"] == "TIMEOUT" and "시간 초과" in out["errors"][0]

    ex3 = CitationExtractor(request_delay=0)
    Fake(raise_on={"lsInfoR.do": httpx.ConnectError("down")}).install(monkeypatch)
    out, _ = _run(ex3, "288701", "건축법", 11)
    assert out["error_code"] == "UPSTREAM_ERROR" and "ConnectError" in out["errors"][0]


@pytest.mark.unit
def test_failures_are_not_cached(monkeypatch, ex):
    Fake(body_status=503).install(monkeypatch)
    assert _run(ex, "288701", "건축법", 11)[0]["success"] is False
    Fake().install(monkeypatch)
    out, calls = _run(ex, "288701", "건축법", 11)
    assert out["success"] is True and calls == 1  # page cached, body fetched again


@pytest.mark.unit
def test_antibot_hop_is_followed_and_counted(monkeypatch, ex):
    fake = Fake(antibot=1).install(monkeypatch)
    out, calls = _run(ex, "288701", "건축법", 11)
    assert out["success"] is True
    assert fake.requests[1][1] == "https://www.law.go.kr/antibot-hop"
    assert calls == 3


@pytest.mark.unit
def test_endless_antibot_is_upstream_error(monkeypatch, ex):
    Fake(antibot=99, page="<script>location.assign('/x')</script>").install(monkeypatch)
    out, _ = _run(ex, "288701", "건축법", 11)
    assert out["error_code"] == "UPSTREAM_ERROR" and "차단" in out["errors"][0]


@pytest.mark.unit
def test_page_name_differs_only_warns(monkeypatch, ex):
    Fake(page=_page(name="자본시장과 금융투자업에 관한 법률")).install(monkeypatch)
    out, _ = _run(ex, "288701", "자본시장법", 11)
    assert out["success"] is True and out["law_name"] == "자본시장법"
    assert out["warnings"] == ["law.go.kr에서 mst=288701의 법령명은 '자본시장과 금융투자업에 관한 법률'입니다"
                               "(law_name='자본시장법')"]


@pytest.mark.unit
def test_body_without_any_link_warns_that_zero_is_not_none(monkeypatch, ex):
    plain = _body(art11='<div class="pgroup"><p>「건축기본법」 제25조</p></div>',
                  art12='<div class="pgroup"><p>제99조</p></div>')
    Fake(body=plain).install(monkeypatch)
    out, _ = _run(ex, "288701", "건축법", 11)
    assert out["success"] is True and out["citation_count"] == 0
    assert len(out["warnings"]) == 2 and "인용 링크가 하나도 없습니다" in out["warnings"][0]
    assert "링크 없는 언급이 2개" in out["warnings"][1]


# ------------------------------------------------------------ tool / resolver wiring

@pytest.mark.unit
def test_tool_keeps_extractor_warnings_after_its_own(monkeypatch):
    async def fake_extract(mst, law_name, article, article_branch=0):
        return {"success": True, "citation_count": 0, "citations": [], "warnings": ["W-extractor"]}

    monkeypatch.setattr(citation_mod, "extract_article_citations", fake_extract)
    monkeypatch.delenv("OC", raising=False)
    fn = server_mod.create_server()._tool_manager.get_tool("article_citation").fn
    out = asyncio.run(fn(mst="1", law_name="민법", article=3))
    assert out["warnings"] == ["OC 없음: mst/법령명 일치와 조문 존재를 확인하지 못했습니다", "W-extractor"]


# ------------------------------------------------------------ text cross-check (review M1)

def _many_articles(n, linked_article_html):
    """A past-version body: n articles, only the first one linked."""
    parts = [f'<a name="J1:0" id="J1:0"></a>{linked_article_html}']
    for i in range(2, n + 1):
        parts.append(f'<a name="J{i}:0" id="J{i}:0"></a><div class="pgroup"><p>제{i}조 본문</p></div>')
    return "".join(parts)


@pytest.mark.unit
def test_past_version_with_few_links_warns_instead_of_silent_zero(monkeypatch, ex):
    first = f'<div class="pgroup"><p>{_link("sfon2", "제5조")}</p></div>'
    body = _many_articles(20, first).replace(
        '<a name="J11:0" id="J11:0"></a><div class="pgroup"><p>제11조 본문</p></div>',
        '<a name="J11:0" id="J11:0"></a><div class="pgroup"><p><span class="bl"><label> 제11조(건축허가) </label></span>'
        ' 「건축기본법」 제25조에 따라 제21조의 신고를 한다.</p></div>')
    Fake(page=_page(mst="261475", ef_yd="20240627"), body=body).install(monkeypatch)
    out, _ = _run(ex, "261475", "건축법", 11)
    assert out["success"] is True and out["citation_count"] == 0
    low, text = out["warnings"]
    assert "조문 20개에 인용 링크가 1개뿐" in low
    assert "링크 없는 언급이 3개" in text and "「건축기본법」" in text and "제21조" in text
    assert "제11조" not in text.split("예:")[1]  # the heading is not a mention


@pytest.mark.unit
def test_partial_list_item_without_link_is_reported(monkeypatch, ex):
    art = ('<div class="pgroup"><p>단순승인('
           f'{_link("sfon2", "제1026조")}{_link("sfon4", "제1호")} 및 제2호에 따라 …)</p></div>')
    Fake(body=_body(art11=art)).install(monkeypatch)
    out, _ = _run(ex, "288701", "건축법", 11)
    assert [(c.get("target_article"), c.get("target_item")) for c in out["citations"]] == [(1026, 1)]
    (w,) = out["warnings"]
    assert "링크 뒤 링크 없는 항·호 나열 1개" in w and "제1호 …제2호" in w


# ------------------------------------------------------------ 시행령 "법"/"영" (review M2)

def _decree_body(article_html):
    return f'<a name="J2:0" id="J2:0"></a>{article_html}<a name="J3:0" id="J3:0"></a><p>x</p>'


def _cites(out):
    return [(c["type"], c.get("target_law_name"), c.get("target_article"), c.get("target_paragraph"),
             c.get("target_item")) for c in out["citations"]]


@pytest.mark.unit
def test_decree_bare_beop_is_the_parent_law_and_alias_gap_merges(monkeypatch, ex):
    art = ('<div class="pgroup"><p>①' + _link("sfon1", "「근로기준법」") + '(이하 “법”이라 한다) '
           + _link("sfon2", "제2조") + _link("sfon3", "제1항") + _link("sfon4", "제6호") + '에 따른 …</p>'
           '<p>2. ' + _link("sfon1", "법", "9") + ' ' + _link("sfon2", "제46조") + '에 따른 …</p>'
           '<p>3. 이 영 ' + _link("sfon2", "제3조") + '</p></div>')
    Fake(page=_page(mst="292561", ef_yd="20261208", name="근로기준법 시행령"),
         body=_decree_body(art)).install(monkeypatch)
    out, _ = _run(ex, "292561", "근로기준법 시행령", 2)
    assert _cites(out) == [
        ("external", "근로기준법", 2, 1, 6),
        ("external", "근로기준법", 46, None, None),
        ("internal", None, 3, None, None),
    ]


@pytest.mark.unit
@pytest.mark.parametrize("source,word,expected", [
    ("근로기준법 시행령", "법", ("external", "근로기준법")),
    ("근로기준법 시행령", "규칙", ("external", "근로기준법 시행규칙")),
    ("근로기준법 시행규칙", "법", ("external", "근로기준법")),
    ("근로기준법 시행규칙", "영", ("external", "근로기준법 시행령")),
    ("근로기준법 시행규칙", "규칙", ("internal", "근로기준법 시행규칙")),
    ("근로기준법", "법", ("internal", "근로기준법")),
])
def test_bare_family_words(source, word, expected):
    html = f'<p>{_link("sfon1", word)} {_link("sfon2", "제60조")}</p>'
    ex = CitationExtractor(request_delay=0)
    cits = ex.consolidate_citations(ex.parse_citations(html, source))
    assert (cits[0].citation_type, cits[0].target_law_name) == expected
    assert cits[0].target_article == 60 or cits[1].target_article == 60


@pytest.mark.unit
def test_page_name_decides_classification(monkeypatch, ex):
    art = '<div class="pgroup"><p>' + _link("sfon1", "법") + ' ' + _link("sfon2", "제116조") + '</p></div>'
    Fake(page=_page(mst="292561", name="근로기준법 시행령"), body=_decree_body(art)).install(monkeypatch)
    out, _ = _run(ex, "292561", "근기법 시행령", 2)
    assert _cites(out) == [("external", "근로기준법", 116, None, None)]


# ------------------------------------------------------------ anti-bot on the POST (review S1)

@pytest.mark.unit
def test_antibot_hop_on_body_post_resends_the_form_with_the_same_client(monkeypatch, ex):
    fake = Fake().install(monkeypatch)
    real_body, served = fake.body, {"n": 0}
    clients = []
    orig = citation_mod.httpx.AsyncClient

    class Tracking(orig):
        async def request(self, method, url, params=None, data=None, **k):
            clients.append(id(self))
            if url.endswith("/lsInfoR.do") and served["n"] == 0:
                served["n"] += 1
                fake.requests.append((method, url, {}, dict(data or {})))
                return type("R", (), {"status_code": 200, "text":
                            "<script>x={o:'/antibot-hopXXXX',c:12},z=4;location.assign(1)</script>"})()
            return await super().request(method, url, params=params, data=data, **k)

    monkeypatch.setattr(citation_mod.httpx, "AsyncClient", Tracking)
    token = start_counter()
    out = asyncio.run(ex.extract_citations("288701", "건축법", 11)).to_dict()
    calls = end_counter(token)
    assert out["success"] is True and out["citation_count"] == 2
    methods = [(m, u.rsplit("/", 1)[-1]) for m, u, _, _ in fake.requests]
    assert methods == [("GET", "lsInfoP.do"), ("POST", "lsInfoR.do"), ("GET", "antibot-hop"), ("POST", "lsInfoR.do")]
    assert fake.requests[1][3] == fake.requests[3][3] and fake.requests[3][3]["efYd"] == "20261112"
    assert len(set(clients)) == 1 and calls == 4
    assert real_body == fake.body


@pytest.mark.unit
def test_antibot_retry_that_stays_blocked_says_so(monkeypatch, ex):
    # every lsInfoP answer is a parseable anti-bot page and the hop path is a 404
    fake = Fake(antibot=99, hop_status=404).install(monkeypatch)
    out, calls = _run(ex, "288701", "건축법", 11)
    assert calls == 7 and len(fake.requests) == 7  # 1 + 3 x (hop + retry)
    assert out["error_code"] == "UPSTREAM_ERROR" and "통과하지 못했습니다" in out["errors"][0]
    assert "법령 정보가 없습니다" not in out["errors"][0]


# ------------------------------------------------------------ tool: DRF date, verified name (S3, nit)

class VerifyClient:
    """lawService fake for the OC check: name + 기본정보 시행일자."""
    name, ef_yd = "근로기준법", "20270610"

    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        import json
        body = {"법령": {"기본정보": {"법령명_한글": VerifyClient.name, "시행일자": VerifyClient.ef_yd},
                       "조문": {"조문단위": [{"조문번호": "23", "조문시행일자": "20261210", "조문내용": "제23조"}]}}}
        return {"status": "ok", "request_id": "r", "raw_content": json.dumps(body, ensure_ascii=False)}


@pytest.mark.unit
@pytest.mark.parametrize("drf,page,as_warning", [
    ("20990610", "20201210", False),  # usual: page shows the version in force, DRF a staged date
    ("20990610", "20990101", True),   # the page itself shows a future version
    ("20200101", "20201210", True),   # DRF date already in force but differs
])
def test_tool_date_note_and_verified_name(monkeypatch, drf, page, as_warning):
    async def fake_extract(mst, law_name, article, article_branch=0):
        return {"success": True, "citation_count": 0, "citations": [], "ef_yd": page,
                "_upstream_requests": 2,
                "warnings": [f"law.go.kr에서 mst={mst}의 법령명은 '근로기준법'입니다(law_name='근기법')", "W2"]}

    from lexlink.cache import get_cache
    get_cache().invalidate()  # lawService answers are cached across cases
    VerifyClient.ef_yd = drf
    monkeypatch.setattr(server_mod, "LawAPIClient", VerifyClient)
    monkeypatch.setattr(server_mod.get_resolver(), "resolve", lambda n: "근로기준법")
    monkeypatch.setattr(citation_mod, "extract_article_citations", fake_extract)
    monkeypatch.setenv("OC", "unit-test-oc")
    fn = server_mod.create_server()._tool_manager.get_tool("article_citation").fn
    out = asyncio.run(fn(mst="286771", law_name="근기법", article=23))
    assert "_upstream_requests" not in out
    note = (f"이 MST의 기본정보 시행일자는 {drf}이고 law.go.kr 화면은 시행일 {page} 버전을 보여 줍니다. "
            f"인용은 화면에 보이는 {page} 버전(ef_yd)에서 읽었습니다")
    if as_warning:
        assert out["warnings"] == [note, "W2"] and "version_note" not in out
    else:
        assert out["warnings"] == ["W2"] and out["version_note"] == note


# ------------------------------------------------------------ re-review: M-a, M-b, S-a, nits

def _law_body(arts, extra_anchors=()):
    """Body with the given {article: html} plus empty anchors for other existing articles."""
    parts = [f'<a name="J{a}:0" id="J{a}:0"></a><div class="pgroup">{h}</div>' for a, h in arts.items()]
    parts += [f'<a name="J{a}:0" id="J{a}:0"></a><p>x</p>' for a in extra_anchors]
    return "".join(parts)


def _decree(monkeypatch, ex, arts, article, name="근로기준법 시행령", extra=()):
    Fake(page=_page(mst="292561", ef_yd="20261208", name=name),
         body=_law_body(arts, extra)).install(monkeypatch)
    out, _ = _run(ex, "292561", name, article)
    return out


L = _link


@pytest.mark.unit
def test_same_article_gaps_keep_the_parent_law(monkeypatch, ex):
    art = ('<p>1. ' + L("sfon1", "법") + ' ' + L("sfon2", "제51조") + L("sfon3", "제2항") + ', '
           + L("sfon2", "제51조의2") + L("sfon3", "제1항") + ', 같은 조 제2항 단서, 같은 조 제5항 단서, '
           + L("sfon2", "제52조") + L("sfon3", "제1항") + ', 같은 조 제2항제1호 단서, '
           + L("sfon2", "제55조") + L("sfon3", "제2항") + ' 단서, ' + L("sfon2", "제59조") + L("sfon3", "제1항")
           + ' 또는 ' + L("sfon2", "제62조") + '에 따른 서면 합의로 변경되는 경우</p>')
    out = _decree(monkeypatch, ex, {8: art}, 8)
    assert {c["type"] for c in out["citations"]} == {"external"}
    assert {c["target_law_name"] for c in out["citations"]} == {"근로기준법"}
    assert [c["target_article"] for c in out["citations"]] == [51, 51, 52, 55, 59, 62]


@pytest.mark.unit
def test_buchik_of_an_amending_law_is_not_an_internal_article(monkeypatch, ex):
    art = ('<p>14. ' + L("sfon1", "법") + ' ' + L("sfon2", "제116조") + '에 따른 과태료의 부과 및 징수</p>'
           '<p>15. 법률 제6974호 근로기준법중개정법률 부칙 ' + L("sfon2", "제2조")
           + '에 따른 특례 신고의 수리</p><p>15의2. ' + L("sfon2", "제23조의7") + L("sfon3", "제1항") + '</p>')
    out = _decree(monkeypatch, ex, {59: art}, 59, extra=(2,))
    got = [(c["type"], c.get("target_law_name"), c.get("target_article")) for c in out["citations"]]
    assert got[1] == ("external", "법률 제6974호 근로기준법중개정법률 부칙", 2)
    # 제23조의7 is missing from this fake body: reattributed to the 법 named before, with a warning
    assert got[2] == ("external", "근로기준법", 23)
    assert any("'제23조의7 제1항'(제23조의7)는 이 법령 본문에 없는 조문이라" in w for w in out["warnings"])


@pytest.mark.unit
def test_same_sentence_bare_article_missing_in_source_goes_to_parent(monkeypatch, ex):
    art = ('<p>' + L("sfon1", "법") + ' ' + L("sfon2", "제61조") + '에 따른 높이 제한: 공동주택에 한정하여 '
           + L("sfon2", "제86조") + L("sfon3", "제3항") + '에 따른 기준 및 ' + L("sfon2", "제9조") + '</p>')
    # 제86조 does not exist in the decree body, 제9조 does
    out = _decree(monkeypatch, ex, {11: art}, 11, extra=(9,))
    got = [(c["type"], c.get("target_law_name"), c.get("target_article")) for c in out["citations"]]
    assert got == [("external", "근로기준법", 61), ("external", "근로기준법", 86), ("internal", None, 9)]
    assert any("'제86조 제3항'(제86조)는 이 법령 본문에 없는 조문이라" in w for w in out["warnings"])
    assert any("'제9조'는 같은 문장에서 근로기준법 조문 뒤에 나오지만" in w for w in out["warnings"])


@pytest.mark.unit
def test_rule_family_from_body_definitions(monkeypatch, ex):
    arts = {
        1: '<p>이 규칙은 ' + L("sfon1", "「건축법」") + ' ' + L("sfon2", "제49조") + '와 '
           + L("sfon1", "같은 법 시행령") + ' ' + L("sfon2", "제87조") + '에 따른 …</p>',
        2: '<p>' + L("sfon1", "「건축법 시행령」") + '(이하 “영”이라 한다) ' + L("sfon2", "제91조의3") + '</p>'
           '<p>' + L("sfon1", "「건축법」") + '(이하 "법"이라 한다)</p>',
        3: '<p>① ' + L("sfon1", "영") + ' ' + L("sfon2", "제91조의3") + L("sfon3", "제2항")
           + '에 따른 건축물 … ' + L("sfon1", "영 별표 1") + ' 제2호가목 … ' + L("sfon1", "법") + ' '
           + L("sfon2", "제62조") + '</p>',
    }
    out = _decree(monkeypatch, ex, arts, 3, name="건축물의 설비기준 등에 관한 규칙")
    got = [(c["type"], c.get("target_law_name"), c.get("target_article")) for c in out["citations"]]
    assert got == [("external", "건축법 시행령", 91), ("external", "건축법 시행령", None),
                   ("external", "건축법", 62)]
    assert "warnings" not in out


@pytest.mark.unit
def test_family_map_rules():
    fm = CitationExtractor.family_map
    assert fm("근로기준법 시행령") == {"법": "근로기준법", "영": None, "규칙": "근로기준법 시행규칙"}
    assert fm("근로기준법 시행규칙") == {"법": "근로기준법", "영": "근로기준법 시행령", "규칙": None}
    assert fm("건축물의 설비기준 등에 관한 규칙") == {"규칙": None}
    assert fm("근로기준법") == {"법": None}
    body = '<p>「건축법」 및 같은 법 시행령(이하 “영”이라 한다)</p><p>「건축법」(이하 "법"이라 한다)</p>'
    assert fm("건축물의 설비기준 등에 관한 규칙", body) == {
        "규칙": None, "영": "건축법 시행령", "법": "건축법"}


@pytest.mark.unit
def test_unmapped_bare_word_warns(monkeypatch, ex):
    art = '<p>' + L("sfon1", "영") + ' ' + L("sfon2", "제3조") + '</p>'
    Fake(body=_law_body({11: art}, (3,))).install(monkeypatch)
    out, _ = _run(ex, "288701", "건축법", 11)
    assert any("단독 '영' 링크가 어느 법령인지" in w for w in out["warnings"])


@pytest.mark.unit
def test_internal_target_missing_without_family_warns(monkeypatch, ex):
    art = '<p>수급인이 ' + L("sfon2", "제44조의4") + L("sfon3", "제6항") + '을 위반하여</p>'
    Fake(page=_page(name="근로기준법"), body=_law_body({116: art})).install(monkeypatch)
    out, _ = _run(ex, "288701", "근로기준법", 116)
    assert out["citations"][0]["type"] == "internal"
    assert any("본문에 없는 조문인데 내부 인용으로" in w for w in out["warnings"])


@pytest.mark.unit
def test_low_density_warning_only_when_the_article_misses_links(monkeypatch, ex):
    arts = {i: "<p>모든 국민은 …</p>" for i in range(1, 21)}
    arts[1] = '<p>' + L("sfon2", "제2조") + '</p>'
    arts[10] = "<p>모든 국민은 인간으로서의 존엄과 가치를 가지며</p>"
    Fake(page=_page(name="대한민국헌법"), body=_law_body(arts)).install(monkeypatch)
    out, _ = _run(ex, "288701", "대한민국헌법", 10)
    assert "warnings" not in out
    arts[10] = "<p>제2조에 따라</p>"
    Fake(page=_page(name="대한민국헌법"), body=_law_body(arts)).install(monkeypatch)
    out, _ = _run(CitationExtractor(request_delay=0), "288701", "대한민국헌법", 10)
    assert any("인용 링크가 1개뿐" in w for w in out["warnings"])


@pytest.mark.unit
def test_coverage_nits():
    ex = CitationExtractor(request_delay=0)
    # 민법 제290조 ②: "제280조 내지 제289조 및 제1항" is this article's own ①, not a miss
    cov = ex.link_coverage('<p>' + L("sfon2", "제280조 내지 제289조") + ' 및 제1항의 규정은</p>')
    assert cov["continuations"] == [] and cov["unlinked"] == []
    # after 본문/단서: "같은 조 제4항 본문ㆍ제7항"
    cov = ex.link_coverage('<p>' + L("sfon2", "제5조") + ' 같은 조 ' + L("sfon3", "제4항") + ' 본문ㆍ제7항</p>')
    assert cov["continuations"] == ["제4항 …제7항"]


@pytest.mark.unit
def test_warning_examples_are_deduplicated(monkeypatch, ex):
    art = "<p>제21조 및 제21조, 제21조에 따른</p>"
    Fake(body=_law_body({11: art}, (21,))).install(monkeypatch)
    out, _ = _run(ex, "288701", "건축법", 11)
    (w,) = [w for w in out["warnings"] if "링크 없는 언급" in w]
    assert "링크 없는 언급이 3개" in w and "예: 제21조)" in w


@pytest.mark.unit
def test_decree_own_word_is_labelled_i_yeong_and_naeji_range_expands():
    ex = CitationExtractor(request_delay=0)
    cits = ex.parse_citations('<p>' + L("sfon1", "영") + ' ' + L("sfon2", "제3조") + '</p>', "근로기준법 시행령")
    assert (cits[0].target_text, cits[0].citation_type) == ("이 영", "internal")
    cits = ex.consolidate_citations(ex.parse_citations(
        '<p>' + L("sfon2", "제216조 내지 제219조") + '</p>', "민법"))
    assert [c.target_article for c in cits] == [216, 217, 218, 219]


# ------------------------------------------------------------ third review: SF-1, SF-2, N1-N3

@pytest.mark.unit
def test_article_inside_a_just_cited_family_range_is_the_parent_law(monkeypatch, ex):
    # 근로기준법 시행령 제7조의2 ③; 시행령 제60조 exists too, so only the range decides
    art = ('<p>③ ' + L("sfon1", "법") + ' ' + L("sfon2", "제60조부터 제62조") + '까지의 규정('
           + L("sfon2", "제60조") + L("sfon3", "제2항") + '에 따른 연차유급휴가에 관한 부분은 제외한다)의 적용</p>')
    out = _decree(monkeypatch, ex, {7: art}, 7, extra=(60,))
    got = [(c["type"], c.get("target_law_name"), c.get("target_article"), c.get("target_paragraph"))
           for c in out["citations"]]
    assert got == [("external", "근로기준법", 60, None), ("external", "근로기준법", 61, None),
                   ("external", "근로기준법", 62, None), ("external", "근로기준법", 60, 2)]
    # the decree has a 제60조 too: kept with the 근로기준법 range, but flagged (round 4)
    (w,) = out["warnings"]
    assert "'제60조 제2항'는 같은 문장에서 방금 인용한 근로기준법 조문 범위" in w


@pytest.mark.unit
def test_range_clones_keep_block_and_naeji_range_text():
    ex = CitationExtractor(request_delay=0)
    cits = ex.parse_citations('<p>' + L("sfon2", "제1조") + ' 내지 ' + L("sfon2", "제3조") + '</p>', "민법")
    assert {c.block for c in cits} == {cits[0].block} and cits[0].block != 0
    assert cits[-1].range_text == "제1조 내지 제3조"
    cits = ex.parse_citations('<p>' + L("sfon2", "제1조") + '부터 ' + L("sfon2", "제3조") + '</p>', "민법")
    assert cits[-1].range_text == "제1조부터 제3조"


@pytest.mark.unit
@pytest.mark.parametrize("source,html,expected", [
    ("근로기준법 시행령", '<p>' + L("sfon1", "법") + ' 부칙 ' + L("sfon2", "제2조") + '에 따른</p>',
     [("external", "근로기준법 부칙", 2)]),
    ("근로기준법", '<p>' + L("sfon1", "「민법」") + ' 부칙 ' + L("sfon2", "제3조") + '</p>',
     [("external", "민법 부칙", 3)]),
    ("근로기준법", '<p>' + L("sfon1", "「민법」") + ' ' + L("sfon2", "제1조") + ' 및 ' + L("sfon1", "같은 법")
     + ' 부칙 ' + L("sfon2", "제2조") + '</p>', [("external", "민법", 1), ("external", "민법 부칙", 2)]),
    ("근로기준법", '<p>이 법 부칙 ' + L("sfon2", "제2조") + '</p>', [("internal", "근로기준법 부칙", 2)]),
])
def test_buchik_belongs_to_the_law_named_before_it(source, html, expected):
    ex = CitationExtractor(request_delay=0)
    cits = ex.consolidate_citations(ex.parse_citations(html, source))
    assert [(c.citation_type, c.target_law_name, c.target_article) for c in cits] == expected


@pytest.mark.unit
def test_staged_only_article(monkeypatch, ex):
    staged = ('<div class="pgroup babl" style="margin: 0px;"><p class="pty1_ye1"> '
              '<span class="bl">제44조의4(도급 사업에서 임금비용의 구분지급)</span> ① …</p></div>')
    arts = {116: '<p>2. 수급인이 ' + L("sfon2", "제44조의4") + L("sfon3", "제6항") + '을 위반하여</p>',
            44: "<p>제44조의3 본문</p>" + staged}
    Fake(page=_page(name="근로기준법"), body=_law_body(arts)).install(monkeypatch)
    out, _ = _run(ex, "288701", "근로기준법", 116)
    assert out["citations"][0]["type"] == "internal" and "warnings" not in out
    body = _law_body(arts).replace('id="J44:0"', 'id="J44:3"').replace('name="J44:0"', 'name="J44:3"')
    Fake(page=_page(name="근로기준법"), body=body).install(monkeypatch)
    out, _ = _run(CitationExtractor(request_delay=0), "288701", "근로기준법", 44, 4)
    assert out["error_code"] == "ARTICLE_NOT_FOUND" and "시행 예정 신설 조문으로만" in out["errors"][0]


@pytest.mark.unit
def test_junyong_gap_skips_the_maybe_warning(monkeypatch, ex):
    art = ('<p>' + L("sfon1", "법") + ' ' + L("sfon2", "제17조") + '를 준용한다. 이 경우 ' + L("sfon2", "제9조")
           + '</p><p>' + L("sfon1", "법") + ' ' + L("sfon2", "제18조") + '의 경우에는 준용하는 ' + L("sfon2", "제9조") + '</p>')
    out = _decree(monkeypatch, ex, {11: art}, 11, extra=(9,))
    assert [c["type"] for c in out["citations"]] == ["external", "internal", "external", "internal"]
    assert "warnings" not in out


@pytest.mark.unit
def test_no_date_note_on_a_failed_extraction(monkeypatch):
    async def failed(mst, law_name, article, article_branch=0):
        return {"success": False, "citations": [], "ef_yd": "20201210", "errors": ["[ARTICLE_NOT_FOUND] x"]}

    from lexlink.cache import get_cache
    get_cache().invalidate()
    VerifyClient.ef_yd, VerifyClient.name = "20990610", "근로기준법"
    monkeypatch.setattr(server_mod, "LawAPIClient", VerifyClient)
    monkeypatch.setattr(citation_mod, "extract_article_citations", failed)
    monkeypatch.setenv("OC", "unit-test-oc")
    fn = server_mod.create_server()._tool_manager.get_tool("article_citation").fn
    out = asyncio.run(fn(mst="286771", law_name="근로기준법", article=23))
    assert "version_note" not in out and "warnings" not in out


# ------------------------------------------------------------ fourth review: S1, S2

@pytest.mark.unit
def test_just_cited_range_respects_junyong_and_warns_when_source_has_it(monkeypatch, ex):
    # "법 제60조부터 제62조까지 … 제61조를 준용한다": 준용 of the decree's own 제61조
    art = ('<p>' + L("sfon1", "법") + ' ' + L("sfon2", "제60조부터 제62조") + '까지의 규정에 따른 휴가에 관하여는 '
           + L("sfon2", "제61조") + '를 준용한다</p>')
    out = _decree(monkeypatch, ex, {7: art}, 7, extra=(61,))
    assert [(c["type"], c.get("target_article")) for c in out["citations"]][-1] == ("internal", 61)
    assert "warnings" not in out
    # without 준용 the range rule applies; the decree also has 제61조, so it warns
    art2 = art.replace("를 준용한다", "에 따른 기준")
    out = _decree(monkeypatch, CitationExtractor(request_delay=0), {7: art2}, 7, extra=(61,))
    assert out["citations"][-1]["type"] == "external" and out["citations"][-1]["target_law_name"] == "근로기준법"
    (w,) = out["warnings"]
    assert "방금 인용한 근로기준법 조문 범위" in w and "수도 있으니 조문 본문으로 확인하세요" in w


@pytest.mark.unit
def test_same_article_number_with_junyong_stays_internal(monkeypatch, ex):
    art = ('<p>' + L("sfon1", "법") + ' ' + L("sfon2", "제14조") + '에 따른 신고에 관하여는 '
           + L("sfon2", "제14조") + '를 준용한다</p>')
    out = _decree(monkeypatch, ex, {9: art}, 9, extra=(14,))
    assert [(c["type"], c.get("target_law_name"), c.get("target_article")) for c in out["citations"]] == [
        ("external", "근로기준법", 14), ("internal", None, 14)]
    assert "warnings" not in out


@pytest.mark.unit
@pytest.mark.parametrize("html,expected", [
    ('<p>' + L("sfon1", "「민법」") + ' ' + L("sfon2", "제1조") + ' 및 부칙 ' + L("sfon2", "제3조") + '</p>',
     [("external", "민법", 1), ("external", "민법 부칙", 3)]),
    ('<p>' + L("sfon1", "「민법」") + ' 부칙 ' + L("sfon2", "제2조") + ' 및 부칙 ' + L("sfon2", "제3조") + '</p>',
     [("external", "민법 부칙", 2), ("external", "민법 부칙", 3)]),
    ('<p>' + L("sfon2", "제1조") + ' 및 부칙 ' + L("sfon2", "제3조") + '</p>',
     [("internal", None, 1), ("internal", "근로기준법 부칙", 3)]),
])
def test_listed_buchik_follows_the_current_law(html, expected):
    ex = CitationExtractor(request_delay=0)
    cits = ex.consolidate_citations(ex.parse_citations(html, "근로기준법"))
    assert [(c.citation_type, c.target_law_name, c.target_article) for c in cits] == expected
