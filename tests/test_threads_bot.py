import httpx
import pytest

from sentinel.threads_bot import REQUIRED, Bot, GraphClient, GraphError, JobStore, format_reply


class FakeGraph:
    def __init__(self):
        self.creates = []
        self.publishes = []
        self.ready = False
        self.ambiguous_publish = False

    def get(self, path, **params):
        if path == "me/mentions":
            return {
                "data": [
                    {
                        "id": "111",
                        "username": "tester",
                        "is_reply": True,
                        "root_post": {"id": "222"},
                        "replied_to": {"id": "333"},
                    }
                ]
            }
        if path == "222":
            return {"id": "222", "text": "保證獲利，先繳稅才能出金", "media_type": "TEXT_POST"}
        if path == "444":
            return {"id": "444", "status": "FINISHED" if self.ready else "IN_PROGRESS"}
        raise AssertionError(path)

    def post(self, path, **params):
        if path == "me/threads":
            self.creates.append(params)
            return {"id": "444"}
        if path == "me/threads_publish":
            self.publishes.append(params)
            if self.ambiguous_publish:
                raise GraphError("network_uncertain")
            return {"id": "555"}
        raise AssertionError(path)


class FakeAnalysis:
    def __init__(self):
        self.calls = []

    def analyze(self, text, **kwargs):
        self.calls.append(text)
        return {
            "level": "high",
            "signals": [{"label": "保證獲利"}, {"label": "出金前繳費"}],
            "links": [],
            "data_gaps": [],
            "mode": "llm",
        }


def setup(tmp_path, **options):
    graph, analysis = FakeGraph(), FakeAnalysis()
    store = JobStore(tmp_path / "bot.sqlite3", "bot-id")
    return Bot(graph, analysis, store, "chainguard_demo", **options), graph, analysis, store


def test_reply_always_has_website_and_fits_threads_limit():
    text = format_reply(
        {"level": "high", "signals": [{"label": "超長訊號" * 100}] * 10, "mode": "llm"}
    )
    assert "https://panoviz.xyz/chainguard/" in text
    assert len(text) <= 500
    assert "犯罪認定" in text


def test_poll_root_analysis_reply_dedup_and_restart(tmp_path):
    bot, graph, analysis, store = setup(tmp_path)
    bot.tick()
    assert analysis.calls == ["保證獲利，先繳稅才能出金"]
    assert graph.creates[0]["reply_to_id"] == "111"
    assert not graph.publishes
    graph.ready = True
    bot.tick()
    bot.tick()
    assert len(graph.creates) == len(graph.publishes) == 1
    assert store.get("111")["state"] == "published"
    again = Bot(graph, analysis, JobStore(tmp_path / "bot.sqlite3", "bot-id"), "chainguard_demo")
    again.tick()
    assert len(graph.publishes) == 1


def test_unknown_original_does_not_analyze_tag_text(tmp_path):
    bot, graph, analysis, store = setup(tmp_path)
    get = graph.get
    graph.get = lambda path, **kw: (
        {
            "data": [
                {
                    "id": "111",
                    "username": "tester",
                    "is_reply": True,
                    "text": "@chainguard_demo 幫我分析",
                }
            ]
        }
        if path == "me/mentions"
        else get(path, **kw)
    )
    bot.tick()
    assert not analysis.calls
    assert "未能取得" in graph.creates[0]["text"]
    assert "https://panoviz.xyz/chainguard/" in graph.creates[0]["text"]


def test_uncertain_publish_never_auto_reposts(tmp_path):
    bot, graph, analysis, store = setup(tmp_path)
    bot.tick()
    graph.ready = True
    graph.ambiguous_publish = True
    bot.tick()
    bot.tick()
    assert len(graph.creates) == len(graph.publishes) == 1
    assert store.get("111")["state"] == "uncertain_publish"


def test_account_binding_and_daily_cap(tmp_path):
    bot, graph, analysis, store = setup(tmp_path, daily_limit=0)
    bot.tick()
    assert not graph.creates
    with pytest.raises(ValueError):
        JobStore(tmp_path / "bot.sqlite3", "different-account")


