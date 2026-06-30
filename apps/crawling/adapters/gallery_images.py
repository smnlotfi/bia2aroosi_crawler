from apps.core.constants import MAX_GALLERY_IMAGES

_GALLERY_SELECTORS = (
    ".gallery img",
    "[class*='gallery'] img",
    ".salon-gallery img",
)

_SKIP_URL_MARKERS = (
    "/logo",
    "logo.",
    "icon.",
    "/icon",
    "sprite",
    "pixel",
    "tracking",
    "badge",
    "avatar",
)


def _img_src(img) -> str:
    for attr in ("data-original", "data-src", "src"):
        val = img.attributes.get(attr)
        if val and val.strip():
            return val.strip()
    return ""


def is_valid_gallery_url(url: str) -> bool:
    if not url or url.startswith("data:"):
        return False
    lower = url.lower().split("?")[0]
    if lower.endswith(".svg"):
        return False
    return not any(marker in lower for marker in _SKIP_URL_MARKERS)


def _images_from_json_ld(ld: dict) -> list[str]:
    raw = ld.get("image")
    if not raw:
        return []
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, list):
        urls: list[str] = []
        for item in raw:
            if isinstance(item, str):
                urls.append(item)
            elif isinstance(item, dict):
                for key in ("contentUrl", "url", "src"):
                    val = item.get(key)
                    if isinstance(val, str) and val.strip():
                        urls.append(val.strip())
                        break
        return urls
    if isinstance(raw, dict):
        for key in ("contentUrl", "url", "src"):
            val = raw.get(key)
            if isinstance(val, str) and val.strip():
                return [val.strip()]
    return []


def pick_gallery_images(tree, ld: dict, *, limit: int = MAX_GALLERY_IMAGES) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []

    def add(url: str) -> bool:
        if not is_valid_gallery_url(url) or url in seen:
            return False
        seen.add(url)
        result.append(url)
        return len(result) >= limit

    for selector in _GALLERY_SELECTORS:
        for img in tree.css(selector):
            if add(_img_src(img)):
                return result

    if not result:
        for url in _images_from_json_ld(ld):
            if add(url):
                return result

    return result
