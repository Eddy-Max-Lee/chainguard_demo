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

    def analyze(self, text):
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
