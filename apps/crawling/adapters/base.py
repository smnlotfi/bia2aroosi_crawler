from dataclasses import dataclass
from typing import Iterator


@dataclass
class DiscoveredLink:
    profile_url: str
    list_name: str = ""
    list_thumbnail: str = ""


class BaseListingAdapter:
    source: str

    def __init__(self, client):
        self.client = client

    def iter_profile_links(self, listing_url: str) -> Iterator[DiscoveredLink]:
        raise NotImplementedError

    def extract_profile(self, profile_url: str) -> dict:
        raise NotImplementedError
