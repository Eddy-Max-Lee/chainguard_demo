"""Taiwan government fraud-domain lists: offline sync and local, read-only matching.

All sources are open data under 政府資料開放授權條款－第1版 and need no API key.
A listed domain means a government agency reported it or had it stop resolving;
that is not a judgement on any person, and an unlisted domain is not "safe".
"""

import argparse
import csv
import io
import json
import os
import re
import sqlite3
import sys
import time
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx

LICENSE = "政府資料開放授權條款－第1版"
PROVIDER = "台灣涉詐網址清單"
MAX_DOWNLOAD = 64 * 1024 * 1024
STALE_AFTER = 45 * 86400
SOURCES = {
    "npa_blocked": {
        "title": "165 遭停止解析涉詐網站",
        "agency": "內政部警政署",
        "dataset": 176455,
        "format": "CSV",
        "fallback": "https://opdadm.moi.gov.tw/api/v1/no-auth/resource/api/dataset/29E8E643-88ED-4952-B21E-BD42A3B7108C/resource/3ED1C637-BCF8-44FD-97D3-F1D0BDCF1775/download",
    },
    "npa_investment": {
        "title": "165 假投資（博弈）網站",
        "agency": "內政部警政署",
        "dataset": 160055,
        "format": "CSV",
        "fallback": "https://opdadm.moi.gov.tw/api/v1/no-auth/resource/api/dataset/033197D4-70F4-45EB-9FB8-6D83532B999A/resource/A00B1802-6A4A-42B4-B842-B66A2D937DAE/download",
    },
    "moda_twnic": {
        "title": "數發部聲請停止解析詐騙網域",
        "agency": "數位發展部數位產業署",
        "dataset": 165027,
        "format": "JSON",
        "fallback": "https://www-api.moda.gov.tw/OpenData/Files/16352",
    },
}

# Hosts where one site holds many unrelated tenants under different paths: a list
# entry here only ever matches its own path, and a bare host entry is ignored.
PATH_TENANT_BASES = {
    "google.com", "apple.com", "line.me", "lin.ee", "t.me", "telegram.me", "facebook.com",
    "fb.com", "fb.me", "instagram.com", "threads.com", "threads.net", "x.com", "twitter.com",
    "youtube.com", "youtu.be", "tiktok.com", "github.com", "gitlab.com", "linktr.ee",
    "bit.ly", "tinyurl.com", "reurl.cc", "ppt.cc", "pse.is", "lihi.cc", "lihi1.cc", "goo.gl",
    "forms.gle", "medium.com", "dropbox.com", "wa.me", "discord.com", "discord.gg",
    "amazonaws.com", "googleapis.com", "googleusercontent.com", "microsoft.com", "live.com",
    "office.com", "sharepoint.com", "notion.so", "linkedin.com", "reddit.com", "pinterest.com",
    "blogger.com", "shopee.tw", "ruten.com.tw", "pchome.com.tw", "momoshop.com.tw",
    "yahoo.com", "yahoo.com.tw", "naver.com", "weibo.com", "qq.com", "baidu.com",
}
# Hosting bases with one tenant per subdomain: the subdomain may match, the base never.
TENANT_SUBDOMAIN_BASES = {
    "cloudfront.net", "azureedge.net", "cloudflare.net", "netlify.app", "vercel.app",
    "github.io", "pages.dev", "workers.dev", "herokuapp.com", "web.app", "firebaseapp.com",
    "blogspot.com", "wixsite.com", "weebly.com", "myshopify.com", "square.site", "glitch.me",
    "onrender.com", "000webhostapp.com", "it.com", "eu.cc", "cn.com", "us.kg", "com.tw",
    "net.tw", "org.tw", "idv.tw", "com.cn", "com.hk", "co.uk", "co.jp", "com.sg", "com.my",
}
# Registry-restricted government and school domains are never flagged by host.
PROTECTED_SUFFIXES = ("gov.tw", "edu.tw", "mil.tw")

