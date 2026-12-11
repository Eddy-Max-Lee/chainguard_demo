"""Evidence-grounded final synthesis; external fact judgments do not clear wallet risk."""

from .fact_check import VERDICTS


def final_summary(addresses, signals, fact, post_intent=None, relation_focus=False):
    parts = []
    if addresses:
        checked = sum(a.get("status") == "ok" for a in addresses)
        flagged = sum(bool(a.get("flags")) for a in addresses)
        parts.append(f"辨識 {len(addresses)} 個地址，完成 {checked} 個情報查詢。")
        if flagged:
            parts.append(f"{flagged} 個地址命中風險標籤。")
        if checked < len(addresses):
            parts.append("其餘地址查核未完成。")
    if signals:
        parts.append(f"文字有 {len(signals)} 項風險訊號。")
    if fact.get("status") == "completed":
        verdict = fact.get("verdict", "insufficient_evidence")
        if not fact.get("evidence_available"):
            verdict = "insufficient_evidence"
        parts.append("事實查核：" + VERDICTS.get(verdict, "證據不足") + "（服務判斷）。")
    else:
        reason = {
            "not_configured": "待授權",
            "forbidden": "來源未獲授權",
            "payment_required": "需要付款",
            "rate_limited": "限流",
            "not_applicable": "未提供可查核主張",
        }.get(fact.get("status"), "服務未完成")
        parts.append("事實查核未完成（" + reason + "）。")
    if post_intent in {"warning", "education"}:
        parts.append("本段為提醒、教育或一般討論；引用實體的歷史標記不代表貼文本身在招攬操作。")
        return "".join(parts)
    if relation_focus:
        parts.append("各指標的風險紀錄不能單獨證明彼此由同一人或團隊控制；關聯仍待查證。")
        return "".join(parts)
    parts.append(
        "建議先暫停付款並核實。"
        if signals or any(a.get("flags") for a in addresses)
        else "目前不能確認交易安全或認定犯罪。"
    )
    return "".join(parts)
