"""
Crawls the full bia2aroosi.com profile page for every salon listed in
tehran_karaj_salons.xlsx, and derives a nested service-category taxonomy
from the result.

Usage:
    python3 scraper.py            # crawl + build categories
    python3 scraper.py --crawl    # crawl only
    python3 scraper.py --categories  # rebuild categories from an existing
                                      # tehran_karaj_salons_crawled.json

Notes on data availability (confirmed against live pages):
  - Per-service price and duration are gated behind a "request a quote"
    form on bia2aroosi and are never present in the public HTML, so both
    fields are always null.
  - Personnel/staff data does not exist anywhere on these profile pages,
    so it is always an empty list.
  - There is no distinct cover image separate from the logo on this site
    template (og:image is a generic site favicon), so cover_image is
    always null.
"""

import argparse
import json
import re
import time
import urllib.request
from collections import OrderedDict, defaultdict
from urllib.parse import parse_qs, unquote, urlparse

import openpyxl
from selectolax.parser import HTMLParser

XLSX_PATH = "tehran_karaj_salons.xlsx"
CRAWL_OUT_PATH = "tehran_karaj_salons_crawled.json"
CATEGORIES_OUT_PATH = "salon_categories.json"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

# Checked in this order (most specific first) so a bare "مو" inside "خدمات مو"
# doesn't swallow nail/lash/makeup/skin/bridal items that happen to mention hair.
CATEGORY_KEYWORDS = [
    ("خدمات ناخن", ("ناخن", "مانیکور", "پدیکور", "کاشت ناخن")),
    ("خدمات مژه و ابرو", ("مژه", "ابرو", "لیفت", "لمینت", "لمینیت")),
    ("خدمات میکاپ و گریم", ("میکاپ", "گریم", "آرایش دائم", "میکروبلیدینگ", "شیدینگ")),
    ("خدمات پوست و زیبایی", ("پوست", "پاکسازی", "ماساژ", "فیشیال", "فیشال")),
    ("خدمات ویژه عروس", ("عروس", "vip", "cip", "نامزدی", "فرمالیته")),
    ("خدمات مو", ("مو", "رنگ", "کراتین", "کوتاهی", "بافت", "اکستنشن", "هایلایت",
                  "لایت", "دکلره", "براشینگ", "شینیون", "احیا")),
]

CATEGORY_META = OrderedDict([
    ("خدمات مو", {"id": "hair", "icon": "https://www.bia2aroosi.com/images/service/hair.png"}),
    ("خدمات ناخن", {"id": "nail", "icon": "https://www.bia2aroosi.com/images/service/nail.png"}),
    ("خدمات مژه و ابرو", {"id": "lash-brow", "icon": "https://www.bia2aroosi.com/images/service/eyebrow.png"}),
    ("خدمات میکاپ و گریم", {"id": "makeup", "icon": "https://www.bia2aroosi.com/images/service/makeup.png"}),
    ("خدمات پوست و زیبایی", {"id": "skincare", "icon": "https://www.bia2aroosi.com/images/service/skin-beauty.png"}),
    ("خدمات ویژه عروس", {"id": "bridal", "icon": "https://www.bia2aroosi.com/images/service/bride.png"}),
    ("خدمات عمومی", {"id": "general", "icon": None}),
])


def guess_category(text: str) -> str:
    for label, keywords in CATEGORY_KEYWORDS:
        for kw in keywords:
            if re.search(r"\b" + re.escape(kw) + r"\b", text, re.IGNORECASE | re.UNICODE):
                return label
    return "خدمات عمومی"


def slugify_fa(text: str, used: set) -> str:
    base = re.sub(r"\s+", "-", text.strip())
    base = re.sub(r"[^\w\-؀-ۿ]", "", base)
    base = base.strip("-")[:80] or "item"
    candidate = base
    i = 2
    while candidate in used:
        candidate = f"{base}-{i}"
        i += 1
    used.add(candidate)
    return candidate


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


