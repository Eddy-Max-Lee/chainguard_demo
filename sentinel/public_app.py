"""Public-only API, isolated from withdrawal data and audit signing keys."""

import asyncio
import json
import logging
import os
import secrets
import sqlite3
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
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .community import CommunityStore, normalize_entity
from .community_api import community_path, entity_lookup, prepare_analysis
from .config import ROOT, settings
from .handoffs import HandoffStore
from .intelligence_store import content_key
from .localization import localize_analysis, localize_reply
from .public_intelligence import SOURCES, PublicIntelligence, crisis_reply
from .report_draft import extraction_prompt, input_key, sources_for, support_reply, update_draft
from .runtime_trace import run_scope
from .tx_lookup import (
    DEFAULT_BNB_RPC,
    BNBTransactionReader,
    ChainUnavailable,
    InvalidTxID,
    TransactionNotFound,
)
from .vision import AgictoImageOCR

COOKIE = "__Secure-cg_session"


class UncachedStaticFiles(StaticFiles):
    def is_not_modified(self, response_headers, request_headers):
        # A refresh must receive the file body, even with validators from an
        # older cached page. The guard also sends Cache-Control: no-store.
        return False


@dataclass
class Session:
    expires: float
    analysis: dict | None = None
    messages: list = field(default_factory=list)
    busy: bool = False
    case_id: str | None = None
    reported_entities: set = field(default_factory=set)
    ocr_receipt: dict | None = None
    report_draft: dict | None = None


class ImageInput(BaseModel):
    image: str = Field(min_length=1, max_length=5_600_000)
    consent: Literal[True]


class AnalyzeInput(BaseModel):
    content: str = Field(default="", max_length=8000)
    ocr_id: str | None = Field(default=None, min_length=10, max_length=100)


class ChatInput(BaseModel):
    message: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    mode: Literal["general", "emotional", "legal"] = "general"
    region: Literal["TW", "OTHER"] = "TW"


class EntityInput(BaseModel):
    value: str = Field(min_length=1, max_length=200)
    type: Literal["line", "social", "phone", "bank", "wallet", "url"]


