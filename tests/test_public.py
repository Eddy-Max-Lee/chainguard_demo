import httpx
from fastapi.testclient import TestClient

from sentinel.public_app import create_public_app
from sentinel.public_intelligence import (
    LinkChecker,
    PublicIntelligence,
    safe_url,
    threads_description,
)


class FakeIntelligence:
    configured = True

    def analyze(self, content):
        return {
            "level": "high",
            "title": "有明顯風險訊號",
            "summary": "請先不要轉帳。",
            "signals": [{"label": "保證收益", "quote": "保證獲利"}],
            "links": [],
            "addresses": [],
            "mode": "llm",
            "model": "test",
            "content_status": "pasted_text",
        }

    def chat(self, messages, context, mode, region):
        return {
            "reply": "你不需要一個人承擔。可以先保留對話與轉帳紀錄；我們先處理眼前最急的一步。",
            "mode": "llm",
            "model": "test",
        }


def client(**kwargs):
    app = create_public_app({"PUBLIC_COOKIE_PATH": "/", **kwargs}, intelligence=FakeIntelligence())
    return TestClient(
        app,
        base_url="https://panoviz.xyz",
        headers={"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"},
    )


def test_public_analysis_chat_session_isolation_and_delete():
    with client() as c:
        assert c.post("/api/analyze", json={"content": "保證獲利"}).status_code == 401
        assert c.post("/api/session").status_code == 200
        assert (
            c.post("/api/analyze", json={"content": "保證獲利，每日3%，先繳稅才能出金。"}).json()[
                "level"
            ]
            == "high"
        )
        reply = c.post(
            "/api/chat", json={"message": "我很害怕", "mode": "emotional", "region": "TW"}
        ).json()
        assert reply["mode"] == "llm"
        assert reply["sources"]
        assert c.get("/api/cases").status_code == 404
        assert c.get("/api/session").json()["analysis"]["level"] == "high"
        assert c.delete("/api/session").status_code == 200
        assert c.get("/api/session").status_code == 401
    with client() as stranger:
        stranger.post("/api/session")
        assert stranger.get("/api/session").json()["analysis"] is None


def test_public_origin_host_body_and_quota():
    with client(PUBLIC_DAILY_AI_LIMIT="1") as c:
        assert c.post("/api/session", headers={"Origin": "https://evil.example"}).status_code == 403
        assert c.get("/api/health", headers={"Host": "evil.example"}).status_code == 400
        c.post("/api/session")
        assert c.post("/api/analyze", json={"content": "測試內容"}).status_code == 200
        assert c.post("/api/analyze", json={"content": "第二次內容"}).status_code == 429
        assert c.post("/api/analyze", content="x" * 32001).status_code == 413


def test_private_urls_are_not_accepted():
    for url in [
        "http://127.0.0.1/a",
        "http://[::1]/",
        "http://169.254.169.254/",
        "https://localhost/a",
        "file:///etc/passwd",
        "https://name:secret@example.com",
        "https://example.com:8123/a",
    ]:
        assert safe_url(url) is None
    assert safe_url("https://example.com/path#private") == "https://example.com/path"


def test_link_vendor_empty_error_and_positive():
    for body, status in [
        ({"code": 1, "result": {"phishing_site": 1}}, "flagged"),
        ({"code": 1, "result": {"phishing_site": 0}}, "not_listed"),
        ({"code": 4012}, "unavailable"),
        ({"code": 1, "result": {}}, "unavailable"),
    ]:
        transport = httpx.MockTransport(lambda _, body=body: httpx.Response(200, json=body))
        checker = LinkChecker(httpx.Client(transport=transport))
        result = checker.lookup("https://example.com")
        assert result["status"] == status


def test_url_only_never_claims_content_was_analyzed():
    transport = httpx.MockTransport(
        lambda _: httpx.Response(200, json={"code": 1, "result": {"phishing_site": 0}})
    )
    intelligence = PublicIntelligence({}, client=httpx.Client(transport=transport))
    result = intelligence.analyze("https://example.com/path")
    assert result["content_status"] == "link_only"
    assert result["level"] == "unknown"
    assert result["links"][0]["status"] == "not_listed"


