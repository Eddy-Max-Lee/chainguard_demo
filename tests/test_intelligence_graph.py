from sentinel.intelligence_graph import build_graph
from sentinel.intelligence_store import IntelligenceStore


def add_post(store, author, post, wallet=None, urls=(), analysis=None):
    key = analysis or post
    source = {
        "platform": "threads",
        "username": author,
        "post_id": post,
        "permalink": f"https://www.threads.net/@{author}/post/{post}",
    }
    store.observe("post", key, key, source, detail={"content": "public post"})
    if wallet:
        store.observe("wallet", wallet, key, source, status="ok")
    for url in urls:
        store.observe("url", url, key, source, status="not_listed")
    return source


def test_two_authors_shared_wallet_domain_and_channel_provenance(tmp_path):
    store = IntelligenceStore(tmp_path / "graph.db")
    wallet = "0x" + "a" * 40
    add_post(store, "alice", "p1", wallet, ["https://invest.example/a", "https://t.me/our_group"])
    add_post(
        store,
        "bob",
        "p2",
        wallet.upper().replace("0X", "0x"),
        ["https://invest.example/b", "https://t.me/our_group"],
    )
    store.put(
        "wallet",
        wallet,
        {"status": "ok", "flags": ["phishing_activities"], "provider": "GoPlus", "chain_id": 56},
        900,
        "goplus:56:evm",
    )
    graph = build_graph(store)
    clusters = graph["clusters"]
    assert {(c["kind"], c["value"]) for c in clusters} >= {
        ("wallet", wallet),
        ("domain", "invest.example"),
        ("channel", "https://t.me/our_group"),
    }
    assert all(c["account_count"] == 2 for c in clusters)
    wallet_node = next(n for n in graph["nodes"] if n["kind"] == "wallet")
    assert wallet_node["risk"] == "flagged"
    assert graph["stats"]["accounts"] == 2
    assert graph["stats"]["posts"] == 2
    assert all(e["relation"] == "observed_in_post" for e in graph["edges"])
    assert all(e["evidence"][0]["analysis_key"] for e in graph["edges"])
    assert {e["evidence"][0]["post_id"] for e in graph["edges"]} == {"p1", "p2"}
    assert all("threads.com" in e["evidence"][0]["permalink"] for e in graph["edges"])
    risk = build_graph(store, risk_only=True)
    assert all(n["kind"] in {"account", "wallet"} for n in risk["nodes"])
    assert len(risk["edges"]) == 2


def test_same_author_same_content_and_mentioned_accounts_do_not_create_clusters(tmp_path):
    store = IntelligenceStore(tmp_path / "graph.db")
    wallet = "0x" + "b" * 40
    source = add_post(store, "alice", "p1", wallet, analysis="same-content")
    add_post(store, "alice", "p2", wallet, analysis="same-content")
    store.observe(
        "account",
        "@mentioned",
        "same-content",
        {**source, "permalink": "https://threads.net/@mentioned/post/xyz"},
    )
    graph = build_graph(store, shared_only=True)
    assert graph["clusters"] == []
    assert graph["nodes"] == []
    graph = build_graph(store)
    assert [n["value"] for n in graph["nodes"] if n["kind"] == "account"] == ["@alice"]
    assert graph["stats"]["posts"] == 2
    assert len(graph["edges"][0]["evidence"]) == 2


def test_same_content_two_actual_authors_are_distinct_sources(tmp_path):
    store = IntelligenceStore(tmp_path / "graph.db")
    add_post(store, "alice", "p1", urls=["https://example.org/out"], analysis="same")
    add_post(store, "bob", "p2", urls=["https://example.org/out"], analysis="same")
    graph = build_graph(store, shared_only=True)
    assert graph["stats"]["accounts"] == 2
    assert graph["stats"]["posts"] == 2
    assert any(c["kind"] == "url" for c in graph["clusters"])


def test_platform_channels_and_hostname_boundaries_are_preserved(tmp_path):
    store = IntelligenceStore(tmp_path / "graph.db")
    add_post(
        store,
        "alice",
        "p1",
        urls=[
            "https://t.me/alpha",
            "https://line.me/ti/g/AA",
            "https://discord.gg/AB",
            "https://www.youtube.com/@Alice",
            "https://invest.example/path",
        ],
    )
    add_post(
        store,
        "bob",
        "p2",
        urls=[
            "https://t.me/beta",
            "https://line.me/ti/g/BB",
            "https://discord.gg/CD",
            "https://www.youtube.com/@Bob",
            "https://invest.example.attacker.com/path",
        ],
    )
    graph = build_graph(store, shared_only=True)
    assert graph["clusters"] == []
    assert graph["nodes"] == []
    values = {n["value"] for n in build_graph(store)["nodes"] if n["kind"] == "domain"}
    assert "invest.example" in values and "invest.example.attacker.com" in values
    assert not values & {"t.me", "line.me", "discord.gg", "www.youtube.com"}


