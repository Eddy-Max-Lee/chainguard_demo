"""Bounded, public-only Threads conversation helpers."""

import re

from .public_intelligence import LEGAL_REQUEST_RE, URL_RE
from .wallet_addresses import address_key, extract_addresses


def question_text(text, username):
    return re.sub(r"@" + re.escape(username) + r"\b", "", text or "", flags=re.I).strip()[:2000]


def support_mode(question):
    if LEGAL_REQUEST_RE.search(question):
        return "legal"
    if re.search(r"自責|害怕|難過|焦慮|睡不著|崩潰|很慌|情緒|被騙.*難受", question):
        return "emotional"
    if re.search(r"已(?:經)?(?:轉帳|付款|匯款)|已經轉了|錢.*(?:轉|匯).*出去", question):
        return "legal"
    return "general"


def conversation_mode(question, messages):
    mode = support_mode(question)
    if mode != "general":
        return mode
    short_answer = re.match(
        r"^(?:(?:我在|人在|住在)?(?:台灣|臺灣|美國|香港|日本|中國|中国|澳洲|加拿大|新加坡|英國)|(?:有|沒有|還沒有|是|不是)[。.!！?？]*$)",
        question,
    )
    if short_answer:
        for previous in reversed(messages[:-1][-2:]):
            if (previous["role"] == "user" and support_mode(previous["content"]) == "legal") or (
                previous["role"] == "assistant" and "一般法律求助資訊" in previous["content"]
            ):
                return "legal"
    return mode


def analysis_request(question):
    question = re.sub(r"[\s，。！？!?～~、：:]+", "", question)
    return not question or bool(
        re.fullmatch(
            r"(?:請|麻煩)?(?:幫我)?(?:分析(?:一下|看看)?|(?:查核|核實|查證)(?:一下)?|查一下|看看|看一下|這是真的嗎|這個是真的嗎|真的假的|這是詐騙嗎|是不是詐騙)",
            question,
        )
    )


def needs_refresh(question, analysis):
    if re.search(r"重查|再查|重新查|重新分析|更新情報|即時查", question):
        return True
    known_addresses = {address_key(a) for a in analysis.get("addresses", [])}
    if any(address_key(a) not in known_addresses for a in extract_addresses(question)):
        return True
    known_urls = {a.get("url") for a in analysis.get("links", [])}
    return any(url not in known_urls for url in URL_RE.findall(question))


def public_reply_body(text):
    # Handoffs contain the actual public answer, without nesting earlier bearer links.
    return re.split(r"\n(?:繼續這次查核｜|詳細查核、情緒支持與法律求助：)", text or "")[0][:600]


def conversation_region(messages):
    # Jurisdiction is user-supplied; never infer it from the bot's own prior wording.
    for message in reversed(messages):
        if message["role"] != "user":
            continue
        text = message["content"]
        if re.search(
            r"(?:我在|人在|住在|所在地[是為：:]?)\s*(?:台灣|臺灣)|^\s*(?:台灣|臺灣)[。.!！]*\s*$",
            text,
        ):
            return "TW"
        if re.search(
            r"(?:我在|人在|住在)\s*(?:美國|香港|日本|中國|中国|澳洲|加拿大|新加坡|英國)", text
        ):
            return "OTHER"
    return "OTHER"


def format_followup(answer, url=None, mode="general"):
    label = {
        "rules_fallback": "\n（依既有情報整理，非 AI 回覆）",
        "grounded_information": "\n（一般法律求助資訊）",
        "safety_response": "\n（安全支持）",
    }.get(answer.get("mode"), "")
    body = "🛡️ 接續這次對話\n" + answer["reply"][:280] + label
    if not url:
        return body
    action = {"legal": "接著整理證據與求助步驟 →", "emotional": "接著聊聊，整理下一步 →"}.get(
        mode, "帶著這段對話繼續 →"
    )
    footer = "\n繼續這次查核｜" + action + "\n" + url
    return body[: 500 - len(footer)] + footer
