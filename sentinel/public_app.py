"""Public-only API, isolated from withdrawal data and audit signing keys."""

import asyncio
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .config import ROOT, settings
from .handoffs import HandoffStore
from .public_intelligence import SOURCES, PublicIntelligence, crisis_reply

COOKIE = "__Secure-cg_session"


@dataclass
class Session:
    expires: float
    analysis: dict | None = None
    messages: list = field(default_factory=list)
    busy: bool = False
    case_id: str | None = None


class AnalyzeInput(BaseModel):
    content: str = Field(min_length=4, max_length=8000, pattern=r"\S")


class ChatInput(BaseModel):
    message: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    mode: Literal["general", "emotional", "legal"] = "general"
    region: Literal["TW", "OTHER"] = "TW"


class ContinueInput(BaseModel):
    case_id: str = Field(min_length=1, max_length=100)


def create_public_app(config=None, intelligence=None, cleanup_interval=60, handoffs=None):
    if config is None:
        # systemd reads EnvironmentFile as root. The unprivileged service never reads .env itself.
        config = dict(os.environ) if os.environ.get("AGICTO_API_KEY") else settings()
    config = {
        **config,
        "ANALYSIS_DB_PATH": config.get("ANALYSIS_DB_PATH")
        or str(ROOT / ".data" / "intelligence.sqlite3"),
    }
    intelligence = intelligence or PublicIntelligence(config)
    handoffs = handoffs or HandoffStore(config.get("HANDOFF_DB_PATH") or ".data/handoffs.sqlite3")

    @asynccontextmanager
    async def lifespan(app):
        async def cleanup():
            while True:
                await asyncio.sleep(cleanup_interval)
                with lock:
                    prune()
                await asyncio.to_thread(handoffs.prune)
                registry = getattr(intelligence, "store", None)
                if registry is not None:
                    await asyncio.to_thread(registry.prune)

        task = asyncio.create_task(cleanup())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    app = FastAPI(
        title="ChainGuard Public",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["panoviz.xyz", "www.panoviz.xyz", "127.0.0.1", "localhost", "testserver"],
    )
    sessions, hits = {}, defaultdict(deque)
    lock = threading.Lock()
    capacity = threading.BoundedSemaphore(3)
    quota = {"day": int(time.time() // 86400), "calls": 0}
    daily_limit = int(config.get("PUBLIC_DAILY_AI_LIMIT") or "200")
    cookie_path = config.get("PUBLIC_COOKIE_PATH") or "/chainguard/"
    app.state.intelligence = intelligence
    app.state.sessions = sessions

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.method in {"POST", "DELETE"}:
            origin = request.headers.get("origin", "")
            if (
                urlsplit(origin).scheme not in {"http", "https"}
                or urlsplit(origin).netloc != request.headers.get("host")
                or request.headers.get("x-chainguard-request") != "1"
            ):
                return JSONResponse({"detail": "請從本站頁面操作"}, 403)
            chunks, total = [], 0
            async for chunk in request.stream():
                total += len(chunk)
                if total > 32000:
                    return JSONResponse({"detail": "內容過長，請縮短後重試"}, 413)
                chunks.append(chunk)
            request._body = b"".join(chunks)
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "X-Frame-Options": "DENY",
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
            }
        )
        return response

    def prune():
        now = time.monotonic()
        for token in list(sessions):
            if sessions[token].expires < now and not sessions[token].busy:
                del sessions[token]
        for address in list(hits):
            while hits[address] and now - hits[address][0] > 3600:
                hits[address].popleft()
            if not hits[address]:
                del hits[address]

    def rate(request, maximum, category="work"):
        # X-Real-IP is written by our loopback nginx proxy; never trust X-Forwarded-For.
        peer = request.client.host if request.client else "unknown"
        ip = request.headers.get("x-real-ip", peer) if peer in {"127.0.0.1", "::1"} else peer
        ip = (ip, category)
        prune()
        if len(hits) >= 2000 and ip not in hits:
            raise HTTPException(429, "目前使用人數較多，請稍後再試")
        if len(hits[ip]) >= maximum:
            raise HTTPException(429, "這個網路來源的使用次數已達上限，請稍後再試")
        hits[ip].append(time.monotonic())

    def current(request):
        token = request.cookies.get(COOKIE, "")
        item = sessions.get(token)
        if not item or item.expires < time.monotonic():
            if item and not item.busy:
                sessions.pop(token, None)
            raise HTTPException(401, "會話已過期，請重新開始")
        return item

    def begin(request):
        with lock:
            item = current(request)
            if item.busy:
                raise HTTPException(409, "上一則請求仍在處理中")
            rate(request, 40)
            day = int(time.time() // 86400)
            if quota["day"] != day:
                quota.update(day=day, calls=0)
            if quota["calls"] >= daily_limit:
                raise HTTPException(
                    429, "今日公開展示額度已用完，請明日再試；仍可使用頁面的官方求助資源"
                )
            if not capacity.acquire(blocking=False):
                raise HTTPException(429, "目前使用人數較多，請稍後再試")
            quota["calls"] += 1
            item.busy = True
            return item

    def finish(item):
        with lock:
            item.busy = False
            capacity.release()

    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "ai_configured": intelligence.configured,
            "privacy": "私人聊天一小時後失效；查核原文、情報與公開案件保留七天供重複比對，不含私人聊天",
        }

    @app.post("/api/session")
    def session(request: Request):
        with lock:
            rate(request, 60, "session")
            token = request.cookies.get(COOKIE)
            if not token or token not in sessions:
                if len(sessions) >= 200:
                    raise HTTPException(429, "目前會話數量已滿，請稍後再試")
                token = secrets.token_urlsafe(32)
                sessions[token] = Session(expires=time.monotonic() + 3600)
        response = JSONResponse({"ready": True, "expires_in": 3600})
        response.set_cookie(
            COOKIE,
            token,
            max_age=3600,
            secure=True,
            httponly=True,
            samesite="strict",
            path=cookie_path,
        )
        return response

    @app.get("/api/session")
    def state(request: Request):
        with lock:
            item = current(request)
            return {"analysis": item.analysis, "messages": item.messages}

    @app.post("/api/continue")
    def continue_case(request: Request, body: ContinueInput):
        with lock:
            item = current(request)
            if item.busy:
                raise HTTPException(409, "上一則請求仍在處理中")
            rate(request, 60, "continue")
            snapshot = handoffs.get(body.case_id)
            if snapshot is None:
                raise HTTPException(404, "這次查核連結已過期或不存在，請重新貼上原文開始查核。")
            if item.case_id != body.case_id:
                item.analysis = snapshot["analysis"]
                item.messages = (
                    [
                        {
                            "role": "assistant",
                            "mode": "scripted",
                            "content": "已接續 Threads 上這段公開對話，以下為當時的內容；你可以從最後一個問題繼續。",
                        },
                        *[{**turn, "source": "threads"} for turn in snapshot["public_messages"]],
                    ]
                    if snapshot.get("public_messages")
                    else [snapshot["opening"]]
                )
                item.case_id = body.case_id
            return {
                "analysis": item.analysis,
                "messages": item.messages,
                "original_text": snapshot["original_text"],
                "created_at": snapshot["created_at"],
                "expires_at": snapshot["expires_at"],
            }

    @app.delete("/api/session")
    def delete(request: Request):
        with lock:
            item = current(request)
            if item.busy:
                raise HTTPException(409, "請等候目前請求完成後清除")
            del sessions[request.cookies[COOKIE]]
        response = JSONResponse({"cleared": True})
        response.delete_cookie(
            COOKIE, path=cookie_path, secure=True, httponly=True, samesite="strict"
        )
        return response

    @app.post("/api/analyze")
    def analyze(request: Request, body: AnalyzeInput):
        with lock:
            item = current(request)
            if item.busy:
                raise HTTPException(409, "上一則請求仍在處理中")
            lookup = getattr(intelligence, "get_cached_analysis", None)
            cached = lookup(body.content) if lookup else None
            if cached is not None:
                rate(request, 40)
                item.analysis, item.messages, item.case_id = cached, [], None
                return cached
        item = begin(request)
        try:
            result = intelligence.analyze(body.content)
            with lock:
                item.analysis = result
                item.messages = []
                item.case_id = None
            return result
        finally:
            finish(item)

    @app.post("/api/chat")
    def chat(request: Request, body: ChatInput):
        urgent = crisis_reply(body.message)
        if urgent:
            return {
                **urgent,
                "sources": [s for s in SOURCES if s["id"] == "mental"]
                if body.region == "TW"
                else [],
            }
        item = begin(request)
        try:
            if len(item.messages) >= 24:
                raise HTTPException(409, "已達本次對話上限，可下載紀錄後重新開始")
            message = {"role": "user", "content": body.message}
            result = intelligence.chat(
                [*item.messages, message], item.analysis, body.mode, body.region
            )
            result["sources"] = SOURCES if body.region == "TW" else []
            with lock:
                item.messages.extend(
                    [
                        message,
                        {
                            "role": "assistant",
                            "content": result["reply"],
                            "mode": result["mode"],
                            "model": result["model"],
                        },
                    ]
                )
            return result
        finally:
            finish(item)

    @app.exception_handler(Exception)
    async def unavailable(_, __):
        return JSONResponse({"detail": "服務暫時無法完成，請稍後重試；也可使用官方求助管道"}, 503)

    @app.get("/api/resources")
    def resources():
        return {"sources": SOURCES, "verified_on": "2026-12-06"}

    # Deliberately separate from sentinel.main: no cases, reports, signing keys, or review APIs.
    app.mount(
        "/",
        StaticFiles(directory=Path(__file__).resolve().parent.parent / "public_site", html=True),
        name="public",
    )
    return app


app = create_public_app()
