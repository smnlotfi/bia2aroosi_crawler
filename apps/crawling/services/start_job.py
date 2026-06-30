from apps.crawling.models import CrawlJob
from apps.crawling.tasks import discover_links_task


def start_crawl_job(city_slug: str, bia2aroosi_url: str, nobatan_url: str) -> CrawlJob:
    job = CrawlJob.objects.create(
        city_slug=city_slug,
        bia2aroosi_listing_url=bia2aroosi_url,
        nobatan_listing_url=nobatan_url,
    )
    discover_links_task.delay(str(job.id))
    return job
