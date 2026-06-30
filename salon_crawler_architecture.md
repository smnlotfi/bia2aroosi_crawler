# Salon Directory Crawler & Matcher — Implementation Guide

A Django + Celery system that discovers salon listing links from two directory sites, matches the same business across both sources, and scrapes/persists full profile data asynchronously.

This guide is written generically against two "site adapters" (`bia2aroosi`, `nobatan`) so it works for any city by only changing the two input listing URLs. Exact CSS selectors are **placeholders** — inspect the live HTML of each site before finalizing scrapers, since markup changes over time.

---

## 1. Project Structure

```
salon_crawler/
├── manage.py
├── config/                      # Django project settings
│   ├── settings/
│   │   ├── base.py
│   │   ├── dev.py
│   │   └── prod.py
│   ├── celery.py                # Celery app instance
│   └── urls.py
├── apps/
│   ├── crawling/                # Phase 1: jobs, raw links, scrapers
│   │   ├── models.py
│   │   ├── adapters/            # one module per source site
│   │   │   ├── base.py
│   │   │   ├── bia2aroosi.py
│   │   │   └── nobatan.py
│   │   ├── services/
│   │   │   ├── link_discovery.py
│   │   │   └── matching.py
│   │   ├── tasks.py
│   │   └── admin.py
│   ├── salons/                  # normalized salon data model layer
│   │   ├── models.py
│   │   ├── admin.py
│   │   └── serializers.py       # optional, for an API/dashboard
│   └── core/                    # shared utils: HTTP client, retry, dedupe
│       ├── http.py
│       └── text_utils.py
├── requirements.txt
└── .env
```

**Installed apps:** `apps.crawling`, `apps.salons`, `apps.core`, plus `django_celery_results` and `django_celery_beat` (optional, for scheduled re-crawls), `django.contrib.postgres` if using Postgres-specific fields (e.g. `TrigramSimilarity` for fuzzy matching).

---

## 2. Dependencies & Environment

```txt
# requirements.txt
Django>=4.2,<5.0
celery>=5.3
redis>=5.0
django-celery-results>=2.5
django-celery-beat>=2.5
httpx>=0.27          # async-capable HTTP client, HTTP/2 support
selectolax>=0.3       # fast HTML parsing (or beautifulsoup4 + lxml)
beautifulsoup4>=4.12
lxml>=5.0
tenacity>=8.2          # retry decorator for scraping
rapidfuzz>=3.6          # fast fuzzy string matching for name/address scoring
phonenumbers>=8.13       # phone normalization
psycopg2-binary>=2.9      # Postgres driver
python-dotenv>=1.0
```

`.env`:

```
DJANGO_SECRET_KEY=...
DJANGO_DEBUG=False
DATABASE_URL=postgres://user:pass@localhost:5432/salons
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/1
SCRAPER_USER_AGENT="SalonCrawler/1.0 (+contact@example.com)"
SCRAPER_REQUEST_DELAY_SECONDS=1.5
SCRAPER_CONCURRENCY=4
```

Use Postgres rather than SQLite: it gives you `JSONField`, trigram similarity (`pg_trgm`) for fuzzy text matching, and handles concurrent Celery writes far better.

---

## 3. Data Model Design

The schema separates **raw discovered links**, **cross-site matches**, and **normalized salon data**. This separation matters because Phase 1 and Phase 2 run independently and at different times — you don't want a half-scraped profile to corrupt your link-discovery bookkeeping, and you want to re-run matching without re-scraping.

### 3.1 `crawling` app

