from sentinel.execution_trace import build_execution_trace


def test_modalities_entities_and_exact_provider_routes_converge():
    result = {
        "input_evidence": {
            "submitted_text": "請查這間公司",
            "images": [
                {"status": "completed", "text": "圖片中的投資邀約", "engine": "Vision model"}
            ],
        },
        "analyzed_text": "文字與圖片整合內容",
        "mode": "llm",
        "model": "model-v1",
        "links": [
            {
                "url": "https://risk.example/pay",
                "status": "flagged",
                "provider": "GoPlus",
                "tw_lists": {"status": "listed", "provider": "165"},
            },
            {"url": "https://other.example", "status": "unavailable", "provider": "GoPlus"},
        ],
        "addresses": [
            {
                "address": "0x" + "a" * 40,
                "kind": "evm",
                "status": "ok",
                "provider": "GoPlus",
                "flags": ["phishing"],
            }
        ],
        "named_entities": [
            {"id": "e1", "name": "甲公司", "mention": "甲公司"},
            {"id": "e2", "name": "乙公司", "mention": "乙公司"},
        ],
        "search_check": {
            "status": "completed",
            "provider": "Tavily",
            "queries": [{"entity_id": "e1", "query": "甲公司 詐騙", "status": "ok"}],
            "sources": [{"id": "s1", "entity_ids": ["e1"], "title": "甲公司證據"}],
            "findings": [{"entity_id": "e1", "source_ids": ["s1"], "summary": "尚待核對"}],
        },
        "account_entities": [{"id": "a1", "handle": "alice", "platform": "threads"}],
        "account_check": {
            "status": "completed",
            "queries": [{"account_ids": ["a1"], "query": "alice", "status": "ok"}],
            "sources": [],
            "assessments": [],
        },
        "signals": [{"name": "guaranteed_returns", "label": "保證收益", "quote": "穩賺"}],
        "fact_check": {"status": "rate_limited"},
        "level": "high",
        "final_summary": "暫停付款",
    }
    trace = build_execution_trace({"value": "case", "content": "原文", "result": result})
    nodes = {n["id"]: n for n in trace["nodes"]}
    edges = {(e["source"], e["target"]) for e in trace["edges"]}
    assert {
        "input:text",
        "input:image:0",
        "image:read:0",
        "input:merged",
        "extraction",
        "integration",
        "output",
    } <= nodes.keys()
    assert ("input:image:0", "image:read:0") in edges
    assert ("image:read:0", "input:merged") in edges
    assert ("input:text", "input:merged") in edges
    assert nodes["entity:url:0"]["value"] == "https://risk.example/pay"
    assert ("entity:url:0", "check:url:0:goplus") in edges
    assert ("entity:url:0", "check:url:0:local") in edges
    assert ("entity:url:1", "check:url:0:goplus") not in edges
    assert nodes["check:url:1:goplus"]["status"] == "unavailable"
    assert ("entity:wallet:0", "check:wallet:0") in edges
    assert ("entity:name:0", "query:name:0") in edges
    assert ("entity:name:1", "query:name:0") not in edges
    assert ("entity:account:0", "query:account:0") in edges
    assert nodes["model:semantic"]["data"]["model"] == "model-v1"
    assert nodes["model:search"]["kind"] == "model"
    assert nodes["check:fact"]["status"] == "rate_limited"
    assert all(a in nodes and b in nodes for a, b in edges)
    assert all(nodes[a]["column"] < nodes[b]["column"] for a, b in edges)
    assert ("integration", "output") in edges


def test_legacy_observations_show_entities_without_inventing_provider_calls():
    trace = build_execution_trace(
        {"value": "old", "content": "歷史原文", "result": {}},
        [
            {
                "kind": "wallet",
                "value": "0x123",
                "status": "ok",
                "detail": {},
                "source": {"platform": "threads"},
            }
        ],
    )
    nodes = {n["id"]: n for n in trace["nodes"]}
    assert nodes["entity:wallet:0"]["value"] == "0x123"
    assert nodes["check:wallet:0"]["status"] == "not_recorded"
    assert "GoPlus" not in nodes["check:wallet:0"]["title"]
    assert nodes["integration"]["status"] == "not_recorded"
    assert "model:semantic" not in nodes
    assert "input:image:0" not in nodes


