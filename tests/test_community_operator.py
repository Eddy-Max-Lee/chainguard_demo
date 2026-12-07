from fastapi.testclient import TestClient

from sentinel.main import create_app


def test_private_moderation_can_review_and_public_site_has_no_queue(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app) as c:
        store = app.state.community
        entity = {"type": "line", "value": "demo_teacher"}
        for identity in ["a", "b", "c"]:
            store.report([entity], identity, "server-case")
        ticket = store.appeal(entity, "請核對帳號所有權", "owner@example.com")
        response = c.get("/api/community/items")
        assert response.status_code == 200
        appeal = response.json()["appeals"][0]
        assert appeal["status"] == "pending"
        assert c.post("/api/community/review", json={"kind": "appeal", "id": appeal["id"], "decision": "accepted", "note": "已核對申訴證據"}, headers={"Origin": "http://testserver"}).status_code == 200
        assert store.appeal_status(ticket)["status"] == "accepted"
        assert store.lookup(entity)["reports"]["count"] == 0
        assert c.post("/api/community/review", json={"kind": "appeal", "id": appeal["id"], "decision": "rejected", "note": "test"}, headers={"Origin": "http://evil.example"}).status_code == 403
    with TestClient(app, client=("203.0.113.123", 40000)) as remote:
        assert remote.get("/api/community/items").status_code == 403