def parse_json_ld(tree: HTMLParser) -> dict:
    for script in tree.css('script[type="application/ld+json"]'):
        raw = script.text() or ""
        try:
            data = json.loads(raw, strict=False)
        except (json.JSONDecodeError, TypeError):
            # some pages embed unescaped stray control chars; strip and retry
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
    # some salon owners paste a doubled protocol by mistake, e.g.
    # "https://t.me/https://t.me/handle" -- keep the last well-formed URL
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


def extract_gallery(tree: HTMLParser):
    items = []
    for fig in tree.css("figure.gallery-item"):
        a = fig.css_first('a[itemprop="contentUrl"]')
        if not a:
            continue
        href = a.attributes.get("href", "")
        if "/gallery/" not in href:
            continue
        items.append({"image": href, "caption": text_of(fig.css_first("figcaption"))})
    return items


def extract_bio(tree: HTMLParser, ld: dict) -> str:
    text = text_of(tree.css_first(".about-box .about__text"))
    return text or (ld.get("description") or "").strip()


def extract_category_chips(tree: HTMLParser):
    chips = []
    for img in tree.css("#Facilities img[data-serviceid]"):
        label = img.attributes.get("alt") or img.attributes.get("title") or ""
        if label:
            chips.append({"label": label.strip(), "image": img.attributes.get("src") or ""})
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
    """Pull granular bullet-point service lines that sit under a 'services' heading.

    The site has no structured service markup; salons that bother to list
    services do it as free-text bullets (▫ or •) under a heading line that
    mentions 'خدمات'. Bullets under any other heading (e.g. 'why choose us')
    are deliberately skipped so we don't mislabel marketing copy as services.
    """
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


def build_service(name: str, category: str, image: str, used_slugs: set) -> dict:
    return {
        "name": name[:200],
        "slug": slugify_fa(name, used_slugs),
        "description": "",
        "price": None,
        "duration_minutes": None,
        "category": category,
        "image": image,
        "personnel": [],
    }


def crawl_one(row: dict) -> dict:
    url = row["source_profile_url"]
    html = fetch(url)
    tree = HTMLParser(html)
    ld = parse_json_ld(tree)

    name = (ld.get("name") or "").strip() or text_of(tree.css_first("h1")) or row["display_name"]

    logo = ""
    logo_obj = ld.get("logo")
    if isinstance(logo_obj, dict):
        logo = logo_obj.get("contentUrl") or logo_obj.get("url") or ""
    elif isinstance(logo_obj, str):
        logo = logo_obj

    addr_obj = ld.get("address") or {}
    address_line = addr_obj.get("streetAddress", "").strip() if isinstance(addr_obj, dict) else ""
    if not address_line:
        address_line = text_of(tree.css_first(".map-box__address"))
    if not address_line:
        address_line = row.get("address_line", "")

    lat, lng = extract_latlng(tree)
    if lat is None and row.get("latitude"):
        lat, lng = row["latitude"], row["longitude"]

    instagram_url, telegram_url, whatsapp_url, website_url = extract_social(tree, ld)
    instagram_url = instagram_url or row.get("instagram_url", "")
    website_url = website_url or row.get("website_url", "")
    whatsapp_url = whatsapp_url or row.get("whatsapp_url", "")
    telegram_url = telegram_url or row.get("telegram_url", "")

    bio = extract_bio(tree, ld)
    about_node = tree.css_first(".about-box .about__text")
    raw_about_html = about_node.html if about_node else ""

    used_slugs: set = set()
    services = []
    bio_service_names = extract_bio_services(raw_about_html or "")
    if bio_service_names:
        seen_names = set()
        for sname in bio_service_names:
            if sname in seen_names:
                continue
            seen_names.add(sname)
            services.append(build_service(sname, guess_category(sname), "", used_slugs))
    else:
        for chip in extract_category_chips(tree):
            services.append(build_service(chip["label"], chip["label"], chip["image"], used_slugs))

    return {
        "display_name": name,
        "slug": row["slug"],
        "bio": bio,
        "logo": logo,
        "cover_image": None,
        "address_line": address_line,
        "province_code": row["province_code"],
        "city_code": row["city_code"],
        "latitude": lat,
        "longitude": lng,
        "instagram_url": instagram_url,
        "telegram_url": telegram_url,
        "whatsapp_url": whatsapp_url,
        "website_url": website_url,
        "phones": extract_phones(tree),
        "gallery_items": extract_gallery(tree),
        "personnel": [],
        "services": services,
        "source_profile_url": url,
    }


