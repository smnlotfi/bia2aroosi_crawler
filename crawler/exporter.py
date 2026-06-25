"""Export scraped salons to Django fixture JSON."""

import json
import re
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session, joinedload

from crawler.checkpoint import CrawlQueue, ImageDownload
from crawler.images import mime_for_path
from schema import PhoneType, Platform, Salon

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
OUTPUT_DIR = ROOT / "output"
CATEGORIES_PATH = CONFIG_DIR / "categories.json"
NOW = "2026-06-23T12:00:00Z"

MODELS_WITHOUT_SOFT_DELETE = frozenset({
    "accounts.user",
    "accounts.profile",
})

MODEL_ALLOWED_FIELDS: dict[str, frozenset[str]] = {
    "accounts.user": frozenset({
        "public_id", "password", "last_login", "email", "phone",
        "is_supplier", "is_onboarding", "avatar",
        "is_active", "is_staff", "is_superuser",
        "created_at", "updated_at", "groups", "user_permissions",
    }),
    "accounts.profile": frozenset({
        "user", "full_name", "province_code", "city_code", "is_complete",
    }),
    "catalog.servicecategory": frozenset({
        "public_id", "created_at", "updated_at", "deleted_at",
        "name", "slug", "parent", "sort_order", "is_active",
    }),
    "files.file": frozenset({
        "public_id", "created_at", "updated_at", "deleted_at",
        "storage_key", "original_name", "mime_type", "size_bytes",
        "checksum", "purpose", "uploaded_by",
    }),
    "suppliers.supplier": frozenset({
        "public_id", "created_at", "updated_at", "deleted_at",
        "user", "slug", "display_name", "bio",
        "cover_image", "logo", "address_line",
        "province_code", "city_code", "latitude", "longitude",
        "service_radius_km", "timezone",
        "is_published", "is_verified",
        "instagram_url", "telegram_url", "whatsapp_url", "website_url",
    }),
    "suppliers.supplierphone": frozenset({
        "public_id", "created_at", "updated_at", "deleted_at",
        "supplier", "phone", "label", "sort_order",
    }),
    "suppliers.supplierpersonnel": frozenset({
        "public_id", "created_at", "updated_at", "deleted_at",
        "supplier", "name", "family_name", "position",
    }),
    "suppliers.suppliergalleryitem": frozenset({
        "public_id", "created_at", "updated_at", "deleted_at",
        "supplier", "image", "caption", "sort_order",
    }),
    "catalog.service": frozenset({
        "public_id", "created_at", "updated_at", "deleted_at",
        "supplier", "category", "name", "slug", "description",
        "price", "duration_minutes", "is_active", "image", "personnel",
    }),
    "scheduling.weeklyday": frozenset({
        "public_id", "created_at", "updated_at", "deleted_at",
        "supplier", "weekday", "is_enabled",
    }),
    "scheduling.weeklyinterval": frozenset({
        "public_id", "created_at", "updated_at", "deleted_at",
        "supplier", "weekday", "start_time", "end_time",
    }),
    "scheduling.dateclosure": frozenset({
        "public_id", "created_at", "updated_at", "deleted_at",
        "supplier", "date", "reason",
    }),
}

FK_FIELDS: dict[str, frozenset[str]] = {
    "accounts.profile": frozenset({"user"}),
    "suppliers.supplier": frozenset({"user", "cover_image", "logo"}),
    "suppliers.supplierphone": frozenset({"supplier"}),
    "suppliers.supplierpersonnel": frozenset({"supplier"}),
    "suppliers.suppliergalleryitem": frozenset({"supplier", "image"}),
    "catalog.service": frozenset({"supplier", "category", "image", "personnel"}),
    "scheduling.weeklyday": frozenset({"supplier"}),
    "scheduling.weeklyinterval": frozenset({"supplier"}),
    "scheduling.dateclosure": frozenset({"supplier"}),
    "files.file": frozenset({"uploaded_by"}),
    "catalog.servicecategory": frozenset({"parent"}),
    "accounts.user": frozenset({"avatar"}),
}