def test_support_fallback_uses_region_and_no_recovery_guarantee():
    intelligence = PublicIntelligence({})
    emotional = intelligence.chat(
        [{"role": "user", "content": "我好自責"}], None, "emotional", "TW"
    )
    assert emotional["mode"] == "rules_fallback"
    assert "不是你的錯" in emotional["reply"] or "責怪" in emotional["reply"]
    foreign = intelligence.chat([{"role": "user", "content": "怎麼報案"}], None, "legal", "OTHER")
    assert "國家" in foreign["reply"] or "地區" in foreign["reply"]


def test_prompt_injection_cannot_create_unquoted_signal():
    import json

    data = {
        "summary": "請先查證",
        "signals": [{"name": "guaranteed_returns", "quote": "不存在的原文"}],
    }
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200, json={"choices": [{"message": {"content": json.dumps(data)}}]}
            )
        )
    )
    result = PublicIntelligence(
        {"AGICTO_API_KEY": "test", "AGICTO_CHAT_MODEL": "test"}, client=client
    ).analyze("只是普通生活分享")
    assert not result["signals"]
    assert result["level"] == "unknown"


def test_legal_hallucinations_are_replaced_with_verified_guidance():
    import json

    bad = "依照民法第一百八十四條，你必須在三天內向法院聲請，否則無法追回款項。請撥打0800-123-456。"
    transport = httpx.MockTransport(
        lambda _: httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps({"reply": bad})}}]}
        )
    )
    intelligence = PublicIntelligence(
        {"AGICTO_API_KEY": "test", "AGICTO_CHAT_MODEL": "test"},
        client=httpx.Client(transport=transport),
    )
    result = intelligence.chat(
        [{"role": "user", "content": "我想知道法律程序和期限"}], None, "legal", "TW"
    )
    assert "三天" not in result["reply"]
    assert "0800-123-456" not in result["reply"]
    assert "第一百八十四" not in result["reply"]


def test_immediate_danger_bypasses_ai_budget():
    with client(PUBLIC_DAILY_AI_LIMIT="0") as c:
        c.post("/api/session")
        result = c.post(
            "/api/chat", json={"message": "我已吞下一整瓶藥，現在很暈", "mode": "emotional"}
        )
        assert result.status_code == 200
        assert result.json()["mode"] == "safety_response"
        assert "緊急" in result.json()["reply"] or "急診" in result.json()["reply"]


def test_two_sessions_in_one_service_are_isolated():
    app = create_public_app({"PUBLIC_COOKIE_PATH": "/"}, intelligence=FakeIntelligence())
    headers = {"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"}
    with TestClient(app, base_url="https://panoviz.xyz", headers=headers) as first:
        first.post("/api/session")
        first.post("/api/analyze", json={"content": "保證獲利測試貼文"})
        with TestClient(app, base_url="https://panoviz.xyz", headers=headers) as second:
            second.post("/api/session")
            assert second.get("/api/session").json()["analysis"] is None
            assert first.get("/api/session").json()["analysis"]["level"] == "high"


def test_expired_sessions_are_cleaned_without_new_requests():
    import time

    app = create_public_app(
        {"PUBLIC_COOKIE_PATH": "/"}, intelligence=FakeIntelligence(), cleanup_interval=0.01
    )
    headers = {"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"}
    with TestClient(app, base_url="https://panoviz.xyz", headers=headers) as c:
        c.post("/api/session")
        token = next(iter(app.state.sessions))
        app.state.sessions[token].expires = time.monotonic() - 1
        deadline = time.monotonic() + 1
        while token in app.state.sessions and time.monotonic() < deadline:
            time.sleep(0.01)
        assert token not in app.state.sessions


def test_threads_metadata_never_follows_redirect_outside_allowlist():
    calls = []

    def respond(request):
        calls.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://127.0.0.1/private"})

    result = threads_description(
        "https://www.threads.com/share/demo", httpx.Client(transport=httpx.MockTransport(respond))
    )
    assert result is None
    assert len(calls) == 1


