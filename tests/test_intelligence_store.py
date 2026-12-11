import httpx

from sentinel.intelligence_store import IntelligenceStore, canonical_url, wallet_key
from sentinel.public_intelligence import PublicIntelligence


def test_durable_expiring_copy_and_registry(tmp_path):
    now = [1000]
    store = IntelligenceStore(tmp_path / "intel.db", clock=lambda: now[0])
    store.put("url", "https://example.com/", {"status": "not_listed"}, 60)
    first = store.get("url", "https://example.com/")
    assert first["cache"]["hit"] is True
    first["status"] = "mutated"
    assert store.get("url", "https://example.com/")["status"] == "not_listed"
    store.observe("account", "@person", "post1", {"url": "https://threads.net/@person/post/X"})
    assert store.list_records("account")[0]["status"] == "observed"
    assert store.stats()["records"] == 1
    assert IntelligenceStore(store.path, clock=lambda: now[0]).get("url", "https://example.com/")
    now[0] += 61
    assert store.get("url", "https://example.com/") is None
    now[0] += 7 * 86400
    store.prune()
    assert store.list_records() == []


def test_conservative_normalization():
    assert (
        canonical_url("https://www.threads.net/@Alice/post/AbC?utm_source=x#hi")
        == "https://www.threads.com/@Alice/post/AbC"
    )
    assert (
        canonical_url("https://example.com/x?item=2&utm_medium=social")
        == "https://example.com/x?item=2"
    )
    assert wallet_key("evm", "0xABC") == "0xabc"
    assert wallet_key("solana", "AbC") != wallet_key("solana", "abc")


def test_engine_components_reused_but_failed_fact_not_full(tmp_path):
    calls = []

    def vendor(request):
        calls.append(str(request.url))
        return httpx.Response(200, json={"code": 1, "result": {"phishing_site": "0"}})

    store = IntelligenceStore(tmp_path / "intel.db")
    engine = PublicIntelligence(
        {}, httpx.Client(transport=httpx.MockTransport(vendor)), store=store
    )
    first = engine.analyze(
        "第一個公開貼文 https://example.com/?utm_source=x",
        source={"url": "https://threads.net/@alice/post/ABC"},
    )
    second = engine.analyze("第二個公開貼文 https://example.com/")
    assert first["cache"]["hit"] is False
    assert second["links"][0]["cache"]["hit"] is True
    assert len(calls) == 1
    assert store.list_records("account")[0]["value"] == "@alice"
    assert len(store.list_records("post")) == 2


def test_complete_hit_concurrent_config_scope_and_no_private_fields(tmp_path):
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor

    calls = []

    def vendor(request):
        calls.append(request.url.host)
        if request.url.host == "check.vtaiwan.tw":
            time.sleep(0.04)
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "verdict": "supported",
                    "confidence": 0.9,
                    "factuality": 0.9,
                    "meta": {"no_relevant_evidence": False},
                    "related_checks": [
                        {"type": "cofacts_human", "url": "https://cofacts.tw/article/123"}
                    ],
                },
            )
        return httpx.Response(200, json={"code": 1, "result": {"phishing_site": "0"}})

    store = IntelligenceStore(tmp_path / "intel.db")
    config = {"FACT_CHECK_ENABLED": "true"}
    engine = PublicIntelligence(
        config, httpx.Client(transport=httpx.MockTransport(vendor)), store=store
    )
    barrier = threading.Barrier(3)

    def run(_):
        barrier.wait()
        return engine.analyze("公開文字內容 https://example.com/")

    with ThreadPoolExecutor(max_workers=3) as executor:
        results = list(executor.map(run, range(3)))
    assert calls.count("check.vtaiwan.tw") == 1
    assert calls.count("api.gopluslabs.io") == 1
    assert sum(r["cache"]["hit"] for r in results) == 2
    assert results[0]["fact_check"]["status"] == "completed"
    engine.analyze(
        "公開文字內容 https://example.com/",
        source={
            "platform": "threads",
            "username": "alice",
            "private_chat": "DO_NOT_SAVE",
            "token": "DO_NOT_SAVE",
        },
    )
    assert "DO_NOT_SAVE" not in (tmp_path / "intel.db").read_bytes().decode(
        "utf-8", errors="ignore"
    )
    assert engine.get_cached_analysis("公開文字內容 https://example.com/")["cache"]["hit"]
    changed = PublicIntelligence(
        {"FACT_CHECK_ENABLED": "true", "LLM_MODEL": "different"}, engine.client, store=store
    )
    assert changed.get_cached_analysis("公開文字內容 https://example.com/") is None
    assert (tmp_path / "intel.db").stat().st_mode & 0o777 == 0o660


