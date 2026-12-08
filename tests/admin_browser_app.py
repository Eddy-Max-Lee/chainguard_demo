"""Isolated browser fixture; never reads production configuration or databases."""

import tempfile
from pathlib import Path

from fastapi import FastAPI

from sentinel.intelligence_store import IntelligenceStore
from sentinel.public_app import create_public_app

_data = tempfile.TemporaryDirectory(prefix="chainguard-admin-e2e-")
root = Path(_data.name)
registry = IntelligenceStore(root / "intel.db")


class BrowserIntelligence:
    configured = True
    store = registry

    def analyze(self, content):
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