```python
# apps/crawling/models.py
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
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class RawSalonLink(models.Model):
    """A single profile URL discovered on a listing/pagination page."""

    crawl_job = models.ForeignKey(CrawlJob, on_delete=models.CASCADE, related_name="raw_links")
    source = models.CharField(max_length=20, choices=Source.choices)
    profile_url = models.URLField(max_length=500)
    list_name = models.CharField(max_length=255, blank=True)   # name as shown on listing card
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


class SalonMatch(models.Model):
    """A candidate or confirmed pairing between a bia2aroosi link and a nobatan link."""

    class ReviewStatus(models.TextChoices):
        AUTO_MATCHED = "auto", "Auto-matched (high confidence)"
        NEEDS_REVIEW = "review", "Needs manual review"
        CONFIRMED = "confirmed", "Confirmed"
        REJECTED = "rejected", "Rejected"

    crawl_job = models.ForeignKey(CrawlJob, on_delete=models.CASCADE, related_name="matches")
    bia2aroosi_link = models.ForeignKey(
        RawSalonLink, on_delete=models.CASCADE, related_name="+",
        limit_choices_to={"source": Source.BIA2AROOSI},
    )
    nobatan_link = models.ForeignKey(
        RawSalonLink, on_delete=models.CASCADE, related_name="+",
        null=True, blank=True,
        limit_choices_to={"source": Source.NOBATAN},
    )
    score = models.FloatField(default=0.0)            # 0.0–1.0 composite match confidence
    score_breakdown = models.JSONField(default=dict)   # {"name": 0.9, "phone": 1.0, "address": 0.4}
    review_status = models.CharField(max_length=20, choices=ReviewStatus.choices,
                                      default=ReviewStatus.NEEDS_REVIEW)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["bia2aroosi_link"], name="uniq_match_per_bia2aroosi_link"
            )
        ]
```

Unmatched links (a salon on only one site) simply have `nobatan_link = NULL` — Phase 2 still scrapes them; they just won't have a merged dual-source record.

### 3.2 `salons` app — normalized output

```python
# apps/salons/models.py
import uuid
from django.db import models
from apps.crawling.models import Source, RawSalonLink, SalonMatch


class Salon(models.Model):
    """The canonical, deduplicated business entity (merged across sources if matched)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    match = models.OneToOneField(
        SalonMatch, on_delete=models.SET_NULL, null=True, blank=True, related_name="salon"
    )
    name = models.CharField(max_length=255)
    normalized_phone = models.CharField(max_length=32, blank=True, db_index=True)
    city = models.CharField(max_length=100, db_index=True)
    address = models.TextField(blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class SalonProfile(models.Model):
    """Raw-but-structured data scraped from ONE source for one salon.
    Keeping one row per (salon, source) preserves provenance and lets you
    compare/audit what each site reported, instead of blindly overwriting."""

    salon = models.ForeignKey(Salon, on_delete=models.CASCADE, related_name="profiles")
    raw_link = models.OneToOneField(RawSalonLink, on_delete=models.CASCADE, related_name="profile")
    source = models.CharField(max_length=20, choices=Source.choices)

    name = models.CharField(max_length=255, blank=True)
    phone = models.CharField(max_length=32, blank=True)
    address = models.TextField(blank=True)
    rating = models.DecimalField(max_digits=3, decimal_places=2, null=True, blank=True)
    rating_count = models.PositiveIntegerField(null=True, blank=True)
    working_hours = models.JSONField(default=dict, blank=True)   # {"sat": "09:00-21:00", ...}
    services = models.JSONField(default=list, blank=True)         # [{"title": "...", "price": ...}]
    images = models.JSONField(default=list, blank=True)           # [url, url, ...]
    description = models.TextField(blank=True)
    raw_payload = models.JSONField(default=dict, blank=True)      # full extracted dict, for debugging

    scraped_at = models.DateTimeField(auto_now=True)
    scrape_error = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["salon", "source"], name="uniq_profile_per_salon_source")
        ]
```

