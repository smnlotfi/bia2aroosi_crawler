from decimal import Decimal

from apps.export.canonical import CanonicalSupplier
from apps.export.fixture.pk_allocator import (
    SEED_PASSWORD,
    SupplierPks,
    new_public_id,
    now_iso,
)
from apps.export.images.downloader import DownloadedImage
from apps.export.images.roles import assign_image_roles
from apps.export.mappers.services import DEFAULT_SERVICE_PRICE


def service_category_fixtures() -> list[dict]:
    categories = [
        (50001, "خدمات مو", "khadamat-mo", 1),
        (50002, "میکاپ و گریم", "makeup-greem", 2),
        (50003, "ناخن", "nakhon", 3),
        (50004, "ابرو و مژه", "abro-o-moze", 4),
    ]
    ts = now_iso()
    records = []
    for pk, name, slug, sort_order in categories:
        records.append(
            {
                "model": "catalog.servicecategory",
                "pk": pk,
                "fields": {
                    "public_id": new_public_id(),
                    "created_at": ts,
                    "updated_at": ts,
                    "deleted_at": None,
                    "name": name,
                    "slug": slug,
                    "parent": None,
                    "sort_order": sort_order,
                    "is_active": True,
                },
            }
        )
    return records


def _file_record(pk: int, downloaded: DownloadedImage) -> dict:
    ts = now_iso()
    return {
        "model": "files.file",
        "pk": pk,
        "fields": {
            "public_id": new_public_id(),
            "created_at": ts,
            "updated_at": ts,
            "deleted_at": None,
            "storage_key": downloaded.storage_key,
            "original_name": downloaded.original_name,
            "mime_type": downloaded.mime_type,
            "size_bytes": downloaded.size_bytes,
            "checksum": downloaded.checksum,
            "purpose": downloaded.purpose,
            "uploaded_by": None,
        },
    }