# Real TLDs common in posts and in these lists. File-extension look-alikes such as
# py, md, sh, zip and mov are left out on purpose, so "app.py" is not a domain.
TLDS = frozenset(
    """
    com net org info biz xyz top cc vip shop store online site club live app io co me tv cn
    hk tw jp sg my uk us asia icu cyou link beer buzz website space sbs cfd bond monster click
    pro lol ink cloud lat bar life mom fun rest work yoga help one xin world art fit best hair
    qpon quest ltd pw uno dev autos motorcycles today fyi pics blog living vu food cam finance
    homes wiki tech gy study win run bid su trade mx garden plus casa in baby beauty mobi love
    ai ru social surf courses ws de capital cd bet im city center ac id group bio coupons moe
    digital exchange forex fund fashion download press boutique cafe name delivery page host
    cx network solutions observer ar cash ceo pub date tokyo golf agency shopping gold pt wang
    travel cv nl works diy au loan tips town zone trading sale tennis re team pl at ren
    industries luxe za credit ninja you tel forum estate chat news email games vg university
    rocks expert gift style red design global cf tr vc band lt br clinic video services ro
    fitness market bingo software taxi coach mp li eu game money family tours cheap codes
    property yachts tickets nz casino limo llc tools college international business training
    institute gallery enterprises bi bike rent pink cab sk bz no ph fr is gd ca kr vn th la kh
    mo ch es it se fi dk be ie gr hu kz ua ge az am media marketing partners support company
    events academy systems financial markets investments ventures fans claims bank insure
    skin cz gripe kaufen democrat ooo boats tires singles futbol directory foundation guru
    productions horse clinic tattoo dog charity onl
    xn--fiqs8s xn--kpry57d xn--kprw13d xn--j6w193g
    """.split()
)
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(r"(?=.{1,253}$)(?:" + _LABEL + r"\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]{1,59})")
_URL_IN_TEXT = re.compile(r"[a-z][a-z0-9+.-]*://\S+", re.I)
_BARE = re.compile(
    r"(?<![a-z0-9@._-])((?:" + _LABEL + r"\.)+(?:[a-z]{2,24}|xn--[a-z0-9-]{1,59}))(?![a-z0-9_-])",
    re.I,
)
_OBFUSCATED_DOT = [
    re.compile(r"\s*[\[\(（【{<]\s*(?:\.|點|点|dot)\s*[\]\)）】}>]\s*", re.I),
    re.compile(r"(?<=[a-z0-9])\s*(?:點|点|。|｡)\s*(?=[a-z0-9])", re.I),
    re.compile(r"(?<=[a-z0-9])\s+dot\s+(?=[a-z0-9])", re.I),
    re.compile(r"(?<=[a-z0-9])\s+\.\s*(?=[a-z])|(?<=[a-z0-9])\.\s+(?=[a-z]{2,24}\b)", re.I),
]

DOMAIN_PROMPT = (
    "另回 domains 陣列，最多8個原文實際提到的網站網域，包含刻意變形寫法"
    "（如「abc點com」「abc[.]com」「abc dot com」「abc . com」），還原為 abc.com 形式。"
    "只列原文出現的網域，不要猜測、補全或推測官方網址；不含電子郵件地址。沒有時回空陣列。"
)


def _host(value):
    """Return a lowercase ASCII host without a leading www., or None."""
    try:
        host = (value or "").strip().rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError:
        return None
    if not _HOST.fullmatch(host):
        return None
    if host.startswith("www.") and host.count(".") >= 2:
        host = host[4:]
    return host


def _under(host, bases):
    return any(host == base or host.endswith("." + base) for base in bases)


def parse_target(value):
    """Split a URL, bare domain or list cell into (host, lowercase path+query)."""
    text = unicodedata.normalize("NFKC", str(value or "")).strip()
    text = re.sub(r"^[^0-9A-Za-zÀ-￿]+", "", text)
    if "@" in text and "://" not in text:
        text = text.rsplit("@", 1)[1]
    if not re.match(r"[a-z][a-z0-9+.-]*://", text, re.I):
        text = "http://" + text
    try:
        parts = urlsplit(text)
        host = _host(parts.hostname)
    except ValueError:
        return None
    if not host:
        return None
    path = parts.path.rstrip("/")
    if parts.query:
        path += "?" + parts.query
    return host, path.casefold()


def classify(host, path):
    """Return (kind, host, path) for an index row, or None when it must not match."""
    if _under(host, PROTECTED_SUFFIXES):
        return None
    if _under(host, PATH_TENANT_BASES):
        return ("path", host, path) if path else None
    if host in TENANT_SUBDOMAIN_BASES:
        return None
    return ("host", host, "")