**Rationale:**
- `RawSalonLink` ≠ `SalonProfile`: discovery and extraction are decoupled, so a failed scrape doesn't lose the fact that the link was discovered, and re-scraping doesn't require re-discovering links.
- `SalonProfile` is per-source, not merged into `Salon` directly — this avoids silently picking "whichever site finished scraping last" as the truth. A separate, optional `Salon`-level "best of" view/serializer can merge fields (e.g. prefer whichever source has a phone number) without losing the originals.
- `JSONField` for `services`, `working_hours`, `images` because schema varies between sites and even between listings on the same site; forcing these into normalized relational tables before you've seen real-world data variance is premature.
- `score_breakdown` stored as JSON on `SalonMatch` so you can audit/tune the matching algorithm later without re-scraping.

---

## 4. Phase 1 — Link Discovery

### 4.1 Adapter interface

```python
# apps/crawling/adapters/base.py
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
        self.client = client  # shared httpx.Client with retry/backoff wired in

    def iter_profile_links(self, listing_url: str) -> Iterator[DiscoveredLink]:
        """Yield every salon profile link across all paginated listing pages."""
        raise NotImplementedError
```

### 4.2 bia2aroosi adapter (pattern: numbered pagination)

```python
# apps/crawling/adapters/bia2aroosi.py
from selectolax.parser import HTMLParser
from urllib.parse import urljoin
from .base import BaseListingAdapter, DiscoveredLink


class Bia2AroosiAdapter(BaseListingAdapter):
    source = "bia2aroosi"

    def iter_profile_links(self, listing_url: str):
        page = 1
        seen = set()
        while True:
            url = listing_url if page == 1 else f"{listing_url.rstrip('/')}/page/{page}"
            resp = self.client.get(url)
            if resp.status_code == 404:
                break
            tree = HTMLParser(resp.text)

            cards = tree.css("a.salon-card")  # placeholder selector — verify on live page
            if not cards:
                break

            for card in cards:
                href = card.attributes.get("href")
                if not href:
                    continue
                full_url = urljoin(listing_url, href)
                if full_url in seen:
                    continue
                seen.add(full_url)
                yield DiscoveredLink(
                    profile_url=full_url,
                    list_name=(card.css_first(".salon-card__title") or card).text(strip=True),
                )

            next_link = tree.css_first("a.pagination__next")
            if not next_link:
                break
            page += 1
```

### 4.3 nobatan adapter (pattern: likely infinite-scroll / API-backed)

Many modern directory sites load listing results via an internal JSON API rather than server-rendered pagination. Inspect the Network tab for an XHR/fetch call (often `/api/...?page=N` or similar) — if one exists, prefer hitting it directly instead of parsing HTML, since it's faster and more stable.

```python
# apps/crawling/adapters/nobatan.py
from selectolax.parser import HTMLParser
from urllib.parse import urljoin
from .base import BaseListingAdapter, DiscoveredLink


class NobatanAdapter(BaseListingAdapter):
    source = "nobatan"

    def iter_profile_links(self, listing_url: str):
        # OPTION A — if the site exposes a JSON listing API, prefer this:
        # page = 1
        # while True:
        #     resp = self.client.get(f"{api_base}?page={page}")
        #     data = resp.json()
        #     if not data["results"]:
        #         break
        #     for item in data["results"]:
        #         yield DiscoveredLink(profile_url=item["url"], list_name=item["name"])
        #     page += 1

        # OPTION B — HTML parsing fallback
        page = 1
        seen = set()
        while True:
            resp = self.client.get(listing_url, params={"page": page})
            tree = HTMLParser(resp.text)
            cards = tree.css("a[data-testid='salon-card']")  # placeholder — verify selector
            if not cards:
                break
            for card in cards:
                href = card.attributes.get("href")
                full_url = urljoin(listing_url, href) if href else None
                if not full_url or full_url in seen:
                    continue
                seen.add(full_url)
                yield DiscoveredLink(profile_url=full_url, list_name=card.text(strip=True))
            page += 1
```

### 4.4 Shared HTTP client (retry, backoff, rate limiting)

