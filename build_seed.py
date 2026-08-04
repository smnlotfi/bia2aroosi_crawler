"""
The only script in this project: reads tehran_karaj_salons.xlsx, crawls
each salon's bia2aroosi.com profile page fresh, downloads every real photo
it finds to local disk, and writes tehran_karaj_suppliers_seed.json shaped
for import into the booking backend (see crawler_seed_prompt.md for the
full spec).

Placeholder images (pinkibook_icon.png + the 6 category icons, checked
into the repo root as static assets) are used wherever a real image isn't
available -- this script does not generate them, only copies them into
images/_shared/ and references them.

Business rules baked in:
  - logo is always the shared placeholder /_shared/pinkibook_icon.png --
    never the site's own logo.
  - cover_image is never null: first successfully downloaded gallery photo,
    else the pinkibook placeholder.
  - service.image is never null: this site has no per-service photos, so
    it always falls back to its top-level category's shared icon.
  - price/duration_minutes/personnel/average_rating/review_count/comments
    are null or [] wherever the source page has no such data -- never
    fabricated.
  - service.category must exactly match a name in categories_seed.json,
    preferring the most specific subcategory.
  - no is_published/is_verified/is_active fields are written; those are
    backend-assigned defaults, not something a crawler can determine.

Usage:
    python3 build_seed.py
"""

import json
import os
import re
import shutil
import time
import urllib.request
from urllib.parse import parse_qs, unquote, urlparse

import openpyxl
from selectolax.parser import HTMLParser

XLSX_PATH = "tehran_karaj_salons.xlsx"
CATEGORIES_JSON = "categories_seed.json"
OUTPUT_JSON = "tehran_karaj_suppliers_seed.json"
IMAGES_DIR = "images"

LOGO_PLACEHOLDER = "/_shared/pinkibook_icon.png"
SHARED_ASSETS = [
    "pinkibook_icon.png", "hair.png", "nail.png", "eyebrow.png",
    "makeup.png", "skin-beauty.png", "bride.png",
]

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

CATEGORY_KEYWORDS = [
    ("خدمات ناخن", ("ناخن", "مانیکور", "پدیکور", "کاشت ناخن")),
    ("خدمات مژه و ابرو", ("مژه", "ابرو", "لیفت", "لمینت", "لمینیت")),
    ("خدمات میکاپ و گریم", ("میکاپ", "گریم", "آرایش دائم", "میکروبلیدینگ", "شیدینگ")),
    ("خدمات پوست و زیبایی", ("پوست", "پاکسازی", "ماساژ", "فیشیال", "فیشال")),
    ("خدمات ویژه عروس", ("عروس", "vip", "cip", "نامزدی", "فرمالیته")),
    ("خدمات مو", ("مو", "رنگ", "کراتین", "کوتاهی", "بافت", "اکستنشن", "هایلایت",
                  "لایت", "دکلره", "براشینگ", "شینیون", "احیا")),
]


# --------------------------------------------------------------- fetch ---

def fetch(url: str, timeout=20, retries=2) -> str:
    last_err = None
    for _ in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception as e:  # noqa: BLE001
            last_err = e
            time.sleep(1.5)
    raise last_err


def guess_ext(url: str) -> str:
    ext = os.path.splitext(urlparse(url).path)[1].lower()
    if ext and len(ext) <= 5 and ext[1:].isalnum():
        return ext
    return ".jpg"


def download(url: str, local_disk_path: str, retries: int = 3) -> bool:
    if os.path.exists(local_disk_path):
        return True
    os.makedirs(os.path.dirname(local_disk_path), exist_ok=True)
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=20) as resp:
                content = resp.read()
            tmp = local_disk_path + ".part"
            with open(tmp, "wb") as f:
                f.write(content)
            os.replace(tmp, local_disk_path)
            return True
        except Exception:  # noqa: BLE001
            time.sleep(1.5 * (attempt + 1))
    return False


# ---------------------------------------------------------------- json-ld

