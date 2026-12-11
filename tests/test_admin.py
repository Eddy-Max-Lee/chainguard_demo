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


def submit_community_report(client):
    client.post("/api/session")
    data = client.post("/api/analyze", json={"content": "保證獲利 LINE ID: admin_teacher"}).json()
    result = client.post("/api/report", json={"accounts": data["accounts"], "case_id": data["case_id"]})
    assert result.status_code == 200
    return data


def test_admin_community_reads_public_reports_from_same_store(admin):
    client, app = admin
    data = submit_community_report(client)
    login(client)
    rows = client.get("/api/admin/community/items").json()["reports"]
    assert len(rows) == 1
    assert rows[0]["case_id"] == data["case_id"]
    assert rows[0]["entity"] == {"type": "line", "value": "admin_teacher"}
    assert "reporter_hash" not in rows[0]
    assert app.state.community.list_items()["reports"] == rows


def test_admin_community_requires_login_for_list_and_review(admin):
    client, _ = admin
    assert client.get("/api/admin/community/items").status_code == 401
    assert client.post("/api/admin/community/review", json={"kind": "report", "id": "x", "decision": "upheld", "note": "已查證"}).status_code == 401


def test_admin_community_review_preserved_on_reopen(admin):
    from sentinel.community import CommunityStore

    client, app = admin
    submit_community_report(client)
    login(client)
    row = client.get("/api/admin/community/items").json()["reports"][0]
    body = {"kind": "report", "id": row["id"], "decision": "dismissed", "note": "已核對原始證據"}
    assert client.post("/api/admin/community/review", json=body).status_code == 200
    reopened = CommunityStore(app.state.community.path)
    saved = reopened.list_items()["reports"][0]
    assert saved["status"] == "dismissed" and saved["note"] == body["note"]
    assert saved["reviewed_at"]


def test_admin_community_rejects_csrf_invalid_decision_and_blank_reason(admin):
    client, app = admin
    submit_community_report(client)
    login(client)
    row = app.state.community.list_items()["reports"][0]
    body = {"kind": "report", "id": row["id"], "decision": "upheld", "note": "已核對證據"}
    assert client.post("/api/admin/community/review", json=body, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/admin/community/review", json={**body, "decision": "accepted"}).status_code == 422
    assert client.post("/api/admin/community/review", json={**body, "note": "   "}).status_code == 422
    assert app.state.community.list_items()["reports"][0]["status"] == "pending"
    assert client.post("/api/admin/community/review", json={**body, "id": "missing"}).status_code == 404


def test_admin_community_empty_and_storage_failures_are_distinct(admin, monkeypatch):
    import sqlite3

    client, app = admin
    login(client)
    assert client.get("/api/admin/community/items").json() == {"reports": [], "appeals": []}

    def failed(*args, **kwargs):
        raise sqlite3.OperationalError("synthetic failure")

    monkeypatch.setattr(app.state.community, "list_items", failed)
    assert client.get("/api/admin/community/items").status_code == 503
    monkeypatch.setattr(app.state.community, "review", failed)
    assert client.post("/api/admin/community/review", json={"kind": "report", "id": "x", "decision": "upheld", "note": "核對證據"}).status_code == 503


def test_admin_community_appeal_review_and_limit(admin):
    from sentinel.community import normalize_entity

    client, app = admin
    app.state.community.appeal(normalize_entity("@owner"), "請核對帳號身分", "")
    login(client)
    row = client.get("/api/admin/community/items").json()["appeals"][0]
    assert client.post("/api/admin/community/review", json={"kind": "appeal", "id": row["id"], "decision": "accepted", "note": "已核對所有權"}).status_code == 200
    assert app.state.community.lookup(normalize_entity("@owner"))["moderation"]["suppressed"]
    assert client.get("/api/admin/community/items?limit=501").status_code == 422