def test_wallet_url_failures_ttls_scopes_and_lock_release(tmp_path):
    now = [1000]
    store = IntelligenceStore(tmp_path / "intel.db", clock=lambda: now[0])
    engine = PublicIntelligence({}, store=store)
    attempts = []

    def lookup():
        attempts.append(1)
        return (
            {"status": "unavailable"}
            if len(attempts) == 1
            else {"status": "ok", "flags": ["phishing_activities"]}
        )

    assert engine._component("wallet", "0xabc", "goplus:56:evm", lookup)["status"] == "unavailable"
    assert engine._component("wallet", "0xabc", "goplus:56:evm", lookup)["cache"]["hit"] is False
    now[0] += 901
    assert engine._component("wallet", "0xabc", "goplus:56:evm", lookup)["cache"]["hit"] is True
    assert store.get("wallet", "0xabc", "goplus:1:evm") is None
    import pytest

    with pytest.raises(RuntimeError):
        with store.singleflight("post", "error"):
            raise RuntimeError("test")
    with store.singleflight("post", "error"):
        pass
    assert not store._flights
    now[0] += 86400
    assert store.get("wallet", "0xabc", "goplus:56:evm") is None
    store.clear()
    assert store.stats()["records"] == 0


def test_bare_entity_fast_path_is_historical_and_account_neutral(tmp_path):
    def no_network(request):
        raise AssertionError("cached entity must not call any provider")

    store = IntelligenceStore(tmp_path / "intel.db")
    engine = PublicIntelligence(
        {}, httpx.Client(transport=httpx.MockTransport(no_network)), store=store
    )
    wallet = "0x" + "a" * 40
    store.put(
        "wallet",
        wallet,
        {
            "status": "ok",
            "flags": ["phishing_activities"],
            "chain_id": 56,
            "provider": "GoPlus",
            "address": wallet,
        },
        86400,
        "goplus:56:evm",
    )
    result = engine.get_cached_analysis(wallet)
    assert result["cache"]["matched_by"] == "wallet"
    assert result["level"] == "high"
    assert result["fact_check"]["status"] == "not_checked"
    assert engine.get_cached_analysis("不要付款給 " + wallet) is None
    store.observe(
        "account", "@alice", "check1", {"permalink": "https://threads.net/@alice/post/ABC"}
    )
    result = engine.get_cached_analysis("@alice")
    assert result["cache"]["matched_by"] == "account"
    assert result["level"] == "unknown"
    assert result["signals"] == []
    assert result["account"]["source_count"] == 1
    assert engine.get_cached_analysis("https://threads.net/@alice/post/NEW") is None
    store.put(
        "url",
        "https://example.com/",
        {"url": "https://example.com/", "status": "not_listed"},
        900,
        "goplus-phishing-v1",
    )
    result = engine.analyze("https://example.com/?utm_source=x")
    assert result["cache"]["matched_by"] == "url"
    assert result["links"][0]["cache"]["hit"] is True


