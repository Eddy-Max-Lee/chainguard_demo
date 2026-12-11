"""Bounded public intelligence history; never used for private support conversations."""

import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .localization import traditional_output
from .runtime_trace import RUN, run_scope, stage

THREADS_HOSTS = {"threads.net", "www.threads.net", "threads.com", "www.threads.com"}
TRACKING = {"fbclid", "gclid", "igshid", "igsh", "ref_src"}


def canonical_url(value):
    """Remove known tracking only; preserve case-sensitive paths and semantic query data."""
    try:
        p = urlsplit(value)
        host = (p.hostname or "").encode("idna").decode("ascii").lower()
        if p.scheme.lower() not in {"http", "https"} or not host or p.username or p.password:
            return None
        port = p.port
        if host in THREADS_HOSTS:
            host = "www.threads.com"
        if port and (p.scheme.lower(), port) not in {("http", 80), ("https", 443)}:
            host += ":" + str(port)
        query = [
            (k, v)
            for k, v in parse_qsl(p.query, keep_blank_values=True)
            if not k.lower().startswith("utm_") and k.lower() not in TRACKING
        ]
        return urlunsplit((p.scheme.lower(), host, p.path or "/", urlencode(query), ""))
    except (ValueError, UnicodeError):
        return None


def wallet_key(kind, value):
    return value.lower() if kind == "evm" else value


def content_key(content, fingerprint):
    # Keep quoted content and whitespace intact; only normalize transport line endings.
    normalized = content.replace("\r\n", "\n").replace("\r", "\n").strip()
    return hashlib.sha256((fingerprint + "\0" + normalized).encode()).hexdigest()


def stamp(value):
    return datetime.fromtimestamp(value, UTC).isoformat()


