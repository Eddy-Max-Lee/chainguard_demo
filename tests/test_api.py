from fastapi.testclient import TestClient

from sentinel.main import create_app


def client(tmp_path):
    return TestClient(create_app(tmp_path))


def test_demo_normal_risky_care_review_and_report(tmp_path):
    with client(tmp_path) as c:
        normal = c.post("/api/cases/demo", json={"scenario": "normal"}).json()
        assert normal["risk"]["level"] == "low"
        risky = c.post("/api/cases/demo", json={"scenario": "suspicious"}).json()
        assert risky["risk"]["level"] == "high"
        case_id = risky["id"]
        care = c.post(
            f"/api/cases/{case_id}/care",
            json={"message": "網路投資老師說保證獲利，叫我先繳稅才能出金"},
        ).json()
        assert "advance_fee" in care["risk"]["signals"]
        reviewed = c.post(
            f"/api/cases/{case_id}/review",
            json={
                "action": "hold",
                "reviewer": "demo-analyst",
                "reason": "使用者提及出金前繳費，暫緩模擬出金",
            },
        ).json()
        assert reviewed["status"] == "held"
        assert c.post(f"/api/cases/{case_id}/care", json={"message": "hi"}).status_code == 409
        report = c.get(f"/api/cases/{case_id}/report").json()
        assert c.post("/api/audit/verify", json=report).json()["valid"]
        tamper = c.post(f"/api/cases/{case_id}/tamper-test").json()
        assert tamper["original_valid"] is True
        assert tamper["tampered_valid"] is False
        assert c.get(f"/api/cases/{case_id}/report").json() == report


def test_validation_not_found_and_cannot_repeat_review(tmp_path):
    with client(tmp_path) as c:
        assert c.post("/api/cases", json={"amount": "-1", "address": "oops"}).status_code == 422
        assert c.get("/api/cases/missing").status_code == 404
        case = c.post("/api/cases/demo", json={"scenario": "normal"}).json()
        url = f"/api/cases/{case['id']}/review"
        assert (
            c.post(
                url, json={"action": "approve", "reviewer": "test", "reason": "已核對模擬資料"}
            ).status_code
            == 200
        )
        assert (
            c.post(url, json={"action": "hold", "reviewer": "test", "reason": "repeat"}).status_code
            == 409
        )


def test_health_never_leaks_secrets_and_same_origin_guard(tmp_path):
    with client(tmp_path) as c:
        data = c.get("/api/health").json()
        assert "secret" not in str(data).lower()
        assert (
            c.post(
                "/api/cases/demo",
                json={"scenario": "normal"},
                headers={"Origin": "https://evil.example"},
            ).status_code
            == 403
        )
        assert c.get("/.env").status_code == 404


def test_human_escalation_cannot_be_downgraded_by_care(tmp_path):
    with client(tmp_path) as c:
        case = c.post("/api/cases/demo", json={"scenario": "normal"}).json()
        url = f"/api/cases/{case['id']}"
        c.post(
            url + "/review",
            json={"action": "escalate", "reviewer": "test", "reason": "轉交主管確認"},
        )
        result = c.post(url + "/care", json={"message": "這是我自己的錢包"}).json()
        assert result["status"] == "manual_review"


def test_live_api_preserves_evidence_and_unknown_requires_review(tmp_path, monkeypatch):
    app = create_app(tmp_path)
    monkeypatch.setattr(
        app.state.goplus,
        "lookup",
        lambda address: {
            "provider": "GoPlus",
            "mode": "live",
            "status": "unavailable",
            "flags": [],
            "error": "test provider unavailable",
        },
    )
    monkeypatch.setattr(
        app.state.chain,
        "lookup",
        lambda address: {"provider": "BNB JSON-RPC", "mode": "live", "status": "unavailable"},
    )
    with TestClient(app) as c:
        result = c.post("/api/cases", json={"amount": "5000", "address": "0x" + "1" * 40})
        assert result.status_code == 201
        case = result.json()
        assert case["status"] == "manual_review"
        assert len(case["risk"]["data_gaps"]) == 2
        report = c.get(f"/api/cases/{case['id']}/report").json()
        calls = [e["payload"]["tool"] for e in report["events"] if e["kind"] == "tool_call"]
        assert calls == ["address_security", "bnb_rpc_read"]
        assert c.post("/api/audit/verify", json=report).json()["valid"]


def test_host_and_request_size_limits(tmp_path):
    with client(tmp_path) as c:
        assert c.get("/api/health", headers={"Host": "evil.example"}).status_code == 400
        assert c.post("/api/audit/verify", content="x" * 512001).status_code == 413


def test_local_intelligence_registry_filters_and_stays_private(tmp_path):
    class Registry:
        def stats(self):
            return {
                "counts": {"post": 1, "account": 1, "wallet": 1, "url": 1},
                "records": 4,
                "cache_hits": 2,
            }

        def list_records(self, kind=None, query="", limit=50):
            rows = [
                {
                    "kind": "post",
                    "value": "虛構示範原文",
                    "status": "high",
                    "last_checked": 1,
                    "hit_count": 2,
                },
                {
                    "kind": "wallet",
                    "value": "0x" + "a" * 40,
                    "status": "ok",
                    "last_checked": 1,
                    "hit_count": 1,
                },
            ]
            return [r for r in rows if (not kind or r["kind"] == kind) and query in r["value"]][
                :limit
            ]

    app = create_app(tmp_path, intelligence_store=Registry())
    with TestClient(app) as c:
        r = c.get("/api/intelligence/records", params={"kind": "wallet", "query": "0x"})
        assert r.status_code == 200
        assert len(r.json()["records"]) == 1
        assert r.json()["stats"]["cache_hits"] == 2
        assert c.get("/api/intelligence/records", params={"kind": "invalid"}).status_code == 422
        assert c.get("/api/intelligence/records", params={"limit": 1000}).status_code == 422
    with TestClient(app, client=("203.0.113.6", 1234)) as external:
        assert external.get("/api/intelligence/records").status_code == 403


def test_local_network_graph_exposes_shared_evidence_only_locally(tmp_path):
    from sentinel.intelligence_store import IntelligenceStore

    store = IntelligenceStore(tmp_path / "graph.sqlite3")
    wallet = "0x" + "a" * 40
    for name in ["alpha", "beta"]:
        source = {
            "platform": "threads",
            "username": name,
            "post_id": name + "1",
            "permalink": "https://www.threads.com/@" + name + "/post/ABC" + name,
        }
        store.observe(
            "post",
            "post-" + name,
            "post-" + name,
            source,
            "high",
            detail={"content": "虛構查核原文"},
        )
        store.observe("account", "@" + name, "post-" + name, source)
        store.observe("wallet", wallet, "post-" + name, source, "ok")
    store.put(
        "wallet",
        wallet,
        {"address": wallet, "status": "ok", "flags": ["phishing_activities"]},
        900,
        scope="goplus:56:evm",
    )
    app = create_app(tmp_path / "app", intelligence_store=store)
    with TestClient(app) as c:
        r = c.get("/api/intelligence/graph")
        assert r.status_code == 200
        graph = r.json()
        assert graph["stats"]["accounts"] == 2
        assert any(cluster["account_count"] == 2 for cluster in graph["clusters"])
        assert all(edge["evidence"] for edge in graph["edges"])
        assert c.get("/api/intelligence/graph", params={"limit": 1000}).status_code == 422
    with TestClient(app, client=("203.0.113.6", 1234)) as external:
        assert external.get("/api/intelligence/graph").status_code == 403
