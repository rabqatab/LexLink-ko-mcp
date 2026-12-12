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


ART_11 = (f'<div class="pgroup"><div class="lawcon"><p>④ 허가권자는 {_link("sfon1", "「건축기본법」")} '
          f'{_link("sfon2", "제25조")}에 따른 ... {_link("sfon2", "제21조")}</p></div></div>')
ART_12 = f'<div class="pgroup"><div class="lawcon"><p>{_link("sfon2", "제99조")}</p></div></div>'


def _body(art11=ART_11, art12=ART_12):
    return ('<a name="pjuk:1" id="pjuk:1"></a><div class="pgroup"><p class="gtit">제2장</p></div>'
            f'<a name="J11:0" id="J11:0"></a>{art11}'
            f'<a name="J12:0" id="J12:0"></a>{art12}'
            '<a name="J12:2" id="J12:2"></a><div class="pgroup"><p>제12조의2(무링크)</p></div>'
            '<a name="arArea" id="arArea"></a>')


class Fake:
    """Routes law.go.kr URLs to canned responses; records every request."""

    def __init__(self, page=None, body=None, page_status=200, body_status=200, raise_on=None,
                 antibot=0):
        self.page = _page() if page is None else page
        self.body = _body() if body is None else body
        self.page_status, self.body_status = page_status, body_status
        self.raise_on = raise_on or {}
        self.antibot = antibot  # number of anti-bot pages served before the real page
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
                    return Resp(200, fake.page)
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
    assert len(out["warnings"]) == 1 and "인용 링크가 하나도 없습니다" in out["warnings"][0]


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