def test_expiration_unknown_source_case_and_empty_db(tmp_path):
    now = [1000]
    store = IntelligenceStore(tmp_path / "graph.db", clock=lambda: now[0])
    assert build_graph(store)["nodes"] == []
    add_post(store, "alice", "p1", wallet="AbCdBase58")
    add_post(store, "bob", "p2", wallet="abcdBase58")
    store.observe("wallet", "0x" + "c" * 40, "unattributed", {})
    graph = build_graph(store)
    assert graph["clusters"] == []
    assert len([n for n in graph["nodes"] if n["kind"] == "wallet"]) == 2
    now[0] += 7 * 86400 + 1
    assert build_graph(store)["nodes"] == []


def test_graph_limits_query_and_provider_risk_is_not_post_label(tmp_path):
    store = IntelligenceStore(tmp_path / "graph.db")
    for n in range(10):
        add_post(store, f"author{n}", f"p{n}", urls=[f"https://site{n}.example/a"])
    store.observe("post", "p0", "p0", detail={"level": "high"})
    assert build_graph(store, risk_only=True)["nodes"] == []
    result = build_graph(store, query="site0.example")
    assert {n["value"] for n in result["nodes"] if n["kind"] == "account"} == {"@author0"}
    bounded = build_graph(store, limit=3)
    assert len(bounded["nodes"]) <= 3
    assert bounded["truncated"] is True
    node_ids = {n["id"] for n in bounded["nodes"]}
    assert all(e["source"] in node_ids and e["target"] in node_ids for e in bounded["edges"])


def test_original_provider_time_latest_status_and_mismatched_authors(tmp_path):
    from sentinel.intelligence_store import stamp

    now = [1000]
    store = IntelligenceStore(tmp_path / "graph.db", clock=lambda: now[0])
    source = add_post(store, "alice", "p1", urls=["https://example.org/a"])
    # Forged mention/source metadata must not become authorship or join Alice's post.
    store.observe("url", "https://unrelated.example/", "p1", {**source, "username": "mallory"})
    now[0] += 100
    store.put(
        "post",
        "p1",
        {
            "links": [
                {
                    "url": "https://example.org/a",
                    "status": "flagged",
                    "provider": "GoPlus",
                    "cache": {"checked_at": stamp(1000)},
                }
            ]
        },
        3600,
    )
    graph = build_graph(store, risk_only=True)
    assert graph["edges"][0]["evidence"][0]["provider_checked_at"] == stamp(1000)
    assert all("unrelated" not in n["value"] for n in graph["nodes"])
    # A later successful not-listed result supersedes an earlier flagged response.
    now[0] += 100
    store.put(
        "url",
        "https://example.org/a",
        {"status": "not_listed", "provider": "GoPlus"},
        900,
        "goplus-phishing-v1",
    )
    assert build_graph(store, risk_only=True)["nodes"] == []


def test_risk_filter_does_not_label_other_paths_on_flagged_domain(tmp_path):
    store = IntelligenceStore(tmp_path / "graph.db")
    add_post(store, "alice", "p1", urls=["https://example.org/flagged"])
    add_post(store, "bob", "p2", urls=["https://example.org/unlisted"])
    store.put(
        "url",
        "https://example.org/flagged",
        {"status": "flagged", "provider": "GoPlus"},
        900,
        "goplus-phishing-v1",
    )
    graph = build_graph(store, risk_only=True)
    assert {n["value"] for n in graph["nodes"] if n["kind"] == "account"} == {"@alice"}
    assert all(e["risk"] == "flagged" for e in graph["edges"])


def test_record_flags_and_generic_social_homepages(tmp_path):
    store = IntelligenceStore(tmp_path / "graph.db")
    wallet = "0x" + "d" * 40
    source = add_post(store, "alice", "p1", wallet, ["https://t.me/", "https://www.google.com/"])
    add_post(store, "bob", "p2", urls=["https://t.me/", "https://www.google.com/"])
    store.observe(
        "wallet",
        wallet,
        "p1",
        source,
        status="ok",
        detail={"flags": ["phishing_activities"], "provider": "GoPlus", "chain_id": 56},
    )
    graph = build_graph(store)
    assert not graph["clusters"]
    assert next(n for n in graph["nodes"] if n["kind"] == "wallet")["risk"] == "flagged"
    assert {n["value"] for n in graph["nodes"] if n["kind"] == "account"} == {"@alice"}


