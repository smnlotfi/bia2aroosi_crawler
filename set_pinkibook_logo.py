"""
Replaces every supplier's logo in tehran_karaj_salons_crawled.json with the
shared pinkibook_icon.png, copying it once into images/_shared/.

Usage:
    python3 set_pinkibook_logo.py
"""

import json
import shutil
import os

JSON_PATH = "tehran_karaj_salons_crawled.json"
SOURCE_LOGO = "pinkibook_icon.png"
SHARED_LOGO_PATH = os.path.join("images", "_shared", "pinkibook_icon.png")


def main():
    os.makedirs(os.path.dirname(SHARED_LOGO_PATH), exist_ok=True)
    shutil.copyfile(SOURCE_LOGO, SHARED_LOGO_PATH)
    print(f"copied {SOURCE_LOGO} -> {SHARED_LOGO_PATH}")

    data = json.load(open(JSON_PATH, encoding="utf-8"))
    for supplier in data["suppliers"]:
        supplier["logo"] = SHARED_LOGO_PATH

    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(f"updated logo for {len(data['suppliers'])} suppliers in {JSON_PATH}")


if __name__ == "__main__":
    main()