# Max lengths aligned with Booking Django models
FIELD_LIMITS: dict[str, dict[str, int]] = {
    "accounts.user": {"phone": 20, "email": 254},
    "accounts.profile": {"full_name": 255, "province_code": 2, "city_code": 10},
    "suppliers.supplier": {
        "slug": 80,
        "display_name": 255,
        "address_line": 255,
        "province_code": 2,
        "city_code": 10,
        "timezone": 63,
    },
    "suppliers.supplierphone": {"phone": 20, "label": 64},
    "suppliers.supplierpersonnel": {"name": 120, "family_name": 120, "position": 120},
    "suppliers.suppliergalleryitem": {"caption": 255},
    "catalog.service": {"name": 200, "slug": 100},
}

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
    "supplierphone": 950001,
    "suppliergalleryitem": 951001,
}


def _public_id(namespace: str, key: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"bia2aroosi:{namespace}:{key}"))


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _truncate(text: str | None, limit: int) -> str:
    if not text:
        return ""
    return _normalize_ws(text)[:limit]


def _supplier_slug(salon_slug: str, city_slug: str, source_id: str) -> str:
    base = f"{salon_slug}-{city_slug}".strip("-")
    if len(base) <= FIELD_LIMITS["suppliers.supplier"]["slug"]:
        return base
    suffix = source_id[-10:]
    head = base[: FIELD_LIMITS["suppliers.supplier"]["slug"] - len(suffix) - 1]
    return f"{head}-{suffix}"[: FIELD_LIMITS["suppliers.supplier"]["slug"]]


def _export_address(address: str | None) -> str:
    if not address:
        return ""
    cleaned = _normalize_ws(address)
    if len(cleaned) > 120 and (
        "بیاتو" in cleaned or "می توانید" in cleaned or "بیاتوعروسی" in cleaned
    ):
        return ""
    return cleaned[: FIELD_LIMITS["suppliers.supplier"]["address_line"]]


def _apply_field_limits(model: str, fields: dict) -> dict:
    limits = FIELD_LIMITS.get(model)
    if not limits:
        return fields
    for key, limit in limits.items():
        if key in fields and isinstance(fields[key], str):
            fields[key] = fields[key][:limit]
    return fields


def _base_fields(namespace: str, key: str) -> dict:
    return {
        "public_id": _public_id(namespace, key),
        "created_at": NOW,
        "updated_at": NOW,
        "deleted_at": None,
    }


def _user_timestamps() -> dict:
    return {"created_at": NOW, "updated_at": NOW}


def serialize_record(model: str, pk: int, fields: dict) -> dict:
    fields = _apply_field_limits(model, dict(fields))
    allowed = MODEL_ALLOWED_FIELDS.get(model)
    if allowed:
        fields = {k: v for k, v in fields.items() if k in allowed}
    if model in MODELS_WITHOUT_SOFT_DELETE:
        fields.pop("deleted_at", None)
    if model == "accounts.user":
        fields.setdefault("groups", [])
        fields.setdefault("user_permissions", [])
    return {"model": model, "pk": pk, "fields": fields}


