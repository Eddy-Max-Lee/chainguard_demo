"""Durable, cross-process live execution events for the admin workflow view."""

import json
import threading
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from datetime import UTC, datetime

RUN = ContextVar("chainguard_run", default=None)
AI_ROUTE = ContextVar("chainguard_ai_route", default="ai-extract")
SEARCH_ROUTE = ContextVar("chainguard_search_route", default="tool-organization-0")
SEARCH_PARENTS = ContextVar("chainguard_search_parents", default=None)


def safe(value, depth=0):
    if depth > 8:
        return "[nested]"
    if isinstance(value, str):
        return "[image bytes omitted]" if value.startswith("data:image/") else value[:8000]
    if isinstance(value, dict):
        return {
            str(k): safe(v, depth + 1)
            for k, v in list(value.items())[:60]
            if not any(
                s in str(k).lower()
                for s in (
                    "authorization",
                    "api_key",
                    "app_secret",
                    "media_url",
                    "image_url",
                    "password",
                    "private_key",
                )
            )
        }
    if isinstance(value, (list, tuple)):
        return [safe(v, depth + 1) for v in value[:40]]
    return value if isinstance(value, (int, float, bool, type(None))) else str(value)[:100]


def stamp():
    return datetime.now(UTC).isoformat()


def init_schema(connection):
    connection.executescript("""
      CREATE TABLE IF NOT EXISTS intelligence_runs (
        id TEXT PRIMARY KEY, status TEXT, content TEXT, source TEXT,
        started REAL, finished REAL, analysis_key TEXT, error TEXT);
      CREATE TABLE IF NOT EXISTS intelligence_run_events (
        run_id TEXT, id TEXT, position INTEGER, payload TEXT,
        PRIMARY KEY(run_id,id));
      CREATE INDEX IF NOT EXISTS runs_started ON intelligence_runs(started);
      CREATE INDEX IF NOT EXISTS runs_key ON intelligence_runs(analysis_key,started);
    """)


class RuntimeStore:
    def __init__(self, registry):
        self.registry = registry
        with registry.connect() as connection:
            init_schema(connection)

    def get(self, run_id):
        with self.registry.connect() as c:
            row = c.execute(
                "SELECT * FROM intelligence_runs WHERE id=? AND started>?",
                (run_id, time.time() - 7 * 86400),
            ).fetchone()
            if row is None:
                return None
            events = [
                json.loads(r[0])
                for r in c.execute(
                    "SELECT payload FROM intelligence_run_events WHERE run_id=? ORDER BY position",
                    (run_id,),
                )
            ]
        nodes = []
        edges = []
        for event in events:
            nodes.append(
                {
                    "id": event["id"],
                    "title": event["title"],
                    "value": event["value"],
                    "kind": event["kind"],
                    "status": event["status"],
                    "template_id": event["template_id"],
                    "is_ai": event.get("is_ai", False),
                    "column": event["position"],
                    "data": {
                        "input": event.get("input"),
                        "output": event.get("output"),
                        "started_at": event.get("started_at"),
                        "finished_at": event.get("finished_at"),
                        "duration_ms": event.get("duration_ms"),
                        "input_origin_run": event.get("input_origin_run"),
                        "execution_basis": "runtime_event",
                    },
                }
            )
            edges.extend(
                {"source": parent, "target": event["id"], "label": "實際資料流"}
                for parent in event.get("parents", [])
            )
        ids = {n["id"] for n in nodes}
        edges = [e for e in edges if e["source"] in ids]
        return {
            "id": row["id"],
            "status": row["status"],
            "content": row["content"],
            "source": json.loads(row["source"]),
            "started_at": datetime.fromtimestamp(row["started"], UTC).isoformat(),
            "analysis_key": row["analysis_key"],
            "error": row["error"],
            "trace": {
                "runtime": True,
                "nodes": nodes,
                "edges": edges,
                "notice": "即時後端事件；節點僅在實際走到時產生，執行中每秒同步。位置依 Overview，時間以事件紀錄為準。",
            },
        }

    def list_recent(self, limit=30):
        with self.registry.connect() as c:
            ids = [
                row[0]
                for row in c.execute(
                    "SELECT id FROM intelligence_runs WHERE started>? AND (status='running' OR finished>?) ORDER BY started DESC LIMIT ?",
                    (time.time() - 3600, time.time() - 300, limit),
                )
            ]
        return [run for key in ids if (run := self.get(key)) is not None]

    def latest(self, key):
        with self.registry.connect() as c:
            row = c.execute(
                "SELECT id FROM intelligence_runs WHERE analysis_key=? ORDER BY started DESC LIMIT 1",
                (key,),
            ).fetchone()
        return self.get(row[0]) if row else None