def test_preflight_rejects_missing_mentions_and_wrong_account():
    def respond(request):
        if request.url.path.endswith("/me"):
            return httpx.Response(200, json={"id": "123", "username": "chainguard_demo"})
        return httpx.Response(200, json={"data": {"is_valid": True, "scopes": ["threads_basic"]}})

    graph = GraphClient("private-token", httpx.Client(transport=httpx.MockTransport(respond)))
    with pytest.raises(GraphError, match="missing_permissions.*threads_manage_mentions"):
        graph.preflight("chainguard_demo")
    with pytest.raises(GraphError, match="account_mismatch"):
        graph.preflight("wrong_account")


def test_preflight_checks_actual_endpoint_even_with_scopes():
    def respond(request):
        if request.url.path.endswith("/me"):
            return httpx.Response(200, json={"id": "123", "username": "chainguard_demo"})
        if request.url.path.endswith("/debug_token"):
            return httpx.Response(200, json={"data": {"is_valid": True, "scopes": list(REQUIRED)}})
        return httpx.Response(403, json={"error": {"code": 10}})

    graph = GraphClient("private-token", httpx.Client(transport=httpx.MockTransport(respond)))
    with pytest.raises(GraphError, match="api_10") as result:
        graph.preflight("chainguard_demo")
    assert "private-token" not in str(result.value)


def test_uncertain_create_never_auto_creates_again(tmp_path):
    bot, graph, analysis, store = setup(tmp_path)

    def uncertain(path, **params):
        graph.creates.append(params)
        raise GraphError("network_uncertain")

    graph.post = uncertain
    bot.tick()
    bot.tick()
    assert len(graph.creates) == 1
    assert store.get("111")["state"] == "uncertain_create"


def test_preflight_cli_never_logs_token(monkeypatch, caplog):
    import logging

    from sentinel import threads_bot

    def respond(request):
        if request.url.path.endswith("/me"):
            return httpx.Response(200, json={"id": "123", "username": "chainguard_demo"})
        if request.url.path.endswith("/debug_token"):
            return httpx.Response(200, json={"data": {"is_valid": True, "scopes": list(REQUIRED)}})
        return httpx.Response(200, json={"data": []})

    client = httpx.Client(transport=httpx.MockTransport(respond))
    monkeypatch.setattr(
        threads_bot,
        "settings",
        lambda: {
            "THREADS_ACCESS_TOKEN": "sensitive-test-token",
            "THREADS_BOT_USERNAME": "chainguard_demo",
        },
    )
    monkeypatch.delenv("THREADS_ACCESS_TOKEN", raising=False)
    monkeypatch.setattr(threads_bot.httpx, "Client", lambda **kwargs: client)
    monkeypatch.setattr("sys.argv", ["threads_bot", "--check"])
    with caplog.at_level(logging.INFO, logger="httpx"):
        assert threads_bot.main() == 0
    assert "sensitive-test-token" not in caplog.text


@pytest.mark.parametrize(
    "status,flags,expected",
    [
        ("ok", ["phishing_activities", "honeypot_related_address"], "釣魚活動、蜜罐相關"),
        ("ok", [], "未命中已知風險標籤"),
        ("unavailable", [], "查詢失敗"),
    ],
)
def test_reply_reports_address_lookup(status, flags, expected):
    address = "0x9c86f79d79dc6ef4f7b9ac6c28a836a7474cf0b0"
    text = format_reply(
        {"addresses": [{"address": address, "chain_id": 56, "status": status, "flags": flags}]}
    )
    assert address in text
    assert "GoPlus／BNB Chain" in text
    assert expected in text
    assert "https://panoviz.xyz/chainguard/" in text
    assert len(text) <= 500