def test_fact_failures_retry_without_repeating_successful_public_text_model(tmp_path):
    calls = []

    def vendor(request):
        calls.append(request.url.host)
        if request.url.host == "check.vtaiwan.tw":
            return httpx.Response(403)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"summary":"請獨立查證資訊。","signals":[]}'}}]
            },
        )

    engine = PublicIntelligence(
        {
            "FACT_CHECK_ENABLED": "true",
            "LLM_API_KEY": "private-key-do-not-store",
            "LLM_MODEL": "test",
            "LLM_BASE_URL": "https://model.example/v1",
        },
        httpx.Client(transport=httpx.MockTransport(vendor)),
        store=IntelligenceStore(tmp_path / "intel.db"),
    )
    first = engine.analyze("同一篇公開貼文的文字")
    engine.fact_checker.next_at = 0
    second = engine.analyze("同一篇公開貼文的文字")
    assert first["mode"] == second["mode"] == "llm"
    assert second["cache"]["hit"] is False
    assert calls.count("check.vtaiwan.tw") == 2
    assert len(calls) == 3
    engine.model_json("private chat", [{"role": "user", "content": "private message"}])
    engine.model_json("private chat", [{"role": "user", "content": "private message"}])
    assert len(calls) == 5
    stored = (tmp_path / "intel.db").read_bytes()
    assert b"private-key-do-not-store" not in stored
    assert b"private message" not in stored


def test_post_detail_retained_on_fact_failure_and_cached_entity_dates_stay_original(tmp_path):
    now = [1000]
    store = IntelligenceStore(tmp_path / "intel.db", clock=lambda: now[0])
    engine = PublicIntelligence({}, store=store)
    engine.analyze("公開貼文原文：提醒查核。")
    post = store.list_records("post")[0]
    assert post["content"] == "公開貼文原文：提醒查核。"
    assert post["summary"]
    store.observe("account", "@alice", "known-post")
    original = store.list_records("account")[0]["last_checked"]
    now[0] += 100
    engine.get_cached_analysis("@alice")
    assert store.list_records("account")[0]["last_checked"] == original
    store.put(
        "url",
        "https://example.com/",
        {"url": "https://example.com/", "status": "not_listed"},
        900,
        "goplus-phishing-v1",
    )
    engine.get_cached_analysis("https://example.com/")
    original = store.list_records("url")[0]["last_checked"]
    now[0] += 100
    engine.get_cached_analysis("https://example.com/")
    assert store.list_records("url")[0]["last_checked"] == original
    now[0] += 7 * 86400
    store.prune()
    assert store.list_records("post") == []


def test_first_component_timestamp_matches_persisted_cache_timestamp(tmp_path):
    ticks = [1700000000.0]

    def clock():
        ticks[0] += 0.01
        return ticks[0]

    store = IntelligenceStore(tmp_path / "clock.db", clock=clock)
    engine = PublicIntelligence(
        {},
        httpx.Client(
            transport=httpx.MockTransport(
                lambda _: httpx.Response(200, json={"code": 1, "result": {"phishing_site": "0"}})
            )
        ),
        store=store,
    )
    first = engine.analyze("第一則貼文 https://example.com/clock")["links"][0]
    second = engine.analyze("第二則貼文 https://example.com/clock")["links"][0]
    assert first["cache"]["checked_at"] == second["cache"]["checked_at"]
    assert first["cache"]["expires_at"] == second["cache"]["expires_at"]


def test_threads_post_link_is_not_answered_from_link_reputation_cache(tmp_path):
    store = IntelligenceStore(tmp_path / "threads.db")
    engine = PublicIntelligence({}, store=store)
    for url in ("https://www.threads.com/share/QrjjNjxI9", "https://www.threads.net/@alice/post/Abc123"):
        store.put("url", canonical_url(url), {"url": canonical_url(url), "status": "not_listed"}, 900, "goplus-phishing-v1")
        assert engine.get_cached_analysis(url) is None
    store.observe("account", "@alice", "known-post")
    assert engine.get_cached_analysis("https://www.threads.com/@alice")["content_status"] == "cached_entity"