class Recorder:
    def __init__(self, registry, content, source=None, entry="analysis"):
        self.store = RuntimeStore(registry)
        self.id = uuid.uuid4().hex
        self.lock = threading.RLock()
        self.events = {}
        self.entities = {}
        self.position = 0
        self.input_id = None
        self.latest_ai = {}
        self.analysis_key = ""
        self.result = None
        with registry.connect() as c:
            c.execute(
                "INSERT INTO intelligence_runs VALUES(?,?,?,?,?,?,?,?)",
                (
                    self.id,
                    "running",
                    str(content)[:8000],
                    json.dumps(
                        safe(
                            {
                                k: v
                                for k, v in (source or {"platform": entry}).items()
                                if k in {"platform", "username", "post_id", "permalink", "url"}
                            }
                        ),
                        ensure_ascii=False,
                    ),
                    time.time(),
                    None,
                    "",
                    "",
                ),
            )
        self.root = self.begin(
            "start", "收到 REQUEST", str(content)[:8000], kind="input", parents=[]
        )
        self.end(self.root, "completed")

    def begin(
        self,
        template_id,
        title,
        value="",
        *,
        kind="tool",
        parents=None,
        input_data=None,
        is_ai=False,
    ):
        with self.lock:
            self.position += 1
            identity = uuid.uuid4().hex
            event = {
                "id": identity,
                "position": self.position,
                "template_id": template_id,
                "title": title,
                "value": str(value)[:8000],
                "kind": kind,
                "status": "running",
                "is_ai": is_ai,
                "parents": parents if parents is not None else [self.input_id or self.root],
                "input": safe(input_data),
                "started_at": stamp(),
                "_started": time.monotonic(),
            }
            self.events[identity] = event
            self._save(event)
            return identity

    def _save(self, event):
        public = {k: v for k, v in event.items() if not k.startswith("_")}
        with self.store.registry.connect() as c:
            c.execute(
                "INSERT OR REPLACE INTO intelligence_run_events VALUES(?,?,?,?)",
                (self.id, event["id"], event["position"], json.dumps(public, ensure_ascii=False)),
            )

    def end(self, identity, status="completed", output=None):
        with self.lock:
            event = self.events[identity]
            event.update(
                status=status,
                output=safe(output),
                finished_at=stamp(),
                duration_ms=round((time.monotonic() - event["_started"]) * 1000, 2),
            )
            self._save(event)
            if event["is_ai"]:
                self.latest_ai[event["template_id"]] = identity

    def instant(self, template_id, title, value="", **kwargs):
        status = kwargs.pop("status", "completed")
        output = kwargs.pop("output", None)
        identity = self.begin(template_id, title, value, **kwargs)
        self.end(identity, status, output)
        return identity

    def entity(self, family, value, detail=None, parent_id=None, identity=None):
        with self.lock:
            key = (
                family,
                str(identity if identity is not None else value).lower()
                if family == "wallet" and str(value).startswith("0x")
                else str(identity if identity is not None else value),
            )
            if key not in self.entities:
                parent = parent_id
                self.entities[key] = self.instant(
                    "family-" + family,
                    "實體萃取："
                    + {
                        "external": "網址",
                        "wallet": "錢包地址",
                        "account": "公開帳號",
                        "organization": "公司／機構",
                        "signals": "風險訊號",
                    }.get(family, family),
                    value,
                    kind="entity",
                    parents=[parent or self.input_id or self.root],
                    output=detail,
                )
            return self.entities[key]

    def import_input(self, run_id):
        if not run_id or run_id == self.id:
            return
        source = self.store.get(run_id)
        if source is None:
            return
        accepted = [
            n
            for n in source["trace"]["nodes"]
            if n["template_id"] in {"input-images", "ai-vision", "image-cache"}
        ]
        idmap = {n["id"]: uuid.uuid4().hex for n in accepted}
        imported = []
        with self.lock:
            for n in accepted:
                self.position += 1
                parents = [
                    idmap[e["source"]]
                    for e in source["trace"]["edges"]
                    if e["target"] == n["id"] and e["source"] in idmap
                ] or [self.root]
                event = {
                    "id": idmap[n["id"]],
                    "position": self.position,
                    "template_id": n["template_id"],
                    "title": n["title"],
                    "value": n["value"],
                    "kind": n["kind"],
                    "status": n["status"],
                    "is_ai": n["is_ai"],
                    "parents": parents,
                    **n["data"],
                    "input_origin_run": run_id,
                }
                self.events[event["id"]] = event
                self._save(event)
                imported.append(event["id"])
            self.extra_input_parents = getattr(self, "extra_input_parents", []) + imported

    def merge_input(self, content):
        if self.input_id is None:
            text = self.instant(
                "input-text", "接收文字／公開貼文", content, kind="input", parents=[self.root]
            )
            self.input_id = self.instant(
                "input-join",
                "整合可分析內容",
                content,
                kind="merge",
                parents=[text, *[e['id'] for e in self.events.values() if e['template_id'] in {'ai-vision','image-cache'}], *getattr(self, "extra_input_parents", [])],
            )

    def complete(self, result=None, failed=False):
        self.result = result or self.result or {}
        if not failed:
            if not (self.result.get("cached") or self.result.get("cache", {}).get("hit")):
                parents = [
                    e["id"]
                    for e in self.events.values()
                    if e["status"] != "running" and e["kind"] in {"tool", "ai", "rule", "cache"}
                ]
                fusion = self.instant(
                    "fusion",
                    "規則式風險融合",
                    self.result.get("summary", ""),
                    kind="rule",
                    parents=parents or [self.input_id or self.root],
                    output={
                        "level": self.result.get("level"),
                        "summary": self.result.get("summary"),
                        "data_gaps": self.result.get("data_gaps"),
                    },
                )
            else:
                fusion = self.instant(
                    "cached-result",
                    "讀取完整分析快取",
                    kind="cache",
                    output=self.result.get("cache"),
                )
            self.instant(
                "response-join",
                "完成結果與證據",
                self.result.get("final_summary") or self.result.get("summary", ""),
                kind="output",
                parents=[fusion],
            )
        with self.store.registry.connect() as c:
            c.execute(
                "UPDATE intelligence_runs SET status=?,finished=?,analysis_key=?,error=? WHERE id=?",
                (
                    "failed" if failed else "completed",
                    time.time(),
                    self.analysis_key,
                    "任務未完成，請查看已保存事件" if failed else "",
                    self.id,
                ),
            )


