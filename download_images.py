"""
Downloads every image referenced in tehran_karaj_salons_crawled.json
(logo, gallery photos, service category icons) to a local images/ folder.

Usage:
    python3 download_images.py

Layout produced:
    images/<supplier-slug>/logo<ext>
    images/<supplier-slug>/gallery/01<ext>, 02<ext>, ...
    images/_shared/<icon-filename>          (the site's ~6 reused category icons)

Safe to re-run: existing files are skipped, so an interrupted run just
picks up where it left off.
"""

import json
import os
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse

JSON_PATH = "tehran_karaj_salons_crawled.json"
IMAGES_DIR = "images"
CONCURRENCY = 8

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)


def guess_ext(url: str) -> str:
    path = urlparse(url).path
    ext = os.path.splitext(path)[1].lower()
    if ext and len(ext) <= 5 and ext[1:].isalnum():
        return ext
    return ".jpg"


def collect_jobs(data: dict):
    """Return a list of (url, local_path) download jobs, de-duplicated by local_path."""
    jobs = []
    seen_paths = set()
    seen_shared_urls = {}

    def add(url: str, local_path: str):
        if not url or local_path in seen_paths:
            return
        seen_paths.add(local_path)
        jobs.append((url, local_path))

    for supplier in data["suppliers"]:
        slug = supplier["slug"]
        supplier_dir = os.path.join(IMAGES_DIR, slug)

        if supplier.get("logo"):
            add(supplier["logo"], os.path.join(supplier_dir, f"logo{guess_ext(supplier['logo'])}"))

        for i, item in enumerate(supplier.get("gallery_items", []), 1):
            url = item.get("image")
            if url:
                add(url, os.path.join(supplier_dir, "gallery", f"{i:02d}{guess_ext(url)}"))

        for svc in supplier.get("services", []):
            url = svc.get("image")
            if not url:
                continue
            if url not in seen_shared_urls:
                basename = os.path.basename(urlparse(url).path) or f"icon{guess_ext(url)}"
                seen_shared_urls[url] = os.path.join(IMAGES_DIR, "_shared", basename)
            add(url, seen_shared_urls[url])

    return jobs


def download(url: str, local_path: str, retries: int = 3) -> tuple[str, str, str | None]:
    if os.path.exists(local_path):
        return url, local_path, None
    os.makedirs(os.path.dirname(local_path), exist_ok=True)
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=20) as resp:
                content = resp.read()
            tmp_path = local_path + ".part"
            with open(tmp_path, "wb") as f:
                f.write(content)
            os.replace(tmp_path, local_path)
            return url, local_path, None
        except Exception as e:  # noqa: BLE001
            last_err = str(e)
            time.sleep(1.5 * (attempt + 1))
    return url, local_path, last_err


def main():
    data = json.load(open(JSON_PATH, encoding="utf-8"))
    jobs = collect_jobs(data)
    print(f"{len(jobs)} unique images to fetch (existing files will be skipped)")

    done = 0
    errors = []
    start = time.time()
    with ThreadPoolExecutor(max_workers=CONCURRENCY) as pool:
        futures = [pool.submit(download, url, path) for url, path in jobs]
        for future in as_completed(futures):
            url, path, error = future.result()
            done += 1
            if error:
                errors.append({"url": url, "path": path, "error": error})
                print(f"[{done}/{len(jobs)}] FAILED {url} -> {error}")
            elif done % 25 == 0 or done == len(jobs):
                print(f"[{done}/{len(jobs)}] ...")

    elapsed = time.time() - start
    print(f"\nDone in {elapsed:.1f}s. {len(jobs) - len(errors)} ok, {len(errors)} failed.")
    if errors:
        with open("download_images_errors.json", "w", encoding="utf-8") as f:
            json.dump(errors, f, ensure_ascii=False, indent=2)
        print("Failures written to download_images_errors.json")


if __name__ == "__main__":
    main()
