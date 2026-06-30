import uuid

from django.db import models

from apps.crawling.models import RawSalonLink, SalonMatch, Source


class Salon(models.Model):
    """The canonical, deduplicated business entity (merged across sources if matched)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    match = models.OneToOneField(
        SalonMatch,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="salon",
    )
    name = models.CharField(max_length=255)
    normalized_phone = models.CharField(max_length=32, blank=True, db_index=True)
    city = models.CharField(max_length=100, db_index=True)
    address = models.TextField(blank=True)
    latitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class SalonProfile(models.Model):
    """Raw-but-structured data scraped from ONE source for one salon."""

    salon = models.ForeignKey(Salon, on_delete=models.CASCADE, related_name="profiles")
    raw_link = models.OneToOneField(
        RawSalonLink, on_delete=models.CASCADE, related_name="profile"
    )
    source = models.CharField(max_length=20, choices=Source.choices)

    name = models.CharField(max_length=255, blank=True)
    phone = models.CharField(max_length=32, blank=True)
    address = models.TextField(blank=True)
    rating = models.DecimalField(max_digits=3, decimal_places=2, null=True, blank=True)
    rating_count = models.PositiveIntegerField(null=True, blank=True)
    working_hours = models.JSONField(default=dict, blank=True)
    services = models.JSONField(default=list, blank=True)
    images = models.JSONField(default=list, blank=True)
    description = models.TextField(blank=True)
    raw_payload = models.JSONField(default=dict, blank=True)

    scraped_at = models.DateTimeField(auto_now=True)
    scrape_error = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["salon", "source"], name="uniq_profile_per_salon_source"
            )
        ]

    def __str__(self):
        return f"{self.name or self.raw_link_id} ({self.source})"
