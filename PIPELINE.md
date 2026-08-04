# Data pipeline

One script: `build_seed.py`.

```bash
python3 build_seed.py
```

It reads `tehran_karaj_salons.xlsx` (the main file — `slug`,
`source_profile_url`, `province_code`, `city_code` per salon), crawls each
salon's bia2aroosi.com profile page fresh, downloads every real photo it
finds to `images/<slug>/...`, and writes `tehran_karaj_suppliers_seed.json`
in the shape `crawler_seed_prompt.md` specifies.

## Placeholder images

`pinkibook_icon.png`, `hair.png`, `nail.png`, `eyebrow.png`, `makeup.png`,
`skin-beauty.png`, `bride.png` are static assets checked into the repo
root — `build_seed.py` only copies them into `images/_shared/` and
references them when a real image isn't available:

- `logo` is always `/_shared/pinkibook_icon.png`.
- `cover_image` is the first downloaded gallery photo, or the placeholder
  if the salon has no gallery.
- `services[].image` always falls back to its top-level category's shared
  icon (this site has no per-service photos).

There is no generator script for these — they're source assets like the
xlsx, not build output.

## Other rules `build_seed.py` enforces

- `services[].category` matches a name in `categories_seed.json` exactly
  (the authoritative taxonomy, hand-maintained, not generated).
- `price`, `duration_minutes`, `average_rating`, `review_count`,
  `comments`, `personnel` are `null`/`[]` wherever the source has no such
  data — never fabricated.
- No `is_published`/`is_verified`/`is_active` fields — those are backend
  defaults, not something a crawler can determine.

Safe to re-run: already-downloaded photos are skipped, so re-running just
refreshes `tehran_karaj_suppliers_seed.json`.

## Source files (never regenerated)

- `tehran_karaj_salons.xlsx` / `.md` — the original manual research.
- `crawler_seed_prompt.md` — the spec this script implements.
- `categories_seed.json` — the category taxonomy.
- The placeholder PNGs listed above.
