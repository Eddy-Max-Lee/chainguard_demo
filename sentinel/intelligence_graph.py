"""Bounded, local graph of public post observations; shared indicators are not ownership."""

import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime
from urllib.parse import urlsplit, urlunsplit

from .intelligence_store import THREADS_HOSTS, canonical_url, stamp

NOTICE = (
    "關聯僅表示不同來源帳號的公開貼文曾出現相同指標，不代表帳號共同經營、地址所有權或犯罪認定。"
    "風險標記僅引用保留期限內的供應商歷史查詢，非即時查詢；未標記不代表安全。"
)
PLATFORMS = {
    "t.me",
    "telegram.me",
    "line.me",
    "discord.gg",
    "discord.com",
    "youtube.com",
    "youtu.be",
    "threads.com",
    "threads.net",
    "google.com",
    "googleapis.com",
    "gstatic.com",
    "googleusercontent.com",
    "facebook.com",
    "fb.com",
    "fbcdn.net",
    "instagram.com",
    "cdninstagram.com",
    "twitter.com",
    "x.com",
    "twimg.com",
    "tiktok.com",
    "linkedin.com",
    "linktr.ee",
    "bit.ly",
    "tinyurl.com",
    "cloudfront.net",
    "cloudflare.com",
    "jsdelivr.net",
    "unpkg.com",
    "github.com",
    "gitlab.com",
    "reddit.com",
    "medium.com",
    "amazonaws.com",
}
AUTHOR = re.compile(r"@?([A-Za-z0-9_.]+)")


def _json(value):
    try:
        data = json.loads(value)
        return data if isinstance(data, dict) else {}
    except (TypeError, ValueError):
        return {}


def _id(kind, value):
    return kind + ":" + hashlib.sha256(value.encode()).hexdigest()[:24]


def _wallet(value):
    return value.lower() if re.fullmatch(r"0x[0-9a-fA-F]{40}", value, re.I) else value


def _origin(source, analysis_key):
    """Accept authorship only from a genuine post-source row, never an account mention."""
    permalink = canonical_url(source.get("permalink") or source.get("url") or "")
    handle = None
    token = None
    if permalink:
        parsed = urlsplit(permalink)
        match = re.fullmatch(r"/@([A-Za-z0-9_.]+)/post/([A-Za-z0-9_-]+)/?", parsed.path)
        if parsed.hostname not in THREADS_HOSTS or not match:
            return None
        handle, token = match[1].lower(), match[2]
    named = AUTHOR.fullmatch(str(source.get("username", "")))
    if source.get("platform") == "threads" and named:
        username = named[1].lower()
        if handle and username != handle:
            return None
        handle = username
    if not handle:
        return None
    account = "@" + handle
    post_id = str(source.get("post_id") or token or "")
    identity = permalink or "threads:" + account + ":" + (post_id or analysis_key)
    return {
        "identity": identity,
        "account": account,
        "permalink": permalink,
        "post_id": post_id,
        "analysis_key": analysis_key,
    }


def _platform(host):
    return any(host == name or host.endswith("." + name) for name in PLATFORMS)


TELEGRAM_UTILITY_ROUTES = {
    "share",
    "proxy",
    "socks",
    "login",
    "iv",
    "stickers",
    "addstickers",
    "addemoji",
    "addtheme",
    "setlanguage",
    "confirmphone",
    "giftcode",
    "invoice",
    "bg",
    "nft",
    "stars",
    "resolve",
    "msg_url",
    "addlist",
    "boost",
    "contact",
}


