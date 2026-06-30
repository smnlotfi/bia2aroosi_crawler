from django.core.management.base import BaseCommand

from apps.core.http import ThrottledClient
from apps.crawling.models import RawSalonLink
from apps.crawling.services.matching import normalize_phone
from apps.crawling.tasks import ADAPTERS


class Command(BaseCommand):
    help = "Re-scrape profile pages and update SalonProfile data (use after adapter fixes)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--job-id",
            type=str,
            help="Only re-scrape links from this CrawlJob UUID",
        )
        parser.add_argument(
            "--missing-phone-only",
            action="store_true",
            help="Only re-scrape profiles whose phone field is empty",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=0,
            help="Max number of links to process (0 = no limit)",
        )

    def handle(self, *args, **options):
        links = RawSalonLink.objects.filter(
            is_scraped=True,
            profile__isnull=False,
        ).select_related("profile__salon")
        if options["job_id"]:
            links = links.filter(crawl_job_id=options["job_id"])

        if options["missing_phone_only"]:
            links = links.filter(profile__phone="")

        links = links.order_by("id")
        if options["limit"]:
            links = links[: options["limit"]]

        total = links.count()
        if total == 0:
            self.stdout.write(self.style.WARNING("No links to re-scrape."))
            return

        updated = 0
        phones_found = 0
        errors = 0

        with ThrottledClient() as client:
            for link in links:
                adapter_cls = ADAPTERS[link.source]
                try:
                    data = adapter_cls(client).extract_profile(link.profile_url)
                except Exception as exc:
                    errors += 1
                    self.stderr.write(f"FAIL {link.profile_url}: {exc}")
                    continue

                phone = data.get("phone", "")
                profile = link.profile
                salon = profile.salon
                salon.name = data.get("name") or salon.name or link.list_name or "Unknown"
                salon.city = data.get("city", salon.city)
                salon.address = data.get("address", salon.address)
                salon.normalized_phone = normalize_phone(phone) or salon.normalized_phone
                salon.save()

                profile.name = data.get("name", profile.name)
                profile.phone = phone
                profile.address = data.get("address", profile.address)
                profile.rating = data.get("rating")
                profile.rating_count = data.get("rating_count")
                profile.working_hours = data.get("working_hours", profile.working_hours)
                profile.services = data.get("services", profile.services)
                profile.images = data.get("images", profile.images)
                profile.description = data.get("description", profile.description)
                profile.raw_payload = data
                profile.scrape_error = ""
                profile.save()

                updated += 1
                if phone:
                    phones_found += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Re-scraped {updated}/{total} profiles, "
                f"{phones_found} with phone, {errors} errors"
            )
        )
