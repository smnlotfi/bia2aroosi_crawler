"""
Converts tehran_karaj_suppliers_seed.json + categories_seed.json into a
Django fixture that `python manage.py loaddata` can load directly into the
Booking project.

Why this exists: the seed JSON (crawler_seed_prompt.md's format) is a flat,
human-readable shape -- category is a name string, image is a path string,
personnel is a list. Booking's real models (apps/suppliers, apps/catalog,
apps/files, apps/accounts) are relational: Service.category is a ForeignKey
to ServiceCategory, Service.image is a ForeignKey to files.File,
Supplier.user is a required OneToOne to a real User account. A plain
`loaddata` on the seed JSON can't create any of that -- this script does,
and writes the real fixture instead.

PK safety: ServiceCategory rows already exist in the target database
(pre-seeded, real PKs 51001-51031) -- this script looks them up by name
via CATEGORY_NAME_TO_PK below and never creates new category rows.
Supplier/File/Service/etc. tables are otherwise empty except for one
existing admin User at pk=1, so this script's User PKs start at 2 by
default. All start-PK values are CLI-overridable -- re-verify them
against the live DB (see the query in this repo's chat history) before
running the script again if Booking has since gained more data.

Business rules that only apply here, not in the seed JSON (see
crawler_seed_prompt.md for the rest, which build_seed.py already enforces):
  - Supplier.is_published=True, is_verified=False, unconditionally --
    imported suppliers are visible by default but never pre-verified.
  - Service.price/duration_minutes are NOT NULL columns in this schema,
    unlike the seed JSON's null-when-unknown convention. Where the crawl
    found no real value, this script fills price=0.00 and
    duration_minutes=60 purely to satisfy the column constraint -- it is
    not claiming to know the real price. Service.is_active=True always,
    per crawler_seed_prompt.md's rule 1.
  - Each Supplier needs a real linked User: one placeholder User per
    supplier, phone = the first crawled phone number, unusable password,
    is_supplier=True, is_onboarding=False. If a supplier has no phone at
    all, a synthetic "<slug>@seed.pinkibook.local" email is used instead.

Usage:
    python3 build_fixture.py [--booking-media-dir PATH]

Without --booking-media-dir (or if the path doesn't exist), the fixture
JSON is still written correctly -- you'll just need to copy images/*
into Booking's MEDIA_ROOT yourself, matching the storage_key paths in the
fixture (they're the same relative paths already used in images/).
"""

import argparse
import hashlib
import json
import mimetypes
import os
import secrets
import shutil
from datetime import datetime, timezone

SEED_JSON = "tehran_karaj_suppliers_seed.json"
CATEGORIES_JSON = "categories_seed.json"
IMAGES_DIR = "images"
OUTPUT_FIXTURE = "tehran_karaj_fixture.json"

DEFAULT_PRICE = "0.00"
DEFAULT_DURATION_MINUTES = 60

NOW = datetime.now(timezone.utc).isoformat()

# Verified live against the Booking dev DB -- ServiceCategory is pre-seeded,
# not created by this script. Re-verify by name if categories_seed.json
# ever changes (a name here that's missing from the DB raises at build
# time, so a mismatch can't silently produce a broken fixture).
CATEGORY_NAME_TO_PK = {
    "خدمات مو": 51001,
    "اکستنشن و بافت مو": 51002,
    "لاین اکستنشن مو": 51003,
    "لاین بافت مو": 51004,
    "لاین تخصصی رنگ و لایت": 51005,
    "لاین کراتین و احیا مو": 51006,
    "لاین کوپ و کوتاهی مو": 51007,
    "کراتین و پروتئین تراپی و بوتاکس تخصصی": 51008,
    "کوتاهی تخصصی مو": 51009,
    "خدمات ناخن": 51010,
    "لاین تخصصی ناخن": 51011,
    "لاین تخصصی ناخن و پدیکور": 51012,
    "لاین پدیکور ریلکسی و درمانی و کف‌سابی": 51013,
    "خدمات مژه و ابرو": 51014,
    "لاین اصلاح ابرو": 51015,
    "لاین اکستنشن مژه": 51016,
    "لیفت و لمینیت مژه و ابرو": 51017,
    "مژه موقت": 51018,
    "خدمات میکاپ و گریم": 51019,
    "لاین vip میکاپ و شینیون همراه": 51020,
    "لاین آرایش دائم": 51021,
    "لاین میکاپ و شینیون": 51022,
    "میکاپ حرفه‌ای و استایل مو": 51023,
    "خدمات پوست و زیبایی": 51024,
    "لاین درمانی و پاکسازی پوست": 51025,
    "لاین ماساژ": 51026,
    "خدمات ویژه عروس": 51027,
    "لاین Vip و Cip عروس": 51028,
    "پکیج‌های اختصاصی عروس": 51029,
    "خدمات عمومی": 51030,
    "وکس و بند": 51031,
}


class PkAllocator:
    def __init__(self, start_pks: dict[str, int] | None = None):
        start_pks = start_pks or {}
        self._counters: dict[str, int] = {m: start - 1 for m, start in start_pks.items()}

    def next(self, model: str) -> int:
        self._counters[model] = self._counters.get(model, 0) + 1
        return self._counters[model]