class IntelligenceStore:
    RETENTION = 7 * 86400
    _guard = threading.Lock()
    _flights = {}

    def __init__(self, path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o660)
        except FileExistsError:
            pass
        else:
            try:
                os.fchmod(fd, 0o660)
            finally:
                os.close(fd)
        with self.connect() as c:
            c.executescript("""
                CREATE TABLE IF NOT EXISTS intelligence_cache (
                    kind TEXT, key TEXT, scope TEXT, checked REAL, expires REAL, payload TEXT,
                    hits INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(kind,key,scope));
                CREATE TABLE IF NOT EXISTS intelligence_records (
                    kind TEXT, value TEXT, status TEXT, last_checked REAL,
                    hit_count INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(kind,value));
                CREATE TABLE IF NOT EXISTS intelligence_sources (
                    kind TEXT, value TEXT, analysis_key TEXT, source TEXT, checked REAL,
                    PRIMARY KEY(kind,value,analysis_key,source));
                CREATE INDEX IF NOT EXISTS intelligence_expiry ON intelligence_cache(expires);
                CREATE INDEX IF NOT EXISTS intelligence_checked ON intelligence_records(last_checked);
            """)
            columns = {row[1] for row in c.execute("PRAGMA table_info(intelligence_records)")}
            if "detail" not in columns:
                c.execute(
                    "ALTER TABLE intelligence_records ADD COLUMN detail TEXT NOT NULL DEFAULT '{}'"
                )
        self.prune()

    @contextmanager
    def connect(self):
        c = sqlite3.connect(self.path, timeout=15)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA secure_delete=ON")
        try:
            with c:
                yield c
        finally:
            c.close()

    @contextmanager
    def singleflight(self, kind, key, scope=""):
        identity = (str(self.path.resolve()), kind, key, scope)
        with self._guard:
            entry = self._flights.setdefault(identity, [threading.Lock(), 0])
            entry[1] += 1
        try:
            with entry[0]:
                yield
        finally:
            with self._guard:
                entry[1] -= 1
                if not entry[1]:
                    self._flights.pop(identity, None)

    def get(self, kind, key, scope=""):
        now = self.clock()
        with self.connect() as c:
            row = c.execute(
                "SELECT * FROM intelligence_cache WHERE kind=? AND key=? AND scope=? AND expires>? AND checked>?",
                (kind, key, scope, now, now - self.RETENTION),
            ).fetchone()
            if row is None:
                return None
            c.execute(
                "UPDATE intelligence_cache SET hits=hits+1 WHERE kind=? AND key=? AND scope=?",
                (kind, key, scope),
            )
            c.execute(
                "UPDATE intelligence_records SET hit_count=hit_count+1 WHERE kind=? AND value=?",
                (kind, key),
            )
        result = json.loads(row["payload"])
        result["cached"] = True
        if kind == "post":
            search = result.get("search_check", {})
            if search.get("cache", {}).get("expires_at"):
                search["cache"]["hit"] = True
                search["cached"] = True
            for item in [*result.get("links", []), *result.get("addresses", [])]:
                if item.get("cache", {}).get("expires_at"):
                    item["cache"]["hit"] = True
                    item["cached"] = True
        result["cache"] = {
            "hit": True,
            "checked_at": stamp(row["checked"]),
            "expires_at": stamp(row["expires"]),
            "matched_by": "exact_content_and_config" if kind == "post" else kind,
        }
        return result

    def put(self, kind, key, result, ttl, scope=""):
        now = self.clock()
        checked, expires = now, now + min(ttl, self.RETENTION)
        metadata = result.get("cache", {})
        try:
            if metadata.get("checked_at"):
                checked = min(now, datetime.fromisoformat(metadata["checked_at"]).timestamp())
            if metadata.get("expires_at"):
                expires = min(expires, datetime.fromisoformat(metadata["expires_at"]).timestamp())
        except (TypeError, ValueError):
            checked, expires = now, now + min(ttl, self.RETENTION)
        payload = dict(result)
        payload.pop("cache", None)
        with self.connect() as c:
            c.execute(
                "INSERT OR REPLACE INTO intelligence_cache(kind,key,scope,checked,expires,payload) VALUES(?,?,?,?,?,?)",
                (
                    kind,
                    key,
                    scope,
                    checked,
                    expires,
                    json.dumps(payload, ensure_ascii=False),
                ),
            )

    def observe(
        self,
        kind,
        value,
        analysis_key="",
        source=None,
        status="observed",
        checked_at=None,
        detail=None,
    ):
        now = self.clock() if checked_at is None else datetime.fromisoformat(checked_at).timestamp()
        detail = detail if isinstance(detail, dict) else {}
        # Only stable public identifiers are retained from caller metadata.
        source = source if isinstance(source, dict) else {}
        public = {
            k: str(source[k])[:2048]
            for k in ("url", "permalink", "post_id", "username", "platform")
            if source.get(k)
        }
        if kind == "account":
            status = "observed"
        with self.connect() as c:
            c.execute(
                "INSERT INTO intelligence_records(kind,value,status,last_checked,hit_count,detail) VALUES(?,?,?,?,0,?) "
                "ON CONFLICT(kind,value) DO UPDATE SET "
                "status=CASE WHEN excluded.last_checked>=intelligence_records.last_checked THEN excluded.status ELSE intelligence_records.status END,"
                "last_checked=max(intelligence_records.last_checked,excluded.last_checked),"
                "detail=CASE WHEN excluded.detail='{}' OR excluded.last_checked<intelligence_records.last_checked THEN intelligence_records.detail ELSE excluded.detail END",
                (kind, value, status, now, json.dumps(detail, ensure_ascii=False)),
            )
            c.execute(
                "INSERT INTO intelligence_sources VALUES(?,?,?,?,?) ON CONFLICT(kind,value,analysis_key,source) DO UPDATE SET checked=max(intelligence_sources.checked,excluded.checked)",
                (
                    kind,
                    value,
                    analysis_key,
                    json.dumps(public, ensure_ascii=False, sort_keys=True),
                    now,
                ),
            )

    def annotate_input_evidence(self, key, evidence, analysis):
        """Attach public input provenance to an existing observation, never to shared cache."""
        with self.connect() as connection:
            row = connection.execute(
                "SELECT detail FROM intelligence_records WHERE kind='post' AND value=?", (key,)
            ).fetchone()
            if row is None:
                return
            detail = json.loads(row['detail'])
            saved = detail.get('analysis') or analysis
            provenance = {k: analysis[k] for k in ('ocr', 'content_status', 'has_images', 'data_gaps') if k in analysis}
            detail['analysis'] = {**saved, **provenance, 'input_evidence': evidence}
            connection.execute(
                "UPDATE intelligence_records SET detail=? WHERE kind='post' AND value=?",
                (json.dumps(detail, ensure_ascii=False), key),
            )

    def list_records(self, kind=None, query="", limit=50):
        self.prune()
        with self.connect() as c:
            rows = c.execute(
                "SELECT * FROM intelligence_records WHERE (? IS NULL OR kind=?) AND (instr(lower(value),lower(?))>0 OR instr(lower(detail),lower(?))>0 OR EXISTS (SELECT 1 FROM intelligence_sources s WHERE s.kind=intelligence_records.kind AND s.value=intelligence_records.value AND instr(lower(s.source),lower(?))>0)) ORDER BY last_checked DESC LIMIT ?",
                (kind, kind, query, query, query, max(1, min(int(limit), 200))),
            ).fetchall()
            records = []
            for row in rows:
                sources = c.execute(
                    "SELECT analysis_key,source,checked FROM intelligence_sources WHERE kind=? AND value=? ORDER BY checked DESC LIMIT 50",
                    (row["kind"], row["value"]),
                ).fetchall()
                count = c.execute(
                    "SELECT count(*) FROM intelligence_sources WHERE kind=? AND value=?",
                    (row["kind"], row["value"]),
                ).fetchone()[0]
                records.append(
                    {
                        **{k: v for k, v in dict(row).items() if k != "detail"},
                        **json.loads(row["detail"]),
                        "last_checked": stamp(row["last_checked"]),
                        "source_count": count,
                        "sources": [
                            {
                                "analysis_key": s["analysis_key"],
                                "source": json.loads(s["source"]),
                                "checked_at": stamp(s["checked"]),
                            }
                            for s in sources
                        ],
                    }
                )
            return records

    def query(self, kind=None, query="", limit=50):
        return self.list_records(kind, query, limit)

    def stats(self):
        self.prune()
        with self.connect() as c:
            counts = {k: 0 for k in ("post", "account", "wallet", "url")}
            counts.update(
                {
                    r[0]: r[1]
                    for r in c.execute(
                        "SELECT kind,count(*) FROM intelligence_records GROUP BY kind"
                    )
                }
            )
            hits = c.execute("SELECT coalesce(sum(hits),0) FROM intelligence_cache").fetchone()[0]
        return {
            "counts": counts,
            "cache_hits": hits,
            "records": sum(counts.values()),
            "retention_days": 7,
        }

    def prune(self):
        cutoff = self.clock() - self.RETENTION
        with self.connect() as c:
            c.execute("DELETE FROM intelligence_cache WHERE checked<=?", (cutoff,))
            if c.execute("SELECT 1 FROM sqlite_master WHERE name='intelligence_runs'").fetchone():
                c.execute('DELETE FROM intelligence_run_events WHERE run_id IN (SELECT id FROM intelligence_runs WHERE started<=?)',(cutoff,))
                c.execute('DELETE FROM intelligence_runs WHERE started<=?',(cutoff,))
            c.execute("DELETE FROM intelligence_records WHERE last_checked<=?", (cutoff,))
            c.execute("DELETE FROM intelligence_sources WHERE checked<=?", (cutoff,))

    def clear(self):
        with self.connect() as c:
            for table in ("intelligence_cache", "intelligence_records", "intelligence_sources"):
                c.execute("DELETE FROM " + table)


