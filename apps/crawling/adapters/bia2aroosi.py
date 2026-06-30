from urllib.parse import urljoin, urlparse

from selectolax.parser import HTMLParser

from .base import BaseListingAdapter, DiscoveredLink
from .json_ld import parse_local_business
from .phone_extract import extract_phone

_BIA2_SKIP_PREFIXES = frozenset(
    {"karaj", "customer", "user", "booking", "c", "panel", "page"}
)


def _empty():
    class _E:
        def text(self, strip=False):
            return ""

    return _E()


def _is_bia2_profile_url(url: str) -> bool:
    path = urlparse(url).path.strip("/")
    parts = path.split("/")
    if len(parts) != 2:
        return False
    if parts[0] in _BIA2_SKIP_PREFIXES:
        return False
    return True


class Bia2AroosiAdapter(BaseListingAdapter):
    source = "bia2aroosi"

    def iter_profile_links(self, listing_url: str):
        page = 1
        seen: set[str] = set()
        while True:
            url = listing_url if page == 1 else f"{listing_url.rstrip('/')}/page/{page}"
            resp = self.client.get(url)
            if resp.status_code == 404:
                break
            tree = HTMLParser(resp.text)

            found_on_page = 0
            for link in tree.css("a.customer-item-title__link"):
                href = link.attributes.get("href")
                if not href:
                    continue
                full_url = urljoin(listing_url, href)
                if not _is_bia2_profile_url(full_url) or full_url in seen:
                    continue
                seen.add(full_url)
                found_on_page += 1
                img = link.css_first("img")
                thumbnail = ""
                if img:
                    thumbnail = img.attributes.get("data-original") or img.attributes.get("src") or ""
                yield DiscoveredLink(
                    profile_url=full_url,
                    list_name=link.text(strip=True),
                    list_thumbnail=thumbnail,
                )

            if found_on_page == 0:
                break
            page += 1

    def extract_profile(self, profile_url: str) -> dict:
        resp = self.client.get(profile_url)
        tree = HTMLParser(resp.text)
        ld = parse_local_business(tree)

        name = ld.get("name") or (tree.css_first("h1.salon-title") or _empty()).text(
            strip=True
        )
        if not name:
            name = (tree.css_first("h1") or _empty()).text(strip=True)

        phone = extract_phone(tree, ld)

        address = ""
        addr_obj = ld.get("address")
        if isinstance(addr_obj, dict):
            address = addr_obj.get("streetAddress", "")
        elif isinstance(addr_obj, str):
            address = addr_obj
        else:
            address = (tree.css_first(".salon-address") or _empty()).text(strip=True)

        rating = None
        rating_count = None
        agg = ld.get("aggregateRating", {})
        if agg:
            try:
                rating = float(agg.get("ratingValue"))
                rating_count = int(agg.get("reviewCount", 0))
            except (TypeError, ValueError):
                pass
        if rating is None:
            rating_el = tree.css_first(".salon-rating__value")
            if rating_el:
                try:
                    rating = float(rating_el.text(strip=True))
                except ValueError:
                    pass

        services = [
            {
                "title": (s.css_first(".service-title") or _empty()).text(strip=True),
                "price": (
                    s.css_first(".service-price").text(strip=True)
                    if s.css_first(".service-price")
                    else None
                ),
            }
            for s in tree.css(".service-item")
        ]
        images = [
            img.attributes.get("src")
            for img in tree.css(".gallery img")
            if img.attributes.get("src")
        ]
        if not images and ld.get("image"):
            img = ld["image"]
            images = img if isinstance(img, list) else [img]

        working_hours = self._parse_hours(tree)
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
            "working_hours": working_hours,
            "description": (tree.css_first(".salon-description") or _empty()).text(
                strip=True
            ),
        }

    @staticmethod
    def _parse_hours(tree) -> dict:
        hours = {}
        for row in tree.css(".working-hours__row"):
            day = (row.css_first(".day") or _empty()).text(strip=True)
            time_range = (row.css_first(".hours") or _empty()).text(strip=True)
            if day:
                hours[day] = time_range
        return hours
