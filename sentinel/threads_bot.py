"""Polling Threads bot with persisted deduplication and conservative publication recovery."""

import argparse
import fcntl
import logging
import os
import sqlite3
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import httpx

from .config import ROOT, settings
from .handoffs import HandoffStore
from .intelligence_store import content_key
from .ocr import ImageOCR
from .public_intelligence import PublicIntelligence
from .runtime_trace import run_scope
from .threads_conversation import (
    analysis_request,
    conversation_mode,
    conversation_region,
    format_followup,
    needs_refresh,
    public_reply_body,
    question_text,
)

SITE = "https://panoviz.xyz/chainguard/"
REQUIRED = {
    "threads_basic",
    "threads_manage_mentions",
    "threads_read_replies",
    "threads_manage_replies",
    "threads_content_publish",
}
LOG = logging.getLogger("chainguard.threads")


class GraphError(Exception):
    """Only sanitized codes; never include request URLs, access tokens or post content."""


class GraphClient:
    def __init__(self, token, client=None):
        self.token = token
        self.client = client or httpx.Client(timeout=25)

    def call(self, method, path, params):
        try:
            response = self.client.request(
                method,
                "https://graph.threads.com/v1.0/" + path,
                params=params if method == "GET" else None,
                data=params if method == "POST" else None,
                headers={"Authorization": "Bearer " + self.token},
            )
            data = response.json()
            if not response.is_success or not isinstance(data, dict) or "error" in data:
                code = (
                    data.get("error", {}).get("code", response.status_code)
                    if isinstance(data, dict)
                    else response.status_code
                )
                raise GraphError(f"api_{code}")
            return data
        except (httpx.HTTPError, ValueError, TypeError, AttributeError) as exc:
            raise GraphError("network_uncertain") from exc

    def get(self, path, **params):
        return self.call("GET", path, params)

    def post(self, path, **params):
        return self.call("POST", path, params)

    def preflight(self, expected_username):
        me = self.get("me", fields="id,username")
        if me.get("username", "").lower() != expected_username.lower().lstrip("@"):
            raise GraphError("account_mismatch")
        data = self.get("debug_token", input_token=self.token).get("data", {})
        missing = REQUIRED - set(data.get("scopes", []))
        if not data.get("is_valid") or missing:
            raise GraphError("missing_permissions:" + ",".join(sorted(missing)))
        # Verify real endpoint access too; a token scope alone does not establish app access.
        self.get("me/mentions", fields="id", limit=1)
        return me


