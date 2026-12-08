"""Compare copied social headers; cite locally verified public author notices.

OCR names are candidates, never proof of the account that published a screenshot.
Notice ingestion is local-only; no public write endpoint or account blacklist.
"""

import re
from urllib.parse import urlsplit

HANDLE = r"[A-Za-z][A-Za-z0-9_.]{0,49}"
TIME = re.compile(
    r"^(?:\d+\s*(?:秒|分鐘|小時|天|週|周|個月|年|[smhdw])(?:前)?|剛剛|昨天|前天|\d{1,4}[/.-]\d{1,2}(?:[/.-]\d{1,2})?)$",
    re.I,
)


def _author(url):
    if not isinstance(url, str):
        return None
    p = urlsplit(url)
    if (
        p.scheme != "https"
        or p.hostname not in {"www.threads.com", "threads.com", "www.threads.net", "threads.net"}
        or p.username
        or p.password
    ):
        return None
    m = re.fullmatch(r"/@(" + HANDLE + r")/post/[A-Za-z0-9_-]+/?", p.path)
    return "@" + m[1].lower() if m else None


def register_notice(store, url, text):
    """Ingest a fetched first-party statement, expire it after 24 hours.

    Called by local maintenance only after checking the source; never from users.
    """
    author = _author(url)
    if not author or not re.search(r"假帳號|假账号|冒用|冒充", text):
        raise ValueError("not an explicit public author notice")
    targets = re.findall(r"^\s*[❌✖×]\s*@(" + HANDLE + r")\b", text, re.M)
    if not targets:
        raise ValueError("no explicitly listed account")
    from .intelligence_store import stamp

    for target in targets[:20]:
        target = "@" + target.lower()
        store.put(
            "account_notice",
            target,
            {
                "author": author,
                "target": target,
                "url": url,
                "quote": text[:3000],
                "checked_at": stamp(store.clock()),
                "source_type": "public_author_statement",
            },
            86400,
            author,
        )


def check_repost(text, source=None, store=None):
    source = source or {}
    source_author = _author(source.get("permalink") or source.get("url"))
    author_source = "post_url" if source_author else "text_candidate"
    if (
        not source_author
        and source.get("platform") == "threads"
        and re.fullmatch("@?" + HANDLE, str(source.get("username", "")))
    ):
        source_author = "@" + source["username"].lstrip("@").lower()
        author_source = "source_metadata"
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.startswith("【圖片 OCR")
    ][:8]
    candidates = []
    for i, line in enumerate(lines):
        match = re.fullmatch(r"@?(" + HANDLE + r")", line)
        explicit = re.match(r"^@\s*(" + HANDLE + r")(?:\s|$)", line)
        if not match and not explicit:
            continue
        name = "@" + (match or explicit)[1].lower()
        has_time = any(TIME.fullmatch(v) for v in lines[i + 1 : i + 4])
        if has_time or explicit:
            candidates.append((name, line))
    if not source_author and len(candidates) >= 2:
        source_author = candidates[0][0]
    claimed = next(((name, line) for name, line in candidates if name != source_author), None)
    result = {
        "status": "not_detected",
        "source_author": source_author,
        "author_source": author_source,
        "claimed_author": None,
        "quote": "",
        "evidence": [],
        "notice": "尚未核驗帳號本人身分；文字未命中話術不代表帳號真實。",
    }
    if not claimed:
        if source_author and candidates:
            result.update(
                status="own_header", notice="貼文標頭與來源帳號一致；這不能證實帳號為本人。"
            )
        return result
    claimed_author, quote = claimed
    result.update(
        status="author_mismatch" if source_author else "unattributed_header",
        claimed_author=claimed_author,
        quote=quote,
        notice=f"來源帳號 {source_author or '尚未確認'} 與內容標頭 {claimed_author} 不同，疑似搬運或引用，需核對授權與原作者聲明；尚不能據此認定冒用。",
    )
    if author_source == "text_candidate":
        result["notice"] += "帳號來自文字／OCR候選，尚未驗證實際發文者。"
    if store and source_author:
        notice = store.get("account_notice", source_author, claimed_author)
        if notice:
            result.update(
                status="author_notice",
                evidence=[notice],
                notice=f"{claimed_author} 的公開原作者聲明已點名 {source_author} 為冒用帳號。此結論引用原作者聲明，非平台或警方認定。",
            )
            if author_source == "text_candidate":
                result["notice"] += (
                    "圖片／文字出現該被點名帳號；仍須核對實際帳號網址，不能只靠截圖認定發文者。"
                )
    return result
