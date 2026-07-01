import uuid

from billiard.exceptions import SoftTimeLimitExceeded
from celery import chord, group, shared_task
from django.db import transaction

from apps.core.http import ThrottledClient
from apps.crawling.adapters.bia2aroosi import Bia2AroosiAdapter
from apps.crawling.adapters.nobatan import NobatanAdapter
from apps.crawling.models import CrawlJob, RawSalonLink, SalonMatch, Source
from apps.crawling.services.link_discovery import run_link_discovery
from apps.crawling.services.matching import normalize_phone, run_matching
from apps.salons.models import Salon, SalonProfile

ADAPTERS = {
    Source.BIA2AROOSI: Bia2AroosiAdapter,
    Source.NOBATAN: NobatanAdapter,
}


def _resolve_salon_id_for_link(link: RawSalonLink):
    """Reuse salon from a matched sibling link if already scraped."""
    if link.source == Source.BIA2AROOSI:
        match = SalonMatch.objects.filter(bia2aroosi_link=link).select_related(
            "nobatan_link__profile__salon"
        ).first()
        if match and match.nobatan_link:
            try:
                return match.nobatan_link.profile.salon_id
            except SalonProfile.DoesNotExist:
                pass
    elif link.source == Source.NOBATAN:
        match = SalonMatch.objects.filter(nobatan_link=link).select_related(
            "bia2aroosi_link__profile__salon"
        ).first()
        if match:
            try:
                return match.bia2aroosi_link.profile.salon_id
            except SalonProfile.DoesNotExist:
                pass
    return uuid.uuid4()


@shared_task(bind=True, max_retries=2)
def discover_links_task(self, crawl_job_id):
    job = CrawlJob.objects.get(id=crawl_job_id)
    job.status = CrawlJob.Status.DISCOVERING
    job.save(update_fields=["status"])
    try:
        run_link_discovery(job)
    except SoftTimeLimitExceeded:
        job.status = CrawlJob.Status.FAILED
        job.error_message = (
            "Link discovery exceeded time limit. "
            "Increase DISCOVERY_TASK_SOFT_TIME_LIMIT or reduce listing scope."
        )
        job.save(update_fields=["status", "error_message"])
        raise
    except Exception as exc:
        job.status = CrawlJob.Status.FAILED
        job.error_message = str(exc)
        job.save(update_fields=["status", "error_message"])
        raise self.retry(exc=exc, countdown=60) from exc

    job.status = CrawlJob.Status.SCRAPING
    job.save(update_fields=["status"])

    link_ids = list(
        RawSalonLink.objects.filter(crawl_job=job).values_list("id", flat=True)
    )
    if link_ids:
        chord(group(scrape_profile.s(link_id) for link_id in link_ids))(
            finalize_scrape_phase.s(crawl_job_id)
        )
    else:
        finalize_scrape_phase.delay([], crawl_job_id)


@shared_task(
    bind=True,
    max_retries=3,
    default_retry_delay=30,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
)
def scrape_profile(self, raw_link_id):
    link = RawSalonLink.objects.get(id=raw_link_id)
    adapter_cls = ADAPTERS[link.source]
    client = ThrottledClient(delay_seconds=1.0)

    try:
        adapter = adapter_cls(client)
        data = adapter.extract_profile(link.profile_url)
    except Exception as exc:
        salon_id = _resolve_salon_id_for_link(link)
        with transaction.atomic():
            salon, _ = Salon.objects.get_or_create(
                id=salon_id,
                defaults={
                    "name": link.list_name or "Unknown",
                    "city": "",
                    "address": "",
                },
            )
            SalonProfile.objects.update_or_create(
                raw_link=link,
                defaults={
                    "salon": salon,
                    "source": link.source,
                    "scrape_error": str(exc),
                },
            )
        link.is_scraped = True
        link.save(update_fields=["is_scraped"])
        client.close()
        raise

    try:
        with transaction.atomic():
            salon_id = _resolve_salon_id_for_link(link)
            phone = data.get("phone", "")
            salon, _ = Salon.objects.update_or_create(
                id=salon_id,
                defaults={
                    "name": data.get("name") or link.list_name or "Unknown",
                    "city": data.get("city", ""),
                    "address": data.get("address", ""),
                    "normalized_phone": normalize_phone(phone) or "",
                },
            )
            SalonProfile.objects.update_or_create(
                raw_link=link,
                defaults={
                    "salon": salon,
                    "source": link.source,
                    "name": data.get("name", ""),
                    "phone": phone,
                    "address": data.get("address", ""),
                    "rating": data.get("rating"),
                    "rating_count": data.get("rating_count"),
                    "working_hours": data.get("working_hours", {}),
                    "services": data.get("services", []),
                    "images": data.get("images", []),
                    "description": data.get("description", ""),
                    "raw_payload": data,
                    "scrape_error": "",
                },
            )
    finally:
        client.close()

    link.is_scraped = True
    link.save(update_fields=["is_scraped"])
    return str(raw_link_id)


@shared_task
def finalize_scrape_phase(results, crawl_job_id):
    job = CrawlJob.objects.get(id=crawl_job_id)
    job.status = CrawlJob.Status.MATCHING
    job.save(update_fields=["status"])
    run_matching_task.delay(crawl_job_id)


@shared_task(bind=True, max_retries=2)
def run_matching_task(self, crawl_job_id):
    job = CrawlJob.objects.get(id=crawl_job_id)
    try:
        run_matching(job)
    except Exception as exc:
        job.status = CrawlJob.Status.FAILED
        job.error_message = str(exc)
        job.save(update_fields=["status", "error_message"])
        raise self.retry(exc=exc, countdown=60) from exc
    job.status = CrawlJob.Status.DONE
    job.save(update_fields=["status"])
