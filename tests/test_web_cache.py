"""Refreshing pages must fetch assets instead of reusing a 304 cache entry."""

import os

import pytest
from fastapi.testclient import TestClient

from sentinel.public_app import create_public_app
from tests.test_public import FakeIntelligence


@pytest.fixture
def web(tmp_path):
    app = create_public_app(
        {
            "PUBLIC_COOKIE_PATH": "/",
            "ANALYSIS_DB_PATH": str(tmp_path / "intelligence.sqlite3"),
            "COMMUNITY_DB_PATH": str(tmp_path / "community.sqlite3"),
            "HANDOFF_DB_PATH": str(tmp_path / "handoffs.sqlite3"),
        },
        intelligence=FakeIntelligence(),
    )
    with TestClient(
        app,
        base_url="https://panoviz.xyz",
        headers={"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"},
    ) as client:
        yield client, app


@pytest.mark.parametrize(
    "path",
    [
        "/", "/index.html", "/app.js", "/style.css", "/report.js", "/report_pdf.js",
        "/admin", "/admin/", "/admin-assets/admin.js", "/admin-assets/admin.css",
        "/admin-assets/trace.js",
    ],
)
def test_pages_and_assets_do_not_allow_storage(web, path):
    client, _ = web
    response = client.get(path)
    assert response.status_code == 200
    assert response.content
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", ["/", "/index.html", "/app.js", "/style.css"])
@pytest.mark.parametrize("validator", ["etag", "last-modified"])
def test_refresh_returns_full_content_even_with_matching_validator(web, path, validator):
    client, _ = web
    first = client.get(path)
    request_header = "if-none-match" if validator == "etag" else "if-modified-since"
    refreshed = client.get(path, headers={request_header: first.headers[validator]})
    assert refreshed.status_code == 200
    assert refreshed.content == first.content
    assert refreshed.headers["cache-control"] == "no-store"


def test_head_with_validators_returns_current_metadata_without_a_body(web):
    client, _ = web
    first = client.get("/app.js")
    refreshed = client.head("/app.js", headers={"if-none-match": first.headers["etag"]})
    assert refreshed.status_code == 200
    assert refreshed.content == b""
    assert int(refreshed.headers["content-length"]) == len(first.content)
    assert refreshed.headers["cache-control"] == "no-store"


def test_asset_query_string_does_not_reenable_conditional_cache(web):
    client, _ = web
    first = client.get("/app.js?v=old")
    refreshed = client.get("/app.js?v=current", headers={"if-none-match": first.headers["etag"]})
    assert refreshed.status_code == 200
    assert refreshed.content == first.content
    assert refreshed.headers["cache-control"] == "no-store"


def test_changed_asset_body_is_served_even_when_file_metadata_matches(web, tmp_path):
    client, app = web
    static = next(route.app for route in app.routes if route.name == "public")
    static.all_directories = [str(tmp_path)]
    asset = tmp_path / "version.js"
    asset.write_text("old body", encoding="utf-8")
    original_stat = asset.stat()
    first = client.get("/version.js")
    asset.write_text("new body", encoding="utf-8")
    os.utime(asset, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))
    refreshed = client.get(
        "/version.js",
        headers={
            "if-none-match": first.headers["etag"],
            "if-modified-since": first.headers["last-modified"],
        },
    )
    assert refreshed.status_code == 200
    assert refreshed.text == "new body"
    assert refreshed.headers["etag"] == first.headers["etag"]
    assert refreshed.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", ["/missing-file.js", "/%2e%2e/.env"])
def test_no_cache_serving_keeps_missing_and_traversal_paths_inaccessible(web, path):
    client, _ = web
    response = client.get(path, headers={"if-none-match": "*"})
    assert response.status_code == 404
    assert response.headers["cache-control"] == "no-store"


def test_admin_asset_refresh_returns_full_body_with_stale_validators(web):
    client, _ = web
    first = client.get("/admin-assets/admin.js")
    refreshed = client.get(
        "/admin-assets/admin.js",
        headers={
            "if-none-match": first.headers["etag"],
            "if-modified-since": first.headers["last-modified"],
        },
    )
    assert refreshed.status_code == 200
    assert refreshed.content == first.content
    assert refreshed.headers["cache-control"] == "no-store"


def test_refresh_does_not_remove_private_session_and_api_is_not_cached(web):
    client, _ = web
    assert client.post("/api/session").status_code == 200
    result = client.post("/api/analyze", json={"content": "保證獲利測試貼文"})
    assert result.status_code == 200
    assert client.get("/", headers={"if-none-match": "*"}).status_code == 200
    session = client.get("/api/session", headers={"if-none-match": "*"})
    assert session.status_code == 200
    assert session.json()["analysis"] == result.json()
    assert session.headers["cache-control"] == "no-store"
