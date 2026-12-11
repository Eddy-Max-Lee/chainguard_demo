"""Exercise the deployed proxy rules with real Nginx and an isolated ASGI app."""

import shutil
import socket
import subprocess
import threading
import time
from http.cookies import SimpleCookie
from pathlib import Path

import httpx
import pytest
import uvicorn
from test_public import FakeIntelligence

from sentinel.public_app import create_public_app

ROOT = Path(__file__).resolve().parent.parent


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def proxy(tmp_path_factory):
    if not shutil.which("nginx"):
        pytest.skip("Nginx is required for proxy integration checks")
    scratch = tmp_path_factory.mktemp("coinradar-proxy")
    upstream = free_port()
    app = create_public_app(
        {
            "PUBLIC_COOKIE_PATH": "/chainguard/",
            "ANALYSIS_DB_PATH": str(scratch / "intelligence.sqlite3"),
            "HANDOFF_DB_PATH": str(scratch / "handoffs.sqlite3"),
        },
        intelligence=FakeIntelligence(),
    )
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=upstream, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    assert server.started, "isolated application did not start"

    locations = (ROOT / "deploy/chainguard-locations.conf").read_text()
    alias = ROOT / "deploy/coinradar-locations.conf"
    if alias.exists():
        locations += "\n" + alias.read_text()
    locations = locations.replace("127.0.0.1:8766", f"127.0.0.1:{upstream}")
    limits = (ROOT / "deploy/chainguard-limits.conf").read_text()
    port = free_port()
    config = scratch / "nginx.conf"
    config.write_text(
        f"""daemon off;
master_process off;
pid {scratch}/nginx.pid;
error_log stderr warn;
events {{ worker_connections 128; }}
http {{
    access_log off;
    client_body_temp_path {scratch}/body;
    {limits}
    server {{
        listen 127.0.0.1:{port};
        server_name panoviz.xyz;
        {locations}
        location = / {{ return 200 'original-homepage'; }}
        location = /threads-callback {{ return 200 'callback-handler'; }}
        location / {{ return 404; }}
    }}
}}
"""
    )
    process = subprocess.Popen(
        ["nginx", "-p", str(scratch), "-c", str(config)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            headers={"Host": "panoviz.xyz", "Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"},
            timeout=10,
        ) as client:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                assert process.poll() is None, process.stderr.read()
                try:
                    if client.get("/").status_code == 200:
                        break
                except httpx.ConnectError:
                    time.sleep(0.02)
            else:
                pytest.fail("isolated Nginx did not start")
            yield client
    finally:
        process.terminate()
        process.communicate(timeout=10)
        server.should_exit = True
        thread.join(timeout=10)


@pytest.mark.parametrize("entry", ["/coinradar", "/coinradar."])
def test_entry_normalizes_to_directory_and_preserves_query(proxy, entry):
    response = proxy.get(entry + "?campaign=threads")
    assert response.status_code == 308
    assert response.headers["location"].endswith("/coinradar/?campaign=threads")


def test_new_entry_serves_site_without_redirect_and_keeps_other_routes(proxy):
    response = proxy.get("/coinradar/")
    assert response.status_code == 200
    assert "幣雷偵 CoinRadar" in response.text
    assert "location" not in response.headers
    assert proxy.get("/coinradar/api/health").json()["status"] == "ok"
    assert proxy.get("/chainguard/api/health").json()["status"] == "ok"
    assert proxy.get("/").text == "original-homepage"
    assert proxy.get("/threads-callback").text == "callback-handler"
    assert proxy.get("/coinradar/api/admin/session").status_code == 401


@pytest.mark.parametrize("prefix", ["/chainguard", "/coinradar"])
def test_session_cookies_round_trip_and_clear_on_their_own_path(proxy, prefix):
    response = proxy.post(prefix + "/api/session")
    assert response.status_code == 200
    cookies = SimpleCookie()
    for header in response.headers.get_list("set-cookie"):
        cookies.load(header)
    assert {"__Secure-cg_session", "__Secure-cg_reporter"} <= set(cookies)
    for morsel in cookies.values():
        assert morsel["path"] == prefix + "/"
        assert morsel["secure"] and morsel["httponly"]
        assert morsel["samesite"].lower() == "strict"
        assert not morsel["domain"]
    # This isolated proxy uses HTTP; supply Secure cookies explicitly for the
    # protocol check. Production browser checks use real HTTPS cookie handling.
    headers = {"Cookie": "; ".join(f"{k}={v.value}" for k, v in cookies.items())}
    state = proxy.get(prefix + "/api/session", headers=headers)
    assert state.status_code == 200
    assert state.json()["messages"] == []
    deleted = proxy.delete(prefix + "/api/session", headers=headers)
    assert deleted.status_code == 200
    assert f"Path={prefix}/" in deleted.headers["set-cookie"]
    assert "Max-Age=0" in deleted.headers["set-cookie"]
    assert proxy.get(prefix + "/api/session", headers=headers).status_code == 401


def test_alias_preserves_origin_protection_and_api_body_limits(proxy):
    assert proxy.post("/coinradar/api/session", headers={"Origin": "https://evil.example"}).status_code == 403
    assert proxy.post("/coinradar/api/session", headers={"X-ChainGuard-Request": ""}).status_code == 403
    assert proxy.post("/coinradar/api/analyze", content=b"x" * 33000).status_code == 413
    assert proxy.post("/coinradar/api/ocr", content=b"x" * 33000).status_code == 422
    assert proxy.post("/coinradar/api/ocr", content=b"x" * 6_300_000).status_code == 413


def test_ai_rate_limit_is_shared_across_both_aliases(proxy):
    statuses = []
    for index in range(20):
        prefix = "/coinradar" if index % 2 else "/chainguard"
        response = proxy.post(prefix + "/api/chat", json={}, headers={"Origin": "https://evil.example"})
        statuses.append(response.status_code)
    assert 429 in statuses
    assert set(statuses) <= {403, 429}
    # Once the old path exhausted the shared budget, the new path cannot bypass it.
    assert proxy.post("/coinradar/api/chat", json={}, headers={"Origin": "https://evil.example"}).status_code == 429
