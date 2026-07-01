from urllib.parse import urljoin, urlparse

from selectolax.parser import HTMLParser

from .base import BaseListingAdapter, DiscoveredLink
from .bia2aroosi import _empty
from .gallery_images import pick_gallery_images
from .json_ld import parse_item_list, parse_local_business
from .phone_extract import extract_phone

_NOBATAN_SKIP_PREFIXES = frozenset({"karaj", "page"})


def _extract_nobatan_services(tree: HTMLParser) -> list[dict]:
    """Parse salon-specific service chips from the Nobatan profile page.

  Nobatan renders the booking-modal service tags in ``.row-tag-services2`` on the
  profile HTML itself (the same chips shown after clicking a category in the modal).
  The old ``[class*='service']`` + descendant-skip approach always returned [] because
  selectolax's ``css()`` matches the element itself, so every node was skipped.
    """
    services: list[dict] = []
    seen_titles: set[str] = set()

    for link in tree.css(".row-tag-services2 .tag-services2.tag-subservices a"):
        href = link.attributes.get("href", "")
        title = link.text(strip=True)
        if not title or title in seen_titles:
            continue
        if "beauty-salons" in href:
            continue
        seen_titles.add(title)
        services.append({"title": title, "price": None})

    if services:
        return services

    for tag in tree.css(".carousel-tag-services .tag-services.tag-subservices"):
        img = tag.css_first("img[title]")
        title = (img.attributes.get("title") if img else None) or tag.text(strip=True)
        if not title or title in seen_titles:
            continue
        seen_titles.add(title)
        services.append({"title": title, "price": None})

    return services


def _is_nobatan_profile_url(url: str) -> bool:
    path = urlparse(url).path.strip("/")
    parts = path.split("/")
    if len(parts) != 2:
        return False
    if parts[0] in _NOBATAN_SKIP_PREFIXES:
        return False
    return True


class NobatanAdapter(BaseListingAdapter):
    source = "nobatan"

    def iter_profile_links(self, listing_url: str):
        page = 1
        seen: set[str] = set()
        while True:
            resp = self.client.get(listing_url, params={"page": page})
            tree = HTMLParser(resp.text)
            items = parse_item_list(tree)

            found_on_page = 0
            for item in items:
                url = item.get("url") or item.get("@id") or ""
                if not url:
                    continue
                full_url = urljoin(listing_url, url)
                if not _is_nobatan_profile_url(full_url) or full_url in seen:
                    continue
                seen.add(full_url)
                found_on_page += 1
                image = item.get("image")
                thumbnail = ""
                if isinstance(image, str):
                    thumbnail = image
                elif isinstance(image, list) and image:
                    thumbnail = image[0]
                yield DiscoveredLink(
                    profile_url=full_url,
                    list_name=item.get("name", ""),
                    list_thumbnail=thumbnail,
                )

            if found_on_page == 0:
                break
            page += 1

    def extract_profile(self, profile_url: str) -> dict:
        resp = self.client.get(profile_url)
        tree = HTMLParser(resp.text)
        ld = parse_local_business(tree)

        name = ld.get("name") or (tree.css_first("h1") or _empty()).text(strip=True)

        phone = extract_phone(tree, ld)

        address = ""
        addr_obj = ld.get("address")
        if isinstance(addr_obj, dict):
            address = addr_obj.get("streetAddress", "")
        elif isinstance(addr_obj, str):
            address = addr_obj
        else:
            address = (tree.css_first("[class*='address']") or _empty()).text(strip=True)

        rating = None
        rating_count = None
        agg = ld.get("aggregateRating", {})
        if agg:
            try:
                rating = float(agg.get("ratingValue"))
                rating_count = int(agg.get("reviewCount", 0))
            except (TypeError, ValueError):
                pass

        services = _extract_nobatan_services(tree)

        images = pick_gallery_images(tree, ld)

        city = ""
        if isinstance(addr_obj, dict):
            city = addr_obj.get("addressLocality", "")

        return {
            "name": name,
            "phone": phone,
            "address": address,
            "city": city,
            "rating": rating,
            "rating_count": rating_count,
            "services": services,
            "images": images,
            "working_hours": {},
            "description": ld.get("description", ""),
        }