def run_crawl():
    wb = openpyxl.load_workbook(XLSX_PATH, data_only=True)
    ws = wb["Suppliers"]
    headers = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    rows = [dict(zip(headers, r)) for r in ws.iter_rows(min_row=2, values_only=True)]

    results = []
    errors = []
    for i, row in enumerate(rows, 1):
        slug = row["slug"]
        print(f"[{i}/{len(rows)}] crawling {slug} ...", flush=True)
        try:
            results.append(crawl_one(row))
        except Exception as e:  # noqa: BLE001
            print(f"  ERROR: {e}", flush=True)
            errors.append({"slug": slug, "url": row["source_profile_url"], "error": str(e)})
        time.sleep(0.6)

    with open(CRAWL_OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"suppliers": results, "errors": errors}, f, ensure_ascii=False, indent=2)
    print(f"\nCrawl done. {len(results)} suppliers written, {len(errors)} errors.")
    print(f"Output: {CRAWL_OUT_PATH}")


def run_categories():
    data = json.load(open(CRAWL_OUT_PATH, encoding="utf-8"))
    suppliers = data["suppliers"]

    tree: dict[str, dict[str, set]] = defaultdict(lambda: defaultdict(set))
    category_suppliers: dict[str, set] = defaultdict(set)

    for supplier in suppliers:
        for svc in supplier["services"]:
            cat_name = svc["category"] or "خدمات عمومی"
            category_suppliers[cat_name].add(supplier["slug"])
            if svc["name"].strip() == cat_name.strip():
                continue
            tree[cat_name][svc["name"]].add(supplier["slug"])

    used_slugs: set = set()
    categories_out = []
    ordered_names = list(CATEGORY_META.keys())
    for name in category_suppliers:
        if name not in ordered_names:
            ordered_names.append(name)

    for cat_name in ordered_names:
        if cat_name not in category_suppliers:
            continue
        meta = CATEGORY_META.get(cat_name, {"id": None, "icon": None})
        cat_id = meta["id"] or slugify_fa(cat_name, used_slugs)
        used_slugs.add(cat_id)

        subcats = []
        for sub_name, supplier_slugs in sorted(
            tree[cat_name].items(), key=lambda kv: (-len(kv[1]), kv[0])
        ):
            subcats.append({
                "id": slugify_fa(sub_name, used_slugs),
                "name": sub_name,
                "supplier_count": len(supplier_slugs),
                "suppliers": sorted(supplier_slugs),
            })

        categories_out.append({
            "id": cat_id,
            "name": cat_name,
            "icon": meta["icon"],
            "supplier_count": len(category_suppliers[cat_name]),
            "subcategories": subcats,
        })

    with open(CATEGORIES_OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"categories": categories_out}, f, ensure_ascii=False, indent=2)
    print(f"Categories done. {len(categories_out)} top-level categories written.")
    print(f"Output: {CATEGORIES_OUT_PATH}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--crawl", action="store_true", help="run only the crawl step")
    parser.add_argument("--categories", action="store_true", help="run only the categories step")
    args = parser.parse_args()

    if args.crawl and not args.categories:
        run_crawl()
    elif args.categories and not args.crawl:
        run_categories()
    else:
        run_crawl()
        run_categories()


if __name__ == "__main__":
    main()
