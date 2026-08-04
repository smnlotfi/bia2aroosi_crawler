"""
Rewrites every image reference in tehran_karaj_salons_crawled.json from a
remote bia2aroosi.com URL to the local path already produced by
download_images.py under images/, e.g.:

    logo               -> /_shared/pinkibook_icon.png
    gallery_items image -> /<slug>/gallery/01.jpg
    services image      -> /_shared/<icon-filename>.png

Paths use the same naming scheme download_images.py used to write the
files to disk, so they line up with what's already in images/. Safe to
re-run: anything already local (doesn't start with "http") is left alone.

Usage:
    python3 localize_image_urls.py
"""

import json
import os
from urllib.parse import urlparse

JSON_PATH = "tehran_karaj_salons_crawled.json"
IMAGES_DIR = "images"
LOGO_PATH = "/_shared/pinkibook_icon.png"


def guess_ext(url: str) -> str:
    path = urlparse(url).path
    ext = os.path.splitext(path)[1].lower()
    if ext and len(ext) <= 5 and ext[1:].isalnum():
        return ext
    return ".jpg"


def main():
    data = json.load(open(JSON_PATH, encoding="utf-8"))
    seen_shared_icons: dict[str, str] = {}
    missing = []

    def check(local_path: str):
        disk_path = os.path.join(IMAGES_DIR, local_path.lstrip("/"))
        if not os.path.exists(disk_path):
            missing.append(disk_path)

    for supplier in data["suppliers"]:
        slug = supplier["slug"]
        supplier["logo"] = LOGO_PATH

        for i, item in enumerate(supplier.get("gallery_items", []), 1):
            url = item.get("image", "")
            if url.startswith("http"):
                item["image"] = f"/{slug}/gallery/{i:02d}{guess_ext(url)}"
            if item.get("image"):
                check(item["image"])

        for svc in supplier.get("services", []):
            url = svc.get("image") or ""
            if url.startswith("http"):
                if url not in seen_shared_icons:
                    basename = os.path.basename(urlparse(url).path) or "icon.png"
                    seen_shared_icons[url] = f"/_shared/{basename}"
                svc["image"] = seen_shared_icons[url]

    check(LOGO_PATH)

    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(f"Rewrote image paths for {len(data['suppliers'])} suppliers.")
    if missing:
        print(f"WARNING: {len(missing)} referenced files don't exist on disk yet:")
        for m in missing[:20]:
            print(f"  - {m}")
        if len(missing) > 20:
            print(f"  ... and {len(missing) - 20} more")
    else:
        print("All referenced local files exist on disk.")


if __name__ == "__main__":
    main()
