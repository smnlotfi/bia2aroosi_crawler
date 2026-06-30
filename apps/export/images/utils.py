from urllib.parse import urljoin


def normalize_image_url(item, base_url: str = "") -> str | None:
    """Extract a downloadable URL string from crawl image data."""
    if isinstance(item, str):
        url = item.strip()
    elif isinstance(item, dict):
        url = ""
        for key in ("contentUrl", "url", "src", "href"):
            val = item.get(key)
            if isinstance(val, str) and val.strip():
                url = val.strip()
                break
    else:
        return None

    if not url:
        return None

    if url.startswith("//"):
        url = f"https:{url}"
    elif url.startswith("/") and base_url:
        url = urljoin(base_url, url)

    if url.startswith(("http://", "https://")):
        return url
    return None


def normalize_image_list(items, base_url: str = "") -> list[str]:
    seen: set[str] = set()
    urls: list[str] = []
    for item in items or []:
        url = normalize_image_url(item, base_url=base_url)
        if url and url not in seen:
            seen.add(url)
            urls.append(url)
    return urls