def _decimal_str(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return str(value)


def _register_file(
    records: list[dict],
    url_to_pk: dict[str, int],
    url: str,
    pk: int,
    downloaded: DownloadedImage,
    purpose: str,
) -> int:
    """Create one files.file row per URL; reuse PK when roles share the same image."""
    if url in url_to_pk:
        return url_to_pk[url]
    dl = DownloadedImage(
        url=downloaded.url,
        storage_key=downloaded.storage_key,
        absolute_path=downloaded.absolute_path,
        original_name=downloaded.original_name,
        mime_type=downloaded.mime_type,
        size_bytes=downloaded.size_bytes,
        checksum=downloaded.checksum,
        purpose=purpose,
    )
    records.append(_file_record(pk, dl))
    url_to_pk[url] = pk
    return pk


def build_supplier_fixtures(
    canonical: CanonicalSupplier,
    pks: SupplierPks,
    downloaded_images: dict[str, DownloadedImage],
    *,
    is_published: bool = False,
) -> list[dict]:
    records: list[dict] = []
    ts = now_iso()
    supplier_n = pks.user - 10000

    avatar_pk = None
    cover_pk = None
    logo_pk = None
    gallery_pairs: list[tuple[int, DownloadedImage]] = []
    url_to_pk: dict[str, int] = {}

    gallery_i = 0
    for assignment in assign_image_roles(canonical):
        downloaded = downloaded_images.get(assignment.url)
        if not downloaded:
            continue
        if assignment.purpose == "avatar":
            avatar_pk = _register_file(
                records, url_to_pk, assignment.url, pks.avatar_file, downloaded, assignment.purpose
            )
        elif assignment.purpose == "supplier_logo":
            logo_pk = _register_file(
                records, url_to_pk, assignment.url, pks.logo_file, downloaded, assignment.purpose
            )
        elif assignment.purpose == "supplier_cover":
            cover_pk = _register_file(
                records, url_to_pk, assignment.url, pks.cover_file, downloaded, assignment.purpose
            )
        else:
            gallery_i += 1
            file_pk = 20400 + (supplier_n * 100) + gallery_i
            file_pk = _register_file(
                records, url_to_pk, assignment.url, file_pk, downloaded, assignment.purpose
            )
            gallery_pairs.append((file_pk, downloaded))

    primary_phone = canonical.user_phone or canonical.phones[0]
    email = f"{canonical.slug}@import.local"

    records.append(
        {
            "model": "accounts.user",
            "pk": pks.user,
            "fields": {
                "public_id": new_public_id(),
                "password": SEED_PASSWORD,
                "last_login": None,
                "email": email,
                "phone": primary_phone,
                "is_supplier": True,
                "is_onboarding": False,
                "avatar": avatar_pk,
                "is_active": True,
                "is_staff": False,
                "is_superuser": False,
                "created_at": ts,
                "updated_at": ts,
                "groups": [],
                "user_permissions": [],
            },
        }
    )

    records.append(
        {
            "model": "accounts.profile",
            "pk": pks.profile,
            "fields": {
                "user": pks.user,
                "full_name": canonical.display_name,
                "province_code": canonical.province_code,
                "city_code": canonical.city_code,
                "is_complete": bool(
                    canonical.display_name
                    and canonical.province_code
                    and canonical.city_code
                ),
            },
        }
    )

    records.append(
        {
            "model": "suppliers.supplier",
            "pk": pks.supplier,
            "fields": {
                "public_id": new_public_id(),
                "created_at": ts,
                "updated_at": ts,
                "deleted_at": None,
                "user": pks.user,
                "slug": canonical.slug,
                "display_name": canonical.display_name,
                "bio": canonical.bio,
                "cover_image": cover_pk,
                "logo": logo_pk,
                "address_line": canonical.address_line,
                "province_code": canonical.province_code,
                "city_code": canonical.city_code,
                "latitude": _decimal_str(canonical.latitude),
                "longitude": _decimal_str(canonical.longitude),
                "service_radius_km": None,
                "timezone": "Asia/Tehran",
                "is_published": is_published,
                "is_verified": False,
                "instagram_url": canonical.instagram_url,
                "telegram_url": canonical.telegram_url,
                "whatsapp_url": canonical.whatsapp_url,
                "website_url": canonical.website_url,
                "average_rating": _decimal_str(canonical.average_rating),
                "rated_service_count": canonical.rated_service_count,
            },
        }
    )

    phone_labels = ["موبایل", "ثابت", "تماس ۳", "تماس ۴", "تماس ۵"]
    for i, phone in enumerate(canonical.phones):
        phone_pk = pks.phones[i] if i < len(pks.phones) else None
        if phone_pk is None:
            continue
        records.append(
            {
                "model": "suppliers.supplierphone",
                "pk": phone_pk,
                "fields": {
                    "public_id": new_public_id(),
                    "created_at": ts,
                    "updated_at": ts,
                    "deleted_at": None,
                    "supplier": pks.supplier,
                    "phone": phone,
                    "label": phone_labels[i] if i < len(phone_labels) else f"تماس {i + 1}",
                    "sort_order": i,
                },
            }
        )

    gallery_item_index = 0
    for sort_order, (file_pk, _) in enumerate(gallery_pairs):
        gallery_item_index += 1
        item_pk = 90000 + (supplier_n * 100) + gallery_item_index
        records.append(
            {
                "model": "suppliers.suppliergalleryitem",
                "pk": item_pk,
                "fields": {
                    "public_id": new_public_id(),
                    "created_at": ts,
                    "updated_at": ts,
                    "deleted_at": None,
                    "supplier": pks.supplier,
                    "image": file_pk,
                    "caption": "",
                    "sort_order": sort_order,
                },
            }
        )

    service_index = 0
    for service in canonical.services:
        service_index += 1
        service_pk = 60000 + (supplier_n * 100) + service_index
        image_pk = None
        image_url = service.get("image_url")
        if image_url and image_url in downloaded_images:
            image_pk = 20300 + (supplier_n * 100) + service_index
            image_pk = _register_file(
                records,
                url_to_pk,
                image_url,
                image_pk,
                downloaded_images[image_url],
                "service_image",
            )

        records.append(
            {
                "model": "catalog.service",
                "pk": service_pk,
                "fields": {
                    "public_id": new_public_id(),
                    "created_at": ts,
                    "updated_at": ts,
                    "deleted_at": None,
                    "supplier": pks.supplier,
                    "category": service["category_id"],
                    "name": service["name"],
                    "slug": service["slug"],
                    "description": service.get("description", ""),
                    "price": service.get("price") or DEFAULT_SERVICE_PRICE,
                    "duration_minutes": service.get("duration_minutes", 60),
                    "is_active": True,
                    "image": image_pk,
                    "personnel": None,
                    "average_rating": None,
                    "review_count": 0,
                },
            }
        )

    day_index = 0
    for day in canonical.schedule:
        day_index += 1
        day_pk = 71000 + (supplier_n * 10) + day_index
        records.append(
            {
                "model": "scheduling.weeklyday",
                "pk": day_pk,
                "fields": {
                    "public_id": new_public_id(),
                    "created_at": ts,
                    "updated_at": ts,
                    "deleted_at": None,
                    "supplier": pks.supplier,
                    "weekday": day["weekday"],
                    "is_enabled": day["is_enabled"],
                },
            }
        )
        for interval_i, interval in enumerate(day.get("intervals", []), start=1):
            interval_pk = 80000 + (supplier_n * 10) + day_index * 10 + interval_i
            records.append(
                {
                    "model": "scheduling.weeklyinterval",
                    "pk": interval_pk,
                    "fields": {
                        "public_id": new_public_id(),
                        "created_at": ts,
                        "updated_at": ts,
                        "deleted_at": None,
                        "supplier": pks.supplier,
                        "weekday": day["weekday"],
                        "start_time": interval["start"],
                        "end_time": interval["end"],
                    },
                }
            )

    return records
