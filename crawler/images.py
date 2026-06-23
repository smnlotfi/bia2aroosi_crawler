"""Download and track salon images on disk."""

import hashlib
import mimetypes
import os
from pathlib import Path
from typing import Optional

from crawler.checkpoint import ImageDownload
from crawler.fetch import fetch_bytes


def _guess_ext(url: str, content: bytes) -> str:
    if url.lower().endswith(".png") or content[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if url.lower().endswith(".webp") or content[:4] == b"RIFF":
        return ".webp"
    return ".jpg"


def _checksum(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def download_image(
    url: str,
    dest_dir: Path,
    filename: str,
    session,
    skip_existing: bool = True,
) -> tuple[str, str, int]:
    """Returns (local_path_relative, checksum, size_bytes)."""
    dest_dir.mkdir(parents=True, exist_ok=True)

    existing = session.query(ImageDownload).filter_by(url=url).first()
    if existing and skip_existing and Path(existing.local_path).exists():
        size = Path(existing.local_path).stat().st_size
        return existing.local_path, existing.checksum or "", size

    content = fetch_bytes(url)
    ext = _guess_ext(url, content)
    if not filename.endswith(ext):
        filename = Path(filename).stem + ext

    local_path = dest_dir / filename
    if not (skip_existing and local_path.exists()):
        local_path.write_bytes(content)

    checksum = _checksum(content)
    rel_path = str(local_path).replace("\\", "/")

    record = session.query(ImageDownload).filter_by(url=url).first()
    if record:
        record.local_path = rel_path
        record.checksum = checksum
        record.status = "done"
    else:
        session.add(ImageDownload(url=url, local_path=rel_path, checksum=checksum, status="done"))
    session.commit()

    return rel_path, checksum, len(content)


def mime_for_path(path: str) -> str:
    mime, _ = mimetypes.guess_type(path)
    return mime or "image/jpeg"