def format_reply(result):
    level = result.get("level", "unknown")
    title = {
        "high": "⚠️ 有明顯風險訊號，建議先暫停轉帳或連接錢包。",
        "medium": "⚠️ 有需要查證的風險訊號，請先別急著付款。",
        "unknown": "目前資訊不足，無法確認是否安全。",
    }.get(level, "目前資訊不足，無法確認是否安全。")
    lines = ["🛡️ ChainGuard 風險初篩", title]
    for address in result.get("addresses", [])[:2]:
        flags = address.get("flags", [])
        if address.get("status") in {"unsupported", "not_checked", "invalid"}:
            outcome = {
                "unsupported": "已辨識；此鏈查詢尚未支援",
                "not_checked": "已辨識；尚未查詢",
                "invalid": "疑似地址校驗碼不符",
            }[address["status"]]
        elif address.get("status") != "ok":
            outcome = "查詢失敗；無法判定"
        elif flags:
            labels = {
                "phishing_activities": "釣魚活動",
                "honeypot_related_address": "蜜罐相關",
            }
            outcome = "命中：" + "、".join(labels.get(flag, "其他風險標籤") for flag in flags[:2])
        else:
            outcome = "未命中已知風險標籤"
        chain = "BNB Chain" if address.get("chain_id") == 56 else "鏈別未確認"
        provider = (
            "GoPlus／" + chain
            if address.get("provider") == "GoPlus" or address.get("chain_id") == 56
            else address.get("format_label", "地址格式辨識")
        )
        value = address.get("address", "")
        display = value if len(value) <= 44 else value[:12] + "…" + value[-8:]
        lines.append(f"{provider}：{display}\n{outcome}")
    labels = list(
        dict.fromkeys(
            str(s.get("label", ""))[:35] for s in result.get("signals", []) if s.get("label")
        )
    )
    lines.extend("• " + label for label in labels[:3])
    links = result.get("links", [])
    if any(link.get("status") == "flagged" and link.get("provider") != "台灣涉詐網址清單" for link in links):
        lines.append("• 連結命中 GoPlus 釣魚風險標籤")
    if any((link.get("tw_lists") or {}).get("status") == "listed" for link in links):
        lines.append("• 網域名列 165／數發部涉詐網站清單")
    if result.get("original_unavailable"):
        lines.append("未能取得原貼文內容，請到網站貼上原文補充。")
    elif result.get("mode") == "rules_fallback":
        lines.append("本次使用規則式備援，未由 AI 模型生成。")
    if result.get("has_images"):
        ocr = result.get("ocr", {})
        if ocr.get("completed"):
            lines.append(f"圖片 OCR 已辨識 {ocr['completed']} 張；文字與地址請核對原圖。")
            if ocr.get("status") == "partial":
                lines.append("仍有圖片未完成辨識。")
        elif ocr.get("status") == "empty":
            lines.append("圖片 OCR 未辨識出文字，不代表安全。")
        else:
            lines.append("本次未分析貼文圖片。")
    continuation = result.get("continuation_url")
    action = (
        "接著查這個地址，確認轉帳風險 →" if result.get("addresses") else "接著釐清風險與下一步 →"
    )
    footer = "\n".join(
        [
            *(["總結：" + result["final_summary"]] if result.get("final_summary") else []),
            "未命中標籤不代表安全；這不是犯罪認定。",
            "繼續這次查核｜" + action if continuation else "詳細查核、情緒支持與法律求助：",
            continuation or SITE,
        ]
    )
    body = "\n".join(lines)
    budget = 500 - len(footer) - 1
    if len(body) > budget:
        body = body[: budget - 1] + "…"
    return body + "\n" + footer


class JobStore:
    def __init__(self, path, account_id):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.connect() as c:
            c.execute(
                "CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY,value TEXT NOT NULL)"
            )
            c.execute(
                "CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, parent TEXT, state TEXT NOT NULL, created REAL NOT NULL, attempted REAL, text TEXT, container TEXT, reply_id TEXT, error TEXT)"
            )
            columns = {row[1] for row in c.execute("PRAGMA table_info(jobs)")}
            for column in ("handoff_id", "author", "question", "in_reply_to"):
                if column not in columns:
                    c.execute(f"ALTER TABLE jobs ADD COLUMN {column} TEXT")
            c.execute("CREATE INDEX IF NOT EXISTS job_conversation ON jobs(parent,author,created)")
            existing = c.execute("SELECT value FROM metadata WHERE key='account_id'").fetchone()
            if existing and existing[0] != account_id:
                raise ValueError("Bot state belongs to a different Threads account")
            c.execute("INSERT OR IGNORE INTO metadata VALUES ('account_id',?)", (account_id,))
            c.execute("INSERT OR IGNORE INTO metadata VALUES ('since',?)", (str(int(time.time())),))
            # A process stopped between an API side effect and its receipt cannot safely retry.
            c.execute("UPDATE jobs SET state='uncertain_create' WHERE state='creating'")
            c.execute("UPDATE jobs SET state='uncertain_publish' WHERE state='publishing'")
            c.execute("UPDATE jobs SET state='queued' WHERE state='analyzing'")

    @contextmanager
    def connect(self):
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        try:
            c.execute("BEGIN IMMEDIATE")
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    def get(self, mention_id):
        with self.connect() as c:
            row = c.execute("SELECT * FROM jobs WHERE id=?", (mention_id,)).fetchone()
            return dict(row) if row else None

    def update(self, mention_id, state, **values):
        allowed = {"text", "container", "reply_id", "error", "attempted", "handoff_id"}
        if not values.keys() <= allowed:
            raise ValueError("Invalid state update")
        assignments = ["state=?"] + [key + "=?" for key in values]
        with self.connect() as c:
            c.execute(
                "UPDATE jobs SET " + ",".join(assignments) + " WHERE id=?",
                (state, *values.values(), mention_id),
            )

    def history(self, job):
        if not job.get("author") or not job.get("parent"):
            return []
        with self.connect() as c:
            rows = c.execute(
                "SELECT * FROM jobs WHERE parent=? AND author=? AND state='published' "
                "AND id!=? AND created<=? AND created>? ORDER BY created DESC LIMIT 5",
                (job["parent"], job["author"], job["id"], job["created"], time.time() - 7 * 86400),
            ).fetchall()
            return [dict(row) for row in reversed(rows)]

    def earlier_pending(self, job):
        if not job.get("author") or not job.get("parent"):
            return False
        with self.connect() as c:
            return (
                c.execute(
                    "SELECT 1 FROM jobs WHERE parent=? AND author=? AND created<? "
                    "AND state IN ('queued','pending','analyzing','creating','publishing') LIMIT 1",
                    (job["parent"], job["author"], job["created"]),
                ).fetchone()
                is not None
            )