def validate_fixture(records: list[dict]) -> list[str]:
    errors: list[str] = []
    pks_by_model: dict[str, set[int]] = {}
    user_phones: dict[str, int] = {}
    supplier_slugs: dict[str, int] = {}

    for rec in records:
        model = rec["model"]
        pk = rec["pk"]
        fields = rec["fields"]
        pks_by_model.setdefault(model, set()).add(pk)

        if model == "accounts.user":
            if "deleted_at" in fields:
                errors.append(f"accounts.user pk={pk}: must not include deleted_at")
            if "groups" not in fields:
                errors.append(f"accounts.user pk={pk}: missing groups")
            if "user_permissions" not in fields:
                errors.append(f"accounts.user pk={pk}: missing user_permissions")
            user_phone = fields.get("phone")
            if user_phone:
                if user_phone in user_phones:
                    errors.append(
                        f"accounts.user pk={pk}: duplicate phone {user_phone} "
                        f"(also used by pk={user_phones[user_phone]})"
                    )
                else:
                    user_phones[user_phone] = pk

        if model == "suppliers.supplier":
            slug = fields.get("slug")
            if slug:
                if slug in supplier_slugs:
                    errors.append(
                        f"suppliers.supplier pk={pk}: duplicate slug {slug!r} "
                        f"(also used by pk={supplier_slugs[slug]})"
                    )
                else:
                    supplier_slugs[slug] = pk

        if model == "accounts.profile":
            for bad in ("public_id", "created_at", "updated_at", "deleted_at"):
                if bad in fields:
                    errors.append(f"accounts.profile pk={pk}: must not include {bad}")

        allowed = MODEL_ALLOWED_FIELDS.get(model)
        if allowed:
            unknown = set(fields) - allowed
            if unknown:
                errors.append(f"{model} pk={pk}: unknown fields {sorted(unknown)}")

        limits = FIELD_LIMITS.get(model)
        if limits:
            for key, limit in limits.items():
                value = fields.get(key)
                if isinstance(value, str) and len(value) > limit:
                    errors.append(
                        f"{model} pk={pk}: {key} length {len(value)} exceeds {limit}"
                    )

    for rec in records:
        model = rec["model"]
        fields = rec["fields"]
        for fk_field in FK_FIELDS.get(model, ()):
            ref = fields.get(fk_field)
            if ref is None:
                continue
            if fk_field == "category":
                target_model = "catalog.servicecategory"
            elif fk_field in ("cover_image", "logo", "avatar", "image"):
                target_model = "files.file"
            elif fk_field == "user":
                target_model = "accounts.user"
            elif fk_field == "supplier":
                target_model = "suppliers.supplier"
            elif fk_field == "personnel":
                target_model = "suppliers.supplierpersonnel"
            elif fk_field == "uploaded_by":
                target_model = "accounts.user"
            elif fk_field == "parent":
                target_model = "catalog.servicecategory"
            else:
                continue
            if ref not in pks_by_model.get(target_model, set()):
                errors.append(
                    f"{model} pk={rec['pk']}: {fk_field}={ref} "
                    f"not found in {target_model}"
                )

    return errors


def _load_templates() -> dict:
    with open(CONFIG_DIR / "service_templates.json", encoding="utf-8") as f:
        return json.load(f)


def _load_categories() -> list[dict]:
    with open(CATEGORIES_PATH, encoding="utf-8") as f:
        return json.load(f)


def _next_pk(counter: str) -> int:
    pk = PK[counter]
    PK[counter] += 1
    return pk


def _reset_pk_counters() -> None:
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
        "supplierphone": 950001,
        "suppliergalleryitem": 951001,
    }


