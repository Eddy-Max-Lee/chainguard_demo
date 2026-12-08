import json
import sqlite3

import httpx
import pytest

from sentinel import fraud_domains as fd
from sentinel.community_api import entity_lookup
from sentinel.public_intelligence import PublicIntelligence

BLOCKED_CSV = (
    "﻿民國年月,網域,網站性質,法律依據,聲請單位\n"
    "11412,www.saxotader.top,金融保險,詐欺犯罪危害防制條例,刑事警察局\n"
    "11411,saxotader.top,金融保險,詐欺犯罪危害防制條例,刑事警察局\n"
    "11412,?shopgroovy.top,電子商務,詐欺犯罪危害防制條例,刑事警察局\n"
    "11412,cloudfront.net,資訊服務,詐欺犯罪危害防制條例,刑事警察局\n"
    "11412,fake.gov.tw,政府機構與國營事業,詐欺犯罪危害防制條例,刑事警察局\n"
    + "".join(f"11410,filler{i}.top,電子商務,詐欺犯罪危害防制條例,刑事警察局\n" for i in range(4))
)
INVEST_CSV = (
    "﻿網站名稱,網址,件數,統計起始日期,統計結束日期\n"
    "假交易所,app.100exbtc.top,2,2024/01/08,2024/01/14\n"
    "假交易所,app.100exbtc.top/h5,3,2024/07/11,2024/07/17\n"
    "假APP,play.google.com/store/apps/details?id=com.bad.app,1,2024/02/01,2024/02/07\n"
    "空白,play.google.com,1,2024/02/01,2024/02/07\n"
)
MODA_JSON = [
    {
        "編號": "1",
        "一頁式數位經濟詐騙網站": "疑似假冒藍新科技",
        "偽冒網址": "https://newebpay55.democrat",
        "網域名稱": "newebpay55.democrat",
        "接獲通報日期": "20261008",
        "停止解析日期": "20261008",
    },
    {"編號": "2", "一頁式數位經濟詐騙網站": "x", "網域名稱": "help@rakutena-tw.shop", "接獲通報日期": "20261001"},
]


def transport(fail=(), blocked=BLOCKED_CSV):
    def respond(request):
        url = str(request.url)
        if "data.gov.tw" in url:
            return httpx.Response(503)  # exercises the fallback download URL
        for source_id, source in fd.SOURCES.items():
            if url == source["fallback"]:
                if source_id in fail:
                    return httpx.Response(500)
                if source_id == "npa_blocked":
                    return httpx.Response(200, content=blocked.encode())
                if source_id == "npa_investment":
                    return httpx.Response(200, content=INVEST_CSV.encode())
                return httpx.Response(200, json=MODA_JSON)
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(respond))


@pytest.fixture
def index(tmp_path):
    path = tmp_path / "fraud.sqlite3"
    report = fd.sync(path, client=transport())
    assert all(r["status"] == "ok" for r in report.values())
    return fd.FraudDomainIndex(path)


def test_parse_target_normalizes_list_cells():
    assert fd.parse_target("www.Example.COM/") == ("example.com", "")
    assert fd.parse_target("?shopgroovy.top") == ("shopgroovy.top", "")
    assert fd.parse_target("help@rakutena-tw.shop") == ("rakutena-tw.shop", "")
    assert fd.parse_target("https://dl.x.com:19865/AbC") == ("dl.x.com", "/abc")
    assert fd.parse_target("不是網址") is None


def test_shared_and_protected_hosts_never_match_by_host():
    assert fd.classify("play.google.com", "") is None
    assert fd.classify("play.google.com", "/store?id=x") == ("path", "play.google.com", "/store?id=x")
    assert fd.classify("cloudfront.net", "") is None
    assert fd.classify("d1.cloudfront.net", "/x") == ("host", "d1.cloudfront.net", "")
    assert fd.classify("fake.gov.tw", "") is None


def test_lookup_matches_host_subdomain_and_path(index):
    hit = index.lookup("https://login.saxotader.top/x")
    assert hit["status"] == "listed"
    assert hit["matches"][0]["matched"] == "saxotader.top"
    assert hit["matches"][0]["last_seen"] == "2025-12"
    assert hit["matches"][0]["first_seen"] == "2025-11"
    assert "不是對個人的犯罪認定" in hit["notice"]
    assert index.lookup("newebpay55.democrat")["matches"][0]["source"] == "moda_twnic"
    assert index.lookup("rakutena-tw.shop")["status"] == "listed"
    app = index.lookup("app.100exbtc.top")["matches"]
    assert app[0]["reports"] == 5  # path entries on an ordinary host count for the host
    assert index.lookup("https://play.google.com/store/apps/details?id=com.bad.app")["status"] == "listed"
    for clean in ("play.google.com", "https://play.google.com/store/apps/details?id=com.ok",
                  "100exbtc.top", "saxotader.top.example.net", "cloudfront.net", "www.gov.tw"):
        assert index.lookup(clean)["status"] == "not_listed", clean


def test_lookup_without_synced_file_is_unavailable(tmp_path):
    result = fd.FraudDomainIndex(tmp_path / "missing.sqlite3").lookup("saxotader.top")
    assert result["status"] == "unavailable"
    assert fd.FraudDomainIndex(None).lookup("a.com")["status"] == "unavailable"