def parse_json_ld(tree: HTMLParser) -> dict:
    for script in tree.css('script[type="application/ld+json"]'):
        raw = script.text() or ""
        try:
            data = json.loads(raw, strict=False)
        except (json.JSONDecodeError, TypeError):
            cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", raw)
            try:
                data = json.loads(cleaned, strict=False)
            except (json.JSONDecodeError, TypeError):
                continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and item.get("@type") in (
                "LocalBusiness", "BeautySalon", "HairSalon",
            ):
                return item
    return {}


def text_of(node) -> str:
    return node.text(strip=True) if node else ""


def normalize_url(u: str) -> str:
    u = (u or "").strip()
    if not u:
        return ""
    last_http = u.rfind("http", 1)
    if last_http > 0:
        u = u[last_http:]
    if u.startswith("http://") or u.startswith("https://"):
        return u
    return "http://" + u


def extract_social(tree: HTMLParser, ld: dict):
    instagram_url = ""
    telegram_url = ""
    whatsapp_url = ""
    website_url = ""

    same_as = ld.get("sameAs") or []
    if isinstance(same_as, str):
        same_as = [same_as]
    for entry in same_as:
        if not entry:
            continue
        low = entry.lower()
        if "instagram.com" in low:
            instagram_url = normalize_url(entry)
        elif "t.me" in low or "telegram.me" in low:
            telegram_url = normalize_url(entry)
        elif "wa.me" in low or "whatsapp.com" in low:
            whatsapp_url = normalize_url(entry).split("?")[0]
        elif not website_url:
            website_url = normalize_url(entry)

    for a in tree.css('a[href*="indirect?url="]'):
        href = a.attributes.get("href", "")
        qs = parse_qs(urlparse(href).query)
        target = unquote(qs.get("url", [""])[0])
        if not target:
            continue
        low = target.lower()
        if "instagram.com" in low and not instagram_url:
            instagram_url = normalize_url(target)
        elif ("t.me" in low or "telegram.me" in low) and not telegram_url:
            telegram_url = normalize_url(target)
        elif ("wa.me" in low or "whatsapp.com" in low) and not whatsapp_url:
            whatsapp_url = normalize_url(target).split("?")[0]
        elif not website_url and "bia2aroosi.com" not in low:
            website_url = normalize_url(target)

    wa_link = tree.css_first("a.js-whatsapp")
    if wa_link:
        href = wa_link.attributes.get("href", "")
        if href:
            whatsapp_url = href.split("?")[0]

    return instagram_url, telegram_url, whatsapp_url, website_url


def extract_phones(tree: HTMLParser):
    seen = []
    for a in tree.css('a[href^="tel:"]'):
        href = a.attributes.get("href", "")
        num = href[4:].strip()
        if num and num not in seen:
            seen.append(num)
    return [{"phone": n, "label": ""} for n in seen]


def extract_latlng(tree: HTMLParser):
    for sel in (".js-jump2Map", ".js-showMap", "[data-lat][data-lng]"):
        node = tree.css_first(sel)
        if node:
            lat = node.attributes.get("data-lat")
            lng = node.attributes.get("data-lng")
            if lat and lng:
                try:
                    return float(lat), float(lng)
                except ValueError:
                    pass
    return None, None


def extract_gallery_urls(tree: HTMLParser):
    items = []
    for fig in tree.css("figure.gallery-item"):
        a = fig.css_first('a[itemprop="contentUrl"]')
        if not a:
            continue
        href = a.attributes.get("href", "")
        if "/gallery/" not in href:
            continue
        items.append((href, text_of(fig.css_first("figcaption"))))
    return items


def extract_bio(tree: HTMLParser, ld: dict) -> str:
    text = text_of(tree.css_first(".about-box .about__text"))
    return text or (ld.get("description") or "").strip()


def extract_rating(ld: dict):
    agg = ld.get("aggregateRating") or {}
    if not isinstance(agg, dict) or not agg:
        return None, None
    average_rating = None
    rated_count = None
    try:
        average_rating = round(float(agg.get("ratingValue")), 2)
    except (TypeError, ValueError):
        pass
    try:
        raw_count = agg.get("ratingCount") or agg.get("reviewCount")
        rated_count = int(raw_count) if raw_count is not None else None
    except (TypeError, ValueError):
        pass
    return average_rating, rated_count


