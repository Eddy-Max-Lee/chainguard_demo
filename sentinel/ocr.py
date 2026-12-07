"""Local, bounded image OCR; source images and signed CDN URLs are never persisted."""

import base64
import binascii
import hashlib
import io
import ipaddress
import os
import re
import socket
import subprocess
import warnings
from contextlib import nullcontext
from urllib.parse import urljoin, urlsplit

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 4 * 1024 * 1024
MAX_PIXELS = 6_000_000
LANGUAGES = "chi_tra+chi_sim+eng"
SCOPE = "tesseract-v2:" + LANGUAGES
MIME_FORMATS = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}


class ImageOCR:
    def __init__(self, store=None, runner=None, client=None):
        self.store = store
        self.runner = runner or subprocess.run
        # This client is independent of the Graph client and carries no credentials.
        self.client = client
        self._available = None

    @property
    def available(self):
        if self._available is None:
            try:
                process = self.runner(
                    ["tesseract", "--list-langs"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=20,
                    env={**os.environ, "OMP_THREAD_LIMIT": "1"},
                )
                languages = process.stdout.decode("utf-8", errors="replace").split()
                self._available = not process.returncode and set(LANGUAGES.split("+")).issubset(
                    languages
                )
            except (OSError, subprocess.SubprocessError):
                self._available = False
        return self._available

    @staticmethod
    def _result(status, text="", digest=""):
        notices = {
            "completed": "圖片文字由本機 OCR 辨識，可能有誤，請核對原圖。",
            "empty": "未能從圖片辨識出文字；這不代表圖片沒有風險。",
            "unavailable": "圖片文字辨識目前無法完成；尚未分析圖片內容。",
        }
        return {
            "status": status,
            "text": text,
            "engine": "Tesseract",
            "digest": digest,
            "notice": notices[status],
        }

    def read_data_url(self, data_url):
        if not isinstance(data_url, str) or len(data_url) > 4 * ((MAX_BYTES + 2) // 3) + 64:
            raise ValueError("圖片不得超過 4 MiB")
        match = re.fullmatch(
            r"data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/]*={0,2})", data_url
        )
        if not match:
            raise ValueError("請提供 PNG、JPEG 或 WebP 圖片")
        try:
            raw = base64.b64decode(match[2], validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError("圖片編碼無效") from exc
        return self._read(raw, MIME_FORMATS[match[1]])

    def read_bytes(self, raw):
        return self._read(raw)

    @staticmethod
    def _normalize(raw, expected=None):
        if not isinstance(raw, bytes) or not raw or len(raw) > MAX_BYTES:
            raise ValueError("圖片必須介於 1 byte 與 4 MiB 之間")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(raw)) as source:
                    if source.format not in MIME_FORMATS.values() or (
                        expected and source.format != expected
                    ):
                        raise ValueError("圖片格式與內容不符")
                    if (
                        source.width * source.height > MAX_PIXELS
                        or getattr(source, "n_frames", 1) != 1
                    ):
                        raise ValueError("圖片不得超過六百萬像素，且不支援動畫")
                    source.load()
                    oriented = ImageOps.exif_transpose(source)
                    rgba = oriented.convert("RGBA")
                    image = Image.new("RGB", rgba.size, "white")
                    image.paste(rgba, mask=rgba.getchannel("A"))
                    output = io.BytesIO()
                    image.save(output, format="PNG")
                    return output.getvalue()
        except (
            UnidentifiedImageError,
            OSError,
            SyntaxError,
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
        ) as exc:
            raise ValueError("圖片內容無效或過大") from exc

    def _read(self, raw, expected=None):
        normalized = self._normalize(raw, expected)
        digest = hashlib.sha256(normalized).hexdigest()
        lock = self.store.singleflight("ocr", digest, SCOPE) if self.store else nullcontext()
        with lock:
            if self.store:
                cached = self.store.get("ocr", digest, SCOPE)
                if cached:
                    return cached
            options = {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "timeout": 20,
                "env": {**os.environ, "OMP_THREAD_LIMIT": "1"},
            }
            try:
                if not self.available:
                    return self._result("unavailable", digest=digest)
                process = self.runner(
                    ["tesseract", "stdin", "stdout", "-l", LANGUAGES],
                    input=normalized,
                    **options,
                )
                if process.returncode:
                    return self._result("unavailable", digest=digest)
            except (OSError, subprocess.SubprocessError):
                return self._result("unavailable", digest=digest)
            full_text = process.stdout.decode("utf-8", errors="replace").strip()
            text = full_text[:8000]
            result = self._result("completed" if text else "empty", text, digest)
            result["truncated"] = len(full_text) > len(text)
            if result["truncated"]:
                result["notice"] += "辨識文字超過8,000字，已截短；目前只提供前段，請拆圖補查剩餘內容。"
            if self.store and text:
                self.store.put("ocr", digest, result, 86400, SCOPE)
            return result

    @staticmethod
    def _cdn_url(url):
        if (
            not isinstance(url, str)
            or len(url) > 8192
            or any(ord(c) <= 32 or ord(c) == 127 for c in url)
            or "\\" in url
        ):
            return False
        try:
            parts = urlsplit(url)
            host = (parts.hostname or "").lower()
            if (
                parts.scheme != "https"
                or parts.username is not None
                or parts.password is not None
                or parts.port not in (None, 443)
                or parts.fragment
            ):
                return False
            if not any(
                host == domain or host.endswith("." + domain)
                for domain in ("cdninstagram.com", "fbcdn.net")
            ):
                return False
            addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            return bool(addresses) and all(
                ipaddress.ip_address(a[4][0]).is_global for a in addresses
            )
        except (ValueError, OSError, UnicodeError):
            return False

    def read_url(self, url):
        """Fetch only HTTPS Meta image CDN URLs, validating every redirect destination."""
        client = self.client or httpx.Client(timeout=10, follow_redirects=False, trust_env=False)
        owned = self.client is None
        try:
            for attempt in range(3):
                if not self._cdn_url(url):
                    return self._result("unavailable")
                with client.stream("GET", url, follow_redirects=False) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        location = response.headers.get("location")
                        if not location or attempt == 2:
                            return self._result("unavailable")
                        url = urljoin(url, location)
                        continue
                    response.raise_for_status()
                    declared = response.headers.get("content-length")
                    if declared and (not declared.isdigit() or int(declared) > MAX_BYTES):
                        return self._result("unavailable")
                    data = bytearray()
                    for chunk in response.iter_bytes(chunk_size=65536):
                        if len(data) + len(chunk) > MAX_BYTES:
                            return self._result("unavailable")
                        data.extend(chunk)
                    return self.read_bytes(bytes(data))
        except (httpx.HTTPError, ValueError, OSError):
            return self._result("unavailable")
        finally:
            if owned:
                client.close()
        return self._result("unavailable")
