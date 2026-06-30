from django.core.management.base import BaseCommand

from apps.crawling.services.start_job import start_crawl_job


class Command(BaseCommand):
    help = "Start a salon crawl job for a city across bia2aroosi and nobatan."

    def add_arguments(self, parser):
        parser.add_argument("city_slug", type=str, help="City slug, e.g. karaj")
        parser.add_argument("bia2aroosi_url", type=str, help="Bia2Aroosi listing URL")
        parser.add_argument("nobatan_url", type=str, help="Nobatan listing URL")
        parser.add_argument(
            "--sync",
            action="store_true",
            help="Run link discovery synchronously (no Celery) for testing",
        )

    def handle(self, *args, **options):
        city_slug = options["city_slug"]
        bia2aroosi_url = options["bia2aroosi_url"]
        nobatan_url = options["nobatan_url"]

        if options["sync"]:
            from apps.crawling.models import CrawlJob
            from apps.crawling.services.link_discovery import run_link_discovery

            job = CrawlJob.objects.create(
                city_slug=city_slug,
                bia2aroosi_listing_url=bia2aroosi_url,
                nobatan_listing_url=nobatan_url,
            )
            job.status = CrawlJob.Status.DISCOVERING
            job.save(update_fields=["status"])
            run_link_discovery(job)
            job.status = CrawlJob.Status.DONE
            job.save(update_fields=["status"])
            self.stdout.write(
                self.style.SUCCESS(
                    f"Sync discovery done: job {job.id}, "
                    f"{job.raw_links.count()} links found"
                )
            )
            return

        job = start_crawl_job(city_slug, bia2aroosi_url, nobatan_url)
        self.stdout.write(
            self.style.SUCCESS(f"Crawl job {job.id} queued for city '{city_slug}'")
        )