def test_address_reply_keeps_limit_and_website_with_long_signals():
    text = format_reply(
        {
            "signals": [{"label": str(i) + "長" * 80} for i in range(3)],
            "addresses": [
                {
                    "address": "0x" + "a" * 40,
                    "chain_id": 56,
                    "status": "ok",
                    "flags": ["phishing_activities", "honeypot_related_address"],
                }
            ]
            * 2,
            "original_unavailable": True,
            "has_images": True,
        }
    )
    assert len(text) <= 500
    assert text.endswith("https://panoviz.xyz/chainguard/")


def test_bot_creates_durable_case_before_reply_and_reuses_pending_link(tmp_path):
    from urllib.parse import parse_qs, urlsplit

    bot, graph, analysis, store = setup(tmp_path)
    bot.tick()
    text = graph.creates[0]["text"]
    assert "繼續這次查核" in text
    assert "接著釐清風險與下一步 →" in text
    url = text.splitlines()[-1]
    token = parse_qs(urlsplit(url).fragment)["case"][0]
    snapshot = bot.handoffs.get(token)
    assert snapshot["original_text"] == "保證獲利，先繳稅才能出金"
    assert snapshot["analysis"]["signals"]
    assert store.get("111")["handoff_id"] == token
    graph.ready = True
    bot.tick()
    assert graph.creates[0]["text"] == text
    assert len(graph.creates) == 1
    assert "保證獲利" not in url


def test_reply_cta_tracks_address_state():
    text = format_reply(
        {
            "continuation_url": "https://panoviz.xyz/chainguard/#case=" + "a" * 43,
            "addresses": [
                {"address": "0x" + "a" * 40, "chain_id": 56, "status": "unavailable", "flags": []}
            ],
        }
    )
    assert "接著查這個地址，確認轉帳風險 →" in text
    assert "繼續這次查核" in text
    assert len(text) <= 500


class ConversationGraph(FakeGraph):
    def __init__(self):
        super().__init__()
        self.mentions = [
            {
                "id": "111",
                "username": "tester",
                "text": "@chainguard_demo 幫我分析一下",
                "is_reply": True,
                "root_post": {"id": "222"},
                "replied_to": {"id": "222"},
            }
        ]
        self.ready = True

    def get(self, path, **params):
        if path == "me/mentions":
            return {"data": self.mentions}
        if path in {"444", "445", "446"}:
            return {"id": path, "status": "FINISHED"}
        return super().get(path, **params)

    def post(self, path, **params):
        if path == "me/threads":
            self.creates.append(params)
            return {"id": str(443 + len(self.creates))}
        if path == "me/threads_publish":
            self.publishes.append(params)
            return {"id": str(554 + len(self.publishes))}
        return super().post(path, **params)


class ConversationAnalysis(FakeAnalysis):
    def __init__(self):
        super().__init__()
        self.chat_calls = []

    def chat(self, messages, context, mode, region):
        self.chat_calls.append((messages, context, mode, region))
        return {
            "reply": "能否提告需依所在地與具體事實確認。請先保存對話與交易紀錄。你所在的國家或地區是哪裡？",
            "mode": "grounded_information",
            "model": "test",
        }


def test_followup_answers_latest_question_reuses_context_across_restart(tmp_path):
    graph, intelligence = ConversationGraph(), ConversationAnalysis()
    store = JobStore(tmp_path / "bot.sqlite3", "bot-id")
    bot = Bot(graph, intelligence, store, "chainguard_demo")
    bot.tick()
    assert len(intelligence.calls) == 1
    graph.mentions.append(
        {
            "id": "112",
            "username": "tester",
            "text": "@chainguard_demo 我可以告他嗎？",
            "is_reply": True,
            "root_post": {"id": "222"},
            "replied_to": {"id": "555"},
        }
    )
    bot = Bot(graph, intelligence, JobStore(store.path, "bot-id"), "chainguard_demo")
    bot.tick()
    assert len(intelligence.calls) == 1
    assert len(intelligence.chat_calls) == 1
    messages, context, mode, region = intelligence.chat_calls[0]
    assert messages[-1]["content"] == "我可以告他嗎？"
    assert messages[0]["content"] == "幫我分析一下"
    assert "先繳稅才能出金" in context["analyzed_text"]
    assert mode == "legal" and region == "OTHER"
    reply = graph.creates[-1]["text"]
    assert "能否提告" in reply
    assert "ChainGuard 風險初篩" not in reply
    assert "繼續這次查核" in reply and len(reply) <= 500
    snapshot = bot.handoffs.get(store.get("112")["handoff_id"])
    assert snapshot["public_messages"][-2]["content"] == "我可以告他嗎？"
    assert "能否提告" in snapshot["public_messages"][-1]["content"]
    bot.tick()
    assert len(graph.publishes) == 2