def test_recent_post_cache_cannot_revive_expired_nested_provider_risk(tmp_path):
    from sentinel.intelligence_store import stamp

    now = [10 * 86400]
    store = IntelligenceStore(tmp_path / "graph.db", clock=lambda: now[0])
    wallet = "0x" + "e" * 40
    add_post(store, "alice", "p1", wallet, ["https://example.org/old"])
    expired = stamp(now[0] - 8 * 86400)
    store.put(
        "post",
        "p1",
        {
            "addresses": [
                {
                    "address": wallet,
                    "status": "ok",
                    "flags": ["phishing_activities"],
                    "provider": "GoPlus",
                    "cache": {"checked_at": expired},
                }
            ],
            "links": [
                {
                    "url": "https://example.org/old",
                    "status": "flagged",
                    "provider": "GoPlus",
                    "cache": {"checked_at": expired},
                }
            ],
        },
        3600,
    )
    assert build_graph(store, risk_only=True)["edges"] == []
    graph = build_graph(store)
    assert graph["stats"]["accounts"] == 1
    assert graph["stats"]["posts"] == 1
    assert graph["edges"]
    assert all(n["risk"] == "unknown" for n in graph["nodes"])
    assert all(e["risk"] == "unknown" for e in graph["edges"])


def test_telegram_message_links_share_channel_but_utilities_and_invites_stay_distinct(tmp_path):
    store = IntelligenceStore(tmp_path / "graph.db")
    add_post(
        store,
        "alice",
        "p1",
        urls=[
            "https://t.me/Shared_Channel/123?comment=3",
            "https://t.me/c/123456/10",
            "https://t.me/+CaseSensitiveToken",
            "https://t.me/share/url?url=https%3A%2F%2Fa.example",
        ],
    )
    add_post(
        store,
        "bob",
        "p2",
        urls=[
            "https://t.me/s/shared_channel/456",
            "https://t.me/c/123456/99",
            "https://t.me/+casesensitivetoken",
            "https://t.me/share/url?url=https%3A%2F%2Fb.example",
        ],
    )
    graph = build_graph(store)
    clusters = {(c["kind"], c["value"]) for c in graph["clusters"]}
    assert ("channel", "https://t.me/shared_channel") in clusters
    assert ("channel", "https://t.me/c/123456") in clusters
    assert not any(
        "share" in c["value"].split("t.me/")[-1] and "shared_channel" not in c["value"]
        for c in graph["clusters"]
    )
    assert not any(n["kind"] == "channel" and "/share/" in n["value"] for n in graph["nodes"])
    assert not any(n["kind"] == "domain" and n["value"] == "t.me" for n in graph["nodes"])
    invites = {n["value"] for n in graph["nodes"] if n["kind"] == "channel" and "/+" in n["value"]}
    assert invites == {"https://t.me/+CaseSensitiveToken", "https://t.me/+casesensitivetoken"}
    channel = next(c for c in graph["clusters"] if c["value"] == "https://t.me/shared_channel")
    assert {e["indicator"] for e in channel["evidence"]} == {
        "https://t.me/Shared_Channel/123?comment=3",
        "https://t.me/s/shared_channel/456",
    }


def test_shared_hosting_exact_urls_and_tenant_hosts_are_preserved(tmp_path):
    store = IntelligenceStore(tmp_path / "graph.db")
    add_post(
        store,
        "alice",
        "p1",
        urls=[
            "https://github.com/alice/project",
            "https://gitlab.com/alice/project",
            "https://reddit.com/r/alice",
            "https://medium.com/@alice/a",
            "https://alice.github.io/a",
            "https://t.me/proxy?server=a&port=443",
            "https://line.me/R/ti/g/GroupToken",
            "https://youtube.com/@SharedHandle/videos",
        ],
    )
    add_post(
        store,
        "bob",
        "p2",
        urls=[
            "https://github.com/bob/project",
            "https://gitlab.com/bob/project",
            "https://reddit.com/r/bob",
            "https://medium.com/@bob/b",
            "https://alice.github.io/b",
            "https://t.me/proxy?server=b&port=443",
            "https://line.me/ti/g/GroupToken",
            "https://www.youtube.com/@sharedhandle/shorts",
        ],
    )
    graph = build_graph(store)
    clusters = {(c["kind"], c["value"]) for c in graph["clusters"]}
    assert ("domain", "alice.github.io") in clusters
    assert ("channel", "https://line.me/ti/g/GroupToken") in clusters
    assert ("channel", "https://www.youtube.com/@sharedhandle") in clusters
    assert not any(
        c["kind"] == "domain"
        and c["value"] in {"github.com", "gitlab.com", "reddit.com", "medium.com"}
        for c in graph["clusters"]
    )
    utility_urls = {
        n["value"] for n in graph["nodes"] if n["kind"] == "url" and "/proxy?" in n["value"]
    }
    assert utility_urls == {
        "https://t.me/proxy?server=a&port=443",
        "https://t.me/proxy?server=b&port=443",
    }
    assert not any(n["kind"] == "channel" and "/proxy" in n["value"] for n in graph["nodes"])
