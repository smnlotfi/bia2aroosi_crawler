"""Export scraped salons to Django fixture JSON."""

import json
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session, joinedload

from crawler.checkpoint import CrawlQueue, ImageDownload
from crawler.images import mime_for_path
from schema import Salon

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
OUTPUT_DIR = ROOT / "output"
SEED_PATH = ROOT / "suppliers_seed.json"
NOW = "2026-06-23T12:00:00Z"

# PK ranges for crawled data (avoid collision with seed)
PK = {
    "user": 110001,
    "profile": 310001,
    "file": 210001,
    "supplier": 410001,
    "personnel": 710001,
    "service": 610001,
    "weeklyday": 720001,
    "weeklyinterval": 820001,
    "dateoverride": 920001,
    "dateoverrideinterval": 930001,
    "dateclosure": 940001,
}


def _public_id(namespace: str, key: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"bia2aroosi:{namespace}:{key}"))


def _ts() -> dict:
    return {"created_at": NOW, "updated_at": NOW, "deleted_at": None}


def _load_templates() -> dict:
    with open(CONFIG_DIR / "service_templates.json", encoding="utf-8") as f:
        return json.load(f)


def _load_categories() -> list[dict]:
    with open(SEED_PATH, encoding="utf-8") as f:
        data = json.load(f)
    return [x for x in data if x["model"] == "catalog.servicecategory"]


def _next_pk(counter: str) -> int:
    pk = PK[counter]
    PK[counter] += 1
    return pk


def _storage_key(local_path: str, purpose: str, idx: int) -> str:
    p = Path(local_path)
    ext = p.suffix or ".jpg"
    month = datetime.utcnow().strftime("%Y/%m")
    names = {
        "avatar": f"avatar-{idx:04d}{ext}",
        "supplier_cover": f"cover-{idx:04d}{ext}",
        "supplier_logo": f"logo-{idx:04d}{ext}",
        "service_image": f"service-{idx:04d}{ext}",
    }
    return f"uploads/{month}/{names.get(purpose, p.name)}"


def _find_image_record(session: Session, url: str) -> ImageDownload | None:
    return session.query(ImageDownload).filter_by(url=url).first()


def _make_file_record(
    session: Session,
    url: str,
    purpose: str,
    uploaded_by: int,
    file_idx: int,
) -> dict | None:
    rec = _find_image_record(session, url)
    if not rec:
        return None
    path = Path(rec.local_path)
    if not path.exists():
        return None
    size = path.stat().st_size
    pk = _next_pk("file")
    storage_key = _storage_key(rec.local_path, purpose, file_idx)
    dest = ROOT / "media" / storage_key
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        dest.write_bytes(path.read_bytes())
    return {
        "model": "files.file",
        "pk": pk,
        "fields": {
            "public_id": _public_id("file", f"{pk}:{url}"),
            **_ts(),
            "storage_key": storage_key,
            "original_name": Path(storage_key).name,
            "mime_type": mime_for_path(rec.local_path),
            "size_bytes": size,
            "checksum": rec.checksum or "",
            "purpose": purpose,
            "uploaded_by": uploaded_by,
        },
    }


def _format_phone(phone: str, idx: int) -> str:
    digits = phone.replace(" ", "").replace("-", "")
    if digits.startswith("0"):
        return f"+98{digits[1:]}"
    if digits.startswith("9") and len(digits) == 10:
        return f"+98{digits}"
    if digits.startswith("+98"):
        return digits
    return f"+98912{idx:07d}"


def _city_code(province_code: str, counters: dict[str, int]) -> str:
    counters[province_code] = counters.get(province_code, 0) + 1
    return f"{province_code}-{counters[province_code]:03d}"