```python
# apps/core/http.py
import time
import httpx
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

DEFAULT_HEADERS = {"User-Agent": "SalonCrawler/1.0 (+contact@example.com)"}


class ThrottledClient:
    def __init__(self, delay_seconds: float = 1.5, timeout: float = 15.0):
        self.delay = delay_seconds
        self._client = httpx.Client(headers=DEFAULT_HEADERS, timeout=timeout, follow_redirects=True)
        self._last_request = 0.0

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=20),
        retry=retry_if_exception_type((httpx.TransportError, httpx.HTTPStatusError)),
    )
    def get(self, url, **kwargs):
        elapsed = time.monotonic() - self._last_request
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)
        resp = self._client.get(url, **kwargs)
        self._last_request = time.monotonic()
        resp.raise_for_status()
        return resp
```

Self-throttling at the client level (rather than relying on Celery rate limits alone) keeps the discovery phase polite even when it's run synchronously outside Celery, e.g. from the admin or a management command.

### 4.5 Discovery service

```python
# apps/crawling/services/link_discovery.py
from apps.core.http import ThrottledClient
from apps.crawling.adapters.bia2aroosi import Bia2AroosiAdapter
from apps.crawling.adapters.nobatan import NobatanAdapter
from apps.crawling.models import CrawlJob, RawSalonLink, Source


def run_link_discovery(crawl_job: CrawlJob):
    client = ThrottledClient(delay_seconds=1.5)
    adapters = {
        Source.BIA2AROOSI: (Bia2AroosiAdapter(client), crawl_job.bia2aroosi_listing_url),
        Source.NOBATAN: (NobatanAdapter(client), crawl_job.nobatan_listing_url),
    }
    for source, (adapter, listing_url) in adapters.items():
        for link in adapter.iter_profile_links(listing_url):
            RawSalonLink.objects.update_or_create(
                crawl_job=crawl_job, source=source, profile_url=link.profile_url,
                defaults={"list_name": link.list_name, "list_thumbnail": link.list_thumbnail},
            )
```

---

## 5. Matching Algorithm (Phase 1, continued)

Run this only after both sources are fully discovered for the job.

### 5.1 Signals & scoring

| Signal | Weight | Notes |
|---|---|---|
| Normalized phone number exact match | 0.45 | Strongest signal; normalize via `phonenumbers` to E.164, strip country code variations |
| Name similarity (token-sort ratio) | 0.30 | Use `rapidfuzz.fuzz.token_sort_ratio` on normalized (lowercased, Persian-normalized) names |
| Address similarity | 0.20 | Token overlap / fuzzy ratio on normalized address strings |
| Geo proximity (if lat/lng available) | 0.05 (bonus) | Distance under ~150m is a strong corroborating signal |

A pair is **auto-matched** above a high threshold (e.g. ≥ 0.85), flagged **needs_review** in a middle band (e.g. 0.55–0.85), and discarded below that.