class Bot:
    def __init__(self, graph, intelligence, store, username, daily_limit=30, handoffs=None, image_ocr=None):
        self.graph, self.intelligence, self.store = graph, intelligence, store
        self.ocr = image_ocr or getattr(intelligence, "image_ocr", None) or ImageOCR(store=getattr(intelligence, "store", None))
        self.username, self.daily_limit = username.lower().lstrip("@"), daily_limit
        self.handoffs = handoffs or HandoffStore(store.path.parent / "handoffs.sqlite3")

    def discover(self):
        with self.store.connect() as c:
            since = c.execute("SELECT value FROM metadata WHERE key='since'").fetchone()[0]
        after = None
        for _ in range(3):
            params = {
                "fields": "id,text,username,is_reply,root_post,replied_to,timestamp",
                "since": since,
                "limit": 50,
            }
            if after:
                params["after"] = after
            result = self.graph.get("me/mentions", **params)
            for mention in result.get("data", []):
                mention_id = str(mention.get("id", ""))
                if not mention_id.isdigit() or mention.get("username", "").lower() == self.username:
                    continue
                # A reply needs its real root; never mistake "幫我分析" for original content.
                root = mention.get("root_post") or mention.get("replied_to") or {}
                parent = str(root.get("id", "")) if isinstance(root, dict) else str(root)
                if not mention.get("is_reply"):
                    parent = mention_id
                author = str(mention.get("username", "")).lower()
                question = question_text(mention.get("text"), self.username)
                immediate = mention.get("replied_to") or {}
                immediate = immediate.get("id") if isinstance(immediate, dict) else str(immediate)
                try:
                    created = datetime.fromisoformat(mention["timestamp"]).timestamp()
                except (ValueError, TypeError, KeyError):
                    created = time.time()
                with self.store.connect() as c:
                    c.execute(
                        "INSERT OR IGNORE INTO jobs (id,parent,state,created,author,question,in_reply_to) "
                        "VALUES (?,?,?,?,?,?,?)",
                        (
                            mention_id,
                            parent if parent.isdigit() else None,
                            "queued",
                            created,
                            author,
                            question,
                            immediate,
                        ),
                    )
                    # Populate old published jobs without changing their publication state.
                    c.execute(
                        "UPDATE jobs SET author=?,question=?,in_reply_to=? WHERE id=?",
                        (author, question, immediate, mention_id),
                    )
            paging = result.get("paging", {})
            after = paging.get("cursors", {}).get("after") if paging.get("next") else None
            if not after:
                break

    def prepare(self, job):
        history = self.store.history(job)
        snapshot = None
        for previous in reversed(history):
            if previous.get("handoff_id"):
                snapshot = self.handoffs.get(previous["handoff_id"])
                if snapshot:
                    break
        question = job.get("question") or ""
        if snapshot and not needs_refresh(question, snapshot["analysis"]):
            result = snapshot["analysis"]
        else:
            result = self.analyze_original(
                job, question if history or (question and not analysis_request(question)) else ""
            )
        if history or (question and not analysis_request(question)):
            messages = []
            for previous in history:
                if previous.get("question"):
                    messages.append({"role": "user", "content": previous["question"]})
                messages.append(
                    {"role": "assistant", "content": public_reply_body(previous["text"])}
                )
            messages = messages[-8:]
            messages.append({"role": "user", "content": question or "請接續上次的查核"})
            mode = conversation_mode(question, messages)
            answer = self.intelligence.chat(
                messages,
                {**result, "public_channel": "threads"},
                mode,
                conversation_region(messages),
            )
            public_messages = [
                *messages,
                {"role": "assistant", "content": format_followup(answer), "mode": answer["mode"]},
            ]
            token = self.handoffs.create(result, public_messages=public_messages)
            self.store.update(job["id"], "analyzing", handoff_id=token)
            return format_followup(answer, SITE + "#case=" + token, mode)
        token = self.handoffs.create(result)
        self.store.update(job["id"], "analyzing", handoff_id=token)
        result["continuation_url"] = SITE + "#case=" + token
        return format_reply(result)

    def analyze_original(self, job, additional=""):
        registry=getattr(self.intelligence,'store',None)
        with run_scope(registry, additional or 'Threads 貼文 '+str(job.get('parent','')),
                       {'platform':'threads','post_id':str(job.get('parent',''))},entry='threads') as rec:
            result=self._analyze_original(job,additional)
            if rec:
                rec.result=result
            return result

    def _analyze_original(self, job, additional=""):
        result = {
            "level": "unknown",
            "title": "目前無法確認是否安全",
            "summary": "未能取得原文，請補上公開貼文內容後繼續查核。",
            "original_unavailable": True,
            "signals": [],
            "links": [],
            "addresses": [],
            "mode": "rules_fallback",
            "content_status": "original_unavailable",
            "data_gaps": ["尚未取得原貼文內容。"],
        }
        text, has_images, original = "", False, {}
        if job["parent"]:
            try:
                try:
                    original = self.graph.get(job["parent"], fields="id,text,media_type,media_url,children{media_type,media_url},username,permalink")
                except GraphError:
                    original = self.graph.get(job["parent"], fields="id,text,media_type,username,permalink")
                value = original.get("text")
                text = value.strip() if isinstance(value, str) else ""
                has_images = original.get("media_type") in {
                    "IMAGE",
                    "CAROUSEL_ALBUM",
                    "VIDEO",
                }
            except GraphError:
                pass
        urls = []
        url_positions = []
        children = original.get("children", {})
        children = children.get("data", []) if isinstance(children, dict) else []
        candidates = [original] if original.get("media_type") == "IMAGE" else children
        image_count = sum(1 for item in candidates if isinstance(item, dict) and item.get("media_type") != "VIDEO")
        for candidate_index, child in enumerate(candidates[:20]):
            if len(urls) >= 3:
                break
            if not isinstance(child, dict):
                continue
            if not child.get("media_type") and child.get("id"):
                try:
                    child = self.graph.get(child["id"], fields="id,media_type,media_url")
                except GraphError:
                    continue
            if child.get("media_type") == "IMAGE" and isinstance(child.get("media_url"), str):
                urls.append(child["media_url"])
                url_positions.append(candidate_index)
        image_texts = []
        image_inputs = []
        content = None
        ocr_truncated = False
        original_truncated = False
        for url_index, url in enumerate(urls[:3]):
            extracted = self.ocr.read_url(url)
            image_inputs.append({
                "source_index": url_positions[url_index] + 1,
                "inference": extracted.get("inference"),
                "cached": extracted.get("cached", False),
                "cache": extracted.get("cache", {}),
                "status": extracted.get("status", "unavailable"),
                "engine": extracted.get("engine") or getattr(self.ocr, "engine", "Tesseract"),
                "text": extracted.get("text", "")[:8000],
                "included": extracted.get("status") == "completed" and bool(extracted.get("text", "").strip()),
                "truncated": bool(extracted.get("truncated")),
            })
            if extracted.get("status") == "completed" and extracted.get("text", "").strip():
                image_texts.append(extracted["text"].strip())
                ocr_truncated = ocr_truncated or bool(extracted.get("truncated"))
        for candidate_index, child in enumerate(candidates[:20]):
            if not isinstance(child, dict) or child.get('media_type') == 'VIDEO' or candidate_index in url_positions:
                continue
            image_inputs.append({
                'source_index': candidate_index + 1,
                'status': 'not_checked' if isinstance(child.get('media_url'), str) else 'unavailable',
                'included': False,
                'text': '',
                'notice': '未取得圖片位址或超過本次三張辨識上限。',
            })
        image_inputs.sort(key=lambda image: image['source_index'])
        ocr_text = "\n\n".join(image_texts)
        if len(text) >= 4 or len(additional.strip()) >= 4 or len(ocr_text) >= 4:
            # Check newly supplied evidence first, even when the root is image-only
            # or cannot be read. Keep it within the provider's per-request limits.
            addition = "公開追問補充：\n" + additional[:2000] + "\n原貼文：\n" if additional else ""
            if ocr_text:
                original_part = text[:2000]
                original_truncated = len(original_part) < len(text)
                # Give every recognized image a share, so a long first image cannot
                # silently remove the wallet or fee demand from later slides.
                per_image = max(1, (8000 - len(addition) - len(original_part) - 80 * len(image_texts)) // len(image_texts))
                sections = []
                for number, value in enumerate(image_texts, 1):
                    excerpt = value[:per_image]
                    ocr_truncated = ocr_truncated or len(excerpt) < len(value)
                    sections.append(f"\n【圖片{number} OCR辨識文字，可能有誤，請核對原圖】\n" + excerpt)
                included_images = [image for image in image_inputs if image['included']]
                for image, section in zip(included_images, image_texts, strict=True):
                    image['truncated'] = image['truncated'] or len(section) > per_image
                    image['text'] = section[:per_image]
                content = addition + original_part + "".join(sections)
            else:
                content = addition + text[: 8000 - len(addition)]
            source = {
                "platform": "threads",
                "post_id": original.get("id", job.get("parent")),
                "username": original.get("username"),
                "permalink": original.get("permalink"),
            }
            result = self.intelligence.analyze(content, source=source)
            result.setdefault("analyzed_text", content)
            if len(text) < 4 and not ocr_text:
                result["original_unavailable"] = True
                result.setdefault("data_gaps", []).append(
                    "未取得原貼文文字；本次僅分析公開追問補充。"
                )
        result["has_images"] = has_images
        if has_images:
            completed = len(image_texts)
            status = ("completed" if completed and completed == image_count and not ocr_truncated else "partial" if completed else "unavailable")
            result["ocr"] = {"status": status, "completed": completed, "attempted": len(urls), "total": image_count,
                             "engine": getattr(self.ocr, "engine", "Tesseract"), "truncated": ocr_truncated, "notice": "圖片OCR僅辨識文字，可能有誤；不判斷圖片真偽、影片或私人留言。"}
            if ocr_text:
                result["content_status"] = "text_and_image_ocr" if text else "image_ocr_text"
                result["notice"] = "這是風險初篩，不是犯罪認定；包含圖片OCR辨識文字，地址與誤字請核對原圖。不判讀圖片真偽或私人留言。"
            if ocr_truncated or original_truncated:
                result.setdefault("data_gaps", []).append("原文或圖片OCR文字已因長度截短；每張圖片均分分析額度，請拆圖或補上剩餘文字再查核。")
            if not completed or completed < image_count:
                result.setdefault("data_gaps", []).append("部分或全部圖片未完成OCR；可能因圖片存取權限、格式、畫質或辨識上限。影片未分析。")
        if content is not None:
            result['input_evidence'] = {
                'submitted_text': text[:2000] if image_texts else text[:8000 - (len(addition) if additional else 0)],
                'additional_text': additional[:2000],
                'analyzed_text': result.get('analyzed_text', content),
                'images': image_inputs,
            }
            registry = getattr(self.intelligence, 'store', None)
            fingerprint = getattr(self.intelligence, 'fingerprint', None)
            if registry is not None and fingerprint:
                registry.annotate_input_evidence(content_key(content, fingerprint), result['input_evidence'], result)
        return result

    def tick(self):
        self.discover()
        with self.store.connect() as c:
            jobs = [
                dict(row)
                for row in c.execute(
                    "SELECT * FROM jobs WHERE state IN ('queued','pending') ORDER BY created LIMIT 5"
                )
            ]
        for job in jobs:
            mention_id = job["id"]
            if job["state"] == "queued":
                if self.store.earlier_pending(job):
                    continue
                day = (
                    datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
                )
                with self.store.connect() as c:
                    used = c.execute(
                        "SELECT count(*) FROM jobs WHERE attempted>=?", (day,)
                    ).fetchone()[0]
                    if used >= self.daily_limit:
                        continue
                self.store.update(mention_id, "analyzing", attempted=time.time())
                reply = self.prepare(job)
                self.store.update(mention_id, "creating", text=reply)
                try:
                    created = self.graph.post(
                        "me/threads", media_type="TEXT", text=reply, reply_to_id=mention_id
                    )
                    container = str(created["id"])
                    if not container.isdigit():
                        raise GraphError("invalid_container_receipt")
                    self.store.update(mention_id, "pending", container=container)
                    job = self.store.get(mention_id)
                except GraphError as exc:
                    self.store.update(
                        mention_id,
                        "uncertain_create" if str(exc) == "network_uncertain" else "failed",
                        error=str(exc),
                    )
                    continue
            try:
                status = self.graph.get(job["container"], fields="id,status").get("status")
                if status == "PUBLISHED":
                    self.store.update(mention_id, "published_unconfirmed")
                    continue
                if status in {"ERROR", "EXPIRED"}:
                    self.store.update(mention_id, "failed", error="container_" + status)
                    continue
                if status != "FINISHED":
                    continue
                self.store.update(mention_id, "publishing")
                published = self.graph.post("me/threads_publish", creation_id=job["container"])
                reply_id = str(published["id"])
                if not reply_id.isdigit():
                    raise GraphError("invalid_publish_receipt")
                self.store.update(mention_id, "published", reply_id=reply_id)
                LOG.info("reply_published mention=%s reply=%s", mention_id, reply_id)
            except GraphError as exc:
                state = self.store.get(mention_id)["state"]
                if state == "publishing":
                    self.store.update(mention_id, "uncertain_publish", error=str(exc))
                else:
                    LOG.warning("container_check_failed code=%s", str(exc))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Read-only token/account preflight")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    # /debug_token includes input_token in its query. Do not emit transport request URLs.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    config = dict(os.environ) if os.environ.get("THREADS_ACCESS_TOKEN") else settings()
    config["ANALYSIS_DB_PATH"] = config.get("ANALYSIS_DB_PATH") or str(
        ROOT / ".data" / "intelligence.sqlite3"
    )
    username = config.get("THREADS_BOT_USERNAME", "chainguard_demo").lstrip("@")
    graph = GraphClient(config.get("THREADS_ACCESS_TOKEN", ""))
    try:
        me = graph.preflight(username)
    except GraphError as exc:
        LOG.error("bot_not_ready code=%s", str(exc))
        return 78
    if args.check:
        print("Threads account and required permissions verified: @" + me["username"])
        return 0
    directory = Path(config.get("STATE_DIRECTORY") or ".data/threads")
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (directory / "worker.lock").open("a") as worker_lock:
        try:
            fcntl.flock(worker_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            LOG.error("another_worker_is_running")
            return 78
        store = JobStore(directory / "jobs.sqlite3", str(me["id"]))
        bot = Bot(
            graph,
            PublicIntelligence(config),
            store,
            username,
            daily_limit=int(config.get("THREADS_DAILY_REPLY_LIMIT", "30")),
            handoffs=HandoffStore(config.get("HANDOFF_DB_PATH") or ".data/handoffs.sqlite3"),
        )
        LOG.info("bot_started username=%s mode=poll interval=60", username)
        while True:
            try:
                bot.tick()
            except GraphError as exc:
                LOG.warning("poll_failed code=%s", str(exc))
            except Exception:
                # Do not log provider exception objects, which may contain credential URLs.
                LOG.error("poll_failed unexpected_error; stored publication states retained")
            time.sleep(60)


if __name__ == "__main__":
    raise SystemExit(main())
