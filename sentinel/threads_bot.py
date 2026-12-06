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

from .config import settings
from .handoffs import HandoffStore
from .public_intelligence import PublicIntelligence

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
        if address.get("status") != "ok":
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
        lines.append(f"GoPlus／{chain}：{address.get('address', '')[:42]}\n{outcome}")
    labels = list(
        dict.fromkeys(
            str(s.get("label", ""))[:35] for s in result.get("signals", []) if s.get("label")
        )
    )
    lines.extend("• " + label for label in labels[:3])
    if any(link.get("status") == "flagged" for link in result.get("links", [])):
        lines.append("• 連結命中 GoPlus 釣魚風險標籤")
    if result.get("original_unavailable"):
        lines.append("未能取得原貼文內容，請到網站貼上原文補充。")
    elif result.get("mode") == "rules_fallback":
        lines.append("本次使用規則式備援，未由 AI 模型生成。")
    if result.get("has_images"):
        lines.append("本次未分析貼文圖片。")
    continuation = result.get("continuation_url")
    action = (
        "接著查這個地址，確認轉帳風險 →" if result.get("addresses") else "接著釐清風險與下一步 →"
    )
    footer = "\n".join(
        [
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
            if "handoff_id" not in {row[1] for row in c.execute("PRAGMA table_info(jobs)")}:
                c.execute("ALTER TABLE jobs ADD COLUMN handoff_id TEXT")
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


class Bot:
    def __init__(self, graph, intelligence, store, username, daily_limit=30, handoffs=None):
        self.graph, self.intelligence, self.store = graph, intelligence, store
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
                with self.store.connect() as c:
                    c.execute(
                        "INSERT OR IGNORE INTO jobs (id,parent,state,created) VALUES (?,?,?,?)",
                        (mention_id, parent if parent.isdigit() else None, "queued", time.time()),
                    )
            paging = result.get("paging", {})
            after = paging.get("cursors", {}).get("after") if paging.get("next") else None
            if not after:
                break

    def prepare(self, job):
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
        if job["parent"]:
            try:
                original = self.graph.get(job["parent"], fields="id,text,media_type")
                value = original.get("text")
                text = value.strip() if isinstance(value, str) else ""
                if len(text) >= 4:
                    result = self.intelligence.analyze(text[:8000])
                    result.setdefault("analyzed_text", text[:8000])
                result["has_images"] = original.get("media_type") in {
                    "IMAGE",
                    "CAROUSEL_ALBUM",
                    "VIDEO",
                }
            except GraphError:
                pass
        token = self.handoffs.create(result)
        self.store.update(job["id"], "analyzing", handoff_id=token)
        result["continuation_url"] = SITE + "#case=" + token
        return format_reply(result)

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
