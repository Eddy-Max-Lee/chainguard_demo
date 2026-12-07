from fastapi.testclient import TestClient

from sentinel.public_app import create_public_app


class Intelligence:
    configured = True
    calls = 0

    def analyze(self, content):
        self.calls += 1
        return {"level": "high", "title": "有風險訊號", "summary": "先查證", "signals": [],
                "links": [], "addresses": [], "analyzed_text": content, "mode": "rules_fallback"}

    def _wallet_lookup(self, descriptor):
        return {"address": descriptor["address"], "status": "ok", "flags": ["phishing_activities"],
                "provider": "GoPlus", "chain_id": 56, "cache": {"hit": True, "checked_at": "2026-12-01T00:00:00+00:00"}}


def browser(tmp_path, intelligence=None):
    config = {"PUBLIC_COOKIE_PATH": "/", "COMMUNITY_DB_PATH": str(tmp_path / "community.sqlite3"),
              "HANDOFF_DB_PATH": str(tmp_path / "handoff.sqlite3"), "ANALYSIS_DB_PATH": str(tmp_path / "intelligence.sqlite3")}
    return TestClient(create_public_app(config, intelligence=intelligence or Intelligence()),
                      base_url="https://panoviz.xyz", headers={"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"})


def test_lookup_no_llm_honest_official_status_and_preserved_provider_time(tmp_path):
    intel = Intelligence()
    with browser(tmp_path, intel) as c:
        assert c.post("/api/lookup", json={"query": "@demo_account"}).status_code == 401
        c.post("/api/session")
        result = c.post("/api/lookup", json={"query": "0x" + "1" * 40})
        assert result.status_code == 200
        data = result.json()
        assert data["official"] == [] and data["official_status"] == "not_connected"
        assert data["chain_risk"]["score"] is None
        assert data["chain_risk"]["checked_at"] == "2026-12-01T00:00:00+00:00"
        assert "phishing_activities" in data["chain_risk"]["reasons"]
        assert intel.calls == 0


def test_report_server_case_binding_account_allowlist_and_dedup_after_clear(tmp_path):
    with browser(tmp_path) as c:
        c.post("/api/session")
        result = c.post("/api/analyze", json={"content": "保證獲利 LINE ID: demo_teacher"}).json()
        assert result.get("case_id")
        assert {"type": "line", "value": "demo_teacher"} in result["accounts"]
        body = {"accounts": [{"type": "line", "value": "demo_teacher"}], "case_id": result["case_id"], "level": "high"}
        assert c.post("/api/report", json={**body, "case_id": "forged"}).status_code == 409
        assert c.post("/api/report", json={**body, "accounts": [{"type": "line", "value": "unrelated"}]}).status_code == 422
        response = c.post("/api/report", json=body)
        assert response.status_code == 200 and response.json()["added"] == 1
        assert c.post("/api/report", json=body).json()["added"] == 0
        c.delete("/api/session")
        c.post("/api/session")
        other = c.post("/api/analyze", json={"content": "保證獲利 LINE ID: demo_teacher"}).json()
        assert c.post("/api/report", json={**body, "case_id": other["case_id"]}).json()["added"] == 0
        assert c.post("/api/report", json=body).status_code == 409


def test_level_cannot_be_forged_or_report_cross_session(tmp_path):
    class Medium(Intelligence):
        def analyze(self, content):
            return {**super().analyze(content), "level": "medium"}
    with browser(tmp_path, Medium()) as c:
        c.post("/api/session")
        data = c.post("/api/analyze", json={"content": "LINE ID: demo_teacher"}).json()
        response = c.post("/api/report", json={"accounts": data["accounts"], "case_id": data["case_id"], "level": "high"})
        assert response.status_code == 409


def test_appeal_ticket_status_private_and_no_email_promise(tmp_path):
    with browser(tmp_path) as c:
        c.post("/api/session")
        result = c.post("/api/appeal", json={"value": "demo_teacher", "type": "line", "text": "請復核這個帳號", "contact": "owner@example.com"})
        assert result.status_code == 200
        ticket = result.json()["ticket"]
        assert result.json()["status"] == "pending"
        assert "Email 回覆" not in result.json().get("notice", "")
        status = c.post("/api/appeal/status", json={"ticket": ticket}).json()
        assert status["status"] == "pending"
        assert "contact" not in status and "text" not in status and "value" not in status
        assert c.get("/api/community/items").status_code == 404


def test_google_fonts_policy_and_invalid_queries(tmp_path):
    with browser(tmp_path) as c:
        policy = c.get("/").headers["Content-Security-Policy"]
        assert "https://fonts.googleapis.com" in policy
        assert "font-src 'self' https://fonts.gstatic.com" in policy
        assert "script-src 'self'" in policy
        c.post("/api/session")
        assert c.post("/api/lookup", json={"query": "https://127.0.0.1/admin"}).status_code == 422
        assert c.post("/api/lookup", json={"query": "user1 user2"}).status_code == 422


def test_wallet_flag_header_contract_and_optional_appeal_contact(tmp_path):
    with browser(tmp_path) as c:
        c.post("/api/session")
        wallet = c.post("/api/lookup", json={"query": "0x" + "1" * 40}).json()
        assert wallet["chain_risk"]["flags"] == ["phishing_activities"]
        appeal = c.post("/api/appeal", json={"value": "demo_teacher", "type": "line", "text": "請核對原始貼文"})
        assert appeal.status_code == 200


def test_one_case_cannot_be_counted_twice_after_reporter_cookie_rotation(tmp_path):
    with browser(tmp_path) as c:
        c.post("/api/session")
        result = c.post("/api/analyze", json={"content": "保證獲利 LINE ID: demo_teacher"}).json()
        body = {"accounts": result["accounts"], "case_id": result["case_id"]}
        assert c.post("/api/report", json=body).json()["added"] == 1
        c.cookies.delete("__Secure-cg_reporter")
        c.post("/api/session")
        assert c.post("/api/report", json=body).json()["added"] == 0
