import threading

import httpx
from fastapi.testclient import TestClient

from sentinel.intelligence_store import IntelligenceStore
from sentinel.public_app import create_public_app
from sentinel.public_intelligence import PublicIntelligence
from sentinel.runtime_trace import RuntimeStore


def test_running_model_is_visible_before_completion_and_reloads_from_database(tmp_path):
    started = threading.Event()
    release = threading.Event()

    def model(request):
        started.set()
        assert release.wait(8)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"summary":"請查證","signals":[],"named_entities":[{"type":"organization","mention":"甲公司","quote":"甲公司公開資訊"}]}'
                        }
                    }
                ]
            },
        )

    store = IntelligenceStore(tmp_path / "i.db")
    engine = PublicIntelligence(
        {"AGICTO_API_KEY": "x", "AGICTO_CHAT_MODEL": "model", "FACT_CHECK_ENABLED": "false"},
        store=store,
        client=httpx.Client(transport=httpx.MockTransport(model)),
    )
    results = []
    thread = threading.Thread(target=lambda: results.append(engine.analyze("甲公司公開資訊")))
    thread.start()
    try:
        assert started.wait(4)
        runtime = RuntimeStore(store)
        runs = runtime.list_recent()
        assert len(runs) == 1 and runs[0]["status"] == "running"
        ai = [n for n in runs[0]["trace"]["nodes"] if n["is_ai"]]
        assert len(ai) == 1 and ai[0]["status"] == "running"
        assert ai[0]["template_id"] == "ai-extract"
        assert "甲公司" in str(ai[0]["data"]["input"])
        reloaded = RuntimeStore(IntelligenceStore(store.path)).get(runs[0]["id"])
        assert reloaded["status"] == "running"
    finally:
        release.set()
        thread.join(10)
    assert results
    finished = runtime.get(runs[0]["id"])
    assert finished["status"] == "completed"
    assert any(n["kind"] == "entity" and n["value"] == "甲公司" for n in finished["trace"]["nodes"])
    assert all(n["status"] != "running" for n in finished["trace"]["nodes"])
    assert runtime.latest(finished["analysis_key"])["id"] == finished["id"]


def test_admin_starts_task_and_protects_live_events(tmp_path):
    store = IntelligenceStore(tmp_path / "i.db")
    engine = PublicIntelligence({"FACT_CHECK_ENABLED": "false"}, store=store)
    app = create_public_app(
        {
            "ANALYSIS_DB_PATH": str(store.path),
            "PUBLIC_COOKIE_PATH": "/",
            "COMMUNITY_DB_PATH": str(tmp_path / "c.db"),
            "HANDOFF_DB_PATH": str(tmp_path / "h.db"),
        },
        intelligence=engine,
    )
    with TestClient(
        app,
        base_url="https://panoviz.xyz",
        headers={"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"},
    ) as c:
        assert c.get("/api/admin/runs").status_code == 401
        assert c.post("/api/admin/tasks/start", json={"content": "公開資訊"}).status_code == 401
        c.post("/api/admin/login", json={"password": "ntpu_12"})
        response = c.post("/api/admin/tasks/start", json={"content": "公開分享資訊"})
        assert response.status_code == 202
        run = c.get("/api/admin/runs/" + response.json()["run_id"]).json()
        assert run["status"] == "completed"
        assert run["trace"]["runtime"] is True
        detail = c.get("/api/admin/tasks/" + run["analysis_key"]).json()
        assert detail["trace"]["runtime"] is True
        c.post("/api/admin/logout")
        assert c.get("/api/admin/runs/" + run["id"]).status_code == 401


