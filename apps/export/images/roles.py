import random
from dataclasses import dataclass

from apps.core.constants import MAX_GALLERY_IMAGES
from apps.export.canonical import CanonicalSupplier


@dataclass
class ImageAssignment:
    url: str
    purpose: str  # avatar | supplier_logo | supplier_cover | supplier_gallery
    filename_suffix: str


def assign_image_roles(canonical: CanonicalSupplier) -> list[ImageAssignment]:
    pool = list(canonical.image_urls)
    if not pool and canonical.thumbnail_url:
        pool = [canonical.thumbnail_url]
    if not pool:
        return []

    rng = random.Random(str(canonical.source_salon_id))
    assignments: list[ImageAssignment] = [
        ImageAssignment(rng.choice(pool), "avatar", "avatar"),
        ImageAssignment(rng.choice(pool), "supplier_logo", "logo"),
        ImageAssignment(rng.choice(pool), "supplier_cover", "cover"),
    ]

    for index, url in enumerate(pool[:MAX_GALLERY_IMAGES], start=1):
        assignments.append(
            ImageAssignment(url, "supplier_gallery", f"gallery-{index:02d}")
        )

    return assignments