def test_failed_or_shrunken_source_keeps_previous_rows(tmp_path):
    path = tmp_path / "fraud.sqlite3"
    fd.sync(path, client=transport())
    report = fd.sync(path, client=transport(fail={"moda_twnic"}))
    assert report["moda_twnic"]["status"] == "failed"
    assert report["moda_twnic"]["kept_entries"] == 2
    index = fd.FraudDomainIndex(path)
    assert index.lookup("newebpay55.democrat")["status"] == "listed"
    shrunk = "﻿民國年月,網域,網站性質,法律依據,聲請單位\n11412,only.top,x,y,z\n"
    report = fd.sync(path, client=transport(blocked=shrunk))
    assert report["npa_blocked"]["status"] == "failed"
    assert index.lookup("saxotader.top")["status"] == "listed"
    with sqlite3.connect(path) as c:
        assert c.execute("SELECT status FROM sources WHERE id='npa_blocked'").fetchone()[0] == "stale"
    assert not list(tmp_path.glob(".*.tmp"))


def test_extract_domains_handles_obfuscation_and_skips_noise():
    text = "加LINE後到 saxotader點top 或 abc[.]com、Bad dot Net；寄 a@mail.shop；跑 app.py、Node.js"
    assert fd.extract_domains(text) == ["saxotader.top", "abc.com", "bad.net"]
    assert fd.extract_domains("看 https://x.com/abc.top 就好") == []
    assert fd.extract_domains("ｓａｘｏｔａｄｅｒ．ｔｏｐ") == ["saxotader.top"]


def test_model_domains_must_exist_in_text():
    text = "請上 saxotader 點 top 註冊"
    assert fd.validate_domains(["saxotader.top", "invented.com", "x@saxotader.top", 3], text) == [
        "saxotader.top"
    ]
    assert fd.validate_domains("saxotader.top", text) == []


def llm_client(model_output, link_calls):
    def respond(request):
        if "gopluslabs" in str(request.url):
            link_calls.append(request.url.params["url"])
            return httpx.Response(200, json={"code": 1, "result": {"phishing_site": 0}})
        if request.url.path.endswith("/chat/completions"):
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(model_output)}}]})
        return httpx.Response(503)

    return httpx.Client(transport=httpx.MockTransport(respond))


def test_bare_domain_in_post_is_listed_and_raises_level(index):
    calls = []
    output = {"summary": "對方要求到外部平台註冊", "signals": [], "domains": ["fresh.top"]}
    engine = PublicIntelligence(
        {"AGICTO_API_KEY": "t", "AGICTO_CHAT_MODEL": "t", "FRAUD_DOMAINS_DB_PATH": str(index.path)},
        client=llm_client(output, calls),
    )
    result = engine.analyze("老師說到 saxotader點top 註冊就能出金，另一個是 fresh點top")
    rows = {link["url"]: link for link in result["links"]}
    listed = rows["https://saxotader.top/"]
    assert listed["detected_from"] == "text"
    assert listed["tw_lists"]["status"] == "listed"
    assert result["level"] == "high"
    assert calls == ["https://saxotader.top/", "https://fresh.top/"]
    assert rows["https://fresh.top/"]["tw_lists"]["status"] == "not_listed"


def test_model_only_domain_is_checked_locally_without_vendor(index):
    calls = []
    output = {"summary": "外部平台", "signals": [], "domains": ["newebpay55.democrat"]}
    engine = PublicIntelligence(
        {"AGICTO_API_KEY": "t", "AGICTO_CHAT_MODEL": "t", "FRAUD_DOMAINS_DB_PATH": str(index.path)},
        client=llm_client(output, calls),
    )
    result = engine.analyze("繳費網址是 newebpay55 點 民主 democrat 那個")
    row = next(link for link in result["links"] if link["url"] == "newebpay55.democrat")
    assert row["provider"] == fd.PROVIDER
    assert row["status"] == "flagged"
    assert row["detected_from"] == "model"
    assert calls == []
    assert result["level"] == "high"


def test_unsynced_list_is_reported_as_gap(tmp_path):
    calls = []
    output = {"summary": "外部平台", "signals": [], "domains": []}
    engine = PublicIntelligence(
        {"AGICTO_API_KEY": "t", "AGICTO_CHAT_MODEL": "t",
         "FRAUD_DOMAINS_DB_PATH": str(tmp_path / "none.sqlite3")},
        client=llm_client(output, calls),
    )
    result = engine.analyze("a點top b點top c點top d點top 都是平台")
    assert len(calls) == 3
    assert "涉詐網址清單尚未同步" in " ".join(result["data_gaps"])
    assert all(link["tw_lists"]["status"] == "unavailable" for link in result["links"])


def test_account_lookup_url_reports_tw_list(index):
    calls = []
    engine = PublicIntelligence({"FRAUD_DOMAINS_DB_PATH": str(index.path)}, client=llm_client({}, calls))

    class Community:
        def lookup(self, entity):
            return {"reports": {"count": 0}}

    result = entity_lookup({"type": "url", "value": "https://saxotader.top/"}, engine, Community())
    assert result["url_risk"]["status"] == "flagged"
    assert result["url_risk"]["tw_lists"]["status"] == "listed"
    assert any("165 遭停止解析涉詐網站" in r for r in result["url_risk"]["reasons"])
