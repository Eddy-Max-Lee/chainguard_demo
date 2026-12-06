import sqlite3
import time

from sentinel.handoffs import HandoffStore, continuation_context

ADDRESS = "0x9c86f79d79dc6ef4f7b9ac6c28a836a7474cf0b0"


def sample():
    return {
        "level": "high",
        "title": "有明顯風險訊號",
        "summary": "先別付款",
        "analyzed_text": "先繳費才能出金 " + ADDRESS,
        "signals": [{"label": "出金前要求繳費", "quote": "先繳費才能出金"}],
        "addresses": [
            {"address": ADDRESS, "chain_id": 56, "status": "ok", "flags": ["phishing_activities"]}
        ],
        "links": [],
        "data_gaps": [],
        "mode": "llm",
        "model": "test",
        "content_status": "pasted_text",
    }


def test_handoff_persistence_expiry_and_unpredictable_id(tmp_path):
    path = tmp_path / "cases.sqlite3"
    store = HandoffStore(path)
    token = store.create(sample())
    assert len(token) >= 40
    assert token not in path.read_bytes().decode(errors="ignore")
    other = HandoffStore(path)
    snapshot = other.get(token)
    assert snapshot["analysis"]["analyzed_text"].endswith(ADDRESS)
    assert snapshot["original_text"].endswith(ADDRESS)
    assert snapshot["analysis"]["pending_checks"]
    assert snapshot["opening"]["mode"] == "scripted"
    assert "接續剛才的查核" in snapshot["opening"]["content"]
    assert "0x9c86…f0b0" in snapshot["opening"]["content"]
    assert other.get("a" * 43) is None
    with sqlite3.connect(path) as c:
        c.execute("UPDATE handoffs SET expires=?", (time.time() - 1,))
    assert store.get(token) is None
    assert store.prune() == 1


def test_continuation_distinguishes_chain_scope_and_missing_results():
    result = sample()
    context = continuation_context(result)
    assert any("鏈" in p for p in context["pending_checks"])
    result["addresses"][0].update(status="unavailable", flags=[])
    context = continuation_context(result)
    assert "尚未確認" in context["opening"]["content"]
    assert any(ADDRESS in p for p in context["pending_checks"])


def test_opening_uses_chain_already_stated_in_original(tmp_path):
    result = sample()
    result["analyzed_text"] += " 使用網路：BNB Smart Chain（BEP20）"
    token = HandoffStore(tmp_path / "cases.sqlite3").create(result)
    snapshot = HandoffStore(tmp_path / "cases.sqlite3").get(token)
    assert snapshot["analysis"]["claimed_chain"] == "BNB Smart Chain（BEP20）"
    opening = snapshot["opening"]["content"]
    assert "原文標示" in opening
    assert "哪條鏈" not in opening
    assert "已經轉帳" in opening


def test_tron_case_opening_does_not_claim_bnb_was_queried(tmp_path):
    token = HandoffStore(tmp_path / "cases.sqlite3").create(
        {
            "analyzed_text": "TRON 地址 TJRabPrwbZy45sbavfcjinPJC18kjpRTv8",
            "addresses": [
                {
                    "address": "TJRabPrwbZy45sbavfcjinPJC18kjpRTv8",
                    "kind": "tron",
                    "status": "unsupported",
                    "chain_id": None,
                    "flags": [],
                }
            ],
            "fact_check": {"status": "not_configured"},
            "final_summary": "事實查核未完成。",
        }
    )
    snapshot = HandoffStore(tmp_path / "cases.sqlite3").get(token)
    assert "BNB" not in snapshot["opening"]["content"]
    assert snapshot["analysis"]["claimed_chain"] == "TRON（TRC20）"
    assert snapshot["analysis"]["fact_check"]["status"] == "not_configured"
    assert snapshot["analysis"]["final_summary"]
