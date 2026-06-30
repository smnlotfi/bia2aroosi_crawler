from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

SEED_PASSWORD = (
    "pbkdf2_sha256$1000000$QGBhU9Eq8XdEY3Br5zfDoI$"
    "5RkquEgn9xbmQIPetcxl1iqUiSbSMJo16lVmeeItPwg="
)


@dataclass
class SupplierPks:
    user: int
    profile: int
    supplier: int
    avatar_file: int | None
    cover_file: int | None
    logo_file: int | None
    phones: list[int]
    gallery_files: list[int]
    gallery_items: list[int]
    services: list[int]
    service_image_files: list[int]
    weekly_days: list[int]
    weekly_intervals: list[int]


class PkAllocator:
    def __init__(self, supplier_base: int = 10000):
        self.supplier_base = supplier_base
        self._supplier_index = 0
        self._global_service_index = 0
        self._global_gallery_index = 0
        self._global_phone_index = 0
        self._global_weekly_day_index = 0
        self._global_weekly_interval_index = 0

    def next_supplier(self) -> tuple[int, SupplierPks]:
        self._supplier_index += 1
        n = self._supplier_index
        return n, SupplierPks(
            user=10000 + n,
            profile=30000 + n,
            supplier=40000 + n,
            avatar_file=20000 + n,
            cover_file=20100 + n,
            logo_file=20200 + n,
            phones=[],
            gallery_files=[],
            gallery_items=[],
            services=[],
            service_image_files=[],
            weekly_days=[],
            weekly_intervals=[],
        )

    def next_service_pk(self) -> int:
        self._global_service_index += 1
        return 60000 + self._global_service_index

    def next_service_image_pk(self, supplier_n: int, service_i: int) -> int:
        return 20300 + (supplier_n * 100) + service_i

    def next_gallery_file_pk(self, supplier_n: int, gallery_i: int) -> int:
        return 20400 + (supplier_n * 100) + gallery_i

    def next_gallery_item_pk(self) -> int:
        self._global_gallery_index += 1
        return 90000 + self._global_gallery_index

    def next_phone_pk(self) -> int:
        self._global_phone_index += 1
        return 950000 + self._global_phone_index

    def next_weekly_day_pk(self) -> int:
        self._global_weekly_day_index += 1
        return 71000 + self._global_weekly_day_index

    def next_weekly_interval_pk(self) -> int:
        self._global_weekly_interval_index += 1
        return 80000 + self._global_weekly_interval_index


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def new_public_id() -> str:
    return str(uuid4())
