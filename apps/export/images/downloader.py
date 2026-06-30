import hashlib
import mimetypes
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx
from django.conf import settings

MAX_IMAGE_BYTES = 5 * 1024 * 1024
ALLOWED_MIME = frozenset({"image/jpeg", "image/png", "image/webp", "image/gif"})

EXT_BY_MIME = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


@dataclass
class DownloadedImage:
    url: str
    storage_key: str
    absolute_path: Path
    original_name: str
    mime_type: str
    size_bytes: int
    checksum: str
    purpose: str


class ImageDownloader:
    def __init__(self, media_root: Path, delay_seconds: float | None = None):
        self.media_root = media_root
        self.delay_seconds = (
            delay_seconds
            if delay_seconds is not None
            else settings.SCRAPER_REQUEST_DELAY_SECONDS
        )
        self._client = httpx.Client(
            headers={"User-Agent": settings.SCRAPER_USER_AGENT},
            timeout=20.0,
            follow_redirects=True,
        )
        self._url_cache: dict[str, DownloadedImage] = {}
        self._errors: list[dict] = []

    @property
    def errors(self) -> list[dict]:
        return self._errors

    def close(self):
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def _storage_key(self, supplier_slug: str, suffix: str, ext: str, url: str) -> str:
        now = datetime.now(timezone.utc)
        url_hash = hashlib.sha256(url.encode()).hexdigest()[:8]
        filename = f"{supplier_slug}-{suffix}-{url_hash}{ext}"
        return f"uploads/{now.year:02d}/{now.month:02d}/{filename}"

    def download(
        self,
        url: str,
        supplier_slug: str,
        suffix: str,
        purpose: str,
    ) -> DownloadedImage | None:
        if url in self._url_cache:
            cached = self._url_cache[url]
            return DownloadedImage(
                url=cached.url,
                storage_key=cached.storage_key,
                absolute_path=cached.absolute_path,
                original_name=cached.original_name,
                mime_type=cached.mime_type,
                size_bytes=cached.size_bytes,
                checksum=cached.checksum,
                purpose=purpose,
            )

        try:
            resp = self._client.get(url)
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            self._errors.append({"url": url, "error": str(exc)})
            return None

        content = resp.content
        if len(content) > MAX_IMAGE_BYTES:
            self._errors.append({"url": url, "error": "file too large"})
            return None

        mime_type = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
        if mime_type not in ALLOWED_MIME:
            guessed, _ = mimetypes.guess_type(url)
            mime_type = guessed or mime_type
        if mime_type not in ALLOWED_MIME:
            self._errors.append({"url": url, "error": f"unsupported mime: {mime_type}"})
            return None

        ext = EXT_BY_MIME.get(mime_type, Path(urlparse(url).path).suffix or ".jpg")
        storage_key = self._storage_key(supplier_slug, suffix, ext, url)
        absolute_path = self.media_root / storage_key
        absolute_path.parent.mkdir(parents=True, exist_ok=True)
        absolute_path.write_bytes(content)

        checksum = hashlib.sha256(content).hexdigest()
        original_name = Path(urlparse(url).path).name or f"{suffix}{ext}"

        downloaded = DownloadedImage(
            url=url,
            storage_key=storage_key,
            absolute_path=absolute_path,
            original_name=original_name[:255],
            mime_type=mime_type,
            size_bytes=len(content),
            checksum=checksum,
            purpose=purpose,
        )
        self._url_cache[url] = downloaded
        return downloaded
