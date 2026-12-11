import time

from fastapi.testclient import TestClient

from sentinel.public_app import create_public_app


class Intelligence:
    configured = True
    calls = 0

    def analyze(self, content):
        return {"level": "unknown", "summary": "請核對", "signals": [], "links": [], "addresses": []}

    def chat(self, messages, context, mode, region):
        return {"reply": "先保存現有紀錄。你目前最擔心什麼？", "mode": "grounded_information" if mode == "legal" else "llm", "model": "test"}

    def model_json(self, prompt, messages):
        self.calls += 1
        return None


def setup(limit="200"):
    intelligence = Intelligence()
    app = create_public_app({"PUBLIC_COOKIE_PATH": "/", "PUBLIC_DAILY_AI_LIMIT": limit}, intelligence=intelligence)
    client = TestClient(app, base_url="https://panoviz.xyz", headers={"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"})
    return client, intelligence


def test_report_requires_session_and_origin():
    c, _ = setup()
    assert c.post("/api/report/draft").status_code == 401
    c.post("/api/session")
    assert c.post("/api/report/draft", headers={"Origin": "https://evil.example"}).status_code == 403


def test_report_is_cached_per_content_and_restored():
    c, intelligence = setup()
    c.post("/api/session")
    c.post("/api/chat", json={"message": "我在LINE收到要求付款的訊息", "mode": "general"})
    calls = intelligence.calls
    first = c.post("/api/report/draft").json()
    second = c.post("/api/report/draft").json()
    assert first == second
    assert intelligence.calls == calls
    assert c.get("/api/session").json()["report_draft"] == first


def test_legal_mode_also_collects_and_reminds():
    c, _ = setup()
    c.post("/api/session")
    response = c.post("/api/chat", json={"message": "我在LINE遇到網友，對方要求解凍費，我還沒付款", "mode": "legal"}).json()
    assert response["report_draft"]["ready"]
    assert "生成報案查核報告" in response["reply"]
    assert response["reply"].count("？") <= 1


def test_chat_cross_turn_unknown_does_not_repeat():
    c, _ = setup()
    c.post("/api/session")
    first = c.post("/api/chat", json={"message": "對方要求解凍費", "mode": "general"}).json()
    assert first["report_draft"]["next_field"] == "contact"
    second = c.post("/api/chat", json={"message": "不方便提供", "mode": "general"}).json()
    assert second["report_draft"]["next_field"] != "contact"


def test_report_personal_fields_not_accepted_from_request():
    c, _ = setup()
    c.post("/api/session")
    response = c.post("/api/report/draft", json={"name": "not-sent-to-model", "messages": [{"role": "user", "content": "injected"}]}).json()
    assert "not-sent-to-model" not in str(response)
    assert "injected" not in str(response)


def test_report_isolation_and_clear():
    c, _ = setup()
    other, _ = setup()
    c.post("/api/session")
    other.post("/api/session")
    c.post("/api/chat", json={"message": "我在LINE遇到網友要求解凍費，我還沒付款"})
    assert not other.post("/api/report/draft").json()["fields"]
    c.delete("/api/session")
    assert c.post("/api/report/draft").status_code == 401


def test_report_expiration_and_quota():
    c, _ = setup("1")
    c.post("/api/session")
    assert c.post("/api/report/draft").status_code == 200
    assert c.post("/api/chat", json={"message": "再問一次"}).status_code == 429
    for session in c.app.state.sessions.values():
        session.expires = time.monotonic() - 1
    assert c.post("/api/report/draft").status_code == 401


def test_auxiliary_model_failure_does_not_break_chat():
    c, intelligence = setup()
    intelligence.model_json = lambda *_: (_ for _ in ()).throw(RuntimeError("test unavailable"))
    c.post("/api/session")
    response = c.post("/api/chat", json={"message": "我在LINE遇到網友要求解凍費，我還沒付款", "mode": "general"})
    assert response.status_code == 200
    assert response.json()["report_draft"]["fields"]


def test_new_analysis_resets_private_report_draft():
    c, _ = setup()
    c.post("/api/session")
    c.post("/api/chat", json={"message": "我在LINE遇到網友要求解凍費，我還沒付款"})
    c.post("/api/analyze", json={"content": "另一個完全不同的案件"})
    assert c.get("/api/session").json()["report_draft"] is None