```python
# apps/crawling/services/matching.py
import phonenumbers
from rapidfuzz import fuzz
from apps.crawling.models import CrawlJob, RawSalonLink, SalonMatch, Source

AUTO_MATCH_THRESHOLD = 0.85
REVIEW_THRESHOLD = 0.55


def normalize_phone(raw: str, region="IR") -> str | None:
    try:
        num = phonenumbers.parse(raw, region)
        if phonenumbers.is_valid_number(num):
            return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)
    except Exception:
        pass
    return None


def normalize_text(s: str) -> str:
    return " ".join(s.replace("\u200c", " ").lower().split())


def score_pair(a: dict, b: dict) -> tuple[float, dict]:
    breakdown = {}

    name_score = fuzz.token_sort_ratio(normalize_text(a.get("name", "")),
                                        normalize_text(b.get("name", ""))) / 100
    breakdown["name"] = round(name_score, 3)

    phone_a, phone_b = normalize_phone(a.get("phone", "")), normalize_phone(b.get("phone", ""))
    phone_score = 1.0 if phone_a and phone_a == phone_b else 0.0
    breakdown["phone"] = phone_score

    addr_score = fuzz.token_set_ratio(normalize_text(a.get("address", "")),
                                       normalize_text(b.get("address", ""))) / 100
    breakdown["address"] = round(addr_score, 3)

    composite = name_score * 0.30 + phone_score * 0.45 + addr_score * 0.20
    breakdown["composite_pre_geo"] = round(composite, 3)
    return composite, breakdown


def run_matching(crawl_job: CrawlJob):
    """NOTE: name/phone/address used here must come from *light-touch* scraping
    of listing cards or a quick profile fetch — see Section 5.2."""
    bia_links = RawSalonLink.objects.filter(crawl_job=crawl_job, source=Source.BIA2AROOSI)
    nob_links = list(RawSalonLink.objects.filter(crawl_job=crawl_job, source=Source.NOBATAN))

    for bia in bia_links:
        best_score, best_match, best_breakdown = 0.0, None, {}
        for nob in nob_links:
            score, breakdown = score_pair(
                {"name": bia.list_name}, {"name": nob.list_name}
            )
            if score > best_score:
                best_score, best_match, best_breakdown = score, nob, breakdown

        status = (
            SalonMatch.ReviewStatus.AUTO_MATCHED if best_score >= AUTO_MATCH_THRESHOLD
            else SalonMatch.ReviewStatus.NEEDS_REVIEW if best_score >= REVIEW_THRESHOLD
            else None
        )
        if status:
            SalonMatch.objects.update_or_create(
                bia2aroosi_link=bia,
                defaults={
                    "crawl_job": crawl_job,
                    "nobatan_link": best_match,
                    "score": best_score,
                    "score_breakdown": best_breakdown,
                    "review_status": status,
                },
            )
        else:
            SalonMatch.objects.update_or_create(
                bia2aroosi_link=bia,
                defaults={"crawl_job": crawl_job, "nobatan_link": None,
                          "score": best_score, "score_breakdown": best_breakdown,
                          "review_status": SalonMatch.ReviewStatus.NEEDS_REVIEW},
            )
```

### 5.2 Important caveat: matching needs *some* extracted data

Listing cards alone usually only give a name (and maybe a thumbnail), which is a weak signal on its own. Two realistic strategies:

