"""Isolated browser fixture; never reads production configuration or databases."""

import tempfile
import time
from pathlib import Path

from fastapi import FastAPI

from sentinel.intelligence_store import IntelligenceStore
from sentinel.public_app import create_public_app
from sentinel.runtime_trace import RUN

_data = tempfile.TemporaryDirectory(prefix="chainguard-admin-e2e-")
root = Path(_data.name)
registry = IntelligenceStore(root / "intel.db")


class BrowserIntelligence:
    configured = True
    store = registry

    def analyze(self, content):
        rec = RUN.get()
        event = (
            rec.begin(
                "ai-extract",
                "AI 02 · 語意抽取",
                content,
                kind="ai",
                is_ai=True,
                input_data={"text": content},
            )
            if rec
            else None
        )
        time.sleep(2.2)
        if rec:
            if "即時公司" in content:
                rec.entity("organization", "即時公司", {"mention": "即時公司"})
            rec.end(event, "completed", {"summary": "請先查證並停止付款"})
            rec.analysis_key = "manual-browser-check"
        result = {
            "level": "high",
            "summary": "請先查證並停止付款",
            "signals": [{"label": "保證收益", "quote": "保證收益"}],
            "links": [],
            "addresses": [],
            "mode": "rules_fallback",
        }
        registry.observe(
            "post",
            "manual-browser-check",
            "manual-browser-check",
            status="high",
            detail={"content": content, "level": "high", "analysis": result},
        )
        return result


for author in ("alice", "bob"):
    source = {
        "platform": "threads",
        "username": author,
        "post_id": author,
        "permalink": f"https://www.threads.net/@{author}/post/{author}",
    }
    result = {
        "level": "high",
        "summary": "歷史風險證據",
        "links": [
            {
                "url": "https://invest.example/pay",
                "status": "flagged" if author == "alice" else "unavailable",
            }
        ],
    }
    if author == "alice":
        result.update(
            {
                "mode": "llm",
                "model": "test-semantic-model",
                "input_evidence": {
                    "submitted_text": "alice 保證收益",
                    "images": [
                        {
                            "status": "completed",
                            "text": "圖片中的風險投資",
                            "engine": "Vision model",
                            "included": True,
                        }
                    ],
                },
                "analyzed_text": "alice 保證收益；圖片中的風險投資",
                "named_entities": [{"id": "e1", "mention": "甲投資公司", "type": "organization"}],
                "search_check": {
                    "status": "completed",
                    "provider": "Tavily",
                    "queries": [{"entity_id": "e1", "query": "甲投資公司 詐騙", "status": "ok"}],
                    "sources": [
                        {
                            "id": "s1",
                            "entity_ids": ["e1"],
                            "title": "查證來源",
                            "content": "尚未確認身分",
                        }
                    ],
                    "findings": [
                        {"entity_id": "e1", "source_ids": ["s1"], "summary": "請獨立查證"}
                    ],
                },
                "addresses": [
                    {
                        "address": "0x" + "a" * 40,
                        "kind": "evm",
                        "status": "ok",
                        "provider": "GoPlus",
                        "flags": [],
                    }
                ],
            }
        )
        result["links"][0].update(
            provider="GoPlus", tw_lists={"status": "listed", "provider": "165 清單"}
        )
    registry.observe(
        "post",
        author,
        author,
        source,
        "high",
        detail={"content": f"{author} 保證收益", "level": "high", "analysis": result},
    )
    registry.observe("url", "https://invest.example/pay", author, source, "flagged")

app = FastAPI()
app.mount(
    "/chainguard",
    create_public_app(
        {
            "ANALYSIS_DB_PATH": str(registry.path),
            "COMMUNITY_DB_PATH": str(root / "community.db"),
            "HANDOFF_DB_PATH": str(root / "handoffs.db"),
            "PUBLIC_COOKIE_PATH": "/chainguard/",
        },
        intelligence=BrowserIntelligence(),
    ),
)
