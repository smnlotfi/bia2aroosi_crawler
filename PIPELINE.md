# Data pipeline

Four scripts, run in this order, each consuming the previous one's output.

## 1. `scraper.py`
Crawls the 40 profile pages from `tehran_karaj_salons.xlsx` and writes
`tehran_karaj_salons_crawled.json`. Image fields (`logo`,
`gallery_items[].image`, `services[].image`) point to the **remote**
bia2aroosi.com URLs at this stage.

## 2. `download_images.py`
Downloads every remote image URL found in `tehran_karaj_salons_crawled.json`
to disk under `images/`:

```
images/<supplier-slug>/logo.<ext>
images/<supplier-slug>/gallery/01.<ext>, 02.<ext>, ...
images/_shared/<icon>.png     (reused service-category icons)
```

Does not modify the JSON. Safe to re-run — existing files are skipped.

## 3. `localize_image_urls.py`
Rewrites `gallery_items[].image` and `services[].image` in the JSON from
remote URLs to the local paths `download_images.py` produced (e.g.
`/84575-opal-beauty-mansion/gallery/01.jpg`, `/_shared/hair.png`). Also sets
every `logo` to `/_shared/pinkibook_icon.png`. Idempotent — anything already
local is left untouched.

## 4. `set_pinkibook_logo.py`
Copies `pinkibook_icon.png` into `images/_shared/` if it isn't there yet.
(Folded into step 3's logo handling as well — kept as its own script since
it was written first.)

## Important: re-running `scraper.py` reverts the JSON

`scraper.py` always writes fresh remote URLs. Running it again after steps
2–4 overwrites `tehran_karaj_salons_crawled.json` back to remote-URL state
— the downloaded files in `images/` are untouched, but the JSON stops
pointing at them until you re-run steps 2–4.

Full rebuild from scratch:

```bash
python3 scraper.py
python3 download_images.py
python3 localize_image_urls.py
```