def test_different_users_do_not_inherit_each_others_conversation(tmp_path):
    graph, intelligence = ConversationGraph(), ConversationAnalysis()
    bot = Bot(graph, intelligence, JobStore(tmp_path / "bot.sqlite3", "bot-id"), "chainguard_demo")
    bot.tick()
    graph.mentions.append(
        {
            "id": "112",
            "username": "someone_else",
            "text": "@chainguard_demo 幫我分析一下",
            "is_reply": True,
            "root_post": {"id": "222"},
            "replied_to": {"id": "555"},
        }
    )
    bot.tick()
    assert len(intelligence.calls) == 2
    assert not intelligence.chat_calls


def test_first_mention_can_ask_a_direct_legal_question(tmp_path):
    graph, intelligence = ConversationGraph(), ConversationAnalysis()
    graph.mentions[0]["text"] = "@chainguard_demo 我可以告他嗎？"
    bot = Bot(graph, intelligence, JobStore(tmp_path / "bot.sqlite3", "bot-id"), "chainguard_demo")
    bot.tick()
    assert intelligence.chat_calls[0][2] == "legal"
    assert "能否提告" in graph.creates[0]["text"]


def test_followup_with_new_address_refreshes_and_answers_question(tmp_path):
    graph, intelligence = ConversationGraph(), ConversationAnalysis()
    bot = Bot(graph, intelligence, JobStore(tmp_path / "bot.sqlite3", "bot-id"), "chainguard_demo")
    bot.tick()
    address = "0x" + "a" * 40
    graph.mentions.append(
        {
            "id": "112",
            "username": "tester",
            "text": "@chainguard_demo 那這個地址呢 " + address,
            "is_reply": True,
            "root_post": {"id": "222"},
            "replied_to": {"id": "555"},
        }
    )
    bot.tick()
    assert len(intelligence.calls) == 2
    assert address in intelligence.calls[-1]
    assert address in intelligence.chat_calls[-1][1]["analyzed_text"]


def test_pending_prior_reply_defers_followup_until_published(tmp_path):
    graph, intelligence = ConversationGraph(), ConversationAnalysis()
    graph.ready = False
    get = graph.get
    graph.get = lambda path, **kw: (
        {"id": path, "status": "IN_PROGRESS"}
        if path == "444" and not graph.ready
        else get(path, **kw)
    )
    bot = Bot(graph, intelligence, JobStore(tmp_path / "bot.sqlite3", "bot-id"), "chainguard_demo")
    bot.tick()
    graph.mentions.append(
        {
            "id": "112",
            "username": "tester",
            "text": "@chainguard_demo 我可以告他嗎？",
            "is_reply": True,
            "root_post": {"id": "222"},
        }
    )
    bot.tick()
    assert not intelligence.chat_calls
    assert len(graph.creates) == 1
    graph.ready = True
    bot.tick()
    assert len(intelligence.chat_calls) == 1
    assert len(graph.publishes) == 2