def unusable_password() -> str:
    # matches Django's User.set_unusable_password() convention: a "!"
    # prefix marks the hash as unusable, so no login can ever match it.
    return "!" + secrets.token_hex(20)


def guess_mime(path: str) -> str:
    mime, _ = mimetypes.guess_type(path)
    return mime or "application/octet-stream"


class FixtureBuilder:
    def __init__(self, booking_media_dir: str | None, start_pks: dict[str, int]):
        self.pk = PkAllocator(start_pks)
        self.rows: list[dict] = []
        self.file_pk_by_storage_key: dict[str, int] = {}
        self.booking_media_dir = booking_media_dir
        self.used_identifiers: set[str] = set()
        self.copied = 0
        self.missing_source_files: list[str] = []

    def add(self, model: str, fields: dict) -> int:
        pk = self.pk.next(model)
        self.rows.append({"model": model, "pk": pk, "fields": fields})
        return pk

    # ------------------------------------------------------------- files --

    def get_or_create_file(self, local_path: str, purpose: str) -> int:
        """local_path is one of our seed JSON's '/slug/...' style paths."""
        storage_key = local_path.lstrip("/")
        if storage_key in self.file_pk_by_storage_key:
            return self.file_pk_by_storage_key[storage_key]

        disk_source = os.path.join(IMAGES_DIR, storage_key)
        size_bytes = 0
        checksum = ""
        if os.path.exists(disk_source):
            size_bytes = os.path.getsize(disk_source)
            with open(disk_source, "rb") as f:
                checksum = hashlib.sha256(f.read()).hexdigest()
            self._copy_to_booking_media(disk_source, storage_key)
        else:
            self.missing_source_files.append(disk_source)

        pk = self.add("files.file", {
            "storage_key": storage_key,
            "original_name": os.path.basename(storage_key),
            "mime_type": guess_mime(storage_key),
            "size_bytes": size_bytes,
            "checksum": checksum,
            "purpose": purpose,
            "uploaded_by": None,
            "created_at": NOW,
            "updated_at": NOW,
        })
        self.file_pk_by_storage_key[storage_key] = pk
        return pk

    def _copy_to_booking_media(self, src: str, storage_key: str):
        if not self.booking_media_dir:
            return
        dst = os.path.join(self.booking_media_dir, storage_key)
        # _shared/ assets are brand/category placeholders this repo owns and
        # can change (e.g. a redesigned icon) -- always refresh those so a
        # stale copy at the destination never silently lingers. Per-supplier
        # real photos are immutable once crawled, so skip re-copying those.
        if os.path.exists(dst) and not storage_key.startswith("_shared/"):
            return
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)
        self.copied += 1

    # -------------------------------------------------------------- user --

    def create_supplier_user(self, slug: str, phones: list[dict]) -> int:
        phone = phones[0]["phone"] if phones else None
        email = None
        if not phone:
            email = f"{slug}@seed.pinkibook.local"
        identifier = phone or email
        suffix = 1
        base_identifier = identifier
        while identifier in self.used_identifiers:
            suffix += 1
            identifier = f"{base_identifier}-{suffix}" if phone is None else base_identifier
            if phone is not None:
                # phones collide across suppliers only in genuine edge cases;
                # fall back to a synthetic email rather than mutate a real number
                email = f"{slug}@seed.pinkibook.local"
                phone = None
                identifier = email
                break
        self.used_identifiers.add(identifier)

        return self.add("accounts.user", {
            "password": unusable_password(),
            "last_login": None,
            "is_superuser": False,
            "email": email,
            "phone": phone,
            "is_supplier": True,
            "is_onboarding": False,
            "avatar": None,
            "is_active": True,
            "is_staff": False,
            "groups": [],
            "user_permissions": [],
            "created_at": NOW,
            "updated_at": NOW,
        })

    # ----------------------------------------------------------- supplier --

    def build_supplier(self, supplier: dict, category_pk_by_name: dict[str, int]):
        user_pk = self.create_supplier_user(supplier["slug"], supplier["phones"])

        logo_pk = self.get_or_create_file(supplier["logo"], "supplier_logo")
        cover_purpose = "supplier_cover" if supplier["cover_image"] != supplier["logo"] else "supplier_logo"
        cover_pk = self.get_or_create_file(supplier["cover_image"], cover_purpose)

        supplier_pk = self.add("suppliers.supplier", {
            "user": user_pk,
            "slug": supplier["slug"],
            "display_name": supplier["display_name"],
            "bio": supplier["bio"] or "",
            "cover_image": cover_pk,
            "logo": logo_pk,
            "address_line": supplier["address_line"] or "",
            "province_code": supplier["province_code"] or "",
            "city_code": supplier["city_code"] or "",
            "latitude": supplier["latitude"],
            "longitude": supplier["longitude"],
            "service_radius_km": None,
            "timezone": "UTC",
            "is_published": True,
            "is_verified": False,
            "instagram_url": supplier["instagram_url"] or "",
            "telegram_url": supplier["telegram_url"] or "",
            "whatsapp_url": supplier["whatsapp_url"] or "",
            "website_url": supplier["website_url"] or "",
            "average_rating": supplier["average_rating"],
            "rated_service_count": supplier["rated_service_count"] or 0,
            "created_at": NOW,
            "updated_at": NOW,
        })

        for sort_order, phone in enumerate(supplier["phones"]):
            self.add("suppliers.supplierphone", {
                "supplier": supplier_pk,
                "phone": phone["phone"],
                "label": phone["label"] or "",
                "sort_order": sort_order,
                "created_at": NOW,
                "updated_at": NOW,
            })

        for sort_order, item in enumerate(supplier["gallery_items"]):
            image_pk = self.get_or_create_file(item["image"], "supplier_gallery")
            self.add("suppliers.suppliergalleryitem", {
                "supplier": supplier_pk,
                "image": image_pk,
                "caption": item["caption"] or "",
                "sort_order": sort_order,
                "created_at": NOW,
                "updated_at": NOW,
            })

        for service in supplier["services"]:
            category_pk = category_pk_by_name.get(service["category"])
            if category_pk is None:
                raise ValueError(
                    f"{supplier['slug']}: service category {service['category']!r} "
                    f"not found in {CATEGORIES_JSON}"
                )
            image_pk = self.get_or_create_file(service["image"], "service_image")
            self.add("catalog.service", {
                "supplier": supplier_pk,
                "category": category_pk,
                "name": service["name"],
                "slug": service["slug"],
                "description": service["description"] or "",
                "price": service["price"] if service["price"] is not None else DEFAULT_PRICE,
                "duration_minutes": (
                    service["duration_minutes"]
                    if service["duration_minutes"] is not None
                    else DEFAULT_DURATION_MINUTES
                ),
                "is_active": True,
                "image": image_pk,
                "personnel": None,
                "average_rating": service["average_rating"],
                "review_count": service["review_count"] or 0,
                "created_at": NOW,
                "updated_at": NOW,
            })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--booking-media-dir",
        default="/home/saman/Desktop/MyGitHub/Booking/media",
        help="Where to copy referenced images so storage_key paths resolve "
             "(default: the sibling Booking project's media/). Pass "
             "an empty string to skip copying and only write the fixture.",
    )
    parser.add_argument("--user-start-pk", type=int, default=2,
                         help="First pk for accounts.user (pk=1 is the real admin account)")
    parser.add_argument("--file-start-pk", type=int, default=1)
    parser.add_argument("--supplier-start-pk", type=int, default=1)
    parser.add_argument("--phone-start-pk", type=int, default=1)
    parser.add_argument("--gallery-start-pk", type=int, default=1)
    parser.add_argument("--service-start-pk", type=int, default=1)
    args = parser.parse_args()

    media_dir = args.booking_media_dir or None
    if media_dir and not os.path.isdir(media_dir):
        print(f"Note: {media_dir} doesn't exist -- fixture will be written, "
              f"but no images will be copied.")
        media_dir = None

    start_pks = {
        "accounts.user": args.user_start_pk,
        "files.file": args.file_start_pk,
        "suppliers.supplier": args.supplier_start_pk,
        "suppliers.supplierphone": args.phone_start_pk,
        "suppliers.suppliergalleryitem": args.gallery_start_pk,
        "catalog.service": args.service_start_pk,
    }
    builder = FixtureBuilder(media_dir, start_pks)

    seed = json.load(open(SEED_JSON, encoding="utf-8"))
    known_categories = set(CATEGORY_NAME_TO_PK)
    seed_categories = {s["category"] for sup in seed["suppliers"] for s in sup["services"]}
    unknown = seed_categories - known_categories
    if unknown:
        raise SystemExit(
            f"{len(unknown)} categories in {SEED_JSON} aren't in the pre-seeded "
            f"Booking DB's CATEGORY_NAME_TO_PK mapping: {sorted(unknown)}\n"
            f"Update CATEGORY_NAME_TO_PK at the top of this script (re-verify "
            f"against the live DB) before continuing."
        )

    for i, supplier in enumerate(seed["suppliers"], 1):
        print(f"[{i}/{len(seed['suppliers'])}] {supplier['slug']} ...")
        builder.build_supplier(supplier, CATEGORY_NAME_TO_PK)

    with open(OUTPUT_FIXTURE, "w", encoding="utf-8") as f:
        json.dump(builder.rows, f, ensure_ascii=False, indent=2)

    print(f"\nWrote {len(builder.rows)} fixture rows to {OUTPUT_FIXTURE}")
    if media_dir:
        print(f"Copied {builder.copied} image files into {media_dir}")
    if builder.missing_source_files:
        print(f"WARNING: {len(builder.missing_source_files)} referenced source "
              f"files were missing under {IMAGES_DIR}/ (File rows still "
              f"created, with size_bytes=0):")
        for p in builder.missing_source_files[:10]:
            print(f"  - {p}")


if __name__ == "__main__":
    main()
