"""Source-bound observations for public posts; separate from withdrawal policy."""

import re

INTENTS = {"risk_request", "warning", "education", "general", "insufficient"}
REFERENCE_INTENTS = {"warning", "education"}
OBSERVATIONS = {
    "secret_request": ("要求提供助記詞／私鑰", "high"),
    "credential_request": ("要求提供密碼／驗證碼", "high"),
    "brand_impersonation": ("具體品牌／網域仿冒疑點", "medium"),
    "dangerous_approval": ("不明簽署／授權請求", "medium"),
    "recovery_fee": ("追款前要求預付費用", "high"),
}
CONTEXTS = {"target", "reported_request", "quoted_warning", "education", "negated", "uncertain"}
PROMPT = (
    '另回 post_intent="risk_request|warning|education|general|insufficient"，辨識整段貼文／提問語境。'
    "risk_request 包含求助者轉述實際風險操作，不因使用者在求助就忽略被描述的行為。"
    "純防詐提醒、教育與否定請求分別標示；缺乏具體資料不直接認定詐騙。"
    '另回 risk_observations 陣列，最多4項，每項 {"kind":"secret_request|credential_request|brand_impersonation|dangerous_approval|recovery_fee",'
    '"quote":"逐字原文證據，200字內", "context":"target|reported_request|quoted_warning|education|negated|uncertain"}。'
    "只有實際目標／轉述操作請求使用 target 或 reported_request；防詐引用危險字詞不是實際操作請求。"
    "secret_request 指向他人交出助記詞、私鑰、恢復詞；credential_request 指要求交出登入密碼或驗證碼。"
    "brand_impersonation 需有具體仿冒疑點，如品牌網域拼字差異或假驗證入口；僅自稱某人團隊、無認證或同名，不足以推定冒用。"
    "dangerous_approval 是具體不明簽署／授權操作；單純討論 approve 或價格下跌不是風險證據。"
    "recovery_fee 指追款服務要求先付款。不得捏造工具查核、歷史事件、真實帳號存在或關聯。"
    "沒有符合的具體觀察回空陣列，quote 必須逐字出現於原文。"
)


def validate_observations(items, text):
    if not isinstance(items, list):
        return []
    result, seen = [], set()
    for item in items[:8]:
        if not isinstance(item, dict):
            continue
        kind, quote, context = item.get("kind"), item.get("quote"), item.get("context")
        if (
            not isinstance(kind, str) or kind not in OBSERVATIONS
            or not isinstance(quote, str) or not 2 <= len(quote) <= 500 or quote not in text
            or not isinstance(context, str) or context not in CONTEXTS
        ):
            continue
        if kind == "secret_request" and not re.search(r"助記詞|助记词|私鑰|私钥|恢復詞|恢复词|recovery\s+phrase|seed\s+phrase|private\s+key", quote, re.I):
            continue
        if kind == "credential_request" and not re.search(r"密碼|密码|驗證碼|验证码|OTP|password|verification\s+code", quote, re.I):
            continue
        key = (kind, quote, context)
        if key not in seen:
            seen.add(key)
            result.append({"kind": kind, "quote": quote, "context": context})
    return result


def observation_signals(observations, intent):
    if intent in REFERENCE_INTENTS:
        return []
    return [
        {"name": item["kind"], "label": OBSERVATIONS[item["kind"]][0], "quote": item["quote"]}
        for item in observations if item["context"] in {"target", "reported_request"}
    ]


def public_level(signals, flagged, intent):
    if intent in REFERENCE_INTENTS:
        return "unknown"
    critical = any(OBSERVATIONS.get(s.get("name"), (None, None))[1] == "high" for s in signals)
    return "high" if flagged or critical or len(signals) >= 2 else "medium" if signals else "unknown"
