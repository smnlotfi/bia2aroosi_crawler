from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.crawling.models import SalonMatch
from apps.export.services.export_runner import run_export


class Command(BaseCommand):
    help = "Export crawled salons as Booking-compatible JSON fixture + media files."

    def add_arguments(self, parser):
        parser.add_argument(
            "--job-id",
            type=str,
            help="CrawlJob UUID (default: latest job)",
        )
        parser.add_argument(
            "--city",
            type=str,
            help="City slug — uses latest job for that city",
        )
        parser.add_argument(
            "--output",
            type=str,
            default="./export_bundle",
            help="Output directory (default: ./export_bundle)",
        )
        parser.add_argument(
            "--match-status",
            type=str,
            default="",
            help="Comma-separated match statuses to include (e.g. auto,confirmed). Empty = all salons.",
        )
        parser.add_argument(
            "--publish",
            action="store_true",
            help="Set is_published=true on exported suppliers",
        )
        parser.add_argument(
            "--no-categories",
            action="store_true",
            help="Skip servicecategory seed records (use if already in Booking DB)",
        )
        parser.add_argument(
            "--no-images",
            action="store_true",
            help="Skip image downloads (fixture only, no media files)",
        )

    def handle(self, *args, **options):
        match_statuses = None
        if options["match_status"]:
            raw = [s.strip() for s in options["match_status"].split(",") if s.strip()]
            valid = {c.value for c in SalonMatch.ReviewStatus}
            invalid = set(raw) - valid
            if invalid:
                raise CommandError(f"Invalid match statuses: {', '.join(sorted(invalid))}")
            match_statuses = set(raw)

        try:
            result = run_export(
                job_id=options.get("job_id"),
                city_slug=options.get("city"),
                output_dir=Path(options["output"]),
                match_statuses=match_statuses,
                is_published=options["publish"],
                include_categories=not options["no_categories"],
                download_images=not options["no_images"],
            )
        except Exception as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(
                f"Exported {result.supplier_count} suppliers to {result.fixture_path}"
            )
        )
        self.stdout.write(f"Media root: {result.output_dir / 'media'}")
        self.stdout.write(f"Manifest: {result.manifest_path}")

        if result.skipped:
            self.stdout.write(self.style.WARNING(f"Skipped {len(result.skipped)} salons"))
        if result.image_errors:
            self.stdout.write(
                self.style.WARNING(f"Image download errors: {len(result.image_errors)}")
            )
        if result.validation_errors:
            self.stdout.write(
                self.style.ERROR(
                    f"Media validation errors: {len(result.validation_errors)}"
                )
            )