@contextmanager
def run_scope(registry, content, source=None, entry="analysis", recorder=None):
    current = RUN.get()
    if current is not None:
        yield current
        return
    if registry is None:
        yield None
        return
    rec = recorder or Recorder(registry, content, source, entry)
    token = RUN.set(rec)
    try:
        yield rec
    except Exception:
        rec.complete(failed=True)
        raise
    else:
        rec.complete()
    finally:
        RUN.reset(token)


@contextmanager
def stage(template_id, title, value="", **kwargs):
    rec = RUN.get()
    if rec is None:
        yield None
        return
    identity = rec.begin(template_id, title, value, **kwargs)
    box = {"id": identity, "status": "completed", "output": None}
    try:
        yield box
    except Exception:
        rec.end(identity, "failed")
        raise
    else:
        rec.end(identity, box["status"], box["output"])


def submit(executor, callback, *args):
    return executor.submit(copy_context().run, callback, *args)


def parallel_map(executor, callback, values):
    return [future.result() for future in [submit(executor, callback, value) for value in values]]


def search_call(callback, query, template, parents=None):
    token = SEARCH_ROUTE.set(template)
    parent_token = SEARCH_PARENTS.set(parents)
    try:
        return callback(query)
    finally:
        SEARCH_ROUTE.reset(token)
        SEARCH_PARENTS.reset(parent_token)