class LookupInput(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    type: Literal["line", "social", "phone", "bank", "wallet", "url"] | None = None


class TxLookupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    txid: str = Field(max_length=256)


class ReportInput(BaseModel):
    accounts: list[EntityInput] = Field(min_length=1, max_length=20)
    case_id: str = Field(min_length=1, max_length=100)
    level: str | None = None  # Never trusted for authorization.


class AppealInput(EntityInput):
    text: str = Field(min_length=4, max_length=1000, pattern=r"\S")
    contact: str = Field(default="", max_length=254, pattern=r"^(?:[^\s@]+@[^\s@]+\.[^\s@]+)?$")


class AppealStatusInput(BaseModel):
    ticket: str = Field(min_length=20, max_length=100)


class ContinueInput(BaseModel):
    case_id: str = Field(min_length=1, max_length=100)


def create_public_app(config=None, intelligence=None, cleanup_interval=60, handoffs=None, image_ocr=None, tx_reader=None):
    if config is None:
        # systemd reads EnvironmentFile as root. The unprivileged service never reads .env itself.
        config = dict(os.environ) if os.environ.get("AGICTO_API_KEY") else settings()
    config = {
        **config,
        "ANALYSIS_DB_PATH": config.get("ANALYSIS_DB_PATH")
        or str(ROOT / ".data" / "intelligence.sqlite3"),
    }
    intelligence = intelligence or PublicIntelligence(config)
    community = CommunityStore(community_path(config))
    image_ocr = image_ocr or getattr(intelligence, "image_ocr", None) or AgictoImageOCR(config, store=getattr(intelligence, "store", None))
    handoffs = handoffs or HandoffStore(config.get("HANDOFF_DB_PATH") or ".data/handoffs.sqlite3")

    @asynccontextmanager
    async def lifespan(app):
        async def cleanup():
            while True:
                await asyncio.sleep(cleanup_interval)
                with lock:
                    prune()
                await asyncio.to_thread(handoffs.prune)
                await asyncio.to_thread(community.prune)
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
    app.state.image_ocr = image_ocr
    ocr_capacity = threading.BoundedSemaphore(1)
    app.state.community = community
    lookup_capacity = threading.BoundedSemaphore(3)
    app.state.lookup_capacity = lookup_capacity
    app.state.intelligence = intelligence
    app.state.sessions = sessions
    tx_reader = tx_reader or BNBTransactionReader(config.get("BNB_RPC_URL") or DEFAULT_BNB_RPC)
    app.state.tx_reader = tx_reader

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
                if total > (6_000_000 if request.url.path == "/api/ocr" else 32000):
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
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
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

    def report_state(item, messages=None):
        messages = item.messages if messages is None else messages
        if item.report_draft and item.report_draft.get("input_key") == input_key(item.analysis, messages):
            return item.report_draft
        selection = None
        model = getattr(intelligence, "model_json", None)
        if model and sources_for(item.analysis, messages):
            try:
                selection = model(extraction_prompt(), [{"role": "user", "content": json.dumps({"sources": sources_for(item.analysis, messages)}, ensure_ascii=False)}])
            except Exception:
                # Auxiliary report extraction must never take down ordinary chat.
                logging.getLogger(__name__).warning("Report extraction unavailable; retaining source-bound draft")
        return update_draft(item.report_draft, item.analysis, messages, selection)

    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "ai_configured": intelligence.configured,
            "ocr_available": image_ocr.available,
            "ocr_engine": getattr(image_ocr, "engine", "Tesseract（繁中／簡中／英文）"),
            "privacy": "私人聊天一小時後失效；查核原文、情報與公開案件保留七天供重複比對；社群回報與申訴加密保存三十天",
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
        _, reporter = community.reporter_cookie(request.cookies.get("__Secure-cg_reporter"))
        response = JSONResponse({"ready": True, "expires_in": 3600})
        response.set_cookie("__Secure-cg_reporter", reporter, max_age=30 * 86400,
                            secure=True, httponly=True, samesite="strict", path=cookie_path)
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
            return localize_analysis({"analysis": item.analysis, "messages": item.messages, "report_draft": item.report_draft})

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
                item.report_draft = None
                item.analysis = prepare_analysis(snapshot["analysis"], snapshot["original_text"], community)
                item.reported_entities.clear()
                item.messages = (
                    [
                        {
                            "role": "assistant",
                            "mode": "scripted",
                            "content": "已接續 Threads 上這段公開對話，以下為當時的內容；你可以從最後一個問題繼續。",
                        },
                        *[localize_analysis({**turn, "source": "threads"}) for turn in snapshot["public_messages"]],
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
                "report_draft": item.report_draft,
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

    @app.post("/api/ocr")
    def recognize_image(request: Request, body: ImageInput):
        with lock:
            item = current(request)
            if item.busy:
                raise HTTPException(409, "請等候目前操作完成")
            rate(request, 20, "ocr")
            if not ocr_capacity.acquire(blocking=False):
                raise HTTPException(429, "目前已有圖片正在辨識，請稍後重試")
            item.busy = True
        try:
            with run_scope(getattr(intelligence,'store',None),'圖片辨識',entry='ocr') as rec:
                if rec:
                    rec.input_id=rec.instant('input-images','接收圖片附件','圖片附件',kind='image',parents=[rec.root])
                result = dict(image_ocr.read_data_url(body.image))
                if rec:
                    rec.result={'summary':'圖片辨識請求結束','ocr':result}
                    result['execution_run_id']=rec.id
            receipt_id = secrets.token_urlsafe(24)
            with lock:
                item.ocr_receipt = {"id": receipt_id, "result": result}
            return {**result, "ocr_id": receipt_id}
        except ValueError as error:
            raise HTTPException(
                422, "圖片格式、大小或像素不符合限制；請使用4MB以內的PNG、JPEG或WebP靜態圖片"
            ) from error
        finally:
            with lock:
                item.busy = False
            ocr_capacity.release()

    @app.post("/api/analyze")
    def analyze(request: Request, body: AnalyzeInput):
        with lock:
            item = current(request)
            if item.busy:
                raise HTTPException(409, "上一則請求仍在處理中")
            submitted_text = body.content.strip()
            content = submitted_text
            receipt = None
            if body.ocr_id:
                stored = item.ocr_receipt
                if not stored or not secrets.compare_digest(stored["id"], body.ocr_id):
                    raise HTTPException(422, "圖片辨識紀錄不存在或已過期，請重新送出圖片。")
                receipt = stored["result"]
                ocr_text = str(receipt.get("text") or "").strip()
                if receipt.get("status") != "completed" or not ocr_text or receipt.get("truncated"):
                    raise HTTPException(422, "圖片文字未完整取得，請核對圖片後重新送出。")
                content = (
                    (submitted_text + "\n\n" if submitted_text else "")
                    + "【圖片 OCR 辨識文字，請核對】\n"
                    + ocr_text
                )
            if not 4 <= len(content) <= 8000:
                raise HTTPException(422, "整合後內容須為4至8,000字，請縮短文字或拆圖再查核。")

            def prepare_result(raw):
                result = prepare_analysis(raw, content, community)
                result["input_evidence"] = {
                    "submitted_text": submitted_text,
                    "analyzed_text": result.get("analyzed_text", content),
                    "images": [],
                }
                if receipt:
                    result["input_evidence"]["images"] = [
                        {
                            "status": receipt["status"],
                            "included": True,
                            "text": receipt["text"],
                            "engine": receipt.get("engine", "Tesseract"),
                            "inference": receipt.get("inference"),
                            "execution_run_id": receipt.get("execution_run_id"),
                            "cached": receipt.get("cached", False),
                            "cache": receipt.get("cache", {}),
                        }
                    ]
                    result["content_status"] = (
                        "text_and_image_ocr" if submitted_text else "image_ocr_text"
                    )
                    result["ocr"] = {
                        "status": "completed",
                        "total": 1,
                        "attempted": 1,
                        "completed": 1,
                        "engine": receipt.get("engine", "Tesseract"),
                    }
                registry = getattr(intelligence, "store", None)
                fingerprint = getattr(intelligence, "fingerprint", None)
                if registry is not None and fingerprint:
                    registry.annotate_input_evidence(
                        content_key(content, fingerprint), result["input_evidence"],
                        {**raw, **{k: result[k] for k in ("ocr", "content_status") if k in result}}
                    )
                return result

            lookup = getattr(intelligence, "get_cached_analysis", None)
            cached = lookup(content) if lookup else None
            if cached is not None:
                rate(request, 40)
                with run_scope(getattr(intelligence,'store',None),content,entry='web') as rec:
                    if rec:
                        rec.import_input((receipt or {}).get('execution_run_id'))
                        rec.merge_input(content)
                        rec.analysis_key=content_key(content,intelligence.fingerprint)
                        rec.result=cached
                    item.analysis, item.messages, item.case_id = prepare_result(cached), [], None
                    item.report_draft = None
                    item.reported_entities.clear()
                return item.analysis
        item = begin(request)
        try:
            with run_scope(getattr(intelligence,'store',None),content,entry='web') as rec:
                if rec:
                    rec.import_input((receipt or {}).get('execution_run_id'))
                result = prepare_result(intelligence.analyze(content))
                if rec:
                    rec.result=result
                with lock:
                    item.analysis = result
                    item.reported_entities.clear()
                    item.messages = []
                    item.case_id = None
                    item.report_draft = None
                return result
        finally:
            finish(item)

    @app.post("/api/lookup")
    def lookup_entity(request: Request, body: LookupInput):
        with lock:
            current(request)
            rate(request, 40, "lookup")
        try:
            entity = normalize_entity(body.query, body.type)
            if not lookup_capacity.acquire(blocking=False):
                raise HTTPException(429, "目前查詢較多，請稍後重試")
            try:
                return entity_lookup(entity, intelligence, community)
            finally:
                lookup_capacity.release()
        except ValueError as error:
            raise HTTPException(422, "請確認單一帳號的類型及格式；不接受私人網址") from error

    @app.post("/api/tx/lookup")
    def lookup_transaction(request: Request, body: TxLookupInput):
        with lock:
            current(request)
            rate(request, 40, "lookup")
        if not lookup_capacity.acquire(blocking=False):
            raise HTTPException(429, "目前查詢較多，請稍後重試")
        try:
            return tx_reader.lookup(body.txid)
        except InvalidTxID as error:
            raise HTTPException(422, "請輸入 0x 開頭、共 66 字元的 BNB Chain 交易編號") from error
        except TransactionNotFound as error:
            raise HTTPException(404, "目前在 BNB Chain 查無這筆交易；請核對鏈別與交易編號") from error
        except ChainUnavailable as error:
            raise HTTPException(503, "鏈上服務暫不可用，請稍後再試") from error
        finally:
            lookup_capacity.release()

    @app.post("/api/report")
    def report_entity(request: Request, body: ReportInput):
        with lock:
            item = current(request)
            rate(request, 10, "report")
            if item.busy:
                raise HTTPException(409, "請等候目前查核完成")
            if not item.analysis or item.analysis.get("case_id") != body.case_id or item.analysis.get("level") != "high":
                raise HTTPException(409, "僅能回報目前會話內已完成的高風險查核")
            try:
                selected = []
                for account in body.accounts:
                    entity = normalize_entity(account.value, account.type)
                    if entity not in selected:
                        selected.append(entity)
            except ValueError as error:
                raise HTTPException(422, "帳號格式不正確") from error
            allowed = {(a["type"], a["value"]) for a in item.analysis.get("accounts", [])}
            if any((a["type"], a["value"]) not in allowed for a in selected):
                raise HTTPException(422, "只能回報這次查核原文中已辨識的帳號")
            cookie = request.cookies.get("__Secure-cg_reporter")
            reporter, signed_cookie = community.reporter_cookie(cookie)
            if cookie != signed_cookie:
                raise HTTPException(401, "請重新整理頁面建立回報識別")
            requested = len(selected)
            selected = [a for a in selected if (a["type"], a["value"]) not in item.reported_entities]
            try:
                added = community.report(selected, reporter, body.case_id) if selected else 0
            except (sqlite3.Error, OSError) as error:
                raise HTTPException(503, "回報暫時無法保存，請稍後重試；本次尚未確認成功。") from error
            item.reported_entities.update((a["type"], a["value"]) for a in selected)
        duplicates = requested - added
        outcome = "added" if not duplicates else "already_reported" if not added else "partial"
        notice = (
            "先前已回報，本次未新增。" if not added else
            f"已保存 {added} 個帳號的回報。" + (f"另有 {duplicates} 個先前已回報，本次未新增。" if duplicates else "")
        )
        return {"ok": True, "added": added, "duplicates": duplicates, "status": outcome,
                "notice": notice + "同瀏覽器對同帳號只計一次；同一帳號達三則才公開提醒，回報則數不等於人數或犯罪認定。"}

    @app.post("/api/appeal")
    def appeal_entity(request: Request, body: AppealInput):
        with lock:
            current(request)
            rate(request, 5, "appeal")
        try:
            ticket = community.appeal(normalize_entity(body.value, body.type), body.text.strip(), body.contact.strip())
        except ValueError as error:
            raise HTTPException(422, "請核對帳號、說明及聯絡方式") from error
        return {"ok": True, "ticket": ticket, "status": "pending",
                "notice": "已送交人工審核，請保存追蹤碼查詢處理狀態。聯絡資料僅供復核；處理進度請使用追蹤碼查詢。"}

    @app.post("/api/appeal/status")
    def appeal_status(request: Request, body: AppealStatusInput):
        with lock:
            current(request)
            rate(request, 30, "appeal_status")
        result = community.appeal_status(body.ticket)
        if result is None:
            raise HTTPException(404, "追蹤碼不存在或已超過三十天保存期限")
        return result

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
            result = localize_reply(intelligence.chat(
                [*item.messages, message], item.analysis, body.mode, body.region
            ))
            draft = report_state(item, [*item.messages, message])
            result = support_reply(result, draft, body.message, body.mode)
            result["report_draft"] = draft
            result["sources"] = SOURCES if body.region == "TW" else []
            with lock:
                item.report_draft = draft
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

    @app.post("/api/report/draft")
    def report_draft(request: Request):
        with lock:
            item = current(request)
            if item.busy:
                raise HTTPException(409, "請等候目前操作完成；你仍可先手動填寫報案資料")
            rate(request, 40, "report")
            if item.report_draft and item.report_draft.get("input_key") == input_key(item.analysis, item.messages):
                return item.report_draft
        item = begin(request)
        try:
            draft = report_state(item)
            with lock:
                item.report_draft = draft
            return draft
        finally:
            finish(item)

    @app.exception_handler(Exception)
    async def unavailable(_, __):
        return JSONResponse({"detail": "服務暫時無法完成，請稍後重試；也可使用官方求助管道"}, 503)

    @app.get("/api/resources")
    def resources():
        return {"sources": SOURCES, "verified_on": "2026-12-06"}

    from .admin import install_admin

    def admin_reserve(request, maximum, category):
        with lock:
            rate(request, maximum, category)

    install_admin(app, config, intelligence, capacity, admin_reserve)

    # Deliberately separate from operator withdrawal data and audit signing keys.
    app.mount(
        "/",
        UncachedStaticFiles(directory=Path(__file__).resolve().parent.parent / "public_site", html=True),
        name="public",
    )
    return app


app = create_public_app()