def extract_category_chips(tree: HTMLParser):
    chips = []
    for img in tree.css("#Facilities img[data-serviceid]"):
        label = img.attributes.get("alt") or img.attributes.get("title") or ""
        if label:
            chips.append(label.strip())
    return chips


_TAG_RE = re.compile(r"<[^>]+>")
_LEADING_JUNK_RE = re.compile(r"^[^\w؀-ۿ]+")
_TRAILING_JUNK_RE = re.compile(r"[^\w؀-ۿ)]+$")
_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "\U00002190-\U000021FF"
    "\U00002B00-\U00002BFF"
    "️"
    "]+"
)
_BULLET_CHARS = ("▫", "•")
_SERVICES_HEADING_RE = re.compile(r"خدمات")


def extract_bio_services(about_html: str):
    """Granular bullet-point service lines under a 'services' heading only --
    bullets under other headings (e.g. 'why choose us') are marketing copy,
    not services, and are deliberately skipped."""
    if not about_html:
        return []
    text = re.sub(r"<br\s*/?>", "\n", about_html, flags=re.IGNORECASE)
    text = _TAG_RE.sub("", text)
    text = _EMOJI_RE.sub("", text)

    items = []
    collecting = False
    for raw_line in text.split("\n"):
        stripped = raw_line.strip()
        is_bullet = any(stripped.startswith(c) for c in _BULLET_CHARS)

        if not is_bullet:
            if stripped and _SERVICES_HEADING_RE.search(stripped) and len(stripped) < 60:
                collecting = True
            elif stripped:
                collecting = False
            continue
        if not collecting:
            continue

        line = stripped
        for c in _BULLET_CHARS:
            line = line.lstrip(c)
        line = _LEADING_JUNK_RE.sub("", line)
        line = _TRAILING_JUNK_RE.sub("", line)
        line = line.strip(" \t_-.")
        if not line or len(line) < 3:
            continue
        for part in re.split(r"[،,]", line):
            part = part.strip(" \t_-.")
            if len(part) >= 3:
                items.append(part)
    return items


def guess_parent_category(text: str) -> str:
    for label, keywords in CATEGORY_KEYWORDS:
        for kw in keywords:
            if re.search(r"\b" + re.escape(kw) + r"\b", text, re.IGNORECASE | re.UNICODE):
                return label
    return "خدمات عمومی"


def slugify_fa(text: str, used: set) -> str:
    base = re.sub(r"\s+", "-", text.strip())
    base = re.sub(r"[^\w\-؀-ۿ]", "", base)
    base = base.strip("-")[:80] or "service"
    candidate = base
    i = 2
    while candidate in used:
        candidate = f"{base}-{i}"
        i += 1
    used.add(candidate)
    return candidate


# --------------------------------------------------------- category map --

def load_category_map():
    data = json.load(open(CATEGORIES_JSON, encoding="utf-8"))
    sub_to_parent = {}
    parent_names = set()
    parent_icon = {}
    for cat in data["categories"]:
        parent_names.add(cat["name"])
        parent_icon[cat["name"]] = cat["icon"]
        for sub in cat.get("subcategories", []):
            sub_to_parent[sub["name"]] = cat["name"]
    return sub_to_parent, parent_names, parent_icon


def resolve_category(raw_name: str, sub_to_parent: dict, parent_names: set, parent_icon: dict):
    if raw_name in sub_to_parent:
        parent = sub_to_parent[raw_name]
        return raw_name, parent_icon[parent]
    if raw_name in parent_names:
        return raw_name, parent_icon[raw_name]
    parent = guess_parent_category(raw_name)
    return parent, parent_icon.get(parent, LOGO_PLACEHOLDER)


# -------------------------------------------------------------- crawling -

