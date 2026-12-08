"""Single-entity public lookup and private-session report preparation."""

import secrets
from pathlib import Path

from .community import extract_entities
from .localization import localize_analysis
from .public_intelligence import safe_url
from .wallet_addresses import extract_addresses


def community_path(config):
    return config.get("COMMUNITY_DB_PATH") or str(
        Path(config["ANALYSIS_DB_PATH"]).parent / "community.sqlite3"
    )


def prepare_analysis(result, content, community):
    """Never mutate shared cache results or persist private report tickets in them."""
    result = localize_analysis(result)
    result["case_id"] = secrets.token_urlsafe(32)
    result["accounts"] = extract_entities(result.get("analyzed_text") or content)[:20]
    result["known_accounts"] = []
    for entity in result["accounts"]:
        known = community.lookup(entity)
        count = known["reports"]["count"]
        if count or known.get("official"):
            result["known_accounts"].append({**entity, "reports": count,
                                            "official": False, "last_at": known["reports"].get("last_at")})
    return result


def entity_lookup(entity, intelligence, community):
    result = {**entity, **community.lookup(entity)}
    if entity["type"] == "wallet":
        descriptors = extract_addresses(entity["value"])
        descriptor = descriptors[0]
        if descriptor["validation"] == "checksum_invalid":
            evidence = {"status": "invalid", "notice": "地址校驗碼不符，請核對原始地址。", "flags": []}
        elif descriptor["kind"] != "evm":
            evidence = {"status": "unsupported", "notice": "已辨識地址格式；此鏈風險查詢尚未支援。", "flags": []}
        else:
            lookup = getattr(intelligence, "_wallet_lookup", None)
            evidence = lookup(descriptor) if lookup else {"status": "unavailable", "flags": []}
        flags = evidence.get("flags", [])
        status = evidence.get("status", "unavailable")
        result["chain_risk"] = {
            "level": "high" if flags and status == "ok" else "unknown",
            "score": None,
            "flags": flags if status == "ok" else [],
            "reasons": flags if status == "ok" and flags else [evidence.get("notice") or (
                "未命中供應商已知標籤，不代表安全。" if status == "ok" else "地址情報尚未取得。")],
            "provider": evidence.get("provider", "格式辨識"),
            "checked_at": evidence.get("cache", {}).get("checked_at") or evidence.get("retrieved_at"),
            "cache": evidence.get("cache"),
            "status": status,
            "scope": "BNB Chain（chain_id=56）；格式不代表已確認實際轉帳鏈" if descriptor["kind"] == "evm" else descriptor["format_label"],
        }
    elif entity["type"] == "url":
        if not safe_url(entity["value"]):
            raise ValueError("此網址不適合公開查詢")
        lookup = getattr(intelligence, "_link_lookup", None)
        evidence = lookup(entity["value"]) if lookup else {"status": "unavailable"}
        result["url_risk"] = {key: evidence.get(key) for key in (
            "status", "flags", "provider", "notice", "cache", "retrieved_at")}
        listed = evidence.get("tw_lists")
        if listed:
            risk = result["url_risk"]
            risk["tw_lists"] = listed
            risk["reasons"] = [
                f"GoPlus：{evidence.get('notice') or '查詢未完成'}",
                f"{listed['provider']}：{listed.get('notice', '')}",
                *(f"{m['title']}：{m['matched']}（{m.get('label') or '未分類'}；最近 {m.get('last_seen') or '日期不明'}）"
                  for m in listed.get("matches", [])[:3]),
            ]
            risk["provider"] = "GoPlus、" + listed["provider"]
            if listed.get("status") == "listed":
                risk["status"] = "flagged"
    result["notice"] = "使用者回報未經查證；回報則數不代表人數或犯罪認定。沒有紀錄也不代表安全。"
    return result
