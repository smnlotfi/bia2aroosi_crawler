# Prompt: Crawl salon data into a supplier/service seed JSON

You are writing a crawler that scrapes a salon/beauty-service directory site and outputs a
single JSON file describing suppliers (salons) and the services they offer, so it can be
imported into the booking backend as seed data.

Output **one JSON file** shaped like this:

```json
{
  "suppliers": [ { ...supplier object... } ],
  "errors": [ "any per-supplier crawl error strings, for suppliers you skipped entirely" ]
}
```

## Step order: download images before writing JSON

For every image you intend to reference (supplier logo, supplier cover, gallery photos,
per-service image), **download it to local disk first**, under a path like
`/{supplier_slug}/logo.png`, `/{supplier_slug}/gallery/01.jpg`, etc. Only ever put a
**local path** you actually saved a file to into the output JSON — never a remote URL.
Placeholders (see below) are the one exception: they already exist on disk, so just
reference their path directly without downloading anything.

## Placeholders

Two of the image fields below are placeholder-only or placeholder-on-miss. The shared
placeholder assets already exist under `/_shared/` in the project's media storage:

| Placeholder | Path |
|---|---|
| Generic supplier logo | `/_shared/pinkibook_icon.png` |
| Hair service icon | `/_shared/hair.png` |
| Nail service icon | `/_shared/nail.png` |
| Lash/brow service icon | `/_shared/eyebrow.png` |
| Makeup service icon | `/_shared/makeup.png` |
| Skincare service icon | `/_shared/skin-beauty.png` |
| Bridal service icon | `/_shared/bride.png` |
| Cover image | *(none yet — see note under `cover_image` below)* |

## Supplier object

| Field | Type | Required or nullable |
|---|---|---|
| `display_name` | string | **Required.** Never null — skip the supplier entirely if you can't find a name. |
| `slug` | string | **Required, must be unique across the whole file.** ASCII/ latin, ok to derive from the source site's own slug or `id`. |
| `bio` | string | Nullable → use `""` if not found. |
| `logo` | string (local path) | **Always the placeholder** `/_shared/pinkibook_icon.png`. Do not crawl or download the site's real logo for this field — every supplier gets the same placeholder, unconditionally. |
| `cover_image` | string (local path) | Never `null`. Try to download a real cover photo (e.g. the first/best gallery image) and use it; if you can't find one, fall back to a placeholder. There isn't a dedicated cover placeholder asset yet — until one is added at `/_shared/cover_placeholder.jpg`, fall back to `/_shared/pinkibook_icon.png` as a stopgap. |
| `address_line` | string | Nullable → `""` if not found. |
| `province_code` | string | Nullable → `""` if not found. Use the backend's 2-letter province codes if you can map them; otherwise leave empty rather than guessing. |
| `city_code` | string | Nullable → `""` if not found, same mapping caveat as `province_code`. |
| `latitude` | number or `null` | Nullable — omit rather than guess if the source page has no map/geo data. |
| `longitude` | number or `null` | Nullable, paired with `latitude`. |
| `instagram_url` | string or `null` | Nullable. |
| `telegram_url` | string or `null` | Nullable. |
| `whatsapp_url` | string or `null` | Nullable. |
| `website_url` | string or `null` | Nullable. |
| `phones` | array of `{ "phone": string, "label": string }` | **At least one entry strongly preferred** — a supplier with zero usable phone numbers can't get a login account during import. `label` is nullable → `""`. |
| `gallery_items` | array of `{ "image": string (local path), "caption": string }` | Nullable → `[]` if no photos found. Real downloaded images only (no placeholder needed here — an empty gallery is fine, an empty gallery item is not). |
| `personnel` | array of `{ "name": string, "family_name": string, "position": string }` | Nullable → `[]` if the source doesn't list staff. |
| `average_rating` | number (1–5) or `null` | Nullable. See **Reviews and ratings** below — this is a crawled snapshot, not a real aggregate. |
| `rated_service_count` | integer or `null` | Nullable, paired with `average_rating`. |
| `services` | array of service objects, see below | **Required, at least one entry** — a supplier with no services isn't useful seed data. |
| `source_profile_url` | string | **Required** — the page you crawled this from, for traceability/re-crawling. |

Do **not** include an `is_published` or `is_verified` field on the supplier object — those
are business-trust flags the backend sets itself, not something a crawler can determine:
- Imported suppliers are published (visible) by default.
- Imported suppliers are **always unverified** (`is_verified: false`) regardless of anything
  on the source site (a "verified" badge on the source site does not mean this business has
  been vetted by us) — verification only ever happens through our own manual process later.

## Service object (nested under a supplier, in `services[]`)