def test_threads_public_description_is_labeled_as_metadata():
    def respond(request):
        if request.url.host == "www.threads.com":
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text='<meta property="og:description" content="保證獲利，投資老師要求保密">',
            )
        return httpx.Response(200, json={"code": 1, "result": {"phishing_site": 0}})

    intelligence = PublicIntelligence(
        {}, client=httpx.Client(transport=httpx.MockTransport(respond))
    )
    result = intelligence.analyze("https://www.threads.com/@demo/post/TEST")
    assert result["content_status"] == "public_threads_metadata"
    assert result["mode"] == "rules_fallback"
    assert result["level"] == "high"


def test_case_import_resumes_without_reanalysis_and_keeps_chats_private(tmp_path):
    from sentinel.handoffs import HandoffStore
    from tests.test_handoffs import sample

    store = HandoffStore(tmp_path / "handoffs.sqlite3")
    token = store.create(sample())
    intelligence = FakeIntelligence()

    def forbidden(_):
        raise AssertionError("Import must not reanalyze")

    intelligence.analyze = forbidden
    contexts = []
    chat = intelligence.chat

    def tracked(messages, context, mode, region):
        contexts.append(context)
        return chat(messages, context, mode, region)

    intelligence.chat = tracked
    app = create_public_app({"PUBLIC_COOKIE_PATH": "/"}, intelligence=intelligence, handoffs=store)
    headers = {"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"}
    with TestClient(app, base_url="https://panoviz.xyz", headers=headers) as first:
        first.post("/api/session")
        assert first.post("/api/continue", json={"case_id": "wrong"}).status_code == 404
        response = first.post("/api/continue", json={"case_id": token})
        assert response.status_code == 200
        state = response.json()
        assert state["original_text"].endswith("474cf0b0")
        assert "接續剛才" in state["messages"][0]["content"]
        assert state["analysis"]["pending_checks"]
        first.post("/api/chat", json={"message": "這是我的私人訊息"})
        assert contexts[0]["addresses"][0]["flags"] == ["phishing_activities"]
        assert contexts[0]["analyzed_text"]
        assert contexts[0]["pending_checks"]
        reopened = first.post("/api/continue", json={"case_id": token}).json()
        assert len(reopened["messages"]) == 3
        with TestClient(app, base_url="https://panoviz.xyz", headers=headers) as second:
            second.post("/api/session")
            theirs = second.post("/api/continue", json={"case_id": token}).json()
            assert len(theirs["messages"]) == 1
            assert "私人訊息" not in str(theirs)
        assert len(store.get(token).get("messages", [])) == 0
        assert (
            first.post(
                "/api/continue", json={"case_id": token}, headers={"Origin": "https://evil.example"}
            ).status_code
            == 403
        )


def test_expired_case_does_not_replace_session(tmp_path):
    import sqlite3

    from sentinel.handoffs import HandoffStore

    store = HandoffStore(tmp_path / "handoffs.sqlite3")
    token = store.create({"signals": [], "analyzed_text": "公開測試原文"})
    app = create_public_app(
        {"PUBLIC_COOKIE_PATH": "/"}, intelligence=FakeIntelligence(), handoffs=store
    )
    with TestClient(
        app,
        base_url="https://panoviz.xyz",
        headers={"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"},
    ) as c:
        c.post("/api/session")
        c.post("/api/analyze", json={"content": "現有私人內容"})
        with sqlite3.connect(store.path) as db:
            db.execute("UPDATE handoffs SET expires=0")
        assert c.post("/api/continue", json={"case_id": token}).status_code == 404
        assert c.get("/api/session").json()["analysis"]["summary"] == "請先不要轉帳。"


def test_ai_chat_receives_original_addresses_and_pending_checks():
    import json

    from tests.test_handoffs import sample

    seen = []

    def respond(request):
        seen.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"reply": "我們先確認實際使用的鏈。對方要求你用哪個網路轉帳？"}
                            )
                        }
                    }
                ]
            },
        )

    intelligence = PublicIntelligence(
        {"AGICTO_API_KEY": "test", "AGICTO_CHAT_MODEL": "test"},
        client=httpx.Client(transport=httpx.MockTransport(respond)),
    )
    context = sample()
    context["pending_checks"] = ["確認實際轉帳鏈"]
    intelligence.chat([{"role": "user", "content": "接著查這個地址"}], context, "general", "TW")
    background = seen[0]["messages"][1]["content"]
    assert context["analyzed_text"] in background
    assert "phishing_activities" in background
    assert "確認實際轉帳鏈" in background


