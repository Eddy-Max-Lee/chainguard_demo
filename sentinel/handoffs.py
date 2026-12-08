"""Expiring public-post snapshots. Private website conversations never enter this store."""

import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path


def continuation_context(analysis):
    pending = list(analysis.get("data_gaps", []))
    addresses = analysis.get("addresses", [])
    claims = [
        label
        for pattern, label in [
            (
                r"\bBNB(?:\s+Smart)?\s+Chain\b|\bBEP[- ]?20\b|\bBSC\b|幣安智能鏈",
                "BNB Smart Chain（BEP20）",
            ),
            (r"\bTRON\b|\bTRC[- ]?20\b|波場", "TRON（TRC20）"),
            (r"\bSolana\b", "Solana"),
            (r"\bEthereum\b|以太坊", "Ethereum"),
            (r"\bBitcoin\b|比特幣", "Bitcoin"),
        ]
        if re.search(pattern, analysis.get("analyzed_text", ""), re.I)
    ]
    claimed_chain = claims[0] if len(claims) == 1 else None
    if addresses:
        pending.append("確認實際轉帳所使用的鏈；格式辨識與情報查詢範圍不代表已確認實際鏈別。")
        for address in addresses:
            if address.get("status") != "ok":
                pending.append(f"補查地址情報：{address['address']}（尚未確認）。")
        address = addresses[0]["address"]
        short = address[:6] + "…" + address[-4:]
        content = f"接續剛才的查核，我們先確認 {short} 所在的鏈與相關情報。"
        if addresses[0].get("status") == "unsupported":
            content += "已辨識地址格式，但此鏈風險查詢尚未支援。"
        elif addresses[0].get("status") != "ok":
            content += "地址查核狀態尚未確認。"
        elif addresses[0].get("flags"):
            content += (
                "先前 GoPlus 在 BNB Chain 查詢已命中風險標籤；這不是即時的安全保證或犯罪認定。"
            )
        else:
            content += "先前查詢未命中已知標籤，但不代表安全。"
        if claimed_chain:
            content += f"原文標示 {claimed_chain}，仍需核對實際轉帳網路。你是否已經轉帳？"
        else:
            content += "對方要求你使用哪條鏈轉帳？"
    else:
        content = "接續剛才的查核，我已帶入原文與風險摘要。我們先釐清對方要求的付款方式與尚未查證的部分。對方現在要求你做什麼？"
        pending.append("確認收款地址、付款方式與所在鏈。")
    pending.append("確認是否已轉帳，並保留交易雜湊、付款要求與對話證據。")
    if analysis.get("original_unavailable"):
        pending.insert(0, "尚未取得原文，請補上公開貼文內容。")
    return {
        "claimed_chain": claimed_chain,
        "pending_checks": list(dict.fromkeys(pending)),
        "opening": {"role": "assistant", "content": content, "mode": "scripted"},
    }


class HandoffStore:
    TTL = 7 * 86400

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # SQLite defaults can remove group-write even with a cooperative service umask.
        # Create the shared file explicitly; existing database permissions stay untouched.
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o660)
        except FileExistsError:
            pass
        else:
            try:
                os.fchmod(fd, 0o660)
            finally:
                os.close(fd)
        with self.connect() as c:
            c.execute(
                "CREATE TABLE IF NOT EXISTS handoffs "
                "(digest TEXT PRIMARY KEY, expires REAL NOT NULL, snapshot TEXT NOT NULL)"
            )
            c.execute("CREATE INDEX IF NOT EXISTS handoff_expiry ON handoffs(expires)")

    @contextmanager
    def connect(self):
        c = sqlite3.connect(self.path, timeout=10)
        try:
            with c:
                yield c
        finally:
            c.close()

    def prune(self):
        with self.connect() as c:
            return c.execute("DELETE FROM handoffs WHERE expires<=?", (time.time(),)).rowcount

    def create(self, analysis, *, public_messages=None):
        # Allowlist snapshot fields: never serialize arbitrary session/job data or private chats.
        keys = {
            "level",
            "title",
            "summary",
            "signals",
            "links",
            "addresses",
            "mode",
            "model",
            "content_status",
            "analyzed_text",
            "data_gaps",
            "notice",
            "original_unavailable",
            "has_images",
            "ocr",
            "input_evidence",
            "repost_check",
            "account_entities",
            "account_check",
            "final_summary",
            "fact_check",
            "named_entities",
            "search_check",
            "topic",
        }
        analysis = {k: v for k, v in analysis.items() if k in keys}
        context = continuation_context(analysis)
        analysis["pending_checks"] = context["pending_checks"]
        analysis["claimed_chain"] = context["claimed_chain"]
        now = time.time()
        snapshot = {
            "analysis": analysis,
            "original_text": analysis.get("analyzed_text", "")[:8000],
            "opening": context["opening"],
            "created_at": now,
            "expires_at": now + self.TTL,
        }
        if public_messages:
            # Only the bot supplies already-public turns. Website sessions never
            # write into this store or export their private messages.
            turns = []
            for message in public_messages[-10:]:
                if message.get("role") not in {"user", "assistant"}:
                    raise ValueError("Invalid public turn role")
                turns.append(
                    {
                        "role": message["role"],
                        "content": str(message["content"])[:2000],
                        "mode": message.get("mode", "scripted"),
                    }
                )
            snapshot["public_messages"] = turns
        payload = json.dumps(snapshot, ensure_ascii=False)
        if len(payload.encode()) > 128000:
            raise ValueError("Case snapshot too large")
        token = secrets.token_urlsafe(32)
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            c.execute("DELETE FROM handoffs WHERE expires<=?", (now,))
            if c.execute("SELECT count(*) FROM handoffs").fetchone()[0] >= 10000:
                raise ValueError("Case capacity reached")
            c.execute(
                "INSERT INTO handoffs VALUES (?,?,?)",
                (hashlib.sha256(token.encode()).hexdigest(), now + self.TTL, payload),
            )
        return token

    def get(self, token):
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            return None
        with self.connect() as c:
            row = c.execute(
                "SELECT snapshot FROM handoffs WHERE digest=? AND expires>?",
                (hashlib.sha256(token.encode()).hexdigest(), time.time()),
            ).fetchone()
        return json.loads(row[0]) if row else None
