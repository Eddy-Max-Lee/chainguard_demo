import io
import json

import httpx
import pytest
from PIL import Image

from sentinel.intelligence_store import IntelligenceStore


def picture():
    out = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(out, format="PNG")
    return out.getvalue()


def reader(tmp_path, handler, configured=True):
    from sentinel.vision import AgictoImageOCR

    return AgictoImageOCR(
        {"AGICTO_API_KEY": "test-key" if configured else ""},
        store=IntelligenceStore(tmp_path / "vision.db"),
        model_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def test_valid_image_uses_doubao_without_thinking_and_caches_text(tmp_path):
    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append(body)
        assert body["model"] == "doubao-seed-2-0-mini-260428"
        assert body["thinking"] == {"type": "disabled"}
        assert body["max_tokens"] <= 1600
        assert body["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")
        return httpx.Response(200, json={"choices": [{"message": {"content": "請補齊8428 USDT"}}]})

    engine = reader(tmp_path, handler)
    assert engine.available
    result = engine.read_bytes(picture())
    assert result["text"] == "請補齊8428 USDT"
    assert result["engine"] == "doubao-seed-2-0-mini-260428"
    assert engine.read_bytes(picture())["cache"]["hit"]
    assert len(calls) == 1
    assert b"data:image" not in engine.store.path.read_bytes()


def test_no_image_invalid_image_or_missing_key_never_calls_provider(tmp_path):
    calls = []
    engine = reader(tmp_path, lambda r: calls.append(r))
    assert calls == []  # initialization and capability checks are local
    assert engine.available
    with pytest.raises(ValueError):
        engine.read_bytes(b"not an image")
    assert calls == []
    engine = reader(tmp_path, lambda r: calls.append(r), configured=False)
    assert engine.read_bytes(picture())["status"] == "unavailable"
    assert calls == []


@pytest.mark.parametrize("response", [httpx.Response(503), httpx.Response(200, json={}), httpx.Response(200, json={"choices": [{"message": {"content": "partial"}, "finish_reason": "length"}]})])
def test_provider_failures_are_unavailable_and_not_cached(tmp_path, response):
    calls = []

    def handler(request):
        calls.append(request)
        return response

    engine = reader(tmp_path, handler)
    assert engine.read_bytes(picture())["status"] == "unavailable"
    assert engine.read_bytes(picture())["status"] == "unavailable"
    assert len(calls) == 2


def test_threads_metadata_exposes_image_only_when_present():
    from sentinel.public_intelligence import threads_description

    page = '<meta property="og:description" content="公開貼文文字"><meta property="og:image" content="https://scontent.cdninstagram.com/photo.jpg">'
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, headers={"content-type": "text/html"}, text=page)))
    result = threads_description("https://www.threads.com/@test/post/abc", client)
    assert result["image_url"] == "https://scontent.cdninstagram.com/photo.jpg"


def test_threads_profile_avatar_is_not_a_post_image():
    from sentinel.public_intelligence import threads_description

    page = '<meta property="og:description" content="只有純文字的貼文"><meta property="og:image" content="https://scontent.cdninstagram.com/v/t51.82787-19/avatar.jpg">'
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, headers={"content-type": "text/html"}, text=page)))
    result = threads_description("https://www.threads.com/@test/post/abc", client)
    assert "image_url" not in result


@pytest.mark.parametrize("content,has_image", [("只有文字，保證獲利", False), ("https://www.threads.com/@demo/post/TEST", False), ("https://www.threads.com/@demo/post/TEST", True)])
def test_analysis_calls_image_reader_only_for_image_metadata(tmp_path, content, has_image):
    from sentinel.public_intelligence import PublicIntelligence

    page = '<meta property="og:description" content="公開貼文：帳戶出金說明">'
    if has_image:
        page += '<meta property="og:image" content="https://scontent.cdninstagram.com/photo.jpg">'
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, headers={"content-type": "text/html"}, text=page)))
    intelligence = PublicIntelligence({"ANALYSIS_DB_PATH": str(tmp_path / "analysis.db")}, client=client)
    calls = []

    def read_url(url):
        calls.append(url)
        return {"status": "completed", "text": "先補齊8428 USDT才能出金", "engine": "doubao-seed-2-0-mini-260428"}

    intelligence.image_ocr.read_url = read_url
    result = intelligence.analyze(content)
    assert len(calls) == int(has_image)
    if has_image:
        assert "8428 USDT" in result["analyzed_text"]
        assert result["ocr"]["status"] == "partial"
        assert result["ocr"]["total"] is None
        assert "預覽圖" in result["ocr"]["notice"]
    else:
        assert "ocr" not in result
