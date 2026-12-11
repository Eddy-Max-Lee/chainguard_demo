"""Serve the requested standalone overview under the admin CSP without inline code."""

import re
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import HTMLResponse, Response

OVERVIEW = Path(__file__).resolve().parent.parent / "chainguard_request_mindmap.html"


def overview_parts():
    source = OVERVIEW.read_text()
    style = re.search(r"<style>([\s\S]*?)</style>", source).group(1)
    script = re.search(r"<script>([\s\S]*?)</script>", source).group(1)
    shared = re.search(
        r"/\* WORKFLOW-SHARED-BEGIN \*/([\s\S]*?)/\* WORKFLOW-SHARED-END \*/", script
    ).group(1)
    return source, style, script, shared


def overview_page():
    source, _, _, _ = overview_parts()
    source = re.sub(
        r"<style>[\s\S]*?</style>",
        '<link rel="stylesheet" href="../admin-assets/overview.css">',
        source,
        count=1,
    )
    source = re.sub(
        r"<script>[\s\S]*?</script>",
        '<script src="../admin-assets/overview.js" defer></script>',
        source,
        count=1,
    )
    return HTMLResponse(source)


def overview_asset(name):
    _, style, script, shared = overview_parts()
    payloads = {
        "overview.css": (style, "text/css"),
        "overview.js": (script, "text/javascript"),
        "workflow.js": (shared, "text/javascript"),
    }
    if name not in payloads:
        raise HTTPException(404)
    payload, media_type = payloads[name]
    return Response(payload, media_type=media_type)
