from sentinel.public_intelligence import PublicIntelligence
from sentinel.threads_bot import format_reply


def engine():
    intelligence = PublicIntelligence({})
    calls = []

    def lookup(address):
        calls.append(address)
        return {
            "address": address,
            "status": "ok",
            "flags": ["phishing_activities"] if len(calls) == 1 else [],
            "chain_id": 56,
            "provider": "GoPlus",
        }

    intelligence.addresses.lookup = lookup
    return intelligence, calls


def test_every_detected_address_remains_visible_and_summary_combines_results():
    intelligence, calls = engine()
    text = " ".join("0x" + f"{n:040x}" for n in range(6))
    result = intelligence.analyze("保證獲利，先繳稅才能出金。" + text + "請小心")
    assert len(result["addresses"]) == 6
    assert len(calls) == 2
    assert result["addresses"][2]["status"] == "not_checked"
    assert result["topic"] == "crypto"
    assert "6" in result["final_summary"]
    assert "風險" in result["final_summary"]
    assert "事實查核" in result["final_summary"]
    reply = format_reply(result)
    assert "總結：" in reply
    assert len(reply) <= 500


def test_non_evm_address_is_reported_without_querying_wrong_chain():
    intelligence, calls = engine()
    result = intelligence.analyze("收款：TJRabPrwbZy45sbavfcjinPJC18kjpRTv8。")
    assert not calls
    assert result["addresses"][0]["kind"] == "tron"
    assert result["addresses"][0]["status"] == "unsupported"
    assert "未完成" in result["final_summary"] or "尚未" in result["final_summary"]


def test_external_fact_verdict_does_not_override_wallet_risk_or_become_crime_finding():
    intelligence, calls = engine()

    class Fact:
        def check(self, text):
            return {
                "status": "completed",
                "provider": "vTaiwan Fact Check",
                "verdict": "supported",
                "evidence_available": True,
                "sources": [{"url": "https://cofacts.tw/article/example", "type": "cofacts_human"}],
            }

    intelligence.fact_checker = Fact()
    result = intelligence.analyze("地址0x" + "a" * 40 + "。")
    assert result["level"] == "high"
    assert result["fact_check"]["verdict"] == "supported"
    assert "風險" in result["final_summary"]
    assert "證據支持" in result["final_summary"]