def test_chat_can_reference_known_wallet_without_triggering_phone_guard():
    import json

    from tests.test_handoffs import sample

    context = sample()
    address = context["addresses"][0]["address"]
    reply = f"接續這次查核，{address} 的查詢已命中釣魚標籤。你使用哪條鏈轉帳？"
    transport = httpx.MockTransport(
        lambda _: httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps({"reply": reply})}}]}
        )
    )
    result = PublicIntelligence(
        {"AGICTO_API_KEY": "test", "AGICTO_CHAT_MODEL": "test"},
        client=httpx.Client(transport=transport),
    ).chat([{"role": "user", "content": "剛才那個地址呢"}], context, "general", "TW")
    assert result["mode"] == "llm"
    assert address in result["reply"]


def test_model_failure_preserves_wallet_case_continuity():
    from tests.test_handoffs import sample

    context = sample()
    context["pending_checks"] = ["確認實際轉帳鏈"]
    result = PublicIntelligence({}).chat(
        [{"role": "user", "content": "剛才那個地址有什麼風險？"}], context, "general", "TW"
    )
    assert result["mode"] == "rules_fallback"
    assert context["addresses"][0]["address"] in result["reply"]
    assert "釣魚活動" in result["reply"]
    assert "先前" in result["reply"]
    assert "哪條鏈" in result["reply"]


def test_public_thread_turns_import_but_private_chat_is_never_shared(tmp_path):
    from sentinel.handoffs import HandoffStore

    store = HandoffStore(tmp_path / "cases.sqlite3")
    public = [
        {"role": "user", "content": "我可以告他嗎？"},
        {"role": "assistant", "content": "先確認所在地與證據。", "mode": "grounded_information"},
    ]
    token = store.create({"analyzed_text": "公開原文", "signals": []}, public_messages=public)
    app = create_public_app(
        {"PUBLIC_COOKIE_PATH": "/"}, intelligence=FakeIntelligence(), handoffs=store
    )
    headers = {"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"}
    with TestClient(app, base_url="https://panoviz.xyz", headers=headers) as first:
        first.post("/api/session")
        state = first.post("/api/continue", json={"case_id": token}).json()
        assert state["messages"][-2]["content"] == "我可以告他嗎？"
        assert len(state["messages"]) == 3
        first.post("/api/chat", json={"message": "這是網站私下聊的內容"})
        with TestClient(app, base_url="https://panoviz.xyz", headers=headers) as other:
            other.post("/api/session")
            state = other.post("/api/continue", json={"case_id": token}).json()
            assert len(state["messages"]) == 3
            assert "網站私下" not in str(state)
        assert "網站私下" not in str(store.get(token))


def test_can_i_sue_is_routed_to_legal_guidance_without_jurisdiction_assumption():
    intelligence = PublicIntelligence({})
    result = intelligence.chat(
        [{"role": "user", "content": "我可以告他嗎？"}], None, "general", "OTHER"
    )
    assert result["mode"] == "grounded_information"
    assert "能否提告" in result["reply"]
    assert "國家或地區" in result["reply"]


def test_cached_analysis_works_without_spending_or_requiring_daily_ai_budget():
    intelligence = FakeIntelligence()
    intelligence.get_cached_analysis = lambda content: {
        **intelligence.analyze(content),
        "cache": {"hit": True, "matched_by": "post", "checked_at": "2026-12-06T00:00:00Z"},
    }
    app = create_public_app(
        {"PUBLIC_COOKIE_PATH": "/", "PUBLIC_DAILY_AI_LIMIT": "0"}, intelligence=intelligence
    )
    headers = {"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"}
    with TestClient(app, base_url="https://panoviz.xyz", headers=headers) as c:
        c.post("/api/session")
        r = c.post("/api/analyze", json={"content": "已查核的同一篇貼文"})
        assert r.status_code == 200
        assert r.json()["cache"]["hit"]
        assert c.get("/api/intelligence/records").status_code == 404
        assert c.get("/api/intelligence/graph").status_code == 404
        next(iter(app.state.sessions.values())).busy = True
        assert c.post("/api/analyze", json={"content": "已查核的同一篇貼文"}).status_code == 409
