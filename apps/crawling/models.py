import uuid

from django.db import models


class Source(models.TextChoices):
    BIA2AROOSI = "bia2aroosi", "Bia2Aroosi"
    NOBATAN = "nobatan", "Nobatan"


class CrawlJob(models.Model):
    """One run of Phase 1 for a given city, across both sites."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        DISCOVERING = "discovering", "Discovering links"
        MATCHING = "matching", "Matching"
        SCRAPING = "scraping", "Scraping profiles"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    city_slug = models.SlugField(max_length=100)
    bia2aroosi_listing_url = models.URLField()
    nobatan_listing_url = models.URLField()
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.city_slug} ({self.status})"


class RawSalonLink(models.Model):
    """A single profile URL discovered on a listing/pagination page."""

    crawl_job = models.ForeignKey(
        CrawlJob, on_delete=models.CASCADE, related_name="raw_links"
    )
    source = models.CharField(max_length=20, choices=Source.choices)
    profile_url = models.URLField(max_length=500)
    list_name = models.CharField(max_length=255, blank=True)
    list_thumbnail = models.URLField(blank=True)
    discovered_at = models.DateTimeField(auto_now_add=True)
    is_scraped = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["crawl_job", "source", "profile_url"],
                name="uniq_link_per_job_source",
            )
        ]
        indexes = [models.Index(fields=["source", "profile_url"])]

    def __str__(self):
        return f"{self.source}: {self.list_name or self.profile_url}"


class SalonMatch(models.Model):
    """A candidate or confirmed pairing between a bia2aroosi link and a nobatan link."""

    class ReviewStatus(models.TextChoices):
        AUTO_MATCHED = "auto", "Auto-matched (high confidence)"
        NEEDS_REVIEW = "review", "Needs manual review"
        CONFIRMED = "confirmed", "Confirmed"
        REJECTED = "rejected", "Rejected"

    crawl_job = models.ForeignKey(
        CrawlJob, on_delete=models.CASCADE, related_name="matches"
    )
    bia2aroosi_link = models.ForeignKey(
        RawSalonLink,
        on_delete=models.CASCADE,
        related_name="bia2aroosi_matches",
        limit_choices_to={"source": Source.BIA2AROOSI},
    )
    nobatan_link = models.ForeignKey(
        RawSalonLink,
        on_delete=models.CASCADE,
        related_name="nobatan_matches",
        null=True,
        blank=True,
        limit_choices_to={"source": Source.NOBATAN},
    )
    score = models.FloatField(default=0.0)
    score_breakdown = models.JSONField(default=dict)
    review_status = models.CharField(
        max_length=20,
        choices=ReviewStatus.choices,
        default=ReviewStatus.NEEDS_REVIEW,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["bia2aroosi_link"], name="uniq_match_per_bia2aroosi_link"
            )
        ]

    def __str__(self):
        return f"Match {self.score:.2f} ({self.review_status})"
