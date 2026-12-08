import json

import httpx
import pytest

from sentinel.entity_search import EntitySearch, validate_entities
from sentinel.handoffs import HandoffStore
from sentinel.intelligence_store import IntelligenceStore
from sentinel.public_intelligence import PublicIntelligence

TEXT = "請到星河交易所買 USDT；星河交易所要求先加入「星河收益計畫」。"


def entity(mention="星河交易所", kind="exchange"):
    return {
        "type": kind,
        "mention": mention,
        "canonical_name": mention,
        "quote": TEXT,
        "context_role": "原文宣稱是購幣平台",
    }


def test_entities_require_literal_grounding_and_reject_identifiers():
    items = [
        entity(),
        entity(),
        entity("不存在"),
        entity("USDT", "token"),
        entity("星河收益計畫", "campaign"),
        entity("0912345678", "person"),
        {**entity(), "quote": "假的證據"},
        entity("星河交易所", "unsupported"),
    ]
    result = validate_entities(items, TEXT)
    assert [e["mention"] for e in result] == ["星河交易所", "USDT", "星河收益計畫"]
    assert [e["id"] for e in result] == ["e1", "e2", "e3"]
    assert validate_entities(None, TEXT) == []
    assert (
        validate_entities([{**entity("台股", "exchange"), "quote": "台股盤前零股"}], "台股盤前零股")
        == []
    )
    assert (
        validate_entities([{**entity("加密貨幣", "product"), "quote": "玩加密貨幣"}], "玩加密貨幣")
        == []
    )
    assert validate_entities([entity("@private")], "@private " + TEXT) == []
    for value, context in [
        ("private_friend", "LINE ID: private_friend"),
        ("example.com", "官網 example.com"),
        ("TJRabPrwbZy45sbavfcjinPJC18kjpRTv8", "錢包 TJRabPrwbZy45sbavfcjinPJC18kjpRTv8"),
    ]:
        assert validate_entities([{**entity(value, "person"), "quote": context}], context) == []
    for value in ["聯絡 0912-345-678", "LINE 帳號 private_friend", "第一銀行帳號 1234 5678 9012"]:
        assert validate_entities([{**entity(value, "organization"), "quote": value}], value) == []


def test_search_bounded_sources_citations_and_success_cache(tmp_path):
    calls = []
    now = [1000]
    store = IntelligenceStore(tmp_path / "search.db", clock=lambda: now[0])

    def vendor(request):
        calls.append(json.loads(request.content))
        assert request.headers["Authorization"] == "Bearer test"
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "官方說明",
                        "url": "https://example.com/info",
                        "content": "星河交易所說明 平台0 平台1 平台2",
                    },
                    {"title": "內部", "url": "https://127.0.0.1/info", "content": "bad"},
                ]
            },
        )

    def model(prompt, messages):
        return {
            "findings": [
                {
                    "entity_id": "e1",
                    "summary": "搜尋摘要描述此平台，尚需確認。",
                    "source_ids": ["s1"],
                },
                {"entity_id": "e1", "summary": "虛構來源", "source_ids": ["s999"]},
            ]
        }

    search = EntitySearch(
        {"TAVILY_API_KEY": "test"}, httpx.Client(transport=httpx.MockTransport(vendor)), store
    )
    entities = validate_entities([entity()], TEXT)
    first = search.check(entities, model)
    assert first["status"] == "completed"
    assert len(first["sources"]) == 1
    assert len(first["findings"]) == 1
    assert first["sources"][0]["id"] == "s1"
    assert search.check(entities, model)["cache"]["hit"] is True
    assert len(calls) == 2
    now[0] += 901
    search.check(entities, model)
    assert len(calls) == 4
    many = [{**entity(), "id": "e" + str(i), "mention": "平台" + str(i)} for i in range(8)]
    before = len(calls)
    bounded = search.check(many, model)
    assert len(calls) - before == 3
    assert len(bounded["queries"]) == 3


@pytest.mark.parametrize(
    "code,status", [(401, "unauthorized"), (429, "rate_limited"), (500, "unavailable")]
)
def test_search_http_failures_are_explicit(code, status):
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(code)))
    result = EntitySearch({"TAVILY_API_KEY": "test"}, client).check(
        validate_entities([entity()], TEXT), lambda *a: None
    )
    assert result["status"] == status
    assert result["sources"] == []


def test_search_missing_disabled_empty_and_failed_synthesis():
    entities = validate_entities([entity()], TEXT)
    assert EntitySearch({}).check(entities, None)["status"] == "not_configured"
    assert (
        EntitySearch({"TAVILY_API_KEY": "x", "AI_SEARCH_ENABLED": "false"}).check(entities, None)[
            "status"
        ]
        == "disabled"
    )
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"results": []}))
    )
    assert (
        EntitySearch({"TAVILY_API_KEY": "x"}, client).check(entities, None)["status"]
        == "no_results"
    )
    assert EntitySearch({"TAVILY_API_KEY": "x"}, client).check([], None)["status"] == "no_entities"
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "來源",
                            "url": "https://example.com",
                            "content": "星河交易所有限摘要",
                        }
                    ]
                },
            )
        )
    )
    result = EntitySearch({"TAVILY_API_KEY": "x"}, client).check(entities, lambda *a: None)
    assert result["status"] == "sources_only"
    assert len(result["sources"]) == 1