def deobfuscate(text):
    text = unicodedata.normalize("NFKC", text or "")
    for pattern in _OBFUSCATED_DOT:
        text = pattern.sub(".", text)
    return text


def extract_domains(text, limit=10):
    """Domains written without a scheme, including 點/[.]/dot spellings; emails excluded."""
    text = _URL_IN_TEXT.sub(" ", deobfuscate(text))
    found = []
    for match in _BARE.finditer(text):
        host = _host(match.group(1))
        if host and host.rsplit(".", 1)[-1] in TLDS and host not in found:
            found.append(host)
            if len(found) >= limit:
                break
    return found


def _skeleton(value):
    return re.sub(r"[^a-z0-9-]", "", unicodedata.normalize("NFKC", value or "").lower())


def validate_domains(items, text, limit=8):
    """Keep model-suggested domains only if every character is present in the post."""
    if not isinstance(items, list):
        return []
    skeleton = _skeleton(deobfuscate(text))
    result = []
    for item in items[:20]:
        if not isinstance(item, str) or len(item) > 300:
            continue
        target = parse_target(item)
        if not target or target[0].rsplit(".", 1)[-1] not in TLDS:
            continue
        host = target[0]
        if "@" in item or _skeleton(host) not in skeleton or host in result:
            continue
        result.append(host)
        if len(result) >= limit:
            break
    return result


def default_path(config):
    if config.get("FRAUD_DOMAINS_DB_PATH"):
        return config["FRAUD_DOMAINS_DB_PATH"]
    if config.get("ANALYSIS_DB_PATH"):
        return str(Path(config["ANALYSIS_DB_PATH"]).parent / "fraud_domains.sqlite3")
    return None


def _iso(ts):
    return datetime.fromtimestamp(ts, UTC).isoformat() if ts else None


class FraudDomainIndex:
    """Read-only lookups against the synced SQLite file; never touches the network."""

    def __init__(self, path):
        self.path = Path(path) if path else None

    def _connect(self):
        if not self.path or not self.path.exists():
            return None
        try:
            c = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, timeout=5)
            c.row_factory = sqlite3.Row
            return c
        except sqlite3.Error:
            return None

    @property
    def available(self):
        return bool(self.path and self.path.exists())

    def lookup(self, value):
        base = {"provider": PROVIDER, "status": "unavailable", "matches": []}
        target = parse_target(value)
        if not target:
            return {**base, "status": "invalid", "notice": "無法辨識網域，未比對台灣涉詐網址清單。"}
        host, path = target
        base["host"] = host
        c = self._connect()
        if c is None:
            return {**base, "notice": "台灣涉詐網址清單尚未同步，本次未比對。"}
        try:
            labels = host.split(".")
            hosts = [".".join(labels[i:]) for i in range(len(labels) - 1)]
            marks = ",".join("?" * len(hosts))
            rows = c.execute(
                "SELECT * FROM entries WHERE kind='host' AND host IN (" + marks + ")", hosts
            ).fetchall()
            for row in c.execute("SELECT * FROM entries WHERE kind='path' AND host=?", (host,)):
                entry = row["path"]
                if path == entry or path.startswith(entry + "/") or ("?" in entry and path.startswith(entry)):
                    rows.append(row)
            meta = {r["id"]: dict(r) for r in c.execute("SELECT * FROM sources")}
        except sqlite3.Error:
            return {**base, "notice": "台灣涉詐網址清單讀取失敗，本次未比對。"}
        finally:
            c.close()
        fetched = [m["fetched_at"] for m in meta.values() if m.get("fetched_at")]
        synced = min(fetched) if fetched else None
        matches = []
        for row in sorted(rows, key=lambda r: r["last_seen"] or "", reverse=True)[:5]:
            source = SOURCES.get(row["source"], {})
            matches.append(
                {
                    "source": row["source"],
                    "title": source.get("title", row["source"]),
                    "agency": source.get("agency"),
                    "dataset_url": "https://data.gov.tw/dataset/" + str(source.get("dataset", "")),
                    "matched": row["host"] + row["path"],
                    "label": row["label"],
                    "first_seen": row["first_seen"],
                    "last_seen": row["last_seen"],
                    "reports": row["reports"],
                }
            )
        result = {
            **base,
            "status": "listed" if matches else "not_listed",
            "matches": matches,
            "synced_at": _iso(synced),
            "license": LICENSE,
        }
        if matches:
            titles = "、".join(dict.fromkeys(m["title"] for m in matches))
            result["notice"] = (
                f"網域名列政府公開清單：{titles}。表示曾遭通報或停止解析，不是對個人的犯罪認定。"
            )
        else:
            result["notice"] = "未列於台灣政府涉詐網址清單；清單只收錄已通報網站，不代表安全。"
        if synced and time.time() - synced > STALE_AFTER:
            result["notice"] += "清單已超過45天未更新。"
        return result


