"""Orchestrate discovery and profile scraping."""

import json
import time
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from crawler.checkpoint import CrawlProvinceState, CrawlQueue
from crawler.fetch import DEFAULT_DELAY, fetch_url
from crawler.images import download_image
from crawler.parsers import listing_url, parse_listing, parse_profile
from crawler.utils import normalize_province_code
from schema import PhoneType, Platform, Salon, SalonImage, SalonPhone, SalonSocialLink

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
MEDIA_DIR = ROOT / "media"


def load_config() -> dict:
    with open(CONFIG_DIR / "provinces.json", encoding="utf-8") as f:
        return json.load(f)


def discover_province(
    session: Session,
    province: dict,
    category_slug: str,
    max_per_province: int,
    delay: float = DEFAULT_DELAY,
) -> int:
    code = province["code"]
    state = session.get(CrawlProvinceState, code)
    if state and state.status == "done":
        return state.salon_count

    if not state:
        state = CrawlProvinceState(province_code=code, status="pending", salon_count=0)
        session.add(state)

    existing_count = session.query(CrawlQueue).filter_by(province_code=code).count()
    if existing_count >= max_per_province:
        state.status = "done"
        state.salon_count = existing_count
        session.commit()
        return existing_count

    added = 0
    for city_slug in province["cities"]:
        page = 1
        while added + existing_count < max_per_province:
            url = listing_url(city_slug, category_slug, page)
            try:
                html = fetch_url(url)
            except RuntimeError:
                break

            items = parse_listing(html)
            if not items:
                break

            for item in items:
                if added + existing_count >= max_per_province:
                    break
                exists = session.query(CrawlQueue).filter_by(slug=item.slug).first()
                if exists:
                    continue
                queue_item = CrawlQueue(
                    source_id=item.slug,
                    slug=item.slug,
                    profile_url=item.profile_url,
                    province_code=code,
                    city_slug=city_slug,
                    list_name=item.name,
                    status="pending",
                )
                session.add(queue_item)
                added += 1
                session.commit()

            if 'rel="next"' not in html:
                break
            page += 1
            time.sleep(delay)

        if added + existing_count >= max_per_province:
            break

    total = session.query(CrawlQueue).filter_by(province_code=code).count()
    state.status = "discovered" if total < max_per_province else "done"
    state.salon_count = total
    session.commit()
    return total


def _phone_type(number: str) -> PhoneType:
    digits = number.replace("+98", "0").replace(" ", "")
    if digits.startswith("09") or digits.startswith("9"):
        return PhoneType.mobile
    return PhoneType.landline


def save_profile_to_db(session: Session, profile, province_code: str, city_slug: str) -> Salon:
    salon = session.query(Salon).filter_by(source_id=profile.source_id).first()
    if not salon:
        salon = session.query(Salon).filter_by(slug=profile.slug).first()

    if salon:
        salon.source_id = profile.source_id
        salon.slug = profile.slug
        salon.name = profile.name
        salon.city = city_slug
        salon.manager_name = profile.manager_name
        salon.address = profile.address
        salon.lat = profile.lat
        salon.lng = profile.lng
        salon.rating_value = profile.rating_value
        salon.rating_count = profile.rating_count
        salon.description = profile.description
        salon.updated_at = datetime.utcnow()
        session.query(SalonPhone).filter_by(salon_id=salon.id).delete()
        session.query(SalonSocialLink).filter_by(salon_id=salon.id).delete()
        session.query(SalonImage).filter_by(salon_id=salon.id).delete()
    else:
        salon = Salon(
            source_id=profile.source_id,
            slug=profile.slug,
            name=profile.name,
            city=city_slug,
            manager_name=profile.manager_name,
            address=profile.address,
            lat=profile.lat,
            lng=profile.lng,
            rating_value=profile.rating_value,
            rating_count=profile.rating_count,
            description=profile.description,
        )
        session.add(salon)
        session.flush()

    for phone in profile.phones[:5]:
        session.add(SalonPhone(
            salon_id=salon.id,
            phone_number=phone,
            phone_type=_phone_type(phone),
        ))

    for key, url in profile.social_links.items():
        try:
            platform = Platform[key]
        except KeyError:
            continue
        session.add(SalonSocialLink(salon_id=salon.id, platform=platform, url=url))

    if profile.logo_url:
        session.add(SalonImage(
            salon_id=salon.id,
            image_id=f"{profile.source_id}-logo",
            url_original=profile.logo_url,
            sort_order=0,
        ))

    for idx, img in enumerate(profile.images[:6], start=1):
        session.add(SalonImage(
            salon_id=salon.id,
            image_id=img.image_id,
            caption=img.caption,
            url_original=img.url_original,
            url_gallery=img.url_gallery,
            sort_order=idx,
        ))

    session.commit()
    return salon


