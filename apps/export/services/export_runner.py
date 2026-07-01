import json
from dataclasses import dataclass, field
from pathlib import Path

from apps.crawling.models import CrawlJob, SalonMatch
from apps.export.canonical import salon_to_canonical
from apps.export.fixture.builder import build_supplier_fixtures, service_category_fixtures
from apps.export.fixture.pk_allocator import PkAllocator
from apps.export.fixture.validators import validate_canonical, validate_fixture_records
from apps.export.images.downloader import ImageDownloader
from apps.export.images.roles import assign_image_roles
from apps.export.mappers.phone import assign_user_login_phone
from apps.salons.models import Salon


@dataclass
class ExportResult:
    output_dir: Path
    fixture_path: Path
    manifest_path: Path
    supplier_count: int
    skipped: list[dict] = field(default_factory=list)
    image_errors: list[dict] = field(default_factory=list)
    validation_errors: list[str] = field(default_factory=list)


def _salons_for_job(
    job: CrawlJob,
    match_statuses: set[str] | None,
) -> list[Salon]:
    salon_ids = (
        Salon.objects.filter(
            profiles__raw_link__crawl_job=job,
            profiles__scrape_error="",
        )
        .distinct()
        .values_list("id", flat=True)
    )

    if not match_statuses:
        return list(
            Salon.objects.filter(id__in=salon_ids).prefetch_related(
                "profiles__raw_link__crawl_job"
            )
        )

    matched_bia_ids = SalonMatch.objects.filter(
        crawl_job=job,
        review_status__in=match_statuses,
        bia2aroosi_link__profile__salon_id__in=salon_ids,
    ).values_list("bia2aroosi_link__profile__salon_id", flat=True)

    matched_nob_ids = SalonMatch.objects.filter(
        crawl_job=job,
        review_status__in=match_statuses,
        nobatan_link__profile__salon_id__in=salon_ids,
    ).values_list("nobatan_link__profile__salon_id", flat=True)

    allowed_ids = set(matched_bia_ids) | set(matched_nob_ids)
    return list(
        Salon.objects.filter(id__in=allowed_ids).prefetch_related(
            "profiles__raw_link__crawl_job"
        )
    )


def run_export(
    *,
    job_id: str | None = None,
    city_slug: str | None = None,
    output_dir: Path,
    match_statuses: set[str] | None = None,
    is_published: bool = False,
    include_categories: bool = True,
    download_images: bool = True,
) -> ExportResult:
    if job_id:
        job = CrawlJob.objects.get(id=job_id)
    elif city_slug:
        job = CrawlJob.objects.filter(city_slug=city_slug).order_by("-created_at").first()
        if not job:
            raise CrawlJob.DoesNotExist(f"No crawl job for city '{city_slug}'")
    else:
        job = CrawlJob.objects.order_by("-created_at").first()
        if not job:
            raise CrawlJob.DoesNotExist("No crawl jobs found")

    output_dir = output_dir.resolve()
    media_root = output_dir / "media"
    fixture_path = output_dir / "suppliers_seed.json"
    manifest_path = output_dir / "manifest.json"

    salons = _salons_for_job(job, match_statuses)
    allocator = PkAllocator()
    used_slugs: set[str] = set()
    claimed_user_phones: set[str] = set()
    all_records: list[dict] = []
    manifest_suppliers: list[dict] = []
    skipped: list[dict] = []

    if include_categories:
        all_records.extend(service_category_fixtures())

    with ImageDownloader(media_root=media_root) as downloader:
        for salon in salons:
            canonical = salon_to_canonical(salon, job.city_slug, used_slugs)
            if not canonical:
                skipped.append({"salon_id": str(salon.id), "reason": "no valid profile"})
                continue

            validation = validate_canonical(canonical)
            if validation:
                skipped.append(
                    {
                        "salon_id": str(salon.id),
                        "name": canonical.display_name,
                        "errors": validation,
                    }
                )
                continue

            _, pks = allocator.next_supplier()
            pks.phones = [allocator.next_phone_pk() for _ in canonical.phones]
            canonical.user_phone = assign_user_login_phone(
                canonical.phones[0], pks.user, claimed_user_phones
            )
            login_is_placeholder = canonical.user_phone != canonical.phones[0]

            downloaded_images: dict = {}
            if download_images:
                for assignment in assign_image_roles(canonical):
                    if assignment.url in downloaded_images:
                        continue
                    result = downloader.download(
                        assignment.url,
                        canonical.slug,
                        assignment.filename_suffix,
                        assignment.purpose,
                    )
                    if result:
                        downloaded_images[assignment.url] = result

                for index, service in enumerate(canonical.services, start=1):
                    url = service.get("image_url")
                    if not url or url in downloaded_images:
                        continue
                    result = downloader.download(
                        url,
                        canonical.slug,
                        f"service-{index:02d}",
                        "service_image",
                    )
                    if result:
                        downloaded_images[url] = result

            supplier_records = build_supplier_fixtures(
                canonical,
                pks,
                downloaded_images,
                is_published=is_published,
            )
            all_records.extend(supplier_records)
            manifest_suppliers.append(
                {
                    "salon_id": str(salon.id),
                    "supplier_pk": pks.supplier,
                    "user_pk": pks.user,
                    "slug": canonical.slug,
                    "display_name": canonical.display_name,
                    "sources": canonical.source_profiles,
                    "image_count": len(downloaded_images),
                    "user_phone": canonical.user_phone,
                    "contact_phone": canonical.phones[0],
                    "user_phone_is_placeholder": login_is_placeholder,
                }
            )

        image_errors = downloader.errors if download_images else []

    media_validation = validate_fixture_records(all_records, media_root) if download_images else []
    output_dir.mkdir(parents=True, exist_ok=True)
    with fixture_path.open("w", encoding="utf-8") as f:
        json.dump(all_records, f, ensure_ascii=False, indent=2)

    manifest = {
        "crawl_job_id": str(job.id),
        "city_slug": job.city_slug,
        "supplier_count": len(manifest_suppliers),
        "record_count": len(all_records),
        "skipped": skipped,
        "image_errors": image_errors,
        "validation_errors": media_validation,
        "suppliers": manifest_suppliers,
    }
    with manifest_path.open("w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    return ExportResult(
        output_dir=output_dir,
        fixture_path=fixture_path,
        manifest_path=manifest_path,
        supplier_count=len(manifest_suppliers),
        skipped=skipped,
        image_errors=image_errors,
        validation_errors=media_validation,
    )