# ---- sync -----------------------------------------------------------------


def _roc_month(value):
    value = (value or "").strip()
    if not re.fullmatch(r"\d{4,5}", value):
        return None
    year, month = int(value[:-2]) + 1911, int(value[-2:])
    return f"{year:04d}-{month:02d}" if 1 <= month <= 12 else None


def _date(value):
    digits = re.sub(r"\D", "", value or "")[:8]
    if len(digits) != 8:
        return None
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:]}"


def _csv_rows(raw):
    return csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))


def parse_source(source_id, raw):
    """Yield (cell, label, first_seen, last_seen, reports) from one downloaded file."""
    if source_id == "npa_blocked":
        for row in _csv_rows(raw):
            month = _roc_month(row.get("民國年月"))
            yield row.get("網域"), row.get("網站性質"), month, month, 1
    elif source_id == "npa_investment":
        for row in _csv_rows(raw):
            try:
                reports = max(int(row.get("件數") or 1), 1)
            except ValueError:
                reports = 1
            yield (
                row.get("網址"),
                row.get("網站名稱"),
                _date(row.get("統計起始日期")),
                _date(row.get("統計結束日期")),
                reports,
            )
    elif source_id == "moda_twnic":
        data = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(data, list):
            raise ValueError("unexpected JSON shape")
        for row in data:
            if not isinstance(row, dict):
                continue
            label = next((v for k, v in row.items() if "一頁式" in k), None)
            day = _date(row.get("接獲通報日期")) or _date(row.get("停止解析日期"))
            yield row.get("網域名稱") or row.get("偽冒網址"), label, day, day, 1
    else:
        raise ValueError("unknown source")


def _resolve(client, source):
    try:
        r = client.get(f"https://data.gov.tw/api/v2/rest/dataset/{source['dataset']}")
        r.raise_for_status()
        for item in r.json()["result"]["distribution"]:
            url = item.get("resourceDownloadUrl") or ""
            if item.get("resourceFormat") == source["format"] and url.startswith("https://"):
                return url
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        pass
    return source["fallback"]


def _download(client, url):
    chunks, size = [], 0
    with client.stream("GET", url) as r:
        r.raise_for_status()
        for chunk in r.iter_bytes():
            size += len(chunk)
            if size > MAX_DOWNLOAD:
                raise ValueError("download too large")
            chunks.append(chunk)
    return b"".join(chunks)


def build_rows(source_id, raw):
    merged, raw_rows, skipped = {}, 0, 0
    for cell, label, first, last, reports in parse_source(source_id, raw):
        raw_rows += 1
        target = parse_target(cell)
        row = classify(*target) if target else None
        if not row:
            skipped += 1
            continue
        key = (*row, source_id)
        label = (label or "").strip()[:60]
        if key in merged:
            item = merged[key]
            if label and label not in item["labels"] and len(item["labels"]) < 3:
                item["labels"].append(label)
            item["first"] = min(filter(None, [item["first"], first]), default=None)
            item["last"] = max(filter(None, [item["last"], last]), default=None)
            item["reports"] += reports
        else:
            merged[key] = {"labels": [label] if label else [], "first": first, "last": last, "reports": reports}
    rows = [
        (*key, "、".join(v["labels"]), v["first"], v["last"], v["reports"])
        for key, v in merged.items()
    ]
    return rows, raw_rows, skipped