def test_mentions_are_processed_in_source_order_not_api_order(tmp_path):
    from datetime import UTC, datetime, timedelta

    graph, intelligence = ConversationGraph(), ConversationAnalysis()
    now = datetime.now(UTC)
    first = {**graph.mentions[0], "timestamp": (now - timedelta(seconds=5)).isoformat()}
    second = {
        **first,
        "id": "112",
        "timestamp": now.isoformat(),
        "text": "@chainguard_demo 我可以告他嗎？",
    }
    graph.mentions = [second, first]
    bot = Bot(graph, intelligence, JobStore(tmp_path / "bot.sqlite3", "bot-id"), "chainguard_demo")
    bot.tick()
    assert [p["reply_to_id"] for p in graph.creates] == ["111", "112"]
    assert intelligence.chat_calls[-1][0][-1]["content"] == "我可以告他嗎？"


def test_public_followup_format_and_jurisdiction():
    from sentinel.threads_conversation import conversation_region, format_followup, support_mode

    assert conversation_region([{"role": "assistant", "content": "若在台灣可求助"}]) == "OTHER"
    assert conversation_region([{"role": "user", "content": "我在台灣，已轉帳了"}]) == "TW"
    assert conversation_region([{"role": "user", "content": "台灣"}]) == "TW"
    assert support_mode("我現在很害怕很自責") == "emotional"
    assert support_mode("我可以告他嗎") == "legal"
    url = "https://panoviz.xyz/chainguard/#case=" + "a" * 43
    text = format_followup({"reply": "長" * 1800, "mode": "rules_fallback"}, url, "legal")
    assert len(text) <= 500 and text.endswith(url)
    assert "非 AI" in text and "證據" in text


def test_address_in_question_is_analyzed_even_when_original_is_image_only(tmp_path):
    graph, intelligence = ConversationGraph(), ConversationAnalysis()
    address = "0x" + "a" * 40
    graph.mentions[0]["text"] = "@chainguard_demo 請查這個地址 " + address
    get = graph.get
    graph.get = lambda path, **kw: (
        {"id": "222", "text": "", "media_type": "IMAGE"} if path == "222" else get(path, **kw)
    )
    bot = Bot(graph, intelligence, JobStore(tmp_path / "bot.sqlite3", "bot-id"), "chainguard_demo")
    bot.tick()
    assert len(intelligence.calls) == 1
    assert address in intelligence.calls[0]
    context = intelligence.chat_calls[0][1]
    assert context["original_unavailable"]
    assert context["data_gaps"]


def test_new_followup_evidence_has_priority_within_lookup_limits(tmp_path):
    from sentinel.public_intelligence import PublicIntelligence

    graph, intelligence = ConversationGraph(), ConversationAnalysis()
    engine = PublicIntelligence({})
    addresses, urls = [], []

    def wallet(value):
        addresses.append(value)
        return {"address": value, "status": "ok", "flags": [], "chain_id": 56}

    def link(value):
        urls.append(value)
        return {"url": value, "status": "not_listed"}

    engine.addresses.lookup = wallet
    engine.checker.lookup = link
    intelligence.analyze = engine.analyze
    root = " ".join(
        [
            "0x" + "1" * 40,
            "0x" + "2" * 40,
            "https://example.com/one",
            "https://example.com/two",
            "https://example.com/three",
        ]
    )
    get = graph.get
    graph.get = lambda path, **kw: (
        {"id": "222", "text": root, "media_type": "TEXT_POST"} if path == "222" else get(path, **kw)
    )
    bot = Bot(graph, intelligence, JobStore(tmp_path / "bot.sqlite3", "bot-id"), "chainguard_demo")
    bot.tick()
    addresses.clear()
    urls.clear()
    new = "0x" + "3" * 40
    graph.mentions.append(
        {
            "id": "112",
            "username": "tester",
            "text": "@chainguard_demo 請再查 " + new + " https://example.com/new",
            "is_reply": True,
            "root_post": {"id": "222"},
        }
    )
    bot.tick()
    assert new in addresses
    assert "https://example.com/new" in urls
    context = intelligence.chat_calls[-1][1]
    assert any("2 個地址" in gap for gap in context["data_gaps"])


def test_initial_verification_wording_is_an_analysis_request():
    from sentinel.threads_conversation import analysis_request

    assert analysis_request("幫我核實")
    assert analysis_request("請幫我查證一下")
    assert not analysis_request("我可以告他嗎？")