| Field | Type | Required or nullable |
|---|---|---|
| `name` | string | **Required.** |
| `slug` | string | **Required, unique within this supplier's own services** (not globally). Unicode/Persian is fine here. |
| `description` | string | Nullable → `""` if not found. |
| `price` | number or `null` | Nullable — if the source page doesn't list a price, output `null` rather than guessing one. |
| `duration_minutes` | integer or `null` | Nullable, same rule as `price`. |
| `category` | string | **Required** — must exactly match a `name` from `categories_seed.json` (see **Category list** below). Prefer the most specific (deepest/sub-) category that matches what the source calls the service; fall back to its parent category name if nothing more specific fits. Never invent a category name that isn't in that file. |
| `image` | string (local path) | Never `null`. Try to download a real per-service photo; if you can't find one, fall back to the shared icon for the service's top-level category (see the **Placeholders** table — e.g. any service under "خدمات مو" falls back to `/_shared/hair.png`). If the category has no dedicated icon (currently only "خدمات عمومی" and its children), fall back to `/_shared/pinkibook_icon.png`. |
| `personnel` | array of strings (personnel names) or `[]` | Nullable → `[]` if not attributable to specific staff. |
| `average_rating` | number (1–5) or `null` | Nullable. See **Reviews and ratings** below. |
| `review_count` | integer or `null` | Nullable, paired with `average_rating`. |
| `comments` | array, see **Reviews and ratings** below | Nullable → `[]` if the source has no reviews for this service. |

**A service should always be imported as active, even when `price` and/or `duration_minutes`
are `null`.** Do not withhold or deactivate a service just because pricing/duration wasn't on
the source page — list it now, real values can be filled in later by the supplier or an
admin. (This is a change from the last import batch, which marked price/duration-less
services inactive — going forward, treat them as active on creation regardless.)

## Category list

Every `category` value must match one of these `name`s exactly (from `categories_seed.json`,
parent categories with their subcategories indented):

- خدمات مو
  - اکستنشن و بافت مو
  - لاین اکستنشن مو
  - لاین بافت مو
  - لاین تخصصی رنگ و لایت
  - لاین کراتین و احیا مو
  - لاین کوپ و کوتاهی مو
  - کراتین و پروتئین تراپی و بوتاکس تخصصی
  - کوتاهی تخصصی مو
- خدمات ناخن
  - لاین تخصصی ناخن
  - لاین تخصصی ناخن و پدیکور
  - لاین پدیکور ریلکسی و درمانی و کف‌سابی
- خدمات مژه و ابرو
  - لاین اصلاح ابرو
  - لاین اکستنشن مژه
  - لیفت و لمینیت مژه و ابرو
  - مژه موقت
- خدمات میکاپ و گریم
  - لاین vip میکاپ و شینیون همراه
  - لاین آرایش دائم
  - لاین میکاپ و شینیون
  - میکاپ حرفه‌ای و استایل مو
- خدمات پوست و زیبایی
  - لاین درمانی و پاکسازی پوست
  - لاین ماساژ
- خدمات ویژه عروس
  - لاین Vip و Cip عروس
  - پکیج‌های اختصاصی عروس
- خدمات عمومی
  - وکس و بند

## Reviews and ratings

Crawl whatever comments/score data the source page exposes per service (star rating,
review text, reviewer display name, date if shown). Put it in the `comments` array on the
service object:

```json
"comments": [
  { "rating": 5, "comment": "عالی بود", "author_name": "زهرا", "date": "2026-05-01" }
]
```

`rating` is 1–5, `comment`/`author_name`/`date` are nullable strings (`null` if not shown).

Also roll the same source data up into `average_rating` / `review_count` (service-level) and
`average_rating` / `rated_service_count` (supplier-level, averaged across its services) as a
plain numeric snapshot.

**Important limitation to be aware of, not something to solve in the crawler:** the backend's
real review system (`ServiceReview`) requires every review to be tied to an actual completed
`Booking` and a real customer account — there is no path to import anonymous scraped comments
as real reviews without fabricating fake bookings, which would also pollute real booking/revenue
stats. So:
- `comments[]` is captured for reference only — it will **not** be turned into real
  `ServiceReview` rows by the import step described here.
- The `average_rating`/`review_count` snapshot fields are a one-time cosmetic import. The
  backend recalculates both fields from real `ServiceReview` rows the moment any real review
  gets approved or rejected for that service/supplier — at that point your crawled snapshot is
  overwritten by the real (likely lower or empty) number. That's expected, not a bug.

## Summary of the must-follow business rules

1. **`is_active: true`** for every imported service, unconditionally — never gate this on
   whether `price`/`duration_minutes` were crawlable.
2. **`is_verified: false`** for every imported supplier, unconditionally — this is never
   something a crawler sets to `true`, no matter what the source site claims.
3. **`logo` is always the placeholder** `/_shared/pinkibook_icon.png` — never attempt to
   crawl or download a supplier's real logo.
4. **`cover_image` and each service's `image` are never `null`** — download a real photo if
   you can find one, otherwise fall back to the placeholders described above.
5. **Every non-placeholder image path must point to a file you actually downloaded** —
   never write a remote URL into the output JSON.
6. **`category` must match a name in `categories_seed.json`** — never a name you made up.
