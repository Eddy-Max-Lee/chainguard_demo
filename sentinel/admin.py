"""Password-protected operations UI over the existing public intelligence registry."""

import hashlib
import json
import secrets
import threading
import time
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from .intelligence_graph import build_graph
from .intelligence_store import IntelligenceStore

ASSETS = Path(__file__).resolve().parent.parent / "admin_site"
COOKIE = "cg_admin"
SESSION_SECONDS = 8 * 3600
# PBKDF2 verifier for the requested initial shared password. Never sent to the browser.
DEFAULT_SALT = b"chainguard-admin-v1"
DEFAULT_DIGEST = "928fa2ecc20b37f3aa4d9b00afd33651c12fa444621e663bf2c19db2ba9ead6c"


class Login(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class Analysis(BaseModel):
    content: str = Field(min_length=4, max_length=8000, pattern=r"\S")


def task_result(record, cache):
    return record.get("analysis") or cache.get(record["value"]) or {}


def execution_status(result):
    components = [*result.get("links", []), *result.get("addresses", [])]
    components += [
        result[k]
        for k in ("fact_check", "search_check", "account_check")
        if isinstance(result.get(k), dict)
    ]
    failed = any(
        c.get("status")
        in {
            "unavailable",
            "error",
            "failed",
            "partial",
            "timeout",
            "partial_failure",
            "rate_limited",
            "forbidden",
            "payment_required",
            "blocked",
        }
        for c in components
    )
    return "error" if failed else "done" if result else "unknown"


def install_admin(app, config, intelligence, capacity, reserve):
    router = APIRouter()
    registry = getattr(intelligence, "store", None) or IntelligenceStore(config["ANALYSIS_DB_PATH"])
    sessions = app.state.admin_sessions = {}
    lock = threading.Lock()
    override = config.get("CHAINGUARD_ADMIN_PASSWORD")
    expected = (
        hashlib.pbkdf2_hmac("sha256", override.encode(), DEFAULT_SALT, 200_000).hex()
        if override
        else DEFAULT_DIGEST
    )
    cookie_path = config.get("PUBLIC_COOKIE_PATH") or "/chainguard/"

    def authenticated(request: Request):
        token = request.cookies.get(COOKIE, "")
        with lock:
            now = time.monotonic()
            for key in list(sessions):
                if sessions[key]["expires"] <= now:
                    sessions.pop(key)
            if token not in sessions:
                raise HTTPException(401, "請先登入管理後台")
        return token

    @router.get("/admin", include_in_schema=False)
    @router.get("/admin/", include_in_schema=False)
    def page(request: Request):
        asset_base = "../admin-assets" if request.url.path.endswith("/") else "./admin-assets"
        return HTMLResponse((ASSETS / "index.html").read_text().replace("__ASSET__", asset_base))

    @router.get("/admin-assets/{name}", include_in_schema=False)
    def asset(name: Literal["admin.css", "admin.js"]):
        return FileResponse(ASSETS / name)

    @router.post("/api/admin/login")
    def login(request: Request, body: Login):
        reserve(request, 10, "admin_login")
        digest = hashlib.pbkdf2_hmac("sha256", body.password.encode(), DEFAULT_SALT, 200_000).hex()
        if not secrets.compare_digest(digest, expected):
            raise HTTPException(401, "密碼不正確")
        token = secrets.token_urlsafe(32)
        with lock:
            now = time.monotonic()
            for key in list(sessions):
                if sessions[key]["expires"] <= now:
                    sessions.pop(key)
            if len(sessions) >= 100:
                raise HTTPException(429, "登入人數已達上限，請稍後重試")
            sessions.pop(request.cookies.get(COOKIE, ""), None)
            sessions[token] = {"expires": now + SESSION_SECONDS}
        response = JSONResponse({"ok": True, "expires_in": SESSION_SECONDS})
        response.set_cookie(
            COOKIE,
            token,
            max_age=SESSION_SECONDS,
            path=cookie_path,
            secure=request.url.hostname not in {"localhost", "127.0.0.1", "testserver"},
            httponly=True,
            samesite="strict",
        )
        return response

    auth = Depends(authenticated)

    @router.get("/api/admin/session")
    def session(token=auth):
        return {"ok": True}

    @router.post("/api/admin/logout")
    def logout(token=auth):
        with lock:
            sessions.pop(token, None)
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE, path=cookie_path)
        return response

    def history(keys):
        registry.prune()
        if not keys:
            return {}
        with registry.connect() as connection:
            placeholders = ",".join("?" for _ in keys)
            rows = connection.execute(
                f"SELECT key,payload FROM intelligence_cache WHERE kind='post' AND key IN ({placeholders}) ORDER BY checked ASC",
                tuple(keys),
            ).fetchall()
        return {row["key"]: json.loads(row["payload"]) for row in rows}

    @router.get("/api/admin/tasks", dependencies=[Depends(authenticated)])
    def tasks(
        query: str = Query("", max_length=200),
        risk: Literal["all", "high", "medium", "low", "unknown"] = "all",
        status: Literal["all", "done", "error", "unknown"] = "all",
    ):
        recent = registry.list_records(kind="post", limit=200)
        records = (
            registry.list_records(kind="post", query=query.strip(), limit=200)
            if query.strip()
            else recent
        )
        cache = history(list({record["value"] for record in [*recent, *records]}))
        for record in [*recent, *records]:
            result = task_result(record, cache)
            record["execution_status"] = execution_status(result)
        stats = {
            "total": registry.stats()["counts"]["post"],
            "loaded": len(recent),
            "high": sum(r.get("level", r["status"]) == "high" for r in recent),
            "done": sum(r["execution_status"] == "done" for r in recent),
            "error": sum(r["execution_status"] == "error" for r in recent),
        }
        truncated = len(records) >= 200 if query.strip() else stats["total"] > stats["loaded"]
        records = [
            r
            for r in records
            if (risk == "all" or r.get("level", r["status"]) == risk)
            and (status == "all" or r["execution_status"] == status)
        ]
        for record in records:
            record.pop("analysis", None)
        return {"tasks": records, "stats": stats, "truncated": truncated}

    @router.get("/api/admin/tasks/{key}", dependencies=[Depends(authenticated)])
    def detail(key: str):
        records = registry.list_records(kind="post", query=key, limit=200)
        record = next((r for r in records if r["value"] == key), None)
        if record is None:
            raise HTTPException(404, "找不到辨識紀錄，可能已超過保存期限")
        result = task_result(record, history([key]))
        record.pop("analysis", None)
        return {**record, "result": result, "execution_status": execution_status(result)}

    @router.get("/api/admin/records", dependencies=[Depends(authenticated)])
    def records(
        kind: Literal["post", "account", "wallet", "url"] | None = None,
        query: str = Query("", max_length=200),
    ):
        return {
            "records": registry.list_records(kind=kind, query=query.strip(), limit=200),
            "stats": registry.stats(),
        }

    @router.get("/api/admin/graph", dependencies=[Depends(authenticated)])
    def graph(
        query: str = Query("", max_length=200),
        shared_only: bool = False,
        risk_only: bool = False,
        limit: int = Query(100, ge=1, le=200),
    ):
        return build_graph(registry, query.strip(), shared_only, risk_only, limit)

    @router.post("/api/admin/analyze", dependencies=[Depends(authenticated)])
    def analyze(request: Request, body: Analysis):
        reserve(request, 30, "admin_analysis")
        if not capacity.acquire(blocking=False):
            raise HTTPException(429, "目前查核忙碌中，請稍後再試")
        try:
            return intelligence.analyze(body.content.strip())
        finally:
            capacity.release()

    app.include_router(router)
