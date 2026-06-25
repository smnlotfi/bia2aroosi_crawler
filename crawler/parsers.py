"""HTML parsers for bia2aroosi listing and profile pages."""

import json
import re
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urlparse


BASE_URL = "https://www.bia2aroosi.com"


@dataclass
class ListingItem:
    slug: str
    profile_url: str
    name: str
    thumbnail_url: Optional[str] = None


@dataclass
class ProfileImage:
    image_id: str
    url_original: str
    url_gallery: Optional[str] = None
    caption: Optional[str] = None


@dataclass
class ProfileData:
    source_id: str
    slug: str
    profile_url: str
    name: str
    description: Optional[str] = None
    address: Optional[str] = None
    manager_name: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    rating_value: Optional[float] = None
    rating_count: int = 0
    phones: list[str] = field(default_factory=list)
    social_links: dict[str, str] = field(default_factory=dict)
    images: list[ProfileImage] = field(default_factory=list)
    logo_url: Optional[str] = None
    city_slug: Optional[str] = None


def parse_listing(html: str) -> list[ListingItem]:
    items: list[ListingItem] = []
    pattern = re.compile(
        r'class="customer-item-title__link"\s+href="([^"]+)"[^>]*>\s*([^<]+?)\s*</a>',
        re.DOTALL,
    )
    thumbs = re.findall(
        r'class="customer-item__img lazy"[^>]*data-original="([^"]+)"[^>]*alt="([^"]*)"',
        html,
    )
    thumb_map = {alt.strip(): url for url, alt in thumbs}

    seen_slugs: set[str] = set()
    for url, raw_name in pattern.findall(html):
        name = re.sub(r"\s+", " ", raw_name).strip()
        parsed = urlparse(url)
        slug = parsed.path.strip("/").split("/")[0]
        if not slug or slug in seen_slugs:
            continue
        seen_slugs.add(slug)
        items.append(ListingItem(
            slug=slug,
            profile_url=url.split("?")[0],
            name=name,
            thumbnail_url=thumb_map.get(name),
        ))
    return items


def _extract_slug(url: str) -> str:
    return urlparse(url).path.strip("/").split("/")[0]


def _parse_phones(html: str) -> list[str]:
    phones = re.findall(r'href="tel:([^"]+)"', html)
    unique: list[str] = []
    for p in phones:
        p = p.strip().replace(" ", "")
        if p and p not in unique:
            unique.append(p)
    return unique


def _parse_social(same_as: list) -> dict[str, str]:
    links: dict[str, str] = {}
    for url in same_as:
        lower = url.lower()
        if "instagram.com" in lower or "instagr.am" in lower:
            links["instagram"] = url
        elif "t.me" in lower or "telegram" in lower:
            links["telegram"] = url
        elif "wa.me" in lower or "whatsapp" in lower:
            links["whatsapp"] = url
        elif "instagram" not in lower and "facebook" not in lower and "twitter" not in lower:
            if not url.startswith("https://www.bia2aroosi.com"):
                links.setdefault("website", url)
    return links


def _parse_gallery_captions(html: str) -> dict[str, str]:
    captions: dict[str, str] = {}
    for url, alt in re.findall(
        r'data-original="([^"]+)"[^>]*alt="([^"]*)"',
        html,
    ):
        if "gallery/" not in url:
            continue
        alt = alt.strip()
        if alt:
            captions[url.split("?")[0]] = alt
    return captions


def _parse_images_from_ld(images) -> list[ProfileImage]:
    result: list[ProfileImage] = []
    if not images:
        return result
    if isinstance(images, dict):
        images = [images]
    for img in images:
        if not isinstance(img, dict):
            continue
        content_url = img.get("contentUrl") or img.get("url", "")
        if not content_url or "gallery/" not in content_url:
            continue
        match = re.search(r"gallery/(\d+-\d+)", content_url)
        image_id = match.group(1) if match else content_url.rsplit("/", 1)[-1]
        gallery_url = img.get("url")
        caption = img.get("caption") or img.get("name") or img.get("description")
        if isinstance(caption, str):
            caption = caption.strip() or None
        else:
            caption = None
        result.append(ProfileImage(
            image_id=image_id,
            url_original=content_url.split("?")[0],
            url_gallery=gallery_url.split("?")[0] if gallery_url else None,
            caption=caption,
        ))
    return result


def _parse_manager(description: Optional[str]) -> Optional[str]:
    if not description:
        return None
    match = re.search(r"مدیریت\s+([^،,\n]+)", description)
    return match.group(1).strip() if match else None


def parse_profile(html: str, profile_url: str) -> ProfileData:
    slug = _extract_slug(profile_url)

    source_match = re.search(r'data-cId="(\d+)"', html)
    source_id = source_match.group(1) if source_match else slug

    lat_match = re.search(r'data-lat="([^"]+)"', html)
    lng_match = re.search(r'data-lng="([^"]+)"', html)
    lat = float(lat_match.group(1)) if lat_match else None
    lng = float(lng_match.group(1)) if lng_match else None

    name = slug
    description = None
    rating_value = None
    rating_count = 0
    logo_url = None
    images: list[ProfileImage] = []
    social_links: dict[str, str] = {}

    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        if data.get("@type") != "LocalBusiness":
            continue
        name = data.get("name", name)
        description = data.get("description", description)
        url = data.get("url", "")
        if url:
            slug = _extract_slug(url if url.startswith("http") else f"{BASE_URL}/{url}")
        logo = data.get("logo")
        if isinstance(logo, dict):
            logo_url = logo.get("contentUrl") or logo.get("url")
        rating = data.get("aggregateRating", {})
        if rating:
            rating_value = float(rating.get("ratingValue", 0) or 0)
            rating_count = int(rating.get("ratingCount", 0) or 0)
        social_links = _parse_social(data.get("sameAs", []))
        images = _parse_images_from_ld(data.get("image", []))
        break

    if images:
        html_captions = _parse_gallery_captions(html)
        for img in images:
            if not img.caption:
                img.caption = html_captions.get(img.url_original)

    meta_desc = re.search(r'<meta name="description" content="([^"]+)"', html)
    if meta_desc and not description:
        description = meta_desc.group(1)

    phones = _parse_phones(html)
    manager_name = _parse_manager(description)

    address = None
    if description:
        addr_match = re.search(r"به آدرس\s+(.+?)(?:\s*$|\"\s*/>)", description)
        if addr_match:
            address = addr_match.group(1).strip().rstrip('"').rstrip("،")

    return ProfileData(
        source_id=source_id,
        slug=slug,
        profile_url=profile_url,
        name=name,
        description=description,
        address=address,
        manager_name=manager_name,
        lat=lat,
        lng=lng,
        rating_value=rating_value,
        rating_count=rating_count,
        phones=phones,
        social_links=social_links,
        images=images,
        logo_url=logo_url,
    )


def listing_url(city_slug: str, category_slug: str, page: int = 1) -> str:
    base = f"{BASE_URL}/{city_slug}/{category_slug}"
    return base if page <= 1 else f"{base}/page/{page}"
