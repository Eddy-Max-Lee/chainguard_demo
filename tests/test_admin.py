import time

import pytest
from fastapi.testclient import TestClient

from sentinel.intelligence_store import IntelligenceStore
from sentinel.public_app import create_public_app


@pytest.fixture
def admin(tmp_path):
    store = IntelligenceStore(tmp_path / "intelligence.db")

    class Intelligence:
        configured = True

        def analyze(self, content):
            result = {
                "level": "high",
                "summary": "請先查證",
                "signals": [],
                "links": [],
                "addresses": [],
            }
            store.observe("post", "manual", "manual", detail={"content": content, **result})
            return result

    intelligence = Intelligence()
    intelligence.store = store
    for author in ["alice", "bob"]:
        source = {
            "platform": "threads",
            "username": author,
            "post_id": author,
            "permalink": f"https://www.threads.net/@{author}/post/{author}",
        }
        store.observe(
            "post", author, author, source, "high", detail={"content": "保證收益", "level": "high"}
        )
        store.observe("url", "https://invest.example/pay", author, source, "flagged")
    store.put(
        "post",
        "alice",
        {
            "level": "high",
            "summary": "歷史證據",
            "links": [{"url": "https://invest.example/pay", "status": "unavailable"}],
        },
        900,
    )
    app = create_public_app(
        {
            "ANALYSIS_DB_PATH": str(store.path),
            "COMMUNITY_DB_PATH": str(tmp_path / "community.db"),
            "HANDOFF_DB_PATH": str(tmp_path / "handoffs.db"),
            "PUBLIC_COOKIE_PATH": "/",
        },
        intelligence=intelligence,
    )
    with TestClient(
        app,
        base_url="https://panoviz.xyz",
        headers={"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"},
    ) as client:
        yield client, app


def login(client):
    return client.post("/api/admin/login", json={"password": "ntpu_12"})


def test_admin_login_protects_all_data_and_logout_revokes_session(admin):
    client, app = admin
    for path in [
        "/api/admin/session",
        "/api/admin/tasks",
        "/api/admin/graph",
        "/api/admin/tasks/alice",
        "/api/admin/records",
    ]:
        assert client.get(path).status_code == 401
    assert client.post("/api/admin/analyze", json={"content": "測試查核內容"}).status_code == 401
    assert client.post("/api/admin/login", json={"password": "wrong"}).status_code == 401
    response = login(client)
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "Secure" in response.headers["set-cookie"]
    assert "SameSite=strict" in response.headers["set-cookie"]
    token = client.cookies.get("cg_admin")
    assert client.get("/api/admin/session").status_code == 200
    assert client.post("/api/admin/logout").status_code == 200
    client.cookies.set("cg_admin", token)
    assert client.get("/api/admin/tasks").status_code == 401


def test_admin_reads_real_tasks_evidence_graph_and_runs_analysis(admin):
    client, _ = admin
    login(client)
    tasks = client.get("/api/admin/tasks").json()
    assert {t["value"] for t in tasks["tasks"]} == {"alice", "bob"}
    assert tasks["stats"]["high"] == 2
    assert tasks["stats"]["error"] == 1
    assert (
        client.get("/api/admin/tasks", params={"query": "alice"}).json()["tasks"][0]["value"]
        == "alice"
    )
    assert len(client.get("/api/admin/tasks", params={"status": "error"}).json()["tasks"]) == 1
    detail = client.get("/api/admin/tasks/alice").json()
    assert detail["result"]["summary"] == "歷史證據"
    assert detail["sources"][0]["source"]["username"] == "alice"
    graph = client.get("/api/admin/graph", params={"shared_only": True}).json()
    assert graph["stats"]["accounts"] == 2
    assert graph["stats"]["shared_indicators"] >= 1
    assert client.get("/api/admin/records").json()["stats"]["counts"]["url"] == 1
    assert (
        client.post("/api/admin/analyze", json={"content": "這是人工查核內容"}).json()["level"]
        == "high"
    )
    assert client.get("/api/admin/tasks/manual").status_code == 200
    assert client.get("/api/admin/tasks/missing").status_code == 404


def test_admin_csrf_expiration_throttle_and_assets(admin):
    client, app = admin
    assert login(client).status_code == 200
    assert (
        client.post("/api/admin/logout", headers={"Origin": "https://evil.example"}).status_code
        == 403
    )
    for value in app.state.admin_sessions.values():
        value["expires"] = time.monotonic() - 1
    assert client.get("/api/admin/tasks").status_code == 401
    for _ in range(9):
        assert client.post("/api/admin/login", json={"password": "bad"}).status_code == 401
    assert login(client).status_code == 429
    for path in ["/admin", "/admin/", "/admin-assets/admin.js", "/admin-assets/admin.css"]:
        response = client.get(path)
        assert response.status_code == 200
        assert "ntpu_12" not in response.text
    assert client.get("/admin-assets/../.env").status_code == 404
    assert client.get("/api/intelligence/records").status_code == 404


def test_failed_analysis_snapshot_survives_without_a_reusable_cache(admin):
    from sentinel.public_intelligence import PublicIntelligence

    client, app = admin
    registry = app.state.intelligence.store
    engine = PublicIntelligence({}, store=registry)
    result = {
        "level": "high",
        "summary": "工具未完成，請人工查證",
        "links": [{"url": "https://unavailable.example/", "status": "unavailable"}],
        "addresses": [],
        "fact_check": {"status": "unavailable"},
    }
    engine._record_analysis("failed-no-cache", "公開貼文證據", result, {})
    assert registry.get("post", "failed-no-cache") is None
    login(client)
    task = client.get("/api/admin/tasks/failed-no-cache").json()
    assert task["execution_status"] == "error"
    assert task["result"] == result
    assert task["content"] == "公開貼文證據"


@pytest.mark.parametrize("status", ["rate_limited", "forbidden", "payment_required", "blocked"])
def test_provider_refusals_are_visible_as_execution_errors(status):
    from sentinel.admin import execution_status

    assert execution_status({"fact_check": {"status": status}}) == "error"


def test_graph_task_search_can_find_records_beyond_recent_200_and_source_only(admin):
    client, app = admin
    registry = app.state.intelligence.store
    registry.observe(
        "post",
        "old-source-key",
        "old-source-key",
        {"platform": "threads", "username": "public-source-only"},
        detail={"content": "公開貼文"},
    )
    for number in range(201):
        registry.observe("post", f"new-{number}", f"new-{number}", detail={"content": "近期紀錄"})
    login(client)
    assert len(client.get("/api/admin/tasks", params={"query": "alice"}).json()["tasks"]) == 1
    rows = client.get("/api/admin/tasks", params={"query": "public-source-only"}).json()["tasks"]
    assert [r["value"] for r in rows] == ["old-source-key"]
