from fastapi.testclient import TestClient

from sentinel.public_app import create_public_app


class Intelligence:
    configured = False


class OCR:
    available = True
    calls = 0

    def read_data_url(self, value):
        if value == "invalid":
            raise ValueError("bad image")
        self.calls += 1
        return {
            "status": "completed",
            "text": "圖片辨識測試 7319",
            "engine": "Tesseract",
            "digest": "example",
            "notice": "請核對辨識文字",
        }


def test_ocr_session_consent_limit_and_no_ai_calls(tmp_path):
    engine = OCR()
    cfg = {
        "PUBLIC_COOKIE_PATH": "/",
        "COMMUNITY_DB_PATH": str(tmp_path / "community.db"),
        "HANDOFF_DB_PATH": str(tmp_path / "handoff.db"),
    }
    app = create_public_app(cfg, intelligence=Intelligence(), image_ocr=engine)
    with TestClient(
        app,
        base_url="https://panoviz.xyz",
        headers={"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"},
    ) as c:
        body = {"image": "data:image/png;base64," + "a" * 40000, "consent": True}
        assert c.post("/api/ocr", json=body).status_code == 401
        c.post("/api/session")
        assert c.post("/api/ocr", json={**body, "consent": False}).status_code == 422
        r = c.post("/api/ocr", json=body)
        assert r.status_code == 200 and r.json()["text"].endswith("7319")
        assert engine.calls == 1
        assert c.get("/api/session").json()["analysis"] is None
        assert c.post("/api/ocr", json={"image": "invalid", "consent": True}).status_code == 422
        assert c.post("/api/analyze", content="x" * 32001).status_code == 413
        assert c.post("/api/ocr", content="x" * 6000001).status_code == 413
        assert c.get("/api/health").json()["ocr_available"] is True


def test_analyze_merges_server_ocr_receipt_with_text_and_preserves_provenance(tmp_path):
    class Analyzer:
        configured = False
        calls = []

        def analyze(self, content):
            self.calls.append(content)
            return {
                "level": "unknown",
                "summary": "需查證",
                "signals": [],
                "analyzed_text": content,
            }

    analyzer = Analyzer()
    cfg = {
        "PUBLIC_COOKIE_PATH": "/",
        "COMMUNITY_DB_PATH": str(tmp_path / "c.db"),
        "HANDOFF_DB_PATH": str(tmp_path / "h.db"),
    }
    app = create_public_app(cfg, intelligence=analyzer, image_ocr=OCR())
    headers = {"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"}
    with TestClient(app, base_url="https://panoviz.xyz", headers=headers) as c:
        c.post("/api/session")
        ocr = c.post(
            "/api/ocr", json={"image": "data:image/png;base64,aaaa", "consent": True}
        ).json()
        assert ocr["ocr_id"]
        result = c.post("/api/analyze", json={"content": "手動輸入的原文", "ocr_id": ocr["ocr_id"]})
        assert result.status_code == 200
        data = result.json()
        assert "手動輸入的原文" in analyzer.calls[-1]
        assert "圖片辨識測試 7319" in analyzer.calls[-1]
        assert data["input_evidence"]["submitted_text"] == "手動輸入的原文"
        assert data["input_evidence"]["images"][0]["included"] is True
        assert data["input_evidence"]["images"][0]["text"] == "圖片辨識測試 7319"
        assert "data:image" not in str(data["input_evidence"])
        assert c.get("/api/session").json()["analysis"]["input_evidence"] == data["input_evidence"]
        image_only = c.post("/api/analyze", json={"content": "", "ocr_id": ocr["ocr_id"]})
        assert image_only.status_code == 200
        assert image_only.json()["content_status"] == "image_ocr_text"
        assert c.post("/api/analyze", json={"content": "", "ocr_id": "fake"}).status_code == 422
        assert c.post("/api/analyze", json={"content": ""}).status_code == 422
    with TestClient(app, base_url="https://panoviz.xyz", headers=headers) as stranger:
        stranger.post("/api/session")
        assert (
            stranger.post(
                "/api/analyze", json={"content": "其他文字", "ocr_id": ocr["ocr_id"]}
            ).status_code
            == 422
        )
