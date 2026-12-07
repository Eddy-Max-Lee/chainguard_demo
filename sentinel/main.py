import copy
import uuid
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .community import CommunityStore
from .config import ROOT, settings
from .intelligence_store import IntelligenceStore
from .models import CareMessage, DemoRequest, ReviewRequest, Withdrawal
from .providers import BNBChain, CareAgent, GoPlus, now
from .risk import assess, next_question
from .store import Store


class CommunityReview(BaseModel):
    kind: Literal["report", "appeal"]
    id: str = Field(min_length=1, max_length=64)
    decision: Literal["dismissed", "upheld", "accepted", "rejected"]
    note: str = Field(min_length=4, max_length=2000, pattern=r"\S")


def create_app(data_dir: Path | None = None, intelligence_store=None):
    config = settings()
    store = Store(data_dir or ROOT / ".data")
    goplus = GoPlus(config.get("GO_PLUS_LAB_API_KEY", ""), config.get("GO_PLUS_LAB_APP_SECRET", ""))
    chain = BNBChain(config.get("BNB_RPC_URL") or "https://bsc-dataseed.bnbchain.org")
    agent = CareAgent(config)
    app = FastAPI(title="ChainGuard Sentinel Sandbox", version="0.1.0")
    app.state.store, app.state.agent = store, agent
    app.state.goplus, app.state.chain = goplus, chain
    registry = intelligence_store or IntelligenceStore(
        config.get("ANALYSIS_DB_PATH") or (data_dir or ROOT / ".data") / "intelligence.sqlite3"
    )
    app.state.intelligence_store = registry
    registry_path = getattr(registry, "path", Path(config.get("ANALYSIS_DB_PATH") or (data_dir or ROOT / ".data") / "intelligence.sqlite3"))
    community = CommunityStore(config.get("COMMUNITY_DB_PATH") or registry_path.parent / "community.sqlite3")
    app.state.community = community
    hosts = ["localhost", "127.0.0.1", "[::1]", "testserver"]
    hosts += [h.strip() for h in (config.get("DEMO_ALLOWED_HOSTS") or "").split(",") if h.strip()]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            if origin and urlsplit(origin).netloc != request.headers.get("host"):
                return JSONResponse({"detail": "僅接受同源操作"}, 403)
            length = 0
            async for chunk in request.stream():
                length += len(chunk)
                if length > 512_000:
                    return JSONResponse({"detail": "請求內容過大"}, 413)
                request.state.body_chunks = getattr(request.state, "body_chunks", []) + [chunk]
            request._body = b"".join(getattr(request.state, "body_chunks", []))
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'"
        )
        return response

    @app.exception_handler(KeyError)
    async def missing(_, __):
        return JSONResponse({"detail": "找不到案件"}, 404)

    @app.exception_handler(ValueError)
    async def integrity(_, __):
        return JSONResponse({"detail": "資料完整性驗證失敗，請保留資料並檢查稽核紀錄"}, 409)

    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "sandbox": True,
            "goplus_configured": bool(goplus.key and goplus.secret),
            "llm_configured": agent.configured,
            "llm_model": agent.model or None,
            "public_key": store.signer.public_key,
            "chain_id": 56,
        }

    @app.get("/api/cases")
    def list_cases():
        with store.connect() as conn:
            ids = [r[0] for r in conn.execute("SELECT id FROM cases ORDER BY rowid DESC LIMIT 100")]
            return [store.load(conn, case_id)["case"] for case_id in ids]

    def require_community_operator(request):
        if not request.client or request.client.host not in {"127.0.0.1", "::1", "testclient"}:
            raise HTTPException(403, "回報與申訴僅供本機後台管理")

    @app.get("/api/community/items")
    def community_items(request: Request):
        require_community_operator(request)
        return community.list_items(limit=100)

    @app.post("/api/community/review")
    def community_review(request: Request, body: CommunityReview):
        require_community_operator(request)
        if urlsplit(request.headers.get("origin", "")).netloc != request.headers.get("host"):
            raise HTTPException(403, "請從本站後台操作")
        try:
            changed = community.review(body.kind, body.id, body.decision, body.note.strip())
        except ValueError as error:
            raise HTTPException(422, "審核動作與資料類型不符") from error
        if not changed:
            raise HTTPException(404, "找不到待審資料，可能已超過保存期限")
        return {"ok": True}

    @app.get("/api/intelligence/records")
    def intelligence_records(
        request: Request,
        kind: Literal["post", "account", "wallet", "url"] | None = None,
        query: str = Query(default="", max_length=200),
        limit: int = Query(default=50, ge=1, le=100),
    ):
        # This registry belongs to the local operator UI, never the public site.
        if not request.client or request.client.host not in {"127.0.0.1", "::1", "testclient"}:
            raise HTTPException(403, "查核紀錄僅供本機後台存取")
        return {
            "records": registry.list_records(kind=kind, query=query.strip(), limit=limit),
            "stats": registry.stats(),
        }

    @app.get("/api/intelligence/graph")
    def intelligence_graph(
        request: Request,
        query: str = Query(default="", max_length=200),
        shared_only: bool = False,
        risk_only: bool = False,
        limit: int = Query(default=100, ge=1, le=200),
    ):
        if not request.client or request.client.host not in {"127.0.0.1", "::1", "testclient"}:
            raise HTTPException(403, "關聯圖譜僅供本機後台存取")
        from .intelligence_graph import build_graph

        return build_graph(
            registry, query=query.strip(), shared_only=shared_only, risk_only=risk_only, limit=limit
        )

    def create(w, mode, scenario=None):
        case_id = str(uuid.uuid4())
        if mode == "demo":
            intelligence = {
                "provider": "GoPlus-shaped demo fixture",
                "mode": "demo",
                "status": "ok",
                "flags": [],
                "address": w.address,
                "chain_id": 56,
                "retrieved_at": now(),
                "notice": "模擬情報；未對此地址執行即時查詢",
            }
            blockchain = {
                "provider": "BNB demo fixture",
                "mode": "demo",
                "status": "ok",
                "chain_id": 56,
                "balance_wei": "1000000000000000000",
                "outgoing_transaction_count": 12,
                "notice": "模擬鏈上資料",
            }
        else:
            intelligence = goplus.lookup(w.address)
            blockchain = chain.lookup(w.address)
        intelligence["chain_status"] = blockchain["status"]
        risk = assess(w, intelligence, [])
        case = {
            "id": case_id,
            "created_at": now(),
            "mode": mode,
            "scenario": scenario,
            "withdrawal": w.model_dump(mode="json"),
            "intelligence": intelligence,
            "blockchain": blockchain,
            "risk": risk,
            "status": risk["decision"],
            "messages": [
                {
                    "role": "assistant",
                    "content": next_question([]),
                    "mode": "scripted",
                    "model": "care-entry-1.0",
                }
            ],
            "reviews": [],
            "sandbox_notice": "所有出金與人工處置均為模擬，不會轉移真實資產。",
        }
        events = []
        for kind, payload in [
            ("withdrawal_requested", case["withdrawal"]),
            (
                "tool_call",
                {"tool": "address_security", "chain_id": 56, "address": w.address, "mode": mode},
            ),
            ("tool_result", intelligence),
            (
                "tool_call",
                {"tool": "bnb_rpc_read", "chain_id": 56, "address": w.address, "mode": mode},
            ),
            ("tool_result", blockchain),
            ("policy_evaluation", risk),
        ]:
            store.signer.append(events, kind, payload, case_id)
        with store.connect() as conn:
            store.save(conn, case, events)
        return case

    @app.post("/api/cases/demo", status_code=201)
    def demo(body: DemoRequest):
        suspicious = body.scenario == "suspicious"
        return create(
            Withdrawal(
                amount="5000",
                address="0x" + ("2" if suspicious else "1") * 40,
                account_age_days=2 if suspicious else 400,
                first_withdrawal=suspicious,
                new_address=suspicious,
                recent_deposit=suspicious,
                historical_average="100" if suspicious else "5000",
            ),
            "demo",
            body.scenario,
        )

    @app.post("/api/cases", status_code=201)
    def live(body: Withdrawal):
        return create(body, "live")

    @app.get("/api/cases/{case_id}")
    def detail(case_id: str):
        with store.connect() as conn:
            return store.load(conn, case_id)["case"]

    @app.post("/api/cases/{case_id}/care")
    def care(case_id: str, body: CareMessage):
        # Read before the network call; compare signed head before committing to prevent stale writes.
        with store.connect() as conn:
            bundle = store.load(conn, case_id)
        case = bundle["case"]
        if case["status"] in {"released", "held"}:
            raise HTTPException(409, "案件已由人工處置，不能新增對話")
        if len(case["messages"]) >= 25:
            raise HTTPException(409, "已達 Demo 對話上限，請交由人工複核")
        case["messages"].append({"role": "user", "content": body.message})
        messages = [{"role": m["role"], "content": m["content"]} for m in case["messages"]]
        response = agent.respond(messages, case["risk"]["signals"])
        case["messages"].append(
            {
                "role": "assistant",
                "content": response["reply"],
                "mode": response["mode"],
                "model": response["model"],
                "notice": response["notice"],
            }
        )
        case["care_result"] = response
        case["risk"] = assess(
            Withdrawal(**case["withdrawal"]), case["intelligence"], response["signals"]
        )
        case["status"] = (
            "manual_review"
            if any(r["action"] == "escalate" for r in case["reviews"])
            else case["risk"]["decision"]
        )
        with store.connect() as conn:
            current = store.load(conn, case_id)
            if current["receipt"]["head"] != bundle["receipt"]["head"]:
                raise HTTPException(409, "案件已更新，請重新整理後再送出")
            events = bundle["events"]
            for kind, payload in [
                ("care_input", {"message": body.message}),
                ("tool_call", {"tool": "care_agent", "model": agent.model or "rules"}),
                ("tool_result", response),
                ("policy_evaluation", case["risk"]),
            ]:
                store.signer.append(events, kind, payload, case_id)
            store.save(conn, case, events)
        return case

    @app.post("/api/cases/{case_id}/review")
    def review(case_id: str, body: ReviewRequest):
        with store.connect() as conn:
            bundle = store.load(conn, case_id)
            case, events = bundle["case"], bundle["events"]
            if case["status"] in {"released", "held"}:
                raise HTTPException(409, "案件已完成處置")
            entry = {**body.model_dump(), "timestamp": now()}
            case["reviews"].append(entry)
            case["status"] = {"approve": "released", "hold": "held", "escalate": "manual_review"}[
                body.action
            ]
            store.signer.append(events, "human_review", entry, case_id)
            store.save(conn, case, events)
        return case

    @app.get("/api/cases/{case_id}/report")
    def report(case_id: str):
        with store.connect() as conn:
            return JSONResponse(
                store.load(conn, case_id),
                headers={
                    "Content-Disposition": f'attachment; filename="sentinel-{uuid.UUID(case_id)}.json"'
                },
            )

    @app.post("/api/audit/verify")
    def verify(body: dict):
        return store.signer.verify(body)

    @app.post("/api/cases/{case_id}/tamper-test")
    def tamper(case_id: str):
        with store.connect() as conn:
            bundle = store.load(conn, case_id)
        changed = copy.deepcopy(bundle)
        changed["events"][0]["payload"]["amount"] = "1"
        return {
            "original_valid": store.signer.verify(bundle)["valid"],
            "tampered_valid": store.signer.verify(changed)["valid"],
            "notice": "只變造記憶體副本，原始案件未修改",
        }

    dist = ROOT / "frontend" / "dist"
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/")
    def index():
        if not (dist / "index.html").exists():
            return JSONResponse(
                {"detail": "請先在 frontend 執行 npm install 與 npm run build"}, 503
            )
        return FileResponse(dist / "index.html")

    return app


app = create_app()
