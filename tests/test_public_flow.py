import httpx

from sentinel.intelligence_store import IntelligenceStore
from sentinel.public_intelligence import PublicIntelligence


def engine(data):
    instance = PublicIntelligence(
        {"AGICTO_API_KEY": "test", "AGICTO_CHAT_MODEL": "test"},
        client=httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"code": 1, "result": {"phishing_site": 0}}))),
    )
    instance.model_json = lambda *args: data
    return instance


def test_specific_brand_observation_survives_unlisted_domain_and_empty_legacy_signals():
    text = "有人給我 setup.mockwallet[.]com，說是錢包官方網站，我還沒操作。"
    summary = "這個網址疑似仿冒錢包設定頁，請先核對官方入口。"
    result = engine({"summary": summary, "signals": [], "post_intent": "risk_request", "risk_observations": [
        {"kind": "brand_impersonation", "quote": "setup.mockwallet[.]com", "context": "target"},
    ]}).analyze(text)
    assert result["level"] == "medium"
    assert result["summary"] == summary
    assert result["risk_observations"][0]["kind"] == "brand_impersonation"


def test_single_request_for_secret_is_high_without_a_second_signal():
    result = engine({"summary": "客服要求交出助記詞，有資產被盜風險。", "signals": [], "post_intent": "risk_request", "risk_observations": [
        {"kind": "secret_request", "quote": "要我交出助記詞", "context": "target"},
    ]}).analyze("有人自稱錢包客服，要我交出助記詞才能驗證。")
    assert result["level"] == "high"
    assert result["signals"][0]["name"] == "secret_request"


def test_warning_preserves_history_but_does_not_label_post_as_solicitation():
    address = "0x" + "a" * 40
    instance = engine({"summary": "這是提醒讀者不要向歷史風險地址付款的防詐筆記。", "signals": [], "post_intent": "warning", "risk_observations": [
        {"kind": "secret_request", "quote": "不要交出助記詞", "context": "quoted_warning"},
    ]})
    instance.addresses.lookup = lambda a: {"address": a, "status": "ok", "flags": ["stealing_attack"], "chain_id": 56}
    result = instance.analyze("防詐筆記：" + address + " 有歷史風險；不要交出助記詞，也沒有請大家付款。")
    assert result["level"] == "unknown"
    assert result["addresses"][0]["flags"] == ["stealing_attack"]
    assert not result["signals"]
    assert "防詐" in result["summary"]
    assert "暫停付款" not in result["final_summary"]


def test_observation_cannot_invent_quote_or_raise_risk_from_identity_uncertainty():
    result = engine({"summary": "沒有可核對資料，無法確認聲稱的團隊身分。", "signals": [], "post_intent": "insufficient", "risk_observations": [
        {"kind": "secret_request", "quote": "要我交出助記詞", "context": "target"},
        {"kind": "identity_unverified", "quote": "自稱某團隊", "context": "target"},
    ]}).analyze("有人自稱某團隊，沒有可核對資料。")
    assert result["level"] == "unknown"
    assert not result["signals"]


def test_text_cache_keeps_context_and_grounded_observations(tmp_path):
    instance = engine({"summary": "請勿提供助記詞。", "signals": [], "post_intent": "risk_request", "risk_observations": [
        {"kind": "secret_request", "quote": "提供助記詞", "context": "target"},
    ]})
    instance.store = IntelligenceStore(tmp_path / "i.db")
    first = instance._text_analysis("prompt", "客服要我提供助記詞")
    second = instance._text_analysis("prompt", "客服要我提供助記詞")
    assert first["post_intent"] == second["post_intent"] == "risk_request"
    assert second["risk_observations"][0]["quote"] == "提供助記詞"


def test_indicator_search_prioritizes_exact_targets_and_filters_generic_names():
    from sentinel.entity_search import indicator_targets, prioritize_entities

    address = "0x" + "a" * 40
    text = "請查這個 ETH 地址 " + address + " 與 example[.]com 的歷史風險"
    targets = indicator_targets(text)
    entities = prioritize_entities([{"id": "e1", "type": "token", "mention": "Ethereum"}], targets)
    assert {e["mention"] for e in entities} == {address, "example.com"}
    assert all(e["id"].startswith("ioc") for e in entities)
    assert all(e["quote"] in text for e in targets)
    assert indicator_targets("只查 https://example.com/path?token=hidden")[0]["mention"] == "example.com"
    assert not indicator_targets("內部 localhost、127.0.0.1、電話 0912345678、縮寫地址 0x1234")