class IntelligenceCacheMixin:
    """Public post engine glue, kept separate from private chat flows."""

    def _init_intelligence_cache(self, config, store):
        self.store = store or (
            IntelligenceStore(config["ANALYSIS_DB_PATH"])
            if config.get("ANALYSIS_DB_PATH")
            else None
        )
        settings = {
            "policy": "public-intelligence-v10-grounded-risk-target-search",
            "model": self.agent.model,
            "base": self.agent.base,
            "effort": self.agent.effort,
            "llm_enabled": self.agent.configured,
            "image_enabled": bool(self.agent.key),
            "wallet_enabled": bool(self.addresses.key and self.addresses.secret),
            "fact_enabled": self.fact_checker.enabled,
            "search_enabled": str(config.get("AI_SEARCH_ENABLED", "true")).lower() in {"1", "true", "yes"},
            "search_configured": bool(config.get("TAVILY_API_KEY") or config.get("TAVILY_API_KEY_BACKUP")),
            "tw_lists": bool(getattr(getattr(self, "fraud_domains", None), "path", None)),
        }
        self.fingerprint = hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()

    def _component(self, kind, key, scope, lookup):
        if not self.store:
            return lookup()
        with self.store.singleflight(kind, key, scope):
            cached = self.store.get(kind, key, scope)
            rec=RUN.get()
            family='wallet' if kind=='wallet' else 'external'
            parent=rec.entity(family,key) if rec else None
            if cached:
                if rec:
                    rec.instant('tool-'+family+'-0','讀取安全情報快取',key,kind='cache',parents=[parent],output=cached.get('cache'))
                return cached
            unavailable = kind=='wallet' and not (self.addresses.key and self.addresses.secret)
            with stage('family-wallet' if unavailable else 'tool-'+family+'-0','地址情報未設定' if unavailable else 'GoPlus 地址情報' if kind=='wallet' else 'GoPlus 網址安全',key,kind='rule' if unavailable else 'tool',parents=[parent] if parent else None,input_data={'target':key,'scope':scope}) as event:
                result = {k: v for k, v in lookup().items() if k != "raw"}
                if event:
                    event['status']='skipped' if unavailable else result.get('status','completed')
                    event['output']=result
            result["cached"] = False
            successful = result.get("status") in (
                {"flagged", "not_listed"} if kind == "url" else {"ok"}
            )
            ttl = 86400 if result.get("status") == "flagged" or result.get("flags") else 900
            now = self.store.clock()
            result["cache"] = {
                "hit": False,
                "checked_at": stamp(now),
                "expires_at": stamp(now + ttl) if successful else None,
                "matched_by": kind,
            }
            if successful:
                self.store.put(kind, key, result, ttl, scope)
            return result

    def _text_analysis(self, prompt, text):
        # Only this public-post call site is cached; chat/model_json remain ephemeral.
        from .account_research import extract_accounts
        from .entity_search import validate_entities
        from .fraud_domains import validate_domains
        from .risk import SIGNALS
        from .public_risk import INTENTS, original_quote, validate_observations

        def lookup():
            data = self.model_json(prompt, [{"role": "user", "content": text[:8000]}])
            if not (
                isinstance(data, dict)
                and isinstance(data.get("summary"), str)
                and 2 <= len(data["summary"]) <= 1000
                and isinstance(data.get("signals"), list)
            ):
                return None
            signals = [
                item
                for item in data["signals"][:15]
                if isinstance(item, dict)
                and isinstance(item.get("name"), str)
                and item.get("name") in SIGNALS
                and isinstance(item.get("quote"), str)
                and 2 <= len(item["quote"]) <= 500
                and original_quote(item["quote"], text)
            ]
            return {
                "summary": data["summary"],
                "signals": [{"name": i["name"], "quote": original_quote(i["quote"], text)} for i in signals],
                "named_entities": validate_entities(data.get("named_entities"), text),
                "account_entities": extract_accounts(data.get('account_entities'), text),
                "domains": validate_domains(data.get("domains"), text),
                "post_intent": data.get("post_intent") if isinstance(data.get("post_intent"), str) and data["post_intent"] in INTENTS else None,
                "risk_observations": validate_observations(data.get("risk_observations"), text),
            }

        if not self.store:
            return lookup()
        key = content_key(prompt + "\0" + text, self.fingerprint)
        with self.store.singleflight("text", key):
            cached = self.store.get("text", key)
            if cached:
                return cached
            result = lookup()
            if result:
                self.store.put("text", key, result, 3600)
            return result

    def _link_lookup(self, url):
        rec=RUN.get()
        if rec:
            rec.entity('external',url,{'normalized':canonical_url(url) or url},identity=canonical_url(url) or url)
        result = self._component(
            "url", canonical_url(url) or url, "goplus-phishing-v1", lambda: self.checker.lookup(url)
        )
        index = getattr(self, "fraud_domains", None)
        # The local list is read fresh each time and never stored in the GoPlus cache entry.
        if index is None:
            return result
        rec=RUN.get()
        parent=rec.entity('external',url,identity=canonical_url(url) or url) if rec else None
        with stage('tool-external-1','台灣涉詐網址清單',url,parents=[parent] if parent else None) as event:
            listed=index.lookup(url)
            if event:
                event['status']=listed.get('status','completed')
                event['output']=listed
        return {**result, 'tw_lists':listed}

    def _wallet_lookup(self, descriptor):
        address = descriptor["address"]
        return self._component(
            "wallet",
            wallet_key(descriptor["kind"], address),
            "goplus:56:" + descriptor["kind"],
            lambda: self.addresses.lookup(address),
        )

    def _record_analysis(self, key, content, result, source):
        from .public_intelligence import URL_RE

        self.store.prune()
        source = dict(source) if isinstance(source, dict) else {}
        if result.get("public_source"):
            source = {**result["public_source"], **source}
        checked_at = result.get("cache", {}).get("checked_at")
        detail = {
            "content": result.get("analyzed_text", content)[:8000],
            "summary": result.get("summary", ""),
            "final_summary": result.get("final_summary", ""),
            "analysis": result,
            "level": result.get("level", "unknown"),
        }
        self.store.observe(
            "post", key, key, source, result.get("level", "unknown"), checked_at, detail
        )
        if re.fullmatch(r"@[A-Za-z0-9_.]+", content.strip()):
            self.store.observe(
                "account", content.strip().lower(), key, source, checked_at=checked_at
            )
        candidates = [source.get("permalink"), source.get("url"), *URL_RE.findall(content)]
        for url in candidates:
            if not isinstance(url, str):
                continue
            normalized = canonical_url(url)
            if not normalized or urlsplit(normalized).hostname != "www.threads.com":
                continue
            match = re.fullmatch(
                r"/(@[A-Za-z0-9_.]+)(?:/post/[A-Za-z0-9_-]+)?/?", urlsplit(normalized).path
            )
            if match:
                self.store.observe(
                    "account",
                    match[1].lower(),
                    key,
                    {**source, "permalink": normalized},
                    checked_at=checked_at,
                )
        if source.get("platform") == "threads" and re.fullmatch(
            r"@?[A-Za-z0-9_.]+", str(source.get("username", ""))
        ):
            self.store.observe(
                "account",
                "@" + str(source["username"]).lstrip("@").lower(),
                key,
                source,
                checked_at=checked_at,
            )
        for link in result.get("links", []):
            self.store.observe(
                "url",
                canonical_url(link["url"]) or link["url"],
                key,
                source,
                link["status"],
                link.get("cache", {}).get("checked_at", checked_at),
            )
        for item in result.get("addresses", []):
            self.store.observe(
                "wallet",
                wallet_key(item["kind"], item["address"]),
                key,
                source,
                item["status"],
                item.get("cache", {}).get("checked_at", checked_at),
            )

    def get_cached_analysis(self, content, source=None):
        if not self.store:
            return None
        key = content_key(content, self.fingerprint)
        result = self.store.get("post", key) or self._entity_cached_analysis(content)
        if result:
            self._record_analysis(key, content, result, source)
        return result

    def _entity_cached_analysis(self, content):
        from .analysis_summary import final_summary
        from .wallet_addresses import extract_addresses

        text = content.strip()
        links, addresses, account = [], [], None
        evidence, kind = None, None
        normalized = canonical_url(text) if not re.search(r"\s", text) else None
        account_name = text.lower() if re.fullmatch(r"@[A-Za-z0-9_.]+", text) else None
        if normalized and urlsplit(normalized).hostname == "www.threads.com":
            profile = re.fullmatch(r"/(@[A-Za-z0-9_.]+)/?", urlsplit(normalized).path)
            if not profile:
                # A post or share link must be fetched and analyzed; a cached
                # link-reputation row says nothing about the post's content.
                return None
            account_name = profile[1].lower()
        if account_name:
            rows = self.store.list_records("account", account_name, 200)
            account = next((r for r in rows if r["value"] == account_name), None)
            if account:
                with self.store.connect() as c:
                    c.execute(
                        "UPDATE intelligence_records SET hit_count=hit_count+1 WHERE kind=? AND value=?",
                        ("account", account_name),
                    )
                checked = datetime.fromisoformat(account["last_checked"]).timestamp()
                evidence = {
                    "cache": {
                        "hit": True,
                        "checked_at": account["last_checked"],
                        "expires_at": stamp(checked + self.store.RETENTION),
                        "matched_by": "account",
                    }
                }
                kind = "account"
        elif normalized:
            # A previously observed author never substitutes for an unseen post.
            is_post = (
                urlsplit(normalized).hostname == "www.threads.com"
                and "/post/" in urlsplit(normalized).path
            )
            if not is_post:
                evidence = self.store.get("url", normalized, "goplus-phishing-v1")
                if evidence:
                    links, kind = [evidence], "url"
        else:
            descriptors = extract_addresses(text)
            if len(descriptors) == 1 and descriptors[0]["address"] == text:
                descriptor = descriptors[0]
                if descriptor["validation"] != "checksum_invalid":
                    evidence = self.store.get(
                        "wallet",
                        wallet_key(descriptor["kind"], text),
                        "goplus:56:" + descriptor["kind"],
                    )
                    if evidence:
                        addresses, kind = [{**evidence, **descriptor}], "wallet"
        if not evidence:
            return None
        fact = {
            "status": "not_checked",
            "provider": "歷史情報",
            "verdict": "insufficient_evidence",
            "evidence_available": False,
            "sources": [],
            "notice": "本次僅顯示先前情報，未執行新的事實查核。",
        }
        flagged = any(x.get("flags") for x in addresses) or any(
            x.get("status") == "flagged" for x in links
        )
        summary = (
            (
                "此帳號曾出現在 "
                + str(account["source_count"])
                + " 筆查核紀錄中；僅表示曾被提及，不能據此判定身分或犯罪。"
            )
            if account
            else "以下是先前供應商查詢紀錄；請核對查詢時間，未命中已知標籤不代表安全。"
        )
        result = {
            "level": "high" if flagged else "unknown",
            "title": "先前情報紀錄",
            "summary": summary,
            "final_summary": summary if account else final_summary(addresses, [], fact),
            "topic": "crypto" if addresses else "general",
            "fact_check": fact,
            "signals": [],
            "links": links,
            "addresses": addresses,
            "mode": "cached_intelligence",
            "model": "歷史情報",
            "content_status": "cached_entity",
            "analyzed_text": text[:8000],
            "data_gaps": [fact["notice"]],
            "notice": "歷史情報不是即時查詢、安全保證或犯罪認定。",
            "cache": {**evidence["cache"], "matched_by": kind},
        }
        if account:
            result["account"] = account
        return result

    @traditional_output
    def analyze(self, content, source=None):
        with run_scope(self.store, content, source, entry='threads' if source else 'analysis') as rec:
            if rec:
                rec.merge_input(content)
                rec.analysis_key=content_key(content,self.fingerprint)
            result=self._analyze_registered(content,source)
            if rec:
                rec.result=result
            return result

    def _analyze_registered(self, content, source=None):
        if not self.store:
            return self._analyze(content)
        key = content_key(content, self.fingerprint)
        with self.store.singleflight("post", key):
            cached = self.get_cached_analysis(content, source)
            if cached:
                return cached
            result = self._analyze(content)
            reusable = (
                result["content_status"] != "link_only"
                and (not self.configured or result["mode"] == "llm")
                and result["fact_check"].get("status") == "completed"
                and all(item["status"] in {"not_listed", "flagged"} for item in result["links"])
                and all(item["status"] == "ok" for item in result["addresses"])
                and result.get("search_check", {}).get("status") in {"completed", "no_results", "no_entities", "disabled", "not_configured"}
                and result.get('account_check',{}).get('status') in {'completed','no_results','no_accounts','not_configured'}
            )
            ttl = 900 if result["links"] or result["addresses"] or result.get("search_check", {}).get("queries") else 3600
            now = self.store.clock()
            expiry = now + ttl
            account_until = result.get('account_check',{}).get('cache',{}).get('expires_at')
            if account_until:
                expiry = min(expiry,datetime.fromisoformat(account_until).timestamp())
            for item in [*result["links"], *result["addresses"]]:
                until = item.get("cache", {}).get("expires_at")
                if until:
                    expiry = min(expiry, datetime.fromisoformat(until).timestamp())
            until = result.get("search_check", {}).get("cache", {}).get("expires_at")
            if until:
                expiry = min(expiry, datetime.fromisoformat(until).timestamp())
            for notice in result.get('repost_check', {}).get('evidence', []):
                until = notice.get('cache', {}).get('expires_at')
                if until:
                    expiry = min(expiry, datetime.fromisoformat(until).timestamp())
            result["cache"] = {
                "hit": False,
                "checked_at": stamp(now),
                "expires_at": stamp(expiry) if reusable else None,
                "matched_by": "exact_content_and_config",
            }
            if reusable:
                self.store.put("post", key, result, max(0, expiry - now))
            self._record_analysis(key, content, result, source)
            return result