1. **Two-pass approach (recommended):** Run a cheap "light scrape" of just name/phone/address from each profile page first (Phase 1.5), feed that into matching, *then* run full Phase 2 extraction only for confirmed/auto-matched pairs plus unmatched singles. This avoids wasting full-detail scraping on certain mismatches but costs one extra fetch per page.
2. **Single-pass with deferred matching:** Run full Phase 2 extraction for everything first (cheap since it's async/parallel anyway), then run `run_matching` against the now-populated `SalonProfile` data (much higher quality signal: real phone numbers and addresses, not just names). This is simpler operationally and usually preferable unless scrape volume is very large.

This guide adopts **approach 2** in the Celery task chain below since it removes a fragile "light scrape" code path; if your dataset is large (>5,000 salons/city) switch to approach 1 to control scraping cost.

---

## 6. Phase 2 — Celery Task Design

### 6.1 Celery app setup

```python
# config/celery.py
import os
from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.prod")
app = Celery("salon_crawler")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
```

```python
# config/settings/base.py (relevant excerpt)
CELERY_BROKER_URL = os.environ["CELERY_BROKER_URL"]
CELERY_RESULT_BACKEND = os.environ["CELERY_RESULT_BACKEND"]
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TASK_TIME_LIMIT = 120
CELERY_TASK_SOFT_TIME_LIMIT = 90
CELERY_TASK_DEFAULT_RETRY_DELAY = 30
CELERY_WORKER_PREFETCH_MULTIPLIER = 1            # important for long-ish HTTP tasks
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_ROUTES = {
    "apps.crawling.tasks.scrape_profile": {"queue": "scraping"},
    "apps.crawling.tasks.run_matching_task": {"queue": "default"},
}
INSTALLED_APPS += ["django_celery_results", "django_celery_beat"]
```

Run a **dedicated `scraping` queue** with limited concurrency (e.g. `-c 4`) so you don't hammer either source site, separate from a `default` queue for orchestration tasks.

### 6.2 Task signatures

```python
# apps/crawling/tasks.py
from celery import shared_task, chord, group
from django.db import transaction
from apps.crawling.models import CrawlJob, RawSalonLink
from apps.crawling.services.link_discovery import run_link_discovery
from apps.crawling.services.matching import run_matching
from apps.crawling.adapters.bia2aroosi import Bia2AroosiAdapter
from apps.crawling.adapters.nobatan import NobatanAdapter
from apps.core.http import ThrottledClient
from apps.salons.models import Salon, SalonProfile


ADAPTERS = {"bia2aroosi": Bia2AroosiAdapter, "nobatan": NobatanAdapter}


@shared_task(bind=True, max_retries=2)
def discover_links_task(self, crawl_job_id):
    job = CrawlJob.objects.get(id=crawl_job_id)
    job.status = CrawlJob.Status.DISCOVERING
    job.save(update_fields=["status"])
    try:
        run_link_discovery(job)
    except Exception as exc:
        job.status, job.error_message = CrawlJob.Status.FAILED, str(exc)
        job.save(update_fields=["status", "error_message"])
        raise self.retry(exc=exc, countdown=60)

    job.status = CrawlJob.Status.SCRAPING
    job.save(update_fields=["status"])
    # fan out one scrape task per discovered link, then run matching once all finish
    link_ids = list(RawSalonLink.objects.filter(crawl_job=job).values_list("id", flat=True))
    chord(
        group(scrape_profile.s(link_id) for link_id in link_ids)
    )(finalize_scrape_phase.s(crawl_job_id))


@shared_task(
    bind=True, max_retries=3, default_retry_delay=30,
    autoretry_for=(Exception,), retry_backoff=True, retry_jitter=True,
)
def scrape_profile(self, raw_link_id):
    """Scrape ONE salon profile page and persist a SalonProfile row.
    Idempotent: safe to re-run (update_or_create on raw_link)."""
    link = RawSalonLink.objects.select_related().get(id=raw_link_id)
    adapter_cls = ADAPTERS[link.source]
    client = ThrottledClient(delay_seconds=1.0)
    adapter = adapter_cls(client)

    try:
        data = adapter.extract_profile(link.profile_url)  # see Section 7
    except Exception as exc:
        SalonProfile.objects.update_or_create(
            raw_link=link, defaults={"source": link.source, "scrape_error": str(exc)}
        )
        link.is_scraped = True
        link.save(update_fields=["is_scraped"])
        raise

    with transaction.atomic():
        salon, _ = Salon.objects.get_or_create(
            id=_resolve_salon_id_for_link(link),
            defaults={"name": data["name"], "city": data.get("city", ""),
                      "address": data.get("address", "")},
        )
        SalonProfile.objects.update_or_create(
            raw_link=link,
            defaults={
                "salon": salon, "source": link.source,
                "name": data.get("name", ""), "phone": data.get("phone", ""),
                "address": data.get("address", ""), "rating": data.get("rating"),
                "rating_count": data.get("rating_count"),
                "working_hours": data.get("working_hours", {}),
                "services": data.get("services", []),
                "images": data.get("images", []),
                "description": data.get("description", ""),
                "raw_payload": data, "scrape_error": "",
            },
        )
    link.is_scraped = True
    link.save(update_fields=["is_scraped"])
    return str(raw_link_id)


def _resolve_salon_id_for_link(link):
    """Reuse an existing Salon if this link is already part of a SalonMatch
    pointing to an already-scraped sibling; otherwise mint a new UUID."""
    import uuid
    match = link.salonmatch_set.first() if hasattr(link, "salonmatch_set") else None
    # simplified placeholder — in practice check both FK directions on SalonMatch
    return uuid.uuid4()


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
        job.status, job.error_message = CrawlJob.Status.FAILED, str(exc)
        job.save(update_fields=["status", "error_message"])
        raise self.retry(exc=exc, countdown=60)
    job.status = CrawlJob.Status.DONE
    job.save(update_fields=["status"])
```

**Chaining strategy:** `discover_links_task` → fan-out `group(scrape_profile...)` → `chord` callback `finalize_scrape_phase` → `run_matching_task`. Using a `chord` (not a plain chain) is important because Phase 2 must wait for *all* per-salon scrapes to finish before matching runs against complete data — a chord's callback only fires once every task in the group completes.

**Retry logic:** `scrape_profile` uses `autoretry_for` with exponential backoff + jitter, capped at 3 attempts, so transient network failures/rate limiting on the target sites self-heal without manual intervention; permanent failures (e.g. 404, page removed) are recorded in `scrape_error` rather than retried forever — add a check in the adapter to raise a non-retryable exception subclass for 4xx errors if you want to short-circuit retries for those.

### 6.3 Triggering a job

```python
# apps/crawling/services/start_job.py
from apps.crawling.models import CrawlJob
from apps.crawling.tasks import discover_links_task


def start_crawl_job(city_slug, bia2aroosi_url, nobatan_url):
    job = CrawlJob.objects.create(
        city_slug=city_slug,
        bia2aroosi_listing_url=bia2aroosi_url,
        nobatan_listing_url=nobatan_url,
    )
    discover_links_task.delay(job.id)
    return job
```

Expose this via a management command (`./manage.py start_crawl karaj <url1> <url2>`) or a small admin action/API endpoint.

---

## 7. Profile Extraction Skeleton (Phase 2 detail)

Each adapter additionally implements `extract_profile`:

```python
# apps/crawling/adapters/bia2aroosi.py (continued)
class Bia2AroosiAdapter(BaseListingAdapter):
    ...
    def extract_profile(self, profile_url: str) -> dict:
        resp = self.client.get(profile_url)
        tree = HTMLParser(resp.text)

        name = (tree.css_first("h1.salon-title") or _empty()).text(strip=True)
        phone = (tree.css_first(".salon-phone") or _empty()).text(strip=True)
        address = (tree.css_first(".salon-address") or _empty()).text(strip=True)
        rating_el = tree.css_first(".salon-rating__value")
        rating = float(rating_el.text(strip=True)) if rating_el else None

        services = [
            {"title": s.css_first(".service-title").text(strip=True),
             "price": s.css_first(".service-price").text(strip=True) if s.css_first(".service-price") else None}
            for s in tree.css(".service-item")
        ]
        images = [img.attributes.get("src") for img in tree.css(".gallery img") if img.attributes.get("src")]
        working_hours = self._parse_hours(tree)

        return {
            "name": name, "phone": phone, "address": address, "rating": rating,
            "services": services, "images": images, "working_hours": working_hours,
            "description": (tree.css_first(".salon-description") or _empty()).text(strip=True),
        }

    @staticmethod
    def _parse_hours(tree) -> dict:
        # Adapt to actual markup; many sites use a table or a list of day/hour rows.
        hours = {}
        for row in tree.css(".working-hours__row"):
            day = row.css_first(".day").text(strip=True)
            time_range = row.css_first(".hours").text(strip=True)
            hours[day] = time_range
        return hours


def _empty():
    class _E:
        def text(self, strip=False): return ""
    return _E()
```

The `nobatan` adapter mirrors this with its own selectors/JSON-API parsing. If either site embeds structured data (`<script type="application/ld+json">` with `LocalBusiness`/`BeautySalon` schema — common on directory sites for SEO), prefer parsing that JSON-LD block first and only fall back to CSS selectors for fields it omits; it's far more stable than scraping rendered HTML.

---

## 8. Step-by-Step Implementation Order

1. **Bootstrap project** — Django project/apps skeleton, Postgres + Redis running locally (docker-compose recommended), base settings, `.env`.
2. **Models first** — implement and migrate `CrawlJob`, `RawSalonLink`, `SalonMatch`, `Salon`, `SalonProfile`. Register all in `admin.py` immediately — the admin becomes your debugging dashboard for the rest of the build.
3. **Core HTTP client** — `ThrottledClient` with retry/backoff; test manually against both target sites with a one-off script to confirm response codes, headers needed, and whether either site needs JS rendering (if so, you'll need Playwright instead of httpx for that adapter — check this early, it changes the whole adapter design).
4. **bia2aroosi listing adapter** — implement `iter_profile_links`, run via a management command against the real Karaj URL, verify selectors against actual HTML, store results via `run_link_discovery` for a manually created `CrawlJob`.
5. **nobatan listing adapter** — same, including checking for an internal JSON API before falling back to HTML parsing.
6. **Profile extraction methods** — implement `extract_profile` for both adapters against a handful of real profile URLs; iterate on selectors until fields populate correctly; check for JSON-LD first.
7. **Celery wiring** — `config/celery.py`, settings, run `celery -A config worker -Q scraping,default -l info` locally, confirm a trivial task executes against Redis.
8. **`scrape_profile` task** — wire adapter extraction into the task, test against a single `RawSalonLink`, confirm `SalonProfile` rows populate and retries behave correctly (simulate failure by pointing at a bad URL).
9. **Matching algorithm** — implement `score_pair`/`run_matching` against already-scraped `SalonProfile` data (approach 2 from Section 5.2); manually inspect a sample of `SalonMatch` rows in the admin and tune thresholds/weights against real results.
10. **Full orchestration** — wire `discover_links_task` → `chord(scrape_profile...)` → `finalize_scrape_phase` → `run_matching_task`; trigger via `start_crawl_job("karaj", BIA2AROOSI_URL, NOBATAN_URL)` and watch a job go from `pending` to `done`.
11. **Operational hardening** — add `django_celery_beat` if you want scheduled re-crawls (e.g. weekly refresh per city), add structured logging per task, add a simple status page/admin view summarizing `CrawlJob` progress (`raw_links.count()`, `is_scraped` ratio, match counts).
12. **Scale out** — once correctness is confirmed on Karaj, generalize the trigger to accept arbitrary city listing URLs (already supported by the schema), and consider per-domain concurrency caps in Celery (`worker -Q scraping --concurrency=4` and possibly separate queues per source if one site is more rate-limit-sensitive than the other).

---

## 9. Operational Notes

- **Respect `robots.txt` and rate limits.** Set a real `User-Agent` with contact info, keep per-request delays, and consider caching listing pages during development to avoid re-hitting the live sites on every test run.
- **Idempotency.** Every task is safe to re-run: `update_or_create` keyed on stable unique constraints (`crawl_job + source + profile_url` for links, `salon + source` for profiles) means re-running a crawl job or retrying a task never creates duplicates.
- **JS-rendered pages.** If either site requires JavaScript execution to reveal profile links or fields (check by diffing `requests`/`httpx` output against what you see in the browser), swap that adapter's transport for `playwright` (sync API works fine inside a Celery task) — the adapter interface above doesn't need to change, only the internals of `iter_profile_links`/`extract_profile`.
- **Re-crawls.** Because `CrawlJob` is per-run, historical data is naturally versioned — you can diff `SalonProfile.scraped_at` snapshots over time to track salon data changes, or add a `is_latest` flag if you only want current state.
