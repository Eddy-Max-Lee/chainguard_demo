import base64
import io
import subprocess

import httpx
import pytest
from PIL import Image

from sentinel.intelligence_store import IntelligenceStore
from sentinel.ocr import ImageOCR


def picture(fmt="PNG", size=(40, 20), mode="RGB"):
    out = io.BytesIO()
    Image.new(mode, size, "white").save(out, format=fmt)
    return out.getvalue()


class Runner:
    def __init__(self, text="辨識文字 hello"):
        self.calls = []
        self.text = text

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        if "--list-langs" in args:
            return subprocess.CompletedProcess(args, 0, b"eng\nchi_tra\nchi_sim\n", b"")
        return subprocess.CompletedProcess(args, 0, self.text.encode(), b"")


def test_normalizes_image_and_caches_only_text(tmp_path):
    runner = Runner()
    store = IntelligenceStore(tmp_path / "cache.db")
    ocr = ImageOCR(store=store, runner=runner)
    raw = picture()
    result = ocr.read_bytes(raw)
    assert result["status"] == "completed"
    assert result["text"] == "辨識文字 hello"
    assert result["engine"] == "Tesseract"
    assert ocr.read_data_url("data:image/png;base64," + base64.b64encode(raw).decode())["cache"][
        "hit"
    ]
    calls = [(a, k) for a, k in runner.calls if "--list-langs" not in a]
    assert len(calls) == 1
    args, options = calls[0]
    assert args == ["tesseract", "stdin", "stdout", "-l", "chi_tra+chi_sim+eng"]
    assert options["timeout"] == 20
    assert options["env"]["OMP_THREAD_LIMIT"] == "1"
    assert options["input"].startswith(b"\x89PNG")
    assert raw not in store.path.read_bytes()


@pytest.mark.parametrize(
    "value",
    [
        "",
        "data:text/plain;base64,YQ==",
        "data:image/png;base64,!!!",
        "data:image/png;base64,YQ==",
        "data:image/svg+xml;base64,YQ==",
        "data:image/png;base64," + "A" * (6 * 1024 * 1024),
    ],
)
def test_invalid_data_urls_are_rejected(value):
    with pytest.raises(ValueError):
        ImageOCR(runner=Runner()).read_data_url(value)


def test_rejects_mismatched_mime_pixels_animation_and_oversized_bytes():
    ocr = ImageOCR(runner=Runner())
    with pytest.raises(ValueError):
        ocr.read_data_url("data:image/jpeg;base64," + base64.b64encode(picture()).decode())
    with pytest.raises(ValueError):
        ocr.read_bytes(picture(size=(3000, 2001)))
    with pytest.raises(ValueError):
        ocr.read_bytes(b"0" * (4 * 1024 * 1024 + 1))
    out = io.BytesIO()
    frames = [Image.new("RGB", (10, 10), c) for c in ["white", "black"]]
    frames[0].save(out, format="PNG", save_all=True, append_images=frames[1:])
    with pytest.raises(ValueError):
        ocr.read_bytes(out.getvalue())


def test_empty_missing_language_timeout_and_text_limit():
    assert ImageOCR(runner=Runner(" \n")).read_bytes(picture())["status"] == "empty"
    assert len(ImageOCR(runner=Runner("a" * 9000)).read_bytes(picture())["text"]) == 8000

    def missing(*args, **kwargs):
        raise FileNotFoundError()

    assert ImageOCR(runner=missing).read_bytes(picture())["status"] == "unavailable"

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("tesseract", 20)

    assert ImageOCR(runner=timeout).read_bytes(picture())["status"] == "unavailable"

    def eng_only(args, **kw):
        return subprocess.CompletedProcess(args, 0, b"eng\n", b"")

    assert ImageOCR(runner=eng_only).read_bytes(picture())["status"] == "unavailable"


@pytest.mark.parametrize(
    "url",
    [
        "http://scontent.fbcdn.net/a",
        "https://example.com/a",
        "https://fbcdn.net.evil.test/a",
        "https://127.0.0.1/a",
        "https://user@fbcdn.net/a",
        "https://fbcdn.net:444/a",
        "https://fbcdn.net/a\n",
        "https://fbcdn.net\\@evil.test/a",
    ],
)
def test_disallowed_urls_never_download(url):
    def unexpected(request):
        pytest.fail("untrusted URL downloaded")

    client = httpx.Client(transport=httpx.MockTransport(unexpected))
    assert ImageOCR(runner=Runner(), client=client).read_url(url)["status"] == "unavailable"


