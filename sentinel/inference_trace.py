"""Per-call AI metadata, isolated across concurrent analyses and never containing credentials."""

import json
import time
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime

from .runtime_trace import AI_ROUTE, RUN

_CAPTURE = ContextVar("chainguard_inference_capture", default=None)


def start_inference(model, input_value=None, parents=None):
    rec = RUN.get()
    route = AI_ROUTE.get()
    if rec and route in {"ai-name", "ai-account"}:
        try:
            supplied = json.loads(input_value) if isinstance(input_value, str) else input_value
            sources = (supplied or {}).get("sources", [])
            supplied_urls = {source.get("url") for source in sources if isinstance(source, dict)}
        except (ValueError, TypeError, AttributeError):
            supplied_urls = set()
        names = {"exchange", "organization", "person", "project", "token", "product", "campaign"}
        parents = [
            e["id"]
            for e in rec.events.values()
            if e["template_id"].startswith("result-")
            and isinstance(e.get("output"), dict)
            and e["output"].get("url") in supplied_urls
            and (
                (route == "ai-account" and e["template_id"] == "result-account")
                or (route == "ai-name" and (
                    e["template_id"].removeprefix("result-") in names
                    or e["template_id"] in {"result-wallet-search", "result-external-search"}
                ))
            )
        ]
    event_id = (
        rec.begin(
            route,
            "AI 推論：" + str(model),
            str(input_value or "")[:2000],
            kind="ai",
            input_data=input_value,
            is_ai=True,
            parents=parents or None,
        )
        if rec
        else None
    )
    return {
        "_runtime_event": event_id,
        "id": event_id or uuid.uuid4().hex,
        "attempted": True,
        "model": model,
        "started_at": datetime.now(UTC).isoformat(),
        "_started": time.monotonic(),
    }


def finish_inference(event, status, output=None):
    data = {k: v for k, v in event.items() if not k.startswith("_")}
    data.update(
        status=status,
        finished_at=datetime.now(UTC).isoformat(),
        duration_ms=round((time.monotonic() - event["_started"]) * 1000, 2),
    )
    rec = RUN.get()
    if rec is not None and event.get("_runtime_event"):
        rec.end(event["_runtime_event"], status, output)
    captured = _CAPTURE.get()
    if captured is not None:
        captured.append(data)
    return data


def capture_inference(callback, *args, workflow_id=None):
    events = []
    token = _CAPTURE.set(events)
    route_token = AI_ROUTE.set(workflow_id) if workflow_id else None
    try:
        result = callback(*args)
    finally:
        _CAPTURE.reset(token)
        if route_token is not None:
            AI_ROUTE.reset(route_token)
    return result, events[-1] if events else {"attempted": False, "status": "no_new_inference"}
