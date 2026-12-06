import re
from decimal import Decimal

from .models import Withdrawal

POLICY_VERSION = "demo-policy-1.0"
SIGNALS = {
    "stranger": (
        "陌生人／網路投資老師引導",
        r"投資老師|網路老師|網友|陌生人|網路上認識|網路認識|交友軟體",
    ),
    "guaranteed_returns": (
        "保證獲利或固定高報酬",
        r"保證獲利|保證收益|穩賺|保本|每日\s*\d+\s*%|每天\s*\d+\s*%|穩定收益",
    ),
    "advance_fee": ("出金前要求繳費", r"先繳稅|先繳費|出金.*(?:繳|稅|費)|解凍金|保證金|繳稅.*出金"),
    "secrecy": ("要求保密", r"保密|不要告訴|不能告訴|別跟.*說"),
    "pressure": ("催促付款或限時名額", r"限時|限量|名額|馬上轉|立即匯|今天.*(?:截止|轉帳)|催促"),
    "proxy_transfer": ("代他人轉帳", r"代.*轉帳|幫.*匯款|代收|代付"),
}


def extract_signals(text: str) -> list[str]:
    # Negation support is intentionally narrow; context interpretation belongs to the LLM.
    cleaned = re.sub(
        r"(?:沒有|並無|不曾|未曾|並未|不會)(?:任何)?(?:保證獲利|保證收益|保本|保密)", "", text
    )
    return [name for name, (_, pattern) in SIGNALS.items() if re.search(pattern, cleaned)]


def next_question(signals):
    if "stranger" not in signals:
        return "這個收款地址是您自己的錢包，還是由其他人提供？您是如何認識對方的？"
    if "guaranteed_returns" not in signals:
        return "對方是否提到保證獲利、保本，或固定的每日收益？"
    if "advance_fee" not in signals:
        return "對方有沒有要求先繳稅、手續費或解凍金，才能提領資金？"
    if "secrecy" not in signals:
        return "對方是否要求保密，或催促您立即轉帳？"
    return "建議先暫停轉帳，透過官方管道獨立確認對方身分。您願意讓風控人員協助複核嗎？"


def assess(w: Withdrawal, intelligence: dict, signals: list[str]) -> dict:
    reasons = []
    score = 0
    rules = [
        (w.account_age_days < 7, 15, "新開立帳戶（未滿 7 天）"),
        (w.first_withdrawal, 15, "首次出金"),
        (w.new_address, 15, "首次使用收款地址"),
        (w.recent_deposit, 20, "短時間入金後立即出金"),
        (w.amount > w.historical_average * Decimal("3"), 20, "金額超過歷史平均 3 倍"),
    ]
    for applies, points, reason in rules:
        if applies:
            score += points
            reasons.append({"source": "account_rule", "reason": reason, "points": points})
    flags = intelligence.get("flags", [])
    if flags:
        score += 70
        reasons.append(
            {
                "source": "address_intelligence",
                "reason": "第三方風險標籤：" + ", ".join(flags),
                "points": 70,
            }
        )
    valid_signals = sorted(set(signals) & SIGNALS.keys())
    for name in valid_signals:
        score += 25
        reasons.append({"source": "care", "reason": SIGNALS[name][0], "points": 25})
    gaps = []
    if intelligence.get("status") != "ok":
        gaps.append("地址風險情報未取得，不能視為安全")
    if intelligence.get("chain_status") == "unavailable":
        gaps.append("鏈上查詢未完成")
    score = min(score, 100)
    level = "high" if score >= 60 else "medium" if score >= 25 or gaps else "low"
    decision = (
        "manual_review"
        if level == "high" or gaps
        else "care_required"
        if level == "medium"
        else "standard_review"
    )
    return {
        "score": score,
        "level": level,
        "decision": decision,
        "reasons": reasons,
        "signals": valid_signals,
        "data_gaps": gaps,
        "policy_version": POLICY_VERSION,
        "notice": "展示門檻尚未校準；風險標籤不等於犯罪，未命中不代表安全。",
    }
