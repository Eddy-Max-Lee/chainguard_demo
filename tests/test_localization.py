"""Generated prose is localized without rewriting evidence or cached records."""

from copy import deepcopy

from sentinel.localization import localize_analysis, localize_reply, to_traditional


def test_to_traditional_converts_generated_prose():
    assert to_traditional("这是风险，请检查软件和网络。") == "這是風險，請檢查軟體和網路。"


def test_to_traditional_preserves_unicode_urls_code_handles_and_wallets():
    wallet = "0x" + "a" * 40
    text = f"这是风险 https://example.com/稳定收益?q=软件 @稳定收益 {wallet} `检查软件` ```json\n检查软件\n```"
    result = to_traditional(text)
    assert result == text.replace("这是风险", "這是風險")


def test_protected_literal_and_quoted_source_are_preserved_in_narrative():
    assert to_traditional("这是风险，每天稳定收益3%，请检查。", ("每天稳定收益3%",)) == (
        "這是風險，每天稳定收益3%，請檢查。"
    )
    assert to_traditional("这是风险：「每天稳定收益3%」。") == "這是風險：「每天稳定收益3%」。"


def test_localize_analysis_copies_cached_analysis_preserving_raw_evidence_and_metadata():
    quote = "每天稳定收益3%"
    source = {"title": "稳定收益说明", "content": "检查软件", "url": "https://example.com/软件"}
    payload = {
        "summary": f"这是风险：{quote}",
        "title": "风险说明", "notice": "请检查", "final_summary": "这是风险",
        "analyzed_text": quote, "original_text": "检查软件", "content": "用户内容",
        "signals": [{"name": "guaranteed_profit", "label": "保证收益", "quote": quote}],
        "named_entities": [{"mention": "稳定公司", "canonical_name": "稳定公司", "name": "稳定公司", "quote": "稳定公司提供服务", "context_role": "提供软件服务"}],
        "search_check": {"notice": "请检查", "findings": [{"summary": "这是风险", "sources": [source]}], "sources": [source], "query": "稳定公司", "checked_at": "2026-12-07T10:00:00Z"},
        "fact_check": {"feedback": "这是风险", "sources": [source]},
        "data_gaps": ["检查失败"], "pending_checks": ["检查网络"],
        "addresses": [{"address": "0x" + "a" * 40, "value": "稳定收益", "label": "风险地址"}],
        "model": "软件-model", "provider": "软件-provider", "metadata": {"title": "检查软件", "checked_at": "原始时间"},
    }
    before = deepcopy(payload)
    result = localize_analysis(payload)
    assert payload == before
    assert result is not payload
    assert result["summary"] == "這是風險：每天稳定收益3%"  # explicit identifier value stays verbatim
    assert result["title"] == "風險說明"
    assert result["notice"] == "請檢查"
    assert result["final_summary"] == "這是風險"
    assert result["signals"][0] == {"name": "guaranteed_profit", "label": "保證收益", "quote": quote}
    assert result["named_entities"][0]["context_role"] == "提供軟體服務"
    for field in ("name", "mention", "canonical_name", "quote"):
        assert result["named_entities"][0][field] == payload["named_entities"][0][field]
    assert result["search_check"]["findings"][0]["summary"] == "這是風險"
    assert result["search_check"]["findings"][0]["sources"] == [source]
    assert result["search_check"]["sources"] == [source]
    assert result["search_check"]["checked_at"] == "2026-12-07T10:00:00Z"
    assert result["fact_check"]["feedback"] == "這是風險"
    assert result["fact_check"]["sources"] == [source]
    assert result["data_gaps"] == ["檢查失敗"]
    assert result["pending_checks"] == ["檢查網路"]
    for field in ("analyzed_text", "original_text", "content", "model", "provider", "metadata"):
        assert result[field] == payload[field]
    assert result["addresses"][0]["address"] == payload["addresses"][0]["address"]
    assert result["addresses"][0]["value"] == "稳定收益"
    result["search_check"]["sources"][0]["title"] = "changed"
    assert payload == before