SCHEMA = """
CREATE TABLE entries (
    kind TEXT NOT NULL, host TEXT NOT NULL, path TEXT NOT NULL, source TEXT NOT NULL,
    label TEXT, first_seen TEXT, last_seen TEXT, reports INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY(kind, host, path, source));
CREATE INDEX entries_host ON entries(host);
CREATE TABLE sources (
    id TEXT PRIMARY KEY, title TEXT, url TEXT, fetched_at REAL, entries INTEGER,
    raw_rows INTEGER, skipped INTEGER, status TEXT, error TEXT, checked_at REAL);
"""


def sync(path, client=None, clock=time.time, sources=None):
    """Download every source and atomically replace the index file.

    A source that fails or shrinks by more than half keeps its previous rows, so one
    broken upstream file never empties the index.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    own_client = client is None
    client = client or httpx.Client(timeout=90, follow_redirects=True, headers={"User-Agent": "ChainGuard-sync"})
    previous = {}
    if path.exists():
        old = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        old.row_factory = sqlite3.Row
        try:
            previous = {r["id"]: dict(r) for r in old.execute("SELECT * FROM sources")}
        finally:
            old.close()
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.unlink(missing_ok=True)
    report = {}
    try:
        db = sqlite3.connect(tmp)
        db.executescript(SCHEMA)
        if path.exists():
            db.execute("ATTACH DATABASE ? AS old", (str(path),))
        for source_id in sources or SOURCES:
            source = SOURCES[source_id]
            now = clock()
            prior = previous.get(source_id) or {}
            try:
                url = _resolve(client, source)
                rows, raw_rows, skipped = build_rows(source_id, _download(client, url))
                if not rows:
                    raise ValueError("no usable rows")
                if prior.get("entries") and len(rows) < prior["entries"] * 0.5:
                    raise ValueError(f"row count dropped from {prior['entries']} to {len(rows)}")
                db.executemany("INSERT INTO entries VALUES (?,?,?,?,?,?,?,?)", rows)
                db.execute(
                    "INSERT INTO sources VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (source_id, source["title"], url, now, len(rows), raw_rows, skipped, "ok", None, now),
                )
                report[source_id] = {"status": "ok", "entries": len(rows), "raw_rows": raw_rows, "skipped": skipped}
            except (httpx.HTTPError, ValueError, KeyError, UnicodeError, csv.Error) as error:
                kept = 0
                if prior:
                    kept = db.execute(
                        "INSERT INTO entries SELECT * FROM old.entries WHERE source=?", (source_id,)
                    ).rowcount
                    db.execute(
                        "INSERT INTO sources VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (source_id, prior.get("title"), prior.get("url"), prior.get("fetched_at"),
                         kept, prior.get("raw_rows"), prior.get("skipped"), "stale", str(error)[:300], now),
                    )
                report[source_id] = {"status": "failed", "error": str(error)[:300], "kept_entries": kept}
        db.commit()
        if path.exists():
            db.execute("DETACH DATABASE old")
        db.close()
        os.chmod(tmp, 0o640)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
        if own_client:
            client.close()
    return report


def status(path):
    path = Path(path)
    if not path.exists():
        return {"available": False}
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    try:
        return {
            "available": True,
            "entries": c.execute("SELECT count(*) FROM entries").fetchone()[0],
            "sources": {
                r["id"]: {**dict(r), "fetched_at": _iso(r["fetched_at"]), "checked_at": _iso(r["checked_at"])}
                for r in c.execute("SELECT * FROM sources")
            },
        }
    finally:
        c.close()


def main(argv=None):
    from .config import settings

    parser = argparse.ArgumentParser(description="Sync or query the Taiwan fraud-domain lists")
    parser.add_argument("command", choices=["sync", "status", "lookup"])
    parser.add_argument("value", nargs="?")
    parser.add_argument("--db")
    args = parser.parse_args(argv)
    # Sandboxed units cannot read .env, so the environment variable wins first.
    path = args.db or os.environ.get("FRAUD_DOMAINS_DB_PATH") or default_path(settings())
    if not path:
        parser.error("set FRAUD_DOMAINS_DB_PATH or ANALYSIS_DB_PATH, or pass --db")
    if args.command == "sync":
        report = sync(path)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if any(r["status"] == "ok" for r in report.values()) else 1
    if args.command == "status":
        print(json.dumps(status(path), ensure_ascii=False, indent=2))
        return 0
    if not args.value:
        parser.error("lookup needs a URL or domain")
    print(json.dumps(FraudDomainIndex(path).lookup(args.value), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