def test_engine_preserves_entities_in_text_cache_and_search(tmp_path):
    calls = []

    def vendor(request):
        calls.append(str(request.url))
        if request.url.host == "api.tavily.com":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"title": "說明", "url": "https://example.com", "content": "星河交易所資訊"}
                    ]
                },
            )
        data = json.loads(request.content)
        if "findings" in data["messages"][0]["content"]:
            result = {
                "findings": [{"entity_id": "e1", "summary": "證據不足。", "source_ids": ["s1"]}]
            }
        else:
            result = {"summary": "需查證平台身分。", "signals": [], "named_entities": [entity()]}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(result)}}]})

    engine = PublicIntelligence(
        {"LLM_API_KEY": "test", "LLM_MODEL": "test", "TAVILY_API_KEY": "test"},
        httpx.Client(transport=httpx.MockTransport(vendor)),
        IntelligenceStore(tmp_path / "i.db"),
    )
    first = engine.analyze(TEXT)
    assert first["named_entities"][0]["mention"] == "星河交易所"
    assert first["search_check"]["status"] == "completed"
    second = engine.analyze(TEXT)
    assert second["named_entities"] == first["named_entities"]
    assert len([c for c in calls if "tavily" in c]) == 2
    assert second["search_check"]["cache"]["hit"] is True
    # Full-post caching must also preserve and label the older component evidence.
    engine.fact_checker.check = lambda text: {"status": "completed"}
    third = engine.analyze(TEXT)
    assert third["cache"]["expires_at"] == third["search_check"]["cache"]["expires_at"]
    fourth = engine.analyze(TEXT)
    assert fourth["cache"]["hit"] is True
    assert fourth["search_check"]["cache"]["hit"] is True
    assert fourth["search_check"]["checked_at"] == first["search_check"]["checked_at"]


def test_public_handoff_keeps_names_and_sources(tmp_path):
    store = HandoffStore(tmp_path / "handoff.db")
    analysis = {
        "named_entities": validate_entities([entity()], TEXT),
        "search_check": {
            "status": "completed",
            "sources": [{"id": "s1", "url": "https://example.com"}],
        },
        "analyzed_text": TEXT,
        "private_messages": ["never share"],
    }
    token = store.create(analysis)
    snapshot = store.get(token)
    assert snapshot["analysis"]["named_entities"] == analysis["named_entities"]
    assert snapshot["analysis"]["search_check"] == analysis["search_check"]
    assert "private_messages" not in snapshot["analysis"]


def test_full_cached_post_labels_search_as_historical(tmp_path):
    store = IntelligenceStore(tmp_path / "post.db")
    evidence = {
        "status": "completed",
        "checked_at": "2026-12-07T00:00:00+00:00",
        "cache": {"hit": False, "expires_at": "2026-12-07T00:15:00+00:00"},
    }
    store.put("post", "key", {"search_check": evidence}, 60)
    result = store.get("post", "key")
    assert result["search_check"]["cache"]["hit"] is True
    assert result["search_check"]["checked_at"] == evidence["checked_at"]


def test_same_url_preserves_each_query_snippet_and_entity_association():
    entities = [
        {"id": "e1", "type": "exchange", "mention": "甲交易所"},
        {"id": "e2", "type": "exchange", "mention": "乙交易所"},
    ]

    def vendor(request):
        query = json.loads(request.content)["query"]
        return httpx.Response(
            200,
            json={"results": [{"url": "https://example.com", "title": "彙整", "content": query}]},
        )

    client = httpx.Client(transport=httpx.MockTransport(vendor))
    result = EntitySearch({"TAVILY_API_KEY": "x"}, client).check(entities, None)
    assert len(result["sources"]) == 3
    assert result["sources"][0]["entity_ids"] == ["e1"]
    assert result["sources"][1]["entity_ids"] == ["e2"]


def test_unknown_exchange_search_keeps_name_and_filters_unrelated_results():
    calls = []

    def vendor(request):
        payload = json.loads(request.content)
        calls.append(payload)
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "上海交易所公告",
                        "url": "https://example.com/irrelevant",
                        "content": "一般公告",
                    },
                    {
                        "title": "Aegisfixpro withdrawal concerns",
                        "url": "https://example.com/relevant",
                        "content": "Aegisfixpro 出金問題",
                    },
                ]
            },
        )

    search = EntitySearch(
        {"TAVILY_API_KEY": "test"}, httpx.Client(transport=httpx.MockTransport(vendor))
    )
    entities = [{"id": "e1", "type": "exchange", "mention": "Aegisfixpro"}]
    result = search.check(entities, None)
    assert calls[0]["query"] == '"Aegisfixpro"'
    assert any("scam" in c["query"] for c in calls)
    assert all(c["exact_match"] is True for c in calls)
    assert len(result["sources"]) == 1
    assert result["sources"][0]["url"] == "https://example.com/relevant"