def test_dialogue_preserves_user_content_and_localizes_assistant_content():
    payload = {"messages": [
        {"role": "user", "content": "这是风险，每天稳定收益3%"},
        {"role": "assistant", "content": "这是风险：「每天稳定收益3%」，请检查。"},
    ]}
    result = localize_analysis(payload)
    assert result["messages"][0] == payload["messages"][0]
    assert result["messages"][1]["content"] == "這是風險：「每天稳定收益3%」，請檢查。"


def test_localize_reply_preserves_raw_quotes_and_sources():
    payload = {"reply": "这是风险，每天稳定收益3%，请检查。", "notice": "检查失败", "evidence": [{"quote": "每天稳定收益3%"}], "sources": [{"title": "风险来源", "content": "软件"}]}
    result = localize_reply(payload)
    assert result["reply"] == "這是風險，每天穩定收益3%，請檢查。"
    assert result["notice"] == "檢查失敗"
    assert result["sources"] == payload["sources"]
    assert payload["reply"].startswith("这是风险")


def test_raw_entity_mention_repeated_in_summary_is_preserved():
    result = localize_analysis({"summary": "稳定软件公司，这是风险。", "named_entities": [{"mention": "稳定软件公司", "quote": "稳定软件公司"}]})
    assert result["summary"] == "稳定软件公司，這是風險。"


def test_unknown_strings_are_unchanged_and_localization_is_idempotent():
    payload = {"summary": "这是风险", "status": "软件状态", "custom": "检查软件", "count": 3, "optional": None}
    result = localize_analysis(payload)
    assert result["status"] == payload["status"]
    assert result["custom"] == payload["custom"]
    assert result["count"] == 3
    assert result["optional"] is None
    assert localize_analysis(result) == result


def test_public_response_boundary_localizes_cached_and_resumed_analysis(tmp_path):
    from fastapi.testclient import TestClient

    from sentinel.public_app import create_public_app
    class Intelligence:
        configured=False
        def get_cached_analysis(self, _):
            return {'level':'high','summary':'陌生账号诱导投资，存在风险。','analyzed_text':'稳赚不赔','signals':[{'label':'稳赚承诺','quote':'稳赚不赔'}]}
        def chat(self,*_):
            return {'reply':'请暂停转账，保存证据。','mode':'llm','model':'test'}
    app=create_public_app({'PUBLIC_COOKIE_PATH':'/','COMMUNITY_DB_PATH':str(tmp_path/'community.db'),'HANDOFF_DB_PATH':str(tmp_path/'handoff.db')},intelligence=Intelligence())
    with TestClient(app,base_url='https://panoviz.xyz',headers={'Origin':'https://panoviz.xyz','X-ChainGuard-Request':'1'}) as c:
        c.post('/api/session')
        result=c.post('/api/analyze',json={'content':'测试文字'}).json()
        assert result['summary']=='陌生帳號誘導投資，存在風險。'
        assert result['signals'][0]['quote']=='稳赚不赔'
        reply = c.post('/api/chat',json={'message':'怎么办'}).json()['reply']
        assert reply.startswith('請暫停轉帳，儲存證據。')
        assert '你是透過哪個平台接觸對方' in reply
        assert reply.count('？') == 1


def test_unquoted_reused_source_fragments_in_generated_summary_are_traditional():
    source = "陌生账号，制造资讯差焦虑，承诺稳赚利"
    payload = {"summary": source, "signals": [{"quote": "陌生账号"}, {"quote": "制造资讯差焦虑，承诺稳赚利"}], "analyzed_text": source}
    result = localize_analysis(payload)
    assert result["summary"] == "陌生帳號，製造資訊差焦慮，承諾穩賺利"
    assert result["signals"] == payload["signals"]