def export_fixture(
    session: Session,
    output_path: Path | None = None,
    province_code: str | None = None,
    mark_exported: bool = True,
    include_exported: bool = False,
) -> Path:
    if include_exported:
        global PK
        PK = {
            "user": 110001,
            "profile": 310001,
            "file": 210001,
            "supplier": 410001,
            "personnel": 710001,
            "service": 610001,
            "weeklyday": 720001,
            "weeklyinterval": 820001,
            "dateoverride": 920001,
            "dateoverrideinterval": 930001,
            "dateclosure": 940001,
        }
    templates = _load_templates()
    records: list[dict] = _load_categories()

    query = session.query(CrawlQueue)
    if include_exported:
        query = query.filter(CrawlQueue.status.in_(["scraped", "exported"]))
    else:
        query = query.filter_by(status="scraped")
    if province_code:
        query = query.filter_by(province_code=province_code)
    jobs = query.order_by(CrawlQueue.province_code, CrawlQueue.id).all()

    city_counters: dict[str, int] = {}
    supplier_idx = 0
    sched = templates["scheduling"]

    for job in jobs:
        salon = (
            session.query(Salon)
            .options(
                joinedload(Salon.phones),
                joinedload(Salon.images),
                joinedload(Salon.social_links),
            )
            .filter_by(source_id=job.source_id)
            .first()
        )
        if not salon:
            continue

        supplier_idx += 1
        user_pk = _next_pk("user")
        profile_pk = _next_pk("profile")
        supplier_pk = _next_pk("supplier")
        city_code = _city_code(job.province_code, city_counters)

        image_urls = [
            img.url_original for img in salon.images
            if img.image_id and "logo" not in img.image_id
        ]
        logo_url = next(
            (img.url_original for img in salon.images if img.image_id and "logo" in img.image_id),
            None,
        )

        avatar_url = image_urls[0] if image_urls else logo_url
        cover_url = image_urls[0] if image_urls else logo_url

        avatar_file = _make_file_record(session, avatar_url, "avatar", user_pk, supplier_idx) if avatar_url else None
        cover_file = _make_file_record(session, cover_url, "supplier_cover", user_pk, supplier_idx) if cover_url else None
        logo_file = _make_file_record(session, logo_url, "supplier_logo", user_pk, supplier_idx) if logo_url else None

        file_records = [f for f in [avatar_file, cover_file, logo_file] if f]
        records.extend(file_records)

        avatar_pk = avatar_file["pk"] if avatar_file else None
        cover_pk = cover_file["pk"] if cover_file else None
        logo_pk = logo_file["pk"] if logo_file else None

        phone = _format_phone(salon.phones[0].phone_number if salon.phones else "", supplier_idx)
        full_name = salon.manager_name or salon.name

        records.append({
            "model": "accounts.user",
            "pk": user_pk,
            "fields": {
                "public_id": _public_id("user", salon.source_id),
                "password": templates["default_password_hash"],
                "last_login": None,
                "email": f"salon{supplier_idx}@bia2aroosi-crawl.ir",
                "phone": phone,
                "is_supplier": True,
                "is_onboarding": False,
                "avatar": avatar_pk,
                "is_active": True,
                "is_staff": False,
                "is_superuser": False,
                **_ts(),
                "groups": [],
                "user_permissions": [],
            },
        })

        records.append({
            "model": "accounts.profile",
            "pk": profile_pk,
            "fields": {
                "user": user_pk,
                "full_name": full_name,
                "province_code": job.province_code,
                "city_code": city_code,
                "is_complete": True,
            },
        })

        bio = salon.description or f"{salon.name} - سالن زیبایی و آرایش عروس"
        records.append({
            "model": "suppliers.supplier",
            "pk": supplier_pk,
            "fields": {
                "public_id": _public_id("supplier", salon.source_id),
                **_ts(),
                "user": user_pk,
                "slug": f"{salon.slug}-{job.city_slug}",
                "display_name": salon.name,
                "bio": bio[:1000],
                "cover_image": cover_pk,
                "address_line": (salon.address or "")[:500],
                "province_code": job.province_code,
                "city_code": city_code,
                "latitude": f"{salon.lat:.6f}" if salon.lat else None,
                "longitude": f"{salon.lng:.6f}" if salon.lng else None,
                "service_radius_km": 15,
                "timezone": "Asia/Tehran",
                "is_published": True,
                "is_verified": False,
                "logo": logo_pk,
            },
        })

        personnel_pks = []
        first_names = templates["personnel_first_names"]
        family_names = templates["personnel_family_names"]
        positions = templates["personnel_positions"]
        for p_idx in range(2):
            p_pk = _next_pk("personnel")
            personnel_pks.append(p_pk)
            fn = first_names[(supplier_idx + p_idx) % len(first_names)]
            ln = family_names[(supplier_idx + p_idx) % len(family_names)]
            records.append({
                "model": "suppliers.supplierpersonnel",
                "pk": p_pk,
                "fields": {
                    "public_id": _public_id("personnel", f"{salon.source_id}:{p_idx}"),
                    **_ts(),
                    "supplier": supplier_pk,
                    "name": fn,
                    "family_name": ln,
                    "position": positions[p_idx % len(positions)],
                },
            })

        for s_idx, svc in enumerate(templates["services"]):
            svc_pk = _next_pk("service")
            img_url = image_urls[s_idx % len(image_urls)] if image_urls else cover_url
            svc_file = _make_file_record(session, img_url, "service_image", user_pk, supplier_idx * 10 + s_idx) if img_url else None
            if svc_file:
                records.append(svc_file)
            records.append({
                "model": "catalog.service",
                "pk": svc_pk,
                "fields": {
                    "public_id": _public_id("service", f"{salon.source_id}:{svc['slug']}"),
                    **_ts(),
                    "supplier": supplier_pk,
                    "category": svc["category"],
                    "name": svc["name"],
                    "slug": svc["slug"],
                    "description": svc["description_template"].format(salon_name=salon.name),
                    "price": svc["price"],
                    "duration_minutes": svc["duration_minutes"],
                    "is_active": True,
                    "image": svc_file["pk"] if svc_file else None,
                    "personnel": personnel_pks[s_idx % len(personnel_pks)],
                },
            })

        for weekday in sched["enabled_weekdays"]:
            wd_pk = _next_pk("weeklyday")
            records.append({
                "model": "scheduling.weeklyday",
                "pk": wd_pk,
                "fields": {
                    "public_id": _public_id("weeklyday", f"{salon.source_id}:{weekday}"),
                    **_ts(),
                    "supplier": supplier_pk,
                    "weekday": weekday,
                    "is_enabled": True,
                },
            })
            wi_pk = _next_pk("weeklyinterval")
            records.append({
                "model": "scheduling.weeklyinterval",
                "pk": wi_pk,
                "fields": {
                    "public_id": _public_id("weeklyinterval", f"{salon.source_id}:{weekday}"),
                    **_ts(),
                    "supplier": supplier_pk,
                    "weekday": weekday,
                    "start_time": sched["start_time"],
                    "end_time": sched["end_time"],
                },
            })

        closure_date = (datetime.utcnow() + timedelta(days=30 + supplier_idx)).strftime("%Y-%m-%d")
        dc_pk = _next_pk("dateclosure")
        records.append({
            "model": "scheduling.dateclosure",
            "pk": dc_pk,
            "fields": {
                "public_id": _public_id("dateclosure", salon.source_id),
                **_ts(),
                "supplier": supplier_pk,
                "date": closure_date,
                "reason": sched["closure_reason"],
            },
        })

        if mark_exported:
            job.status = "exported"
    session.commit()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out = output_path or OUTPUT_DIR / "suppliers_crawled.json"
    with open(out, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)
    print(f"Exported {supplier_idx} suppliers, {len(records)} total records -> {out}")
    return out
