from dataclasses import dataclass

from apps.export.canonical import CanonicalSupplier


@dataclass
class ImageAssignment:
    url: str
    purpose: str  # avatar | supplier_logo | supplier_cover | supplier_gallery
    filename_suffix: str


def assign_image_roles(canonical: CanonicalSupplier) -> list[ImageAssignment]:
    assignments: list[ImageAssignment] = []
    seen_urls: set[str] = set()

    def add(url: str, purpose: str, suffix: str):
        if not url or url in seen_urls:
            return
        seen_urls.add(url)
        assignments.append(ImageAssignment(url=url, purpose=purpose, filename_suffix=suffix))

    thumbnail = canonical.thumbnail_url
    gallery = list(canonical.image_urls)

    if thumbnail:
        add(thumbnail, "avatar", "avatar")
        add(thumbnail, "supplier_logo", "logo")

    for url in gallery:
        if url == thumbnail:
            continue
        if not any(a.purpose == "supplier_cover" for a in assignments):
            add(url, "supplier_cover", "cover")
            break

    if not any(a.purpose == "supplier_cover" for a in assignments) and thumbnail:
        add(thumbnail, "supplier_cover", "cover")

    gallery_index = 1
    for url in gallery:
        if url in seen_urls:
            continue
        if len([a for a in assignments if a.purpose == "supplier_gallery"]) >= 30:
            break
        add(url, "supplier_gallery", f"gallery-{gallery_index:02d}")
        gallery_index += 1

    if not any(a.purpose == "avatar" for a in assignments) and gallery:
        add(gallery[0], "avatar", "avatar")

    return assignments
