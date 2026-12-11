"""Source-bound observations for public posts; separate from withdrawal policy."""

import re
from urllib.parse import urlsplit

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
    "只有實際目標／轉述操作請求使用 target 或 reported_request；求助者轉述假客服要求升級，屬 risk_request；防詐引用危險字詞不是實際操作請求。"
    "secret_request 指向他人交出助記詞、私鑰、恢復詞；credential_request 指要求交出登入密碼或驗證碼。"
    "brand_impersonation 需有具體仿冒疑點，如品牌網域拼字差異或假驗證入口；僅自稱某人團隊、無認證或同名，不足以推定冒用。"
    "dangerous_approval 是具體不明簽署／授權操作；單純討論 approve 或價格下跌不是風險證據。"
    "recovery_fee 指追款服務要求先付款。不得捏造工具查核、歷史事件、真實帳號存在或關聯。"
    "沒有符合的具體觀察回空陣列，quote 必須逐字出現於原文，繁簡字形也須與原文一致。"
)

_SIMPLE_TO_TRAD = str.maketrans({"记": "記", "词": "詞", "钥": "鑰", "复": "復", "证": "證", "码": "碼", "号": "號", "帐": "帳", "户": "戶", "称": "稱", "说": "說", "钱": "錢", "转": "轉", "链": "鏈", "骗": "騙", "险": "險", "网": "網", "设": "設", "级": "級"})


def original_quote(quote, text):
    """Accept a small script conversion only when the original span is unambiguous."""
    if quote in text:
        return quote
    converted = quote.translate(_SIMPLE_TO_TRAD)
    if converted == quote:
        return None
    spans = [text[i:i + len(quote)] for i in range(len(text) - len(quote) + 1)
             if text[i:i + len(quote)].translate(_SIMPLE_TO_TRAD) == converted]
    return spans[0] if len(spans) == 1 else None


def resolve_intent(text, intent):
    if intent not in REFERENCE_INTENTS:
        return intent
    if re.search(r"防詐|防诈|提醒|教學|教学|範例|范例|不要|請勿|请勿", text[:12]):
        return intent
    reported = re.search(r"有人.{0,35}(?:冒稱|冒充|自稱|自称).{0,80}(?:要求|要我|叫我|催我)", text)
    return "risk_request" if reported else intent


def relation_question(text):
    relation = re.search(r"同一(?:人|個人|个人|團隊|团队|客服|主嫌|控制者)|同夥|同伙|關聯|关联|人與案|人与案", text)
    doubt = re.search(r"沒有.{0,22}(?:證據|证据|路徑|路径|連結|链接)|能(?:否|不能|夠|够).{0,18}(?:證明|证明|成立|確認|确认)|只憑|只凭|就(?:說|说|斷言|断言)", text)
    return bool(relation and doubt)


def search_risk_evidence(search):
    """Promote only source bound, exact indicator history. Snippets are not live status."""
    result = {"level": "unknown", "scope": "unverified", "source_ids": [], "indicators": []}
    entities = {e.get("id"): e for e in search.get("entities", []) if isinstance(e, dict)}
    sources = {s.get("id"): s for s in search.get("sources", []) if isinstance(s, dict)}
    risk = re.compile(r"fraud|fraudulent|scam|phish|seiz(?:e|ed|ure)|defraud|詐騙|诈骗|釣魚|钓鱼|查扣|查封", re.I)
    for entity in entities.values():
        if entity.get("type") not in {"domain", "wallet"}:
            continue
        mention = entity.get("mention", "")
        if not mention:
            continue
        matched = []
        for sid, source in sources.items():
            if not source or entity["id"] not in source.get("entity_ids", []):
                continue
            from .entity_search import indicator_match
            content = source.get("content", "")
            match = indicator_match(content, mention, entity["type"])
            host = (urlsplit(source.get("url", "")).hostname or "").lower()
            official = host == "justice.gov" or host.endswith(".justice.gov") or host == "fbi.gov" or host.endswith(".fbi.gov") or host == "secretservice.gov" or host.endswith(".secretservice.gov")
            if not match or not (risk.search(content[match.end():match.end() + 180]) or official and risk.search(content[max(0, match.start() - 200):match.start()])):
                continue
            matched.append((sid, official))
        if matched:
            result["source_ids"].extend(sid for sid, _ in matched)
            result["indicators"].append(mention)
            if any(official for _, official in matched) or len(matched) >= 2:
                result["level"] = "high"
            elif result["level"] != "high":
                result["level"] = "medium"
    if result["source_ids"]:
        result["scope"] = "historical"
        result["source_ids"] = list(dict.fromkeys(result["source_ids"]))[:5]
        result["indicators"] = list(dict.fromkeys(result["indicators"]))
    return result


def validate_observations(items, text):
    if not isinstance(items, list):
        return []
    result, seen = [], set()
    for item in items[:8]:
        if not isinstance(item, dict):
            continue
        kind, quote, context = item.get("kind"), item.get("quote"), item.get("context")
        quote = original_quote(quote, text) if isinstance(quote, str) else None
        if (
            not isinstance(kind, str) or kind not in OBSERVATIONS
            or not isinstance(quote, str) or not 2 <= len(quote) <= 500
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