def _telegram_channel(path):
    parts = path.strip("/").split("/")
    if not parts or not parts[0] or parts[0].casefold() in TELEGRAM_UTILITY_ROUTES:
        return None
    if len(parts) == 1 and re.fullmatch(r"\+[A-Za-z0-9_-]+", parts[0]):
        return "/" + parts[0]
    if len(parts) == 2 and parts[0] == "joinchat" and re.fullmatch(r"[A-Za-z0-9_-]+", parts[1]):
        return "/joinchat/" + parts[1]
    if parts[0] == "c":
        if len(parts) in {2, 3} and parts[1].isdigit() and (len(parts) == 2 or parts[2].isdigit()):
            return "/c/" + parts[1]
        return None
    if parts[0] == "s":
        parts = parts[1:]
    if (
        len(parts) in {1, 2}
        and re.fullmatch(r"[A-Za-z0-9_]+", parts[0])
        and (len(parts) == 1 or parts[1].isdigit())
    ):
        if parts[0].casefold() not in TELEGRAM_UTILITY_ROUTES | {"joinchat", "s", "c"}:
            return "/" + parts[0].casefold()
    return None


def _indicators(value):
    url = canonical_url(value)
    if not url:
        return []
    parsed = urlsplit(url)
    host, path = parsed.hostname, parsed.path
    plain_host = host.removeprefix("www.")
    channel = False
    if plain_host in {"t.me", "telegram.me"}:
        identity = _telegram_channel(path)
        if identity:
            channel = True
            url = "https://t.me" + identity
    elif plain_host == "line.me" and re.fullmatch(r"/(?:R/)?ti/[gp]/[^/]+/?", path):
        channel = True
        identity = path.removeprefix("/R").rstrip("/")
        url = "https://line.me" + identity
    elif plain_host == "line.me" and re.fullmatch(r"/group/[^/]+/?", path):
        channel = True
        url = "https://line.me" + path.rstrip("/")
    elif plain_host == "discord.gg" and path.strip("/"):
        channel = True
    elif plain_host == "discord.com" and path.startswith("/invite/") and path[8:]:
        channel = True
        url = urlunsplit((parsed.scheme, "discord.gg", path[7:], parsed.query, ""))
    elif plain_host == "youtube.com" and re.match(
        r"/(?:@[^/]+|channel/[^/]+|c/[^/]+|user/[^/]+)(?:/|$)", path
    ):
        channel = True
        identity = re.match(r"/(@[^/]+|channel/[^/]+|c/[^/]+|user/[^/]+)", path)[1]
        if identity.startswith("@"):
            identity = identity.casefold()
        url = "https://www.youtube.com/" + identity
    if channel:
        return [("channel", url)]
    # A platform's home page is not an identifying shared destination.
    if _platform(host) and path in {"", "/"} and not parsed.query:
        return []
    result = [("url", url)]
    if not _platform(host):
        result.append(("domain", host))
    return result


