from pathlib import Path

from fastapi.testclient import TestClient

from sentinel.public_app import create_public_app


def test_overview_requires_login_and_serves_the_requested_html_with_csp(tmp_path):
    class Intelligence:
        configured = False

    app = create_public_app(
        {
            "ANALYSIS_DB_PATH": str(tmp_path / "i.db"),
            "PUBLIC_COOKIE_PATH": "/",
            "COMMUNITY_DB_PATH": str(tmp_path / "c.db"),
            "HANDOFF_DB_PATH": str(tmp_path / "h.db"),
        },
        intelligence=Intelligence(),
    )
    with TestClient(
        app,
        base_url="https://panoviz.xyz",
        headers={"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"},
    ) as client:
        assert client.get("/admin/overview").status_code == 401
        assert client.post("/api/admin/login", json={"password": "ntpu_12"}).status_code == 200
        page = client.get("/admin/overview")
        assert page.status_code == 200
        assert "REQUEST" in page.text
        assert '<script src="../admin-assets/overview.js"' in page.text
        assert "<style>" not in page.text
        assert "script-src 'self'" in page.headers["content-security-policy"]
        assert client.get("/admin-assets/overview.js").status_code == 200
        assert client.get("/admin-assets/overview.css").status_code == 200
        shared = client.get("/admin-assets/workflow.js")
        assert shared.status_code == 200
        assert "ChainGuardWorkflow" in shared.text
        original = Path("chainguard_request_mindmap.html").read_text()
        assert "WORKFLOW-SHARED-BEGIN" in original
        assert "function build()" in shared.text