def download_salon_images(session: Session, profile) -> dict[str, str]:
    dest = MEDIA_DIR / profile.source_id
    mapping: dict[str, str] = {}

    if profile.logo_url:
        path, _, _ = download_image(profile.logo_url, dest, "logo", session)
        mapping[profile.logo_url] = path

    for idx, img in enumerate(profile.images[:6], start=1):
        path, _, _ = download_image(img.url_original, dest, f"gallery-{idx:02d}", session)
        mapping[img.url_original] = path

    return mapping


def scrape_profile(session: Session, job: CrawlQueue, delay: float = DEFAULT_DELAY) -> None:
    try:
        html = fetch_url(job.profile_url)
        profile = parse_profile(html, job.profile_url)

        if job.source_id != profile.source_id:
            conflict = session.query(CrawlQueue).filter_by(source_id=profile.source_id).first()
            if conflict and conflict.id != job.id:
                job.status = "failed"
                job.error = f"duplicate source_id {profile.source_id}"
                session.commit()
                return
            job.source_id = profile.source_id

        download_salon_images(session, profile)
        save_profile_to_db(session, profile, job.province_code, job.city_slug)

        job.status = "scraped"
        job.scraped_at = datetime.utcnow()
        job.error = None
        session.commit()
    except Exception as exc:
        job.retries += 1
        job.error = str(exc)
        job.status = "failed" if job.retries >= 3 else "pending"
        session.commit()
        raise
    finally:
        time.sleep(delay)


def run_discovery(session: Session, province_code: str | None = None, delay: float = DEFAULT_DELAY):
    config = load_config()
    max_per = config["max_per_province"]
    category = config["category_slug"]
    provinces = config["provinces"]
    province_code = normalize_province_code(province_code)
    if province_code:
        provinces = [p for p in provinces if p["code"] == province_code]
        if not provinces:
            print(f"  Unknown province code: {province_code}")
            return

    for province in provinces:
        count = discover_province(session, province, category, max_per, delay)
        print(f"  [{province['code']}] {province['name']}: {count} salons queued")


def run_scrape(
    session: Session,
    province_code: str | None = None,
    retry_failed: bool = False,
    delay: float = DEFAULT_DELAY,
):
    province_code = normalize_province_code(province_code)
    query = session.query(CrawlQueue)
    if province_code:
        query = query.filter_by(province_code=province_code)
    if retry_failed:
        query = query.filter(CrawlQueue.status.in_(["pending", "failed"]))
    else:
        query = query.filter_by(status="pending")

    jobs = query.order_by(CrawlQueue.id).all()
    total = len(jobs)
    if total == 0:
        hint = f" for province {province_code}" if province_code else ""
        print(f"  No pending jobs{hint}. Run --phase discover first.")
        return
    for i, job in enumerate(jobs, 1):
        print(f"  [{i}/{total}] scraping {job.slug} ({job.province_code})...", flush=True)
        try:
            scrape_profile(session, job, delay)
        except Exception as exc:
            print(f"    ERROR: {exc}")