def build_graph(store, query="", shared_only=False, risk_only=False, limit=100):
    """Return a historical graph, bounded by both SQL input and returned node count.

    Only matching post-source and indicator-source identities produce edges. Account
    mention rows are intentionally ignored. No provider calls or cache-hit writes occur.
    """
    limit = max(1, min(int(limit), 200))
    budget = min(8000, max(500, limit * 30))
    cutoff = store.clock() - store.RETENTION
    store.prune()
    with store.connect() as c:
        rows = c.execute(
            "SELECT s.*,r.status,r.detail FROM intelligence_sources s "
            "JOIN intelligence_records r ON r.kind=s.kind AND r.value=s.value "
            "WHERE s.kind IN ('post','wallet','url') AND s.checked>? AND r.last_checked>? "
            "ORDER BY s.checked DESC, CASE s.kind WHEN 'post' THEN 0 ELSE 1 END,s.value,s.source LIMIT ?",
            (cutoff, cutoff, budget + 1),
        ).fetchall()
        caches = c.execute(
            "SELECT kind,key,scope,checked,payload FROM intelligence_cache WHERE kind IN ('wallet','url','post') AND checked>? "
            "ORDER BY checked DESC LIMIT ?",
            (cutoff, budget + 1),
        ).fetchall()
    truncated = len(rows) > budget or len(caches) > budget
    rows, caches = rows[:budget], caches[:budget]
    origins = {}
    for row in rows:
        if row["kind"] != "post":
            continue
        origin = _origin(_json(row["source"]), row["analysis_key"])
        if origin:
            origins[(row["analysis_key"], origin["identity"])] = origin

    # Last successful result wins. Preserve the actual provider scope and check time.
    risks = {}

    def remember(kind, value, payload, checked, scope=""):
        try:
            original = payload.get("cache", {}).get("checked_at")
            if original:
                checked = min(checked, datetime.fromisoformat(original).timestamp())
        except (ValueError, TypeError, AttributeError):
            pass
        # A recently saved post cannot renew the age of its nested provider evidence.
        if checked <= cutoff:
            return
        successful = payload.get("status") in (
            {"ok"} if kind == "wallet" else {"flagged", "not_listed"}
        )
        if not successful:
            return
        value = _wallet(value) if kind == "wallet" else canonical_url(value)
        if not value:
            return
        key = (kind, value)
        if key in risks and risks[key]["time"] >= checked:
            return
        flagged = (
            bool(payload.get("flags")) if kind == "wallet" else payload.get("status") == "flagged"
        )
        risks[key] = {
            "time": checked,
            "risk": "flagged" if flagged else "unknown",
            "provider": payload.get("provider", "GoPlus"),
            "provider_scope": scope,
            "provider_checked_at": stamp(checked),
            "provider_flags": payload.get("flags", []),
        }

    for row in caches:
        data = _json(row["payload"])
        if row["kind"] in {"wallet", "url"}:
            remember(row["kind"], row["key"], data, row["checked"], row["scope"])
        else:
            for kind, collection, field in [
                ("wallet", "addresses", "address"),
                ("url", "links", "url"),
            ]:
                for item in data.get(collection, []):
                    if isinstance(item, dict) and isinstance(item.get(field), str):
                        remember(
                            kind, item[field], item, row["checked"], str(item.get("chain_id") or "")
                        )
    for row in rows:
        if row["kind"] == "url":
            remember("url", row["value"], {"status": row["status"]}, row["checked"], "url")
        elif row["kind"] == "wallet":
            detail = _json(row["detail"])
            if row["status"] == "ok" and "flags" in detail:
                remember(
                    "wallet",
                    row["value"],
                    {**detail, "status": row["status"]},
                    row["checked"],
                    str(detail.get("chain_id") or ""),
                )

    nodes, edges = {}, {}
    indicator_accounts = defaultdict(set)
    node_evidence = defaultdict(dict)
    for row in rows:
        if row["kind"] not in {"wallet", "url"}:
            continue
        origin = _origin(_json(row["source"]), row["analysis_key"])
        if not origin or (row["analysis_key"], origin["identity"]) not in origins:
            continue
        origin = origins[(row["analysis_key"], origin["identity"])]
        account = origin["account"]
        account_id = _id("account", account)
        indicators = (
            [("wallet", _wallet(row["value"]))]
            if row["kind"] == "wallet"
            else _indicators(row["value"])
        )
        lookup_key = (
            ("wallet", _wallet(row["value"]))
            if row["kind"] == "wallet"
            else ("url", canonical_url(row["value"]))
        )
        risk_info = risks.get(lookup_key, {})
        for kind, value in indicators:
            indicator_id = _id(kind, value)
            risk = risk_info.get("risk", "unknown")
            evidence = {k: v for k, v in origin.items() if k != "identity" and v}
            evidence.update(
                {
                    "checked_at": stamp(row["checked"]),
                    "indicator": row["value"],
                    "risk": risk,
                    "risk_scope": row["kind"],
                }
            )
            evidence.update({k: v for k, v in risk_info.items() if k not in {"time", "risk"}})
            evidence_key = (row["analysis_key"], origin["identity"], row["value"])
            for node_id, node_kind, node_value in [
                (account_id, "account", account),
                (indicator_id, kind, value),
            ]:
                nodes.setdefault(
                    node_id,
                    {
                        "id": node_id,
                        "kind": node_kind,
                        "value": node_value,
                        "label": node_value,
                        "risk": "unknown",
                        "account_count": 0,
                    },
                )
                node_evidence[node_id][evidence_key] = evidence
            if risk == "flagged":
                nodes[indicator_id]["risk"] = risk
            indicator_accounts[indicator_id].add(account_id)
            edge_id = _id("edge", account_id + ":" + indicator_id)
            edge = edges.setdefault(
                edge_id,
                {
                    "id": edge_id,
                    "source": account_id,
                    "target": indicator_id,
                    "relation": "observed_in_post",
                    "risk": "unknown",
                    "_evidence": {},
                },
            )
            edge["_evidence"][evidence_key] = evidence
            if risk == "flagged":
                edge["risk"] = risk

    for node_id, node in nodes.items():
        node["account_count"] = len(indicator_accounts[node_id]) if node["kind"] != "account" else 1
        if len(node_evidence[node_id]) > 50:
            truncated = True
        node["evidence"] = list(node_evidence[node_id].values())[:50]
    shared_ids = {node_id for node_id, accounts in indicator_accounts.items() if len(accounts) >= 2}
    selected = {
        node_id
        for node_id, node in nodes.items()
        if node["kind"] != "account"
        and (not shared_only or node_id in shared_ids)
        and (not risk_only or node["risk"] == "flagged")
    }
    needle = str(query).strip().casefold()[:500]
    if needle:
        account_hits = {
            n["id"]
            for n in nodes.values()
            if n["kind"] == "account" and needle in n["value"].casefold()
        }
        neighbors = {e["target"] for e in edges.values() if e["source"] in account_hits}
        selected = {
            node_id
            for node_id in selected
            if needle in nodes[node_id]["value"].casefold() or node_id in neighbors
        }
    selected_edges = [
        e
        for e in edges.values()
        if e["target"] in selected and (not risk_only or e["risk"] == "flagged")
    ]
    # Add edges atomically so the returned graph never contains dangling endpoints.
    selected_edges.sort(
        key=lambda e: (
            e["target"] not in shared_ids,
            e["risk"] != "flagged",
            e["target"],
            e["source"],
        )
    )
    included, output_edges = set(), []
    for edge in selected_edges:
        pair = {edge["source"], edge["target"]}
        if len(included | pair) > limit:
            truncated = True
            continue
        included |= pair
        output_edges.append(
            {k: v for k, v in edge.items() if k != "_evidence"}
            | {"evidence": list(edge["_evidence"].values())[:50]}
        )
    output_nodes = [nodes[key] for key in sorted(included)]
    clusters = []
    for indicator_id in sorted(shared_ids & included):
        accounts = sorted({e["source"] for e in output_edges if e["target"] == indicator_id})
        if len(accounts) < 2:
            continue
        node = nodes[indicator_id]
        clusters.append(
            {
                "id": _id("cluster", indicator_id),
                "indicator_id": indicator_id,
                "kind": node["kind"],
                "value": node["value"],
                "account_ids": accounts,
                "account_count": len(accounts),
                "risk": node["risk"],
                "evidence": node["evidence"],
            }
        )
    posts = {
        evidence.get("permalink")
        or (evidence.get("account"), evidence.get("post_id") or evidence["analysis_key"])
        for edge in output_edges
        for evidence in edge["evidence"]
    }
    return {
        "nodes": output_nodes,
        "edges": output_edges,
        "clusters": clusters,
        "stats": {
            "accounts": sum(n["kind"] == "account" for n in output_nodes),
            "shared_indicators": len(clusters),
            "links": len(output_edges),
            "posts": len(posts),
        },
        "truncated": truncated,
        "notice": NOTICE,
    }