def test_unsupported_and_unqueried_entities_are_separate_leaves():
    trace = build_execution_trace(
        {
            "value": "case",
            "result": {
                "addresses": [
                    {"address": "x", "status": "unsupported", "kind": "solana"},
                    {"address": "y", "status": "not_checked", "kind": "evm"},
                ]
            },
        }
    )
    nodes = {n["id"]: n for n in trace["nodes"]}
    assert nodes["check:wallet:0"]["status"] == "unsupported"
    assert nodes["check:wallet:1"]["status"] == "not_checked"
    assert nodes["check:wallet:0"]["data"]["input"]["address"] == "x"


def test_admin_detail_includes_observed_legacy_entities_and_trace(tmp_path):
    from fastapi.testclient import TestClient

    from sentinel.intelligence_store import IntelligenceStore
    from sentinel.public_app import create_public_app
    from sentinel.public_intelligence import PublicIntelligence

    store = IntelligenceStore(tmp_path / "history.db")
    engine = PublicIntelligence({}, store=store)
    store.observe("post", "old-key", "old-key", detail={"content": "歷史原文"})
    store.observe("url", "https://old.example", "old-key", status="flagged")
    app = create_public_app(
        {
            "ANALYSIS_DB_PATH": str(store.path),
            "PUBLIC_COOKIE_PATH": "/",
            "COMMUNITY_DB_PATH": str(tmp_path / "community.db"),
            "HANDOFF_DB_PATH": str(tmp_path / "handoffs.db"),
        },
        intelligence=engine,
    )
    with TestClient(
        app,
        base_url="https://panoviz.xyz",
        headers={"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"},
    ) as client:
        client.post("/api/admin/login", json={"password": "ntpu_12"})
        response = client.get("/api/admin/tasks/old-key")
        assert response.status_code == 200
        nodes = {n["id"]: n for n in response.json()["trace"]["nodes"]}
        assert nodes["entity:url:0"]["value"] == "https://old.example"
        assert nodes["check:url:0:missing"]["status"] == "not_recorded"


def test_public_upload_provenance_is_saved_for_admin_without_image_bytes(tmp_path):
    from fastapi.testclient import TestClient

    from sentinel.intelligence_store import IntelligenceStore
    from sentinel.public_app import create_public_app
    from sentinel.public_intelligence import PublicIntelligence

    class OCR:
        available = True

        def read_data_url(self, value):
            return {"status": "completed", "text": "圖片中的高收益邀約", "engine": "Vision test"}

    store = IntelligenceStore(tmp_path / "image.db")
    engine = PublicIntelligence({}, store=store)
    app = create_public_app(
        {
            "ANALYSIS_DB_PATH": str(store.path),
            "PUBLIC_COOKIE_PATH": "/",
            "COMMUNITY_DB_PATH": str(tmp_path / "community.db"),
            "HANDOFF_DB_PATH": str(tmp_path / "handoffs.db"),
        },
        intelligence=engine,
        image_ocr=OCR(),
    )
    with TestClient(
        app,
        base_url="https://panoviz.xyz",
        headers={"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"},
    ) as client:
        client.post("/api/session")
        receipt = client.post(
            "/api/ocr", json={"image": "data:image/png;base64,AAAA", "consent": True}
        ).json()
        response = client.post(
            "/api/analyze", json={"content": "公開貼文文字", "ocr_id": receipt["ocr_id"]}
        )
        assert response.status_code == 200
        record = store.list_records("post")[0]
        assert record["analysis"]["input_evidence"]["submitted_text"] == "公開貼文文字"
        assert record["analysis"]["input_evidence"]["images"][0]["engine"] == "Vision test"
        assert "data:image" not in str(record)
        trace = build_execution_trace({"value": record["value"], "result": record["analysis"]})
        assert any(n["id"] == "input:image:0" for n in trace["nodes"])


def test_threads_images_are_preserved_individually_for_admin(tmp_path):
    from sentinel.handoffs import HandoffStore
    from sentinel.intelligence_store import IntelligenceStore
    from sentinel.public_intelligence import PublicIntelligence
    from sentinel.threads_bot import Bot, JobStore

    class Graph:
        def get(self, *args, **kwargs):
            return {
                "id": "post",
                "text": "公開貼文文字",
                "username": "alice",
                "media_type": "CAROUSEL_ALBUM",
                "children": {
                    "data": [
                        {
                            "media_type": "IMAGE",
                            "media_url": f"https://scontent.cdninstagram.com/{i}?private-signature=secret",
                        }
                        for i in range(2)
                    ]
                },
            }

    class OCR:
        engine = "Vision fixture"

        def read_url(self, url):
            return {
                "status": "completed",
                "text": "第一張圖片" if "/0?" in url else "第二張圖片",
                "engine": self.engine,
            }

    registry = IntelligenceStore(tmp_path / "intel.db")
    engine = PublicIntelligence({}, store=registry)
    bot = Bot(
        Graph(),
        engine,
        JobStore(tmp_path / "jobs.db", "bot"),
        "bot",
        handoffs=HandoffStore(tmp_path / "handoffs.db"),
        image_ocr=OCR(),
    )
    bot.analyze_original({"parent": "post"})
    record = registry.list_records("post")[0]
    assert record["analysis"]["ocr"]["attempted"] == 2
    images = record["analysis"]["input_evidence"]["images"]
    assert [i["text"] for i in images] == ["第一張圖片", "第二張圖片"]
    assert "private-signature" not in str(record)
    trace = build_execution_trace({"result": record["analysis"], "value": record["value"]})
    assert len([n for n in trace["nodes"] if n["kind"] == "image"]) == 2