def test_search_edges_use_structured_entity_ids_not_overlapping_strings(tmp_path):
    from sentinel.account_research import AccountResearch
    from sentinel.entity_search import EntitySearch
    from sentinel.runtime_trace import run_scope

    store = IntelligenceStore(tmp_path / "routes.db")
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"results": []}))
    )
    config = {"TAVILY_API_KEY": "test"}
    with run_scope(store, "alpha") as rec:
        rec.merge_input("alpha")
        organization = rec.entity("organization", "alpha")
        account = rec.entity("account", "alpha")
        EntitySearch(config, client, store).check(
            [
                {
                    "id": "e1",
                    "type": "organization",
                    "mention": "alpha",
                    "canonical_name": "alpha",
                    "quote": "alpha",
                }
            ],
            None,
        )
        AccountResearch(config, client, store).check(
            [{"id": "a1", "handle": "alpha", "platform": "threads", "role": "source_author"}], None
        )
    run = RuntimeStore(store).get(rec.id)
    for node in run["trace"]["nodes"]:
        if node["template_id"] in {"tool-account-0", "tool-organization-0"}:
            parents = {
                edge["source"] for edge in run["trace"]["edges"] if edge["target"] == node["id"]
            }
            assert parents == {account if node["template_id"] == "tool-account-0" else organization}


def test_uploaded_image_run_is_linked_into_the_analysis_runtime(tmp_path):
    from sentinel.inference_trace import finish_inference, start_inference
    from sentinel.runtime_trace import AI_ROUTE

    class OCR:
        available = True

        def read_data_url(self, value):
            token = AI_ROUTE.set("ai-vision")
            try:
                event = start_inference("vision-fixture", {"digest": "safe"})
                return {
                    "status": "completed",
                    "text": "圖片原文",
                    "engine": "vision-fixture",
                    "inference": finish_inference(event, "completed", {"text": "圖片原文"}),
                }
            finally:
                AI_ROUTE.reset(token)

    store = IntelligenceStore(tmp_path / "image.db")
    engine = PublicIntelligence({}, store=store)
    app = create_public_app(
        {
            "ANALYSIS_DB_PATH": str(store.path),
            "PUBLIC_COOKIE_PATH": "/",
            "COMMUNITY_DB_PATH": str(tmp_path / "c.db"),
            "HANDOFF_DB_PATH": str(tmp_path / "h.db"),
        },
        intelligence=engine,
        image_ocr=OCR(),
    )
    with TestClient(
        app,
        base_url="https://panoviz.xyz",
        headers={"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"},
    ) as c:
        c.post("/api/session")
        image = c.post(
            "/api/ocr", json={"image": "data:image/png;base64,AAAA", "consent": True}
        ).json()
        assert (
            c.post(
                "/api/analyze", json={"content": "公開文字", "ocr_id": image["ocr_id"]}
            ).status_code
            == 200
        )
        key = store.list_records("post")[0]["value"]
        run = RuntimeStore(store).latest(key)
        assert any(n["template_id"] == "input-images" for n in run["trace"]["nodes"])
        assert any(n["template_id"] == "ai-vision" and n["is_ai"] for n in run["trace"]["nodes"])
        assert any(
            n["data"].get("input_origin_run") == image["execution_run_id"]
            for n in run["trace"]["nodes"]
        )
        assert "data:image" not in str(run)


def test_source_author_rule_is_not_attributed_to_the_semantic_model(tmp_path):
    def vendor(request):
        if request.url.host in {'www.threads.com','www.threads.net'}:
            return httpx.Response(200,text='<meta property="og:description" content="公開貼文內容 @alice">',headers={'content-type':'text/html'})
        if request.url.host=='api.gopluslabs.io':
            return httpx.Response(200,json={'code':1,'result':{'phishing_site':'0'}})
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"summary":"請核對來源","signals":[]}'}}]},
        )

    store = IntelligenceStore(tmp_path / "author.db")
    engine = PublicIntelligence(
        {"AGICTO_API_KEY": "t", "AGICTO_CHAT_MODEL": "m"},
        client=httpx.Client(transport=httpx.MockTransport(vendor)),
        store=store,
    )
    engine.analyze('https://www.threads.net/@bob/post/ABC')
    run = RuntimeStore(store).list_recent()[0]
    node = next(n for n in run["trace"]["nodes"] if n["kind"] == "entity" and n["value"] == "bob")
    parents = {edge["source"] for edge in run["trace"]["edges"] if edge["target"] == node["id"]}
    templates = {n["id"]: n["template_id"] for n in run["trace"]["nodes"]}
    assert {templates[parent] for parent in parents} == {"tool-repost-0"}
