from django.conf import settings

from apps.core.http import ThrottledClient
from apps.crawling.adapters.bia2aroosi import Bia2AroosiAdapter
from apps.crawling.adapters.nobatan import NobatanAdapter
from apps.crawling.models import CrawlJob, RawSalonLink, Source


def run_link_discovery(crawl_job: CrawlJob):
    client = ThrottledClient(delay_seconds=settings.SCRAPER_REQUEST_DELAY_SECONDS)
    try:
        adapters = {
            Source.BIA2AROOSI: (Bia2AroosiAdapter(client), crawl_job.bia2aroosi_listing_url),
            Source.NOBATAN: (NobatanAdapter(client), crawl_job.nobatan_listing_url),
        }
        for source, (adapter, listing_url) in adapters.items():
            for link in adapter.iter_profile_links(listing_url):
                RawSalonLink.objects.update_or_create(
                    crawl_job=crawl_job,
                    source=source,
                    profile_url=link.profile_url,
                    defaults={
                        "list_name": link.list_name,
                        "list_thumbnail": link.list_thumbnail,
                    },
                )
    finally:
        client.close()