def crawl_supplier(row: dict, sub_to_parent: dict, parent_names: set, parent_icon: dict):
    slug = row["slug"]
    url = row["source_profile_url"]
    html = fetch(url)
    tree = HTMLParser(html)
    ld = parse_json_ld(tree)

    display_name = (ld.get("name") or "").strip() or text_of(tree.css_first("h1")) or row.get("display_name", "")
    if not display_name:
        raise ValueError("no display_name found")

    addr_obj = ld.get("address") or {}
    address_line = addr_obj.get("streetAddress", "").strip() if isinstance(addr_obj, dict) else ""
    if not address_line:
        address_line = text_of(tree.css_first(".map-box__address"))

    lat, lng = extract_latlng(tree)
    instagram_url, telegram_url, whatsapp_url, website_url = extract_social(tree, ld)
    bio = extract_bio(tree, ld)
    average_rating, rated_service_count = extract_rating(ld)

    # gallery: download every real photo immediately, local paths only
    gallery_items = []
    for i, (remote_url, caption) in enumerate(extract_gallery_urls(tree), 1):
        ext = guess_ext(remote_url)
        disk_path = os.path.join(IMAGES_DIR, slug, "gallery", f"{i:02d}{ext}")
        if download(remote_url, disk_path):
            gallery_items.append({"image": f"/{slug}/gallery/{i:02d}{ext}", "caption": caption})

    cover_image = gallery_items[0]["image"] if gallery_items else LOGO_PLACEHOLDER

    # services: granular bio bullets if present, else the site's own coarse
    # category chips -- always at least the chips, so never empty
    about_node = tree.css_first(".about-box .about__text")
    raw_names = extract_bio_services(about_node.html if about_node else "")
    if not raw_names:
        raw_names = extract_category_chips(tree)
    if not raw_names:
        raw_names = ["خدمات عمومی"]

    used_slugs: set = set()
    seen_names: set = set()
    services = []
    for raw_name in raw_names:
        if raw_name in seen_names:
            continue
        seen_names.add(raw_name)
        category, icon = resolve_category(raw_name, sub_to_parent, parent_names, parent_icon)
        services.append({
            "name": raw_name[:200],
            "slug": slugify_fa(raw_name, used_slugs),
            "description": "",
            "price": None,
            "duration_minutes": None,
            "category": category,
            "image": icon,
            "personnel": [],
            "average_rating": None,
            "review_count": None,
            "comments": [],
        })

    return {
        "display_name": display_name,
        "slug": slug,
        "bio": bio,
        "logo": LOGO_PLACEHOLDER,
        "cover_image": cover_image,
        "address_line": address_line,
        "province_code": row.get("province_code") or "",
        "city_code": row.get("city_code") or "",
        "latitude": lat,
        "longitude": lng,
        "instagram_url": instagram_url or None,
        "telegram_url": telegram_url or None,
        "whatsapp_url": whatsapp_url or None,
        "website_url": website_url or None,
        "phones": extract_phones(tree),
        "gallery_items": gallery_items,
        "personnel": [],
        "average_rating": average_rating,
        "rated_service_count": rated_service_count,
        "services": services,
        "source_profile_url": url,
    }


def ensure_shared_assets():
    os.makedirs(os.path.join(IMAGES_DIR, "_shared"), exist_ok=True)
    for name in SHARED_ASSETS:
        dst = os.path.join(IMAGES_DIR, "_shared", name)
        if not os.path.exists(dst) and os.path.exists(name):
            shutil.copyfile(name, dst)


def load_supplier_links():
    wb = openpyxl.load_workbook(XLSX_PATH, data_only=True)
    ws = wb["Suppliers"]
    headers = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    return [dict(zip(headers, r)) for r in ws.iter_rows(min_row=2, values_only=True)]


def main():
    ensure_shared_assets()
    sub_to_parent, parent_names, parent_icon = load_category_map()
    rows = load_supplier_links()

    suppliers = []
    errors = []
    for i, row in enumerate(rows, 1):
        slug = row["slug"]
        print(f"[{i}/{len(rows)}] {slug} ...", flush=True)
        try:
            supplier = crawl_supplier(row, sub_to_parent, parent_names, parent_icon)
            if not supplier["services"]:
                raise ValueError("no services resolved")
            suppliers.append(supplier)
        except Exception as e:  # noqa: BLE001
            print(f"  ERROR: {e}", flush=True)
            errors.append(f"{slug}: {e}")
        time.sleep(0.5)

    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump({"suppliers": suppliers, "errors": errors}, f, ensure_ascii=False, indent=2)

    print(f"\nDone. {len(suppliers)} suppliers written, {len(errors)} errors.")
    print(f"Output: {OUTPUT_JSON}")


if __name__ == "__main__":
    main()
