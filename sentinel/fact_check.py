"""Explicitly enabled vTaiwan integration; no payments or origin impersonation."""

import ipaddress
import math
import sqlite3
import threading
import time
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx

from .handoffs import HandoffStore

VERDICTS = {
    "supported": "證據支持",
    "mostly_supported": "證據大致支持",
    "mixed": "支持與反駁證據並存",
    "mostly_refuted": "證據大致反駁",
    "refuted": "證據反駁",
    "insufficient_evidence": "證據不足",
}


def source_url(value):
    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        url = urlsplit(value)
        host = (url.hostname or "").lower()
        if (
            url.scheme != "https"
            or not host
            or url.username
            or url.password
            or url.port not in {None, 443}
        ):
            return None
        if "." not in host or host.endswith((".local", ".internal", ".localhost")):
            return None
        try:
            if not ipaddress.ip_address(host).is_global:
                return None
        except ValueError:
            pass
        return value
    except ValueError:
        return None


class FactChecker:
    def __init__(self, config, client=None):
        self.enabled = str(config.get("FACT_CHECK_ENABLED", "")).lower() in {"1", "true", "yes"}
        self.client = client or httpx.Client(timeout=20, follow_redirects=False)
        self.state_path = config.get("HANDOFF_DB_PATH")
        self.lock = threading.Lock()
        self.next_at = 0

    def reserve(self):
        now = time.time()
        with self.lock:
            if self.state_path:
                store = HandoffStore(self.state_path)
                with store.connect() as c:
                    c.execute("BEGIN IMMEDIATE")
                    c.execute(
                        "CREATE TABLE IF NOT EXISTS external_check_slot (id INTEGER PRIMARY KEY,next_at REAL NOT NULL)"
                    )
                    row = c.execute("SELECT next_at FROM external_check_slot WHERE id=1").fetchone()
                    if row and row[0] > now:
                        return False
                    c.execute(
                        "INSERT OR REPLACE INTO external_check_slot VALUES (1,?)", (now + 60,)
                    )
                return True
            if now < self.next_at:
                return False
            self.next_at = now + 60
            return True

    def check(self, text):
        base = {
            "provider": "vTaiwan Fact Check",
            "source": "https://check.vtaiwan.tw/",
            "retrieved_at": datetime.now(UTC).isoformat(),
            "verdict": "insufficient_evidence",
            "evidence_available": False,
            "sources": [],
        }

        def failure(status, notice):
            return {**base, "status": status, "notice": notice}

        if not self.enabled:
            return failure(
                "not_configured",
                "尚待 vTaiwan 開放 panoviz.xyz 或提供正式整合方式；本次未完成事實查核。",
            )
        try:
            if not self.reserve():
                return failure("rate_limited", "事實查核間隔未滿 60 秒，本次尚未查核。")
            with self.client.stream(
                "POST",
                "https://check.vtaiwan.tw/api/demo",
                json={"text": text[:10000]},
                headers={"Origin": "https://panoviz.xyz"},
                timeout=20,
                follow_redirects=False,
            ) as response:
                error = {
                    402: ("payment_required", "事實查核服務要求 x402 付款，本次未付款、未查核。"),
                    403: ("forbidden", "事實查核來源尚未獲授權，本次未完成查核。"),
                    429: ("rate_limited", "事實查核服務限流，本次未完成查核。"),
                }
                if response.status_code in error:
                    return failure(*error[response.status_code])
                response.raise_for_status()
                chunks = []
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > 1_000_000:
                        raise ValueError("Oversized fact response")
                    chunks.append(chunk)
                import json

                data = json.loads(b"".join(chunks))
            if (
                not isinstance(data, dict)
                or data.get("status") != "completed"
                or data.get("verdict") not in VERDICTS
            ):
                raise ValueError("Invalid fact response")
            for name in ["factuality", "confidence"]:
                n = data.get(name)
                if (
                    isinstance(n, bool)
                    or not isinstance(n, (int, float))
                    or not math.isfinite(n)
                    or not 0 <= n <= 1
                ):
                    raise ValueError("Invalid score")
            related = data.get("related_checks")
            meta = data.get("meta", {})
            if (
                not isinstance(related, list)
                or not isinstance(meta, dict)
                or not isinstance(meta.get("no_relevant_evidence"), bool)
            ):
                raise ValueError("Invalid evidence")
            sources = []
            seen = set()
            for check in related[:10]:
                if not isinstance(check, dict):
                    continue
                kind = check.get("type")
                if kind not in {"cofacts_human", "cofacts_ai"}:
                    continue
                refs = check.get("reference_urls", [])
                refs = refs if isinstance(refs, list) else []
                for value in [check.get("url"), check.get("reference_url"), *refs[:6]]:
                    url = source_url(value)
                    if url and (url, kind) not in seen:
                        seen.add((url, kind))
                        sources.append({"url": url, "type": kind})
            sources = sources[:8]
            evidence = bool(sources) and meta.get("no_relevant_evidence") is not True
            verdict = (
                data["verdict"]
                if evidence and data["confidence"] >= 0.5
                else "insufficient_evidence"
            )
            return {
                **base,
                "status": "completed",
                "reported_verdict": data["verdict"],
                "verdict": verdict,
                "evidence_available": evidence,
                "sources": sources,
                "factuality": data["factuality"],
                "confidence": data["confidence"],
                "feedback": str(data.get("feedback", ""))[:2000],
                "notice": VERDICTS[verdict] + "；這是事實主張查核，不代表地址或交易安全。",
            }
        except (httpx.HTTPError, ValueError, TypeError, KeyError, OSError, sqlite3.Error):
            return failure("unavailable", "事實查核服務未能完成，本次無法確認；不代表主張正確。")