def _storage_key(local_path: str, purpose: str, idx: int) -> str:
    p = Path(local_path)
    ext = p.suffix or ".jpg"
    month = datetime.utcnow().strftime("%Y/%m")
    names = {
        "avatar": f"avatar-{idx:04d}{ext}",
        "supplier_cover": f"cover-{idx:04d}{ext}",
        "supplier_logo": f"logo-{idx:04d}{ext}",
        "supplier_gallery": f"gallery-{idx:04d}{ext}",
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
    return serialize_record("files.file", pk, {
        **_base_fields("file", f"{pk}:{url}"),
        "storage_key": storage_key,
        "original_name": Path(storage_key).name,
        "mime_type": mime_for_path(rec.local_path),
        "size_bytes": size,
        "checksum": rec.checksum or "",
        "purpose": purpose,
        "uploaded_by": uploaded_by,
    })


def _format_phone(phone: str, idx: int) -> str:
    digits = phone.replace(" ", "").replace("-", "")
    if digits.startswith("0"):
        return f"+98{digits[1:]}"
    if digits.startswith("9") and len(digits) == 10:
        return f"+98{digits}"
    if digits.startswith("+98"):
        return digits
    return f"+98912{idx:07d}"


def _primary_contact_phone(salon_phones, supplier_idx: int) -> str:
    if salon_phones:
        return _format_phone(salon_phones[0].phone_number, supplier_idx)
    return _format_phone("", supplier_idx)


def _unique_user_phone(
    contact_phone: str,
    source_id: str,
    supplier_idx: int,
    used: set[str],
) -> str:
    """accounts.User.phone is unique — keep supplier phones real, synthesize login phone on clash."""
    if contact_phone and contact_phone not in used:
        used.add(contact_phone)
        return contact_phone
    seed = int(re.sub(r"\D", "", source_id) or str(supplier_idx)) % 100_000_000
    for offset in range(1_000_000):
        candidate = f"+9891{(seed + offset) % 100_000_000:08d}"
        if candidate not in used:
            used.add(candidate)
            return candidate
    raise RuntimeError("could not allocate unique user phone")


def _city_code(province_code: str, counters: dict[str, int]) -> str:
    counters[province_code] = counters.get(province_code, 0) + 1
    return f"{province_code}-{counters[province_code]:03d}"


def _phone_label(phone_type: PhoneType) -> str:
    if phone_type == PhoneType.mobile:
        return "موبایل"
    return "ثابت"


def _split_name(full_name: str) -> tuple[str, str]:
    parts = full_name.strip().split()
    if len(parts) >= 2:
        return parts[0], " ".join(parts[1:])
    return full_name, ""


def _whatsapp_url(phone: str) -> str:
    digits = phone.replace(" ", "").replace("-", "")
    if digits.startswith("+"):
        digits = digits[1:]
    if digits.startswith("0"):
        digits = f"98{digits[1:]}"
    elif digits.startswith("9") and len(digits) == 10:
        digits = f"98{digits}"
    return f"https://wa.me/{digits}"


def _supplier_social_fields(social_links, primary_phone: str | None = None) -> dict[str, str]:
    field_map = {
        Platform.instagram: "instagram_url",
        Platform.telegram: "telegram_url",
        Platform.whatsapp: "whatsapp_url",
        Platform.website: "website_url",
    }
    fields = {
        field_map[link.platform]: link.url
        for link in social_links
        if link.platform in field_map
    }
    if "whatsapp_url" not in fields and primary_phone:
        fields["whatsapp_url"] = _whatsapp_url(primary_phone)
    return fields


def _gallery_caption(img, g_idx: int, defaults: list[str]) -> str:
    caption = (img.caption or "").strip()
    if caption:
        return _truncate(caption, FIELD_LIMITS["suppliers.suppliergalleryitem"]["caption"])
    return defaults[g_idx % len(defaults)]


def _cached_file_record(
    session: Session,
    url: str | None,
    purpose: str,
    uploaded_by: int,
    file_idx: int,
    cache: dict[str, dict],
) -> dict | None:
    if not url:
        return None
    if url not in cache:
        cache[url] = _make_file_record(session, url, purpose, uploaded_by, file_idx)
    return cache[url]


def _append_unique(records: list[dict], seen_pks: set[int], record: dict | None) -> None:
    if record and record["pk"] not in seen_pks:
        records.append(record)
        seen_pks.add(record["pk"])


def export_fixture(
    session: Session,
    output_path: Path | None = None,
    province_code: str | None = None,
    mark_exported: bool = True,
    include_exported: bool = False,
    include_files: bool = False,
    validate: bool = True,
) -> Path:
    if include_exported:
        _reset_pk_counters()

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
    gallery_captions = templates.get("gallery_captions", ["فضای داخلی"])
    export_dateclosure = templates.get("export_dateclosure", False)
    used_user_phones: set[str] = set()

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
        block: list[dict] = []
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

        avatar_pk = None
        cover_pk = None
        logo_pk = None
        file_cache: dict[str, dict] = {}
        seen_file_pks: set[int] = set()

        if include_files:
            avatar_file = _cached_file_record(
                session, avatar_url, "avatar", user_pk, supplier_idx, file_cache,
            )
            cover_file = _cached_file_record(
                session, cover_url, "supplier_cover", user_pk, supplier_idx, file_cache,
            )
            logo_file = _cached_file_record(
                session, logo_url, "supplier_logo", user_pk, supplier_idx, file_cache,
            )
            for f in (avatar_file, cover_file, logo_file):
                _append_unique(block, seen_file_pks, f)
            avatar_pk = avatar_file["pk"] if avatar_file else None
            cover_pk = cover_file["pk"] if cover_file else None
            logo_pk = logo_file["pk"] if logo_file else None

        contact_phone = _primary_contact_phone(salon.phones, supplier_idx)
        user_phone = _unique_user_phone(
            contact_phone, salon.source_id, supplier_idx, used_user_phones,
        )
        full_name = salon.manager_name or salon.name

        block.append(serialize_record("accounts.user", user_pk, {
            "public_id": _public_id("user", salon.source_id),
            "password": templates["default_password_hash"],
            "last_login": None,
            "email": f"salon{supplier_idx}@bia2aroosi-crawl.ir",
            "phone": user_phone,
            "is_supplier": True,
            "is_onboarding": False,
            "avatar": avatar_pk,
            "is_active": True,
            "is_staff": False,
            "is_superuser": False,
            **_user_timestamps(),
            "groups": [],
            "user_permissions": [],
        }))

        block.append(serialize_record("accounts.profile", profile_pk, {
            "user": user_pk,
            "full_name": _truncate(full_name, FIELD_LIMITS["accounts.profile"]["full_name"]),
            "province_code": job.province_code,
            "city_code": city_code,
            "is_complete": True,
        }))

        bio = salon.description or f"{salon.name} - سالن زیبایی و آرایش عروس"
        block.append(serialize_record("suppliers.supplier", supplier_pk, {
            **_base_fields("supplier", salon.source_id),
            "user": user_pk,
            "slug": _supplier_slug(salon.slug, job.city_slug, salon.source_id),
            "display_name": _truncate(salon.name, FIELD_LIMITS["suppliers.supplier"]["display_name"]),
            "bio": _truncate(bio, 5000),
            "cover_image": cover_pk,
            "address_line": _export_address(salon.address),
            "province_code": job.province_code,
            "city_code": city_code,
            "latitude": f"{salon.lat:.6f}" if salon.lat else None,
            "longitude": f"{salon.lng:.6f}" if salon.lng else None,
            "service_radius_km": 15,
            "timezone": "Asia/Tehran",
            "is_published": True,
            "is_verified": False,
            "logo": logo_pk,
            **_supplier_social_fields(salon.social_links, contact_phone),
        }))

        if salon.phones:
            for ph_idx, salon_phone in enumerate(salon.phones[:5]):
                ph_pk = _next_pk("supplierphone")
                block.append(serialize_record("suppliers.supplierphone", ph_pk, {
                    **_base_fields("supplierphone", f"{salon.source_id}:{ph_idx}"),
                    "supplier": supplier_pk,
                    "phone": _format_phone(salon_phone.phone_number, supplier_idx),
                    "label": _phone_label(salon_phone.phone_type),
                    "sort_order": ph_idx,
                }))
        else:
            ph_pk = _next_pk("supplierphone")
            block.append(serialize_record("suppliers.supplierphone", ph_pk, {
                **_base_fields("supplierphone", f"{salon.source_id}:0"),
                "supplier": supplier_pk,
                "phone": contact_phone,
                "label": "موبایل",
                "sort_order": 0,
            }))

        personnel_pks: list[int] = []
        first_names = templates["personnel_first_names"]
        family_names = templates["personnel_family_names"]
        positions = templates["personnel_positions"]
        if salon.manager_name:
            manager_first, manager_last = _split_name(salon.manager_name)
        else:
            manager_first = first_names[supplier_idx % len(first_names)]
            manager_last = family_names[supplier_idx % len(family_names)]
        personnel_defs = [
            (manager_first, manager_last, positions[0]),
            (
                first_names[(supplier_idx + 1) % len(first_names)],
                family_names[(supplier_idx + 1) % len(family_names)],
                positions[1 % len(positions)],
            ),
        ]
        for p_idx, (fn, ln, position) in enumerate(personnel_defs):
            p_pk = _next_pk("personnel")
            personnel_pks.append(p_pk)
            block.append(serialize_record("suppliers.supplierpersonnel", p_pk, {
                **_base_fields("personnel", f"{salon.source_id}:{p_idx}"),
                "supplier": supplier_pk,
                "name": fn,
                "family_name": ln,
                "position": position,
            }))

        if include_files:
            gallery_images = [
                img for img in salon.images
                if img.image_id and "logo" not in img.image_id
            ]
            for g_idx, img in enumerate(gallery_images[:6]):
                gallery_file = _cached_file_record(
                    session,
                    img.url_original,
                    "supplier_gallery",
                    user_pk,
                    supplier_idx * 100 + g_idx,
                    file_cache,
                )
                if not gallery_file:
                    continue
                _append_unique(block, seen_file_pks, gallery_file)
                gi_pk = _next_pk("suppliergalleryitem")
                block.append(serialize_record("suppliers.suppliergalleryitem", gi_pk, {
                    **_base_fields("galleryitem", f"{salon.source_id}:{g_idx}"),
                    "supplier": supplier_pk,
                    "image": gallery_file["pk"],
                    "caption": _gallery_caption(img, g_idx, gallery_captions),
                    "sort_order": g_idx,
                }))

        for s_idx, svc in enumerate(templates["services"]):
            svc_pk = _next_pk("service")
            svc_image_pk = None
            if include_files:
                img_url = image_urls[s_idx % len(image_urls)] if image_urls else cover_url
                svc_file = _cached_file_record(
                    session,
                    img_url,
                    "service_image",
                    user_pk,
                    supplier_idx * 10 + s_idx,
                    file_cache,
                )
                _append_unique(block, seen_file_pks, svc_file)
                svc_image_pk = svc_file["pk"] if svc_file else None
            block.append(serialize_record("catalog.service", svc_pk, {
                **_base_fields("service", f"{salon.source_id}:{svc['slug']}"),
                "supplier": supplier_pk,
                "category": svc["category"],
                "name": svc["name"],
                "slug": svc["slug"],
                "description": svc["description_template"].format(salon_name=salon.name),
                "price": svc["price"],
                "duration_minutes": svc["duration_minutes"],
                "is_active": True,
                "image": svc_image_pk,
                "personnel": personnel_pks[s_idx % len(personnel_pks)],
            }))

        for weekday in sched["enabled_weekdays"]:
            wd_pk = _next_pk("weeklyday")
            block.append(serialize_record("scheduling.weeklyday", wd_pk, {
                **_base_fields("weeklyday", f"{salon.source_id}:{weekday}"),
                "supplier": supplier_pk,
                "weekday": weekday,
                "is_enabled": True,
            }))
            wi_pk = _next_pk("weeklyinterval")
            block.append(serialize_record("scheduling.weeklyinterval", wi_pk, {
                **_base_fields("weeklyinterval", f"{salon.source_id}:{weekday}"),
                "supplier": supplier_pk,
                "weekday": weekday,
                "start_time": sched["start_time"],
                "end_time": sched["end_time"],
            }))

        if export_dateclosure:
            closure_date = (
                datetime.utcnow() + timedelta(days=30 + supplier_idx)
            ).strftime("%Y-%m-%d")
            dc_pk = _next_pk("dateclosure")
            block.append(serialize_record("scheduling.dateclosure", dc_pk, {
                **_base_fields("dateclosure", salon.source_id),
                "supplier": supplier_pk,
                "date": closure_date,
                "reason": sched["closure_reason"],
            }))

        records.extend(block)

        if mark_exported:
            job.status = "exported"
    session.commit()

    if validate:
        errors = validate_fixture(records)
        if errors:
            raise ValueError(
                "Fixture validation failed:\n" + "\n".join(f"  - {e}" for e in errors[:20])
            )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out = output_path or OUTPUT_DIR / "suppliers_crawled.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)
    print(f"Exported {supplier_idx} suppliers, {len(records)} total records -> {out}")
    return out