def test_cdn_download_redirect_boundaries_and_download_size(monkeypatch):
    monkeypatch.setattr(
        "sentinel.ocr.socket.getaddrinfo", lambda *a, **kw: [(2, 1, 6, "", ("157.240.1.1", 443))]
    )
    seen = []

    def server(request):
        seen.append(request)
        if request.url.path == "/redirect":
            return httpx.Response(302, headers={"location": "https://example.com/private"})
        if request.url.path == "/large":
            return httpx.Response(200, content=b"a", headers={"content-length": "5000000"})
        return httpx.Response(200, content=picture())

    client = httpx.Client(transport=httpx.MockTransport(server))
    ocr = ImageOCR(runner=Runner(), client=client)
    assert ocr.read_url("https://scontent.fbcdn.net/image?token=secret")["status"] == "completed"
    assert "authorization" not in seen[0].headers
    assert ocr.read_url("https://scontent.fbcdn.net/redirect")["status"] == "unavailable"
    assert len(seen) == 2
    assert ocr.read_url("https://scontent.fbcdn.net/large")["status"] == "unavailable"
    monkeypatch.setattr(
        "sentinel.ocr.socket.getaddrinfo", lambda *a, **kw: [(2, 1, 6, "", ("127.0.0.1", 443))]
    )
    assert ocr.read_url("https://scontent.fbcdn.net/image")["status"] == "unavailable"
    assert len(seen) == 3


def test_available_checks_languages_once_and_reuses_probe():
    runner = Runner()
    ocr = ImageOCR(runner=runner)
    assert ocr.available is True
    assert ocr.available is True
    ocr.read_bytes(picture())
    assert len([a for a, k in runner.calls if "--list-langs" in a]) == 1

    def missing(*args, **kwargs):
        raise FileNotFoundError()

    assert ImageOCR(runner=missing).available is False


def test_transparency_exif_orientation_and_supported_formats():
    seen = []
    runner = Runner()

    def capture(args, **options):
        if "input" in options:
            with Image.open(io.BytesIO(options["input"])) as normalized:
                seen.append((normalized.size, normalized.getpixel((0, 0))))
        return runner(args, **options)

    transparent = io.BytesIO()
    Image.new("RGBA", (40, 20), (0, 0, 0, 0)).save(transparent, format="PNG")
    assert ImageOCR(runner=capture).read_bytes(transparent.getvalue())["status"] == "completed"
    assert seen[-1] == ((40, 20), (255, 255, 255))
    rotated = io.BytesIO()
    image = Image.new("RGB", (40, 20), "white")
    exif = image.getexif()
    exif[274] = 6
    image.save(rotated, format="JPEG", exif=exif)
    assert ImageOCR(runner=capture).read_bytes(rotated.getvalue())["status"] == "completed"
    assert seen[-1][0] == (20, 40)
    assert ImageOCR(runner=capture).read_bytes(picture("WEBP"))["status"] == "completed"


def test_empty_not_cached_and_success_expires_after_one_day(tmp_path):
    now = [1000]
    store = IntelligenceStore(tmp_path / "ocr.db", clock=lambda: now[0])
    runner = Runner("")
    ocr = ImageOCR(store=store, runner=runner)
    assert ocr.read_bytes(picture())["status"] == "empty"
    runner.text = "new text"
    assert ocr.read_bytes(picture())["text"] == "new text"
    runner.text = "changed text"
    assert ocr.read_bytes(picture())["text"] == "new text"
    now[0] += 86401
    assert ocr.read_bytes(picture())["text"] == "changed text"


def test_download_stream_cap_and_redirect_hop_limit(monkeypatch):
    monkeypatch.setattr(
        "sentinel.ocr.socket.getaddrinfo", lambda *a, **kw: [(2, 1, 6, "", ("157.240.1.1", 443))]
    )

    class BigStream(httpx.SyncByteStream):
        def __iter__(self):
            for _ in range(65):
                yield b"a" * 65536

    requests = []

    def server(request):
        requests.append(request)
        if request.url.path == "/stream":
            return httpx.Response(200, stream=BigStream())
        return httpx.Response(302, headers={"location": "/loop"})

    ocr = ImageOCR(runner=Runner(), client=httpx.Client(transport=httpx.MockTransport(server)))
    assert ocr.read_url("https://scontent.fbcdn.net/stream")["status"] == "unavailable"
    assert ocr.read_url("https://scontent.fbcdn.net/loop")["status"] == "unavailable"
    assert len(requests) == 4


def test_long_ocr_output_marks_partial_text_instead_of_silent_truncation():
    result=ImageOCR(runner=Runner('長'*8001)).read_bytes(picture())
    assert len(result['text']) == 8000
    assert result['truncated'] is True
    assert '截' in result['notice'] or '前段' in result['notice']