def test_indicator_queries_share_existing_limit_and_keep_identifier_near_snippet():
    from sentinel.entity_search import EntitySearch, indicator_targets

    calls = []
    address = "0x" + "b" * 40
    def vendor(request):
        import json
        calls.append(json.loads(request.content)["query"])
        return httpx.Response(200, json={"results": [{"url": "https://example.org/report", "title": "Historical report", "content": "intro " * 400 + address + " linked to a historical theft"}]})
    search = EntitySearch({"TAVILY_API_KEY": "x"}, httpx.Client(transport=httpx.MockTransport(vendor)))
    targets = indicator_targets("查 " + address)
    result = search.check([], None, targets=targets)
    assert len(calls) <= 3
    assert all('"' + address + '"' in q for q in calls)
    assert "Ethereum" not in " ".join(calls)
    assert address in result["sources"][0]["content"]
    assert result["entities"][0]["mention"] == address


def test_secret_policy_query_targets_the_claim_not_just_the_product_name():
    from sentinel.entity_search import EntitySearch

    queries = []
    search = EntitySearch({"TAVILY_API_KEY": "x"})
    search._query = lambda q: (queries.append(q) or ("ok", []))
    search.check([{"id": "e1", "type": "product", "mention": "Example Wallet"}], None, concerns=["secret_request"])
    assert '"Example Wallet"' in queries[0]
    assert "recovery phrase" in queries[0]


def test_simplified_secret_request_is_not_dropped():
    result = engine({"summary": "對方索取助記詞。", "signals": [], "post_intent": "risk_request", "risk_observations": [
        {"kind": "secret_request", "quote": "交出助记词", "context": "target"},
    ]}).analyze("有人要我交出助记词才能解锁。")
    assert result["level"] == "high"


def test_domain_search_does_not_merge_hyphenated_or_suffix_identifiers():
    from sentinel.entity_search import EntitySearch, indicator_targets

    def vendor(request):
        return httpx.Response(200, json={"results": [
            {"url": "https://news.example.org/a", "title": "Other", "content": "walletcheck.com was seized"},
            {"url": "https://news.example.org/b", "title": "Other", "content": "wallet-check.com.evil.com phishing"},
            {"url": "https://news.example.org/c", "title": "Exact", "content": "wallet-check[.]com historical report"},
        ]})
    search = EntitySearch({"TAVILY_API_KEY": "x"}, httpx.Client(transport=httpx.MockTransport(vendor)))
    result = search.check([], None, targets=indicator_targets("查 wallet-check.com"))
    assert [s["title"] for s in result["sources"]] == ["Exact"]


def test_general_discussion_does_not_clear_a_target_wallet_flag():
    instance = engine({"summary": "一般討論。", "signals": [], "post_intent": "general"})
    instance.addresses.lookup = lambda a: {"address": a, "status": "ok", "flags": ["stealing_attack"], "chain_id": 56}
    result = instance.analyze("一般討論收款地址 0x" + "a" * 40)
    assert result["level"] == "high"


def test_account_history_does_not_override_warning_context():
    summary = "這是提醒讀者留意歷史風險帳號的防詐筆記。"
    instance = engine({"summary": summary, "signals": [], "post_intent": "warning"})
    instance.account_research.check = lambda *args: {"status": "completed", "assessments": [{"verdict": "scam_association_reported"}]}
    result = instance.analyze("防詐筆記提醒大家別付錢給來源不明的帳號。")
    assert result["level"] == "unknown"
    assert result["summary"] == summary
    assert result["account_check"]["assessments"]


def test_domain_source_matching_accepts_only_the_same_optional_www_host():
    from sentinel.entity_search import indicator_match

    assert indicator_match("https://www.wallet-check.com/", "wallet-check.com", "domain")
    assert not indicator_match("https://www.wallet-check.com.evil.com/", "wallet-check.com", "domain")
    assert not indicator_match("https://other.wallet-check.com/", "wallet-check.com", "domain")


