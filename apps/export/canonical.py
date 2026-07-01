from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from uuid import UUID

from apps.core.constants import MAX_GALLERY_IMAGES
from apps.crawling.models import Source
from apps.export.mappers.hours import parse_working_hours
from apps.export.mappers.location import resolve_location
from apps.export.mappers.phone import collect_phones
from apps.export.mappers.services import map_services
from apps.export.mappers.slug import make_supplier_slug
from apps.export.images.utils import normalize_image_list, normalize_image_url
from apps.salons.models import Salon, SalonProfile


@dataclass
class ImageRef:
    url: str
    role: str  # avatar | logo | cover | gallery | service


@dataclass
class CanonicalSupplier:
    source_salon_id: UUID
    display_name: str
    slug: str
    bio: str
    address_line: str
    province_code: str
    city_code: str
    city_text: str
    latitude: Decimal | None
    longitude: Decimal | None
    phones: list[str]
    instagram_url: str = ""
    telegram_url: str = ""
    whatsapp_url: str = ""
    website_url: str = ""
    average_rating: Decimal | None = None
    rated_service_count: int = 0
    services: list[dict] = field(default_factory=list)
    schedule: list[dict] = field(default_factory=list)
    image_urls: list[str] = field(default_factory=list)
    thumbnail_url: str = ""
    user_phone: str = ""
    source_profiles: list[str] = field(default_factory=list)


def _profile_quality(profile: SalonProfile) -> int:
    score = 0
    if profile.name:
        score += 1
    if profile.phone:
        score += 2
    if profile.address:
        score += 1
    if profile.description:
        score += 2
    if profile.services:
        score += len(profile.services)
    if profile.images:
        score += len(profile.images)
    if profile.working_hours:
        score += 5
    return score


def _pick_profiles(profiles: list[SalonProfile]) -> tuple[SalonProfile | None, SalonProfile | None]:
    bia = next((p for p in profiles if p.source == Source.BIA2AROOSI), None)
    nob = next((p for p in profiles if p.source == Source.NOBATAN), None)
    return bia, nob


def _best_text(*values: str) -> str:
    cleaned = [v.strip() for v in values if v and v.strip()]
    if not cleaned:
        return ""
    return max(cleaned, key=len)


def _merge_images(thumbnail_raw: str, base_url: str, *image_sources) -> list[str]:
    ordered: list[str] = []
    thumb = normalize_image_url(thumbnail_raw, base_url) if thumbnail_raw else None
    if thumb:
        ordered.append(thumb)
    for src in image_sources:
        ordered.extend(normalize_image_list(src, base_url=base_url))
    seen: set[str] = set()
    result: list[str] = []
    for url in ordered:
        if url not in seen:
            seen.add(url)
            result.append(url)
    return result


def _merge_ratings(*profiles: SalonProfile | None) -> tuple[Decimal | None, int]:
    ratings = []
    counts = []
    for profile in profiles:
        if profile and profile.rating is not None:
            ratings.append(float(profile.rating))
            counts.append(profile.rating_count or 0)
    if not ratings:
        return None, 0
    avg = sum(ratings) / len(ratings)
    return Decimal(str(round(avg, 1))), max(counts) if counts else 0


def salon_to_canonical(
    salon: Salon,
    city_slug: str,
    used_slugs: set[str],
) -> CanonicalSupplier | None:
    profiles = list(
        salon.profiles.filter(scrape_error="").select_related("raw_link")
    )
    if not profiles:
        return None

    bia, nob = _pick_profiles(profiles)
    primary = bia if _profile_quality(bia or nob) >= _profile_quality(nob or bia) else nob
    secondary = nob if primary is bia else bia

    display_name = _best_text(
        salon.name,
        *(p.name for p in profiles),
    ) or "Unknown"
    address = _best_text(salon.address, *(p.address for p in profiles))
    city_text = salon.city or ""
    province_code, city_code = resolve_location(city_text, city_slug)

    phones = collect_phones(*(p.phone for p in profiles if p.phone))

    services_raw: list[Any] = []
    if bia and bia.services:
        services_raw = bia.services
    elif nob and nob.services:
        services_raw = nob.services
    elif primary:
        services_raw = primary.services or []

    hours_raw = {}
    if bia and bia.working_hours:
        hours_raw = bia.working_hours
    elif nob and nob.working_hours:
        hours_raw = nob.working_hours

    base_url = next(
        (p.raw_link.profile_url for p in profiles if p.raw_link.profile_url),
        "",
    )

    images = _merge_images(
        next(
            (p.raw_link.list_thumbnail for p in profiles if p.raw_link.list_thumbnail),
            "",
        ),
        base_url,
        bia.images if bia else [],
        nob.images if nob else [],
    )

    bio = _best_text(*(p.description for p in profiles))
    avg_rating, rated_count = _merge_ratings(bia, nob)

    slug = make_supplier_slug(display_name, city_slug, str(salon.id), used_slugs)
    service_slugs: set[str] = set()
    image_pool = images[:MAX_GALLERY_IMAGES]
    services = map_services(services_raw, service_slugs)
    if image_pool:
        for index, service in enumerate(services):
            service["image_url"] = image_pool[index % len(image_pool)]

    return CanonicalSupplier(
        source_salon_id=salon.id,
        display_name=display_name[:255],
        slug=slug,
        bio=bio,
        address_line=address[:255],
        province_code=province_code,
        city_code=city_code,
        city_text=city_text,
        latitude=salon.latitude,
        longitude=salon.longitude,
        phones=phones,
        whatsapp_url=f"https://wa.me/{phones[0].lstrip('+')}" if phones else "",
        average_rating=avg_rating,
        rated_service_count=rated_count,
        services=services,
        schedule=parse_working_hours(hours_raw),
        image_urls=image_pool,
        thumbnail_url=normalize_image_url(
            next(
                (p.raw_link.list_thumbnail for p in profiles if p.raw_link.list_thumbnail),
                images[0] if images else "",
            ),
            base_url,
        )
        or (images[0] if images else ""),
        source_profiles=[p.source for p in profiles],
    )