def test_jurisdiction_answer_continues_legal_topic(tmp_path):
    graph, intelligence = ConversationGraph(), ConversationAnalysis()
    bot = Bot(graph, intelligence, JobStore(tmp_path / "bot.sqlite3", "bot-id"), "chainguard_demo")
    bot.tick()
    graph.mentions.append(
        {
            "id": "112",
            "username": "tester",
            "text": "@chainguard_demo 我可以告他嗎？",
            "is_reply": True,
            "root_post": {"id": "222"},
        }
    )
    bot.tick()
    graph.mentions.append(
        {
            "id": "113",
            "username": "tester",
            "text": "@chainguard_demo 我在台灣",
            "is_reply": True,
            "root_post": {"id": "222"},
        }
    )
    bot.tick()
    assert intelligence.chat_calls[-1][2:] == ("legal", "TW")


def test_payment_followup_routes_to_incident_help():
    from sentinel.threads_conversation import support_mode

    assert support_mode("我已經轉帳了，接下來怎麼辦？") == "legal"


def test_image_only_original_ocr_enters_analysis_and_snapshot_without_cdn_url(tmp_path):
    class OCR:
        def read_url(self, url):
            assert url == 'https://scontent.cdninstagram.com/image?private-signature=secret'
            return {'status':'completed','text':'保證獲利，先繳稅才能出金','engine':'Tesseract'}
    bot, graph, analysis, _ = setup(tmp_path, image_ocr=OCR())
    get=graph.get
    graph.get=lambda path,**kw: ({'id':'222','text':'','media_type':'IMAGE','media_url':'https://scontent.cdninstagram.com/image?private-signature=secret','username':'demo_author'} if path=='222' else get(path,**kw))
    result=bot.analyze_original({'parent':'222'})
    assert '保證獲利' in analysis.calls[0]
    assert not result.get('original_unavailable')
    assert result['ocr']['completed'] == 1
    snapshot=bot.handoffs.get(bot.handoffs.create(result))
    assert snapshot['analysis']['ocr']['completed'] == 1
    assert 'private-signature' not in str(snapshot)
    assert 'OCR' in format_reply(result)
    assert '本次未分析貼文圖片' not in format_reply(result)


def test_failed_image_ocr_keeps_original_text_and_marks_gap(tmp_path):
    class OCR:
        def read_url(self, _):
            return {'status':'unavailable','text':''}
    bot, graph, analysis, _ = setup(tmp_path, image_ocr=OCR())
    get=graph.get
    graph.get=lambda path,**kw: ({'id':'222','text':'先繳稅才能出金','media_type':'IMAGE','media_url':'https://scontent.cdninstagram.com/image'} if path=='222' else get(path,**kw))
    result=bot.analyze_original({'parent':'222'})
    assert analysis.calls == ['先繳稅才能出金']
    assert result['ocr']['status'] == 'unavailable'
    assert any('圖片' in gap for gap in result['data_gaps'])


def test_carousel_budget_keeps_later_image_evidence_and_marks_truncation(tmp_path):
    class OCR:
        def read_url(self, url):
            return {'status':'completed','text': 'A'*7000 if url.endswith('/1') else '轉帳前先繳稅 0x'+'1'*40}
    bot, graph, analysis, _ = setup(tmp_path,image_ocr=OCR())
    get=graph.get
    graph.get=lambda path,**kw: ({'id':'222','text':'','media_type':'CAROUSEL_ALBUM','children':{'data':[{'media_type':'IMAGE','media_url':'https://scontent.cdninstagram.com/'+str(i)} for i in [1,2,3]]}} if path=='222' else get(path,**kw))
    result=bot.analyze_original({'parent':'222'})
    assert '轉帳前先繳稅' in analysis.calls[0]
    assert len(analysis.calls[0]) <=8000
    assert result['ocr']['truncated'] is True
    assert result['ocr']['status'] == 'partial'
    assert any('截' in gap for gap in result['data_gaps'])