def test_observed_canonical_urls_and_casefolded_wallets_are_not_duplicate_entities():
    trace = build_execution_trace(
        {
            "result": {
                "links": [{"url": "https://example.org", "status": "not_listed"}],
                "addresses": [{"address": "0x" + "A" * 40, "status": "ok"}],
            }
        },
        [
            {"kind": "url", "value": "https://example.org/", "detail": {}},
            {"kind": "wallet", "value": "0x" + "a" * 40, "detail": {}},
        ],
    )
    assert len([n for n in trace["nodes"] if n["kind"] == "entity"]) == 2


def test_final_summary_is_not_attributed_to_semantic_model_when_raw_output_missing():
    trace = build_execution_trace(
        {
            "result": {
                "mode": "llm",
                "model": "m",
                "summary": "規則改寫的結論",
                "signals": [{"name": "account_provenance"}],
            }
        }
    )
    model = next(n for n in trace["nodes"] if n["id"] == "model:semantic")
    assert "規則改寫的結論" not in str(model["data"]["output"])
    assert "account_provenance" not in str(model["data"]["output"])


def test_semantic_snapshot_precedes_rule_rewrites_and_is_saved(tmp_path):
    import httpx

    from sentinel.intelligence_store import IntelligenceStore
    from sentinel.public_intelligence import PublicIntelligence

    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "choices": [
                        {"message": {"content": '{"summary":"模型的原始摘要","signals":[]}'}}
                    ]
                },
            )
        )
    )
    store = IntelligenceStore(tmp_path / "model.db")
    engine = PublicIntelligence(
        {
            "AGICTO_API_KEY": "test",
            "AGICTO_CHAT_MODEL": "test",
            "FACT_CHECK_ENABLED": "false",
            "AI_SEARCH_ENABLED": "false",
        },
        client=client,
        store=store,
    )
    result = engine.analyze("這是一篇普通的公開分享文章")
    assert result["semantic_analysis"]["summary"] == "模型的原始摘要"
    assert result["summary"] != result["semantic_analysis"]["summary"]
    assert (
        store.list_records("post")[0]["analysis"]["semantic_analysis"]["summary"]
        == "模型的原始摘要"
    )


def test_threads_unattempted_and_inaccessible_image_slots_remain_branches(tmp_path):
    from sentinel.handoffs import HandoffStore
    from sentinel.intelligence_store import IntelligenceStore
    from sentinel.public_intelligence import PublicIntelligence
    from sentinel.threads_bot import Bot, JobStore

    class Graph:
        def get(self, *args, **kwargs):
            return {
                "id": "post",
                "text": "公開貼文文字",
                "media_type": "CAROUSEL_ALBUM",
                "children": {
                    "data": [
                        {
                            "media_type": "IMAGE",
                            **(
                                {"media_url": f"https://scontent.cdninstagram.com/{i}"}
                                if i != 1
                                else {}
                            ),
                        }
                        for i in range(5)
                    ]
                },
            }

    class OCR:
        def read_url(self, url):
            return {"status": "completed", "text": "圖片文字", "engine": "Vision test"}

    store = IntelligenceStore(tmp_path / "db")
    bot = Bot(
        Graph(),
        PublicIntelligence({}, store=store),
        JobStore(tmp_path / "jobs", "bot"),
        "bot",
        handoffs=HandoffStore(tmp_path / "handoffs"),
        image_ocr=OCR(),
    )
    result = bot.analyze_original({"parent": "post"})
    images = result["input_evidence"]["images"]
    assert [i["status"] for i in images] == [
        "completed",
        "unavailable",
        "completed",
        "completed",
        "not_checked",
    ]
    trace = build_execution_trace({"result": result})
    assert len([n for n in trace["nodes"] if n["kind"] == "image"]) == 5