def test_search_evidence_promotes_historical_domain_risk_with_exact_official_source():
    from sentinel.public_risk import search_risk_evidence
    result = search_risk_evidence({"entities": [{"id": "ioc1", "type": "domain", "mention": "fraud.example"}],
        "sources": [{"id": "s1", "entity_ids": ["ioc1"], "url": "https://www.justice.gov/opa/pr/example",
                     "title": "Domain seized", "content": "The domain fraud.example was seized for cryptocurrency investment fraud."}],
        "findings": [{"entity_id": "ioc1", "source_ids": ["s1"], "summary": "fraud.example 曾用於投資詐騙並被查扣。"}]})
    assert result["level"] == "high"
    assert result["source_ids"] == ["s1"]
    assert result["scope"] == "historical"


def test_search_evidence_does_not_promote_unrelated_or_weak_source():
    from sentinel.public_risk import search_risk_evidence
    result = search_risk_evidence({"entities": [{"id": "ioc1", "type": "domain", "mention": "fraud.example"}],
        "sources": [{"id": "s1", "entity_ids": ["ioc1"], "url": "https://news.example.org/a",
                     "title": "Scam news", "content": "other.example was seized for fraud. fraud.example is mentioned."}],
        "findings": [{"entity_id": "ioc1", "source_ids": ["s1"], "summary": "fraud.example 是詐騙網站。"}]})
    assert result["level"] == "unknown"


def test_traditional_source_quote_accepts_simplified_model_quote_but_keeps_original():
    from sentinel.public_risk import validate_observations
    original = "有人自稱客服，要我交出助記詞，並立即升級。"
    rows = validate_observations([{"kind": "secret_request", "quote": "交出助记词", "context": "reported_request"}], original)
    assert rows == [{"kind": "secret_request", "quote": "交出助記詞", "context": "reported_request"}]


def test_reported_fake_support_request_is_not_education_context():
    from sentinel.public_risk import resolve_intent
    text = "有人冒稱 MetaMask 支援人員，說錢包即將停用，要求立刻做帳號升級，卻不提供正式說明。"
    assert resolve_intent(text, "warning") == "risk_request"
    assert resolve_intent("防詐提醒：假客服會要求升級帳號，請勿理會。", "warning") == "warning"


def test_relation_question_separates_indicator_risk_from_claim_verdict():
    from sentinel.public_risk import relation_question
    assert relation_question("兩個地址同列清單，就說同一人控制；沒有交易路徑，這個關聯能成立嗎？")
    assert not relation_question("這個地址曾與詐騙有關嗎？")


def test_simplified_quote_promotes_reported_secret_request_in_full_flow():
    text = "有人自稱錢包客服，要我交出助記詞。"
    result = engine({"summary": "疑似索取助記詞。", "signals": [], "post_intent": "risk_request",
                     "risk_observations": [{"kind": "secret_request", "quote": "交出助记词", "context": "reported_request"}]}).analyze(text)
    assert result["level"] == "high"
    assert result["risk_observations"][0]["quote"] == "交出助記詞"


def test_fake_support_report_stays_risk_request_in_full_flow():
    text = "有人冒稱 MetaMask 支援人員，說錢包即將停用，要求立刻做帳號升級。"
    result = engine({"summary": "假客服要求升級。", "signals": [], "post_intent": "warning"}).analyze(text)
    assert result["post_intent"] == "risk_request"


def test_relation_question_keeps_flagged_indicator_but_claim_unknown():
    address = "0x" + "a" * 40
    instance = engine({"summary": "關聯缺乏證據。", "signals": [], "post_intent": "general"})
    instance.addresses.lookup = lambda a: {"address": a, "status": "ok", "flags": ["stealing_attack"], "chain_id": 56}
    result = instance.analyze("有人把 " + address + " 與另一事件同列，就說同一人控制。沒有交易路徑，這個關聯能成立嗎？")
    assert result["indicator_level"] == "high"
    assert result["level"] == "unknown"
    assert result["relation_verdict"] == "insufficient_evidence"
