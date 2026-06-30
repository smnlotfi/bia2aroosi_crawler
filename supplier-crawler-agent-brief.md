# Supplier Models — Crawler Import Agent Brief

> **هدف:** این سند برای agent/crawler نوشته شده تا داده‌های crawl‌شده از سایت‌های خارجی (مثلاً سالن‌های زیبایی) را به فرمت import پروژه **Booking** تبدیل کند.
>
> **خروجی مورد انتظار:** فایل JSON fixture + فایل‌های media در مسیر `media/uploads/...`
>
> **روش import:** `python manage.py loaddata path/to/suppliers_seed.json`

---

## ۱. خلاصه معماری

هر **Supplier** (کسب‌وکار / سالن) در سیستم Booking از این اجزا تشکیل شده:

```
accounts.User (is_supplier=true)
    └── accounts.Profile
    └── suppliers.Supplier  ← هسته اصلی
            ├── suppliers.SupplierPhone (1–5)
            ├── suppliers.SupplierGalleryItem (0–30) → files.File
            ├── suppliers.SupplierPersonnel (0–N)
            ├── catalog.Service (0–N) → files.File (image)
            ├── scheduling.WeeklyDay + WeeklyInterval
            └── (اختیاری) reviews, bookings, consultation
```

**قانون طلایی:** هر Supplier دقیقاً **یک** `User` با `is_supplier=true` دارد (رابطه OneToOne).

---

## ۲. فهرست کامل مدل‌های مرتبط

### ۲.۱ مدل‌های اصلی (الزامی برای import پایه)

| app_label | model | نقش | FK به |
|-----------|-------|-----|-------|
| `catalog` | `servicecategory` | دسته‌بندی خدمات (سراسری) | `parent` → خودش |
| `files` | `file` | ذخیره metadata فایل/تصویر | `uploaded_by` → user |
| `accounts` | `user` | حساب supplier | `avatar` → file |
| `accounts` | `profile` | نام و مکان کاربر | `user` → user |
| `suppliers` | `supplier` | پروفایل کسب‌وکار | `user`, `cover_image`, `logo` → file |
| `suppliers` | `supplierphone` | شماره‌های تماس | `supplier` |
| `suppliers` | `suppliergalleryitem` | آیتم گالری | `supplier`, `image` → file |
| `suppliers` | `supplierpersonnel` | پرسنل | `supplier` |
| `catalog` | `service` | خدمات ارائه‌شده | `supplier`, `category`, `image`, `personnel` |
| `scheduling` | `weeklyday` | روزهای کاری فعال | `supplier` |
| `scheduling` | `weeklyinterval` | بازه ساعت کاری | `supplier` |

### ۲.۲ مدل‌های زمان‌بندی (اختیاری — اگر crawl دارید)

| app_label | model | نقش | FK به |
|-----------|-------|-----|-------|
| `scheduling` | `weeklybreak` | استراحت در روز هفته | `supplier` |
| `scheduling` | `dateclosure` | تعطیلی یک روز خاص | `supplier` |
| `scheduling` | `dateoverride` | ساعت کاری متفاوت در یک تاریخ | `supplier` |
| `scheduling` | `dateoverrideinterval` | بازه ساعت override | `override` → dateoverride |
| `scheduling` | `blockedperiod` | عدم دسترسی یک‌باره (بازه datetime) | `supplier` |

### ۲.۳ مدل‌های تکمیلی (معمولاً برای crawl نیاز نیست)

| app_label | model | توضیح |
|-----------|-------|-------|
| `suppliers` | `consultationrequest` | درخواست مشاوره از مشتری — runtime، نه seed |
| `notifications` | `suppliernotificationrule` | قوانین اعلان — توسط migration/seed داخلی ساخته می‌شود |
| `notifications` | `usernotificationpreference` | تنظیمات اعلان کاربر |
| `bookings` | `booking` | رزرو — فقط اگر نظرات import می‌شود |
| `reviews` | `servicereview` | نظرات — نیاز به booking تکمیل‌شده دارد |

---

## ۳. میکسین‌های پایه Django

### BaseModel (اکثر entityها)

```python
# apps/core/models.py
class BaseModel:
    public_id: UUID          # یکتا، در fixture صریح ست شود
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime|null  # soft delete؛ معمولاً null
```

### User (بدون soft delete)

```python
# apps/accounts/models.py
class User:
    public_id: UUID
    created_at: datetime
    updated_at: datetime
    # بدون deleted_at
```

### Profile (بدون timestamp / public_id)

```python
class Profile:
    user: OneToOne → User
    full_name, province_code, city_code, is_complete
```

---

## ۴. جزئیات مدل‌ها

### ۴.۱ `suppliers.supplier`

**فایل:** `apps/suppliers/models.py`

| فیلد | نوع | max | یکتا | پیش‌فرض | توضیح crawler |
|------|-----|-----|------|---------|---------------|
| `user` | FK | — | ✓ (OneToOne) | — | pk کاربر supplier |
| `slug` | SlugField | 80 | ✓ global | — | از نام انگلیسی/فینگلیش؛ یکتا در کل سیستم |
| `display_name` | CharField | 255 | — | — | نام نمایشی سالن |
| `bio` | TextField | — | — | `""` | توضیحات |
| `cover_image` | FK File | — | — | null | `purpose=supplier_cover` |
| `logo` | FK File | — | — | null | `purpose=supplier_logo` |
| `address_line` | CharField | 255 | — | `""` | آدرس متنی |
| `province_code` | CharField | 2 | — | `""` | کد استان ایران |
| `city_code` | CharField | 10 | — | `""` | کد شهر |
| `latitude` | Decimal(9,6) | — | — | null | `"35.689200"` |
| `longitude` | Decimal(9,6) | — | — | null | `"51.389000"` |
| `service_radius_km` | PositiveSmallInt | — | — | null | شعاع خدمت |
| `timezone` | CharField | 63 | — | `"UTC"` | برای ایران: `"Asia/Tehran"` |
| `is_published` | Boolean | — | — | `false` | `true` برای نمایش عمومی |
| `is_verified` | Boolean | — | — | `false` | تأیید ادمین |
| `instagram_url` | URLField | — | — | `""` | |
| `telegram_url` | URLField | — | — | `""` | |
| `whatsapp_url` | URLField | — | — | `""` | مثلاً `https://wa.me/98912...` |
| `website_url` | URLField | — | — | `""` | |
| `average_rating` | Decimal(3,1) | — | — | null | میانگین امتیاز خدمات |
| `rated_service_count` | PositiveInt | — | — | `0` | تعداد خدمات دارای امتیاز |

**Related names:**
- `user.supplier_profile` → Supplier
- `supplier.gallery_items`, `.phones`, `.personnel`, `.catalog_services`, `.weekly_days`, `.weekly_intervals`, `.bookings`, `.service_reviews`, `.consultation_requests`, `.notification_rules`

---

### ۴.۲ `suppliers.supplierphone`

| فیلد | نوع | max | توضیح |
|------|-----|-----|-------|
| `supplier` | FK | — | |
| `phone` | CharField | 20 | فرمت E.164: `+989121234567` |
| `label` | CharField | 64 | مثلاً `"موبایل"`, `"ثابت"` |
| `sort_order` | PositiveSmallInt | — | ترتیب نمایش |

**محدودیت:** حداکثر **۵** شماره per supplier (`MAX_PHONES` در `apps/suppliers/service.py`)

---

### ۴.۳ `suppliers.suppliergalleryitem`

| فیلد | نوع | max | توضیح |
|------|-----|-----|-------|
| `supplier` | FK | — | |
| `image` | FK File | — | `purpose=supplier_gallery` |
| `caption` | CharField | 255 | توضیح تصویر |
| `sort_order` | PositiveSmallInt | — | |

**محدودیت:** حداکثر **۳۰** تصویر per supplier (`MAX_GALLERY_ITEMS`)

**جریان import:**
1. ابتدا `files.file` با `purpose: "supplier_gallery"`
2. سپس `suppliers.suppliergalleryitem` با FK به همان file

---

### ۴.۴ `suppliers.supplierpersonnel`

| فیلد | نوع | max | توضیح |
|------|-----|-----|-------|
| `supplier` | FK | — | |
| `name` | CharField | 120 | نام |
| `family_name` | CharField | 120 | نام خانوادگی |
| `position` | CharField | 120 | سمت: `"آرایشگر"`, `"متخصص مو"` |

**نکته:** `catalog.service.personnel` می‌تواند به یکی از این رکوردها اشاره کند (اختیاری).

---

### ۴.۵ `suppliers.consultationrequest`

| فیلد | نوع | max | توضیح |
|------|-----|-----|-------|
| `supplier` | FK | — | |
| `customer_name` | CharField | 255 | |
| `customer_phone` | CharField | 20 | E.164 |
| `message` | TextField | — | |
| `status` | CharField | 16 | `new` \| `contacted` \| `closed` |
| `customer_user` | FK User | — | null اگر مهمان |

> معمولاً از crawl import **نمی‌شود** — درخواست runtime است.

---

### ۴.۶ `accounts.user` (supplier)

| فیلد | نوع | الزامی | توضیح |
|------|-----|--------|-------|
| `public_id` | UUID | ✓ | |
| `password` | string | ✓ | hash Django (یا hash ثابت seed) |
| `email` | string | یکی از email/phone | یکتا |
| `phone` | string | یکی از email/phone | E.164، یکتا |
| `is_supplier` | bool | ✓ | **`true`** |
| `is_onboarding` | bool | ✓ | **`false`** برای seed |
| `avatar` | FK File | — | `purpose=avatar` |
| `is_active` | bool | ✓ | `true` |
| `is_staff` | bool | ✓ | `false` |
| `is_superuser` | bool | ✓ | `false` |
| `groups` | M2M | ✓ | `[]` |
| `user_permissions` | M2M | ✓ | `[]` |

**فرمت تلفن E.164:**

| ورودی crawl | خروجی |
|-------------|-------|
| `09121234567` | `+989121234567` |
| `989121234567` | `+989121234567` |
| `+989121234567` | `+989121234567` |

Regex: `^\+[1-9]\d{7,14}$`

**Password seed (اختیاری — همه supplierها یک رمز):**
```
pbkdf2_sha256$1000000$QGBhU9Eq8XdEY3Br5zfDoI$5RkquEgn9xbmQIPetcxl1iqUiSbSMJo16lVmeeItPwg=
```

---

### ۴.۷ `accounts.profile`

| فیلد | نوع | max | توضیح |
|------|-----|-----|-------|
| `user` | OneToOne FK | — | |
| `full_name` | CharField | 255 | معمولاً = `display_name` supplier |
| `province_code` | CharField | 2 | هم‌خوان با supplier |
| `city_code` | CharField | 10 | هم‌خوان با supplier |
| `is_complete` | Boolean | — | `true` اگر نام+استان+شهر پر باشد |

---

### ۴.۸ `files.file`

| فیلد | نوع | max | توضیح |
|------|-----|-----|-------|
| `storage_key` | CharField | 512 | **یکتا** — مسیر نسبی در media |
| `original_name` | CharField | 255 | نام فایل اصلی |
| `mime_type` | CharField | 127 | `image/jpeg`, `image/png`, `image/webp` |
| `size_bytes` | PositiveBigInt | — | اندازه بایت |
| `checksum` | CharField | 64 | SHA-256 hex یا `""` |
| `purpose` | enum | 32 | جدول زیر |
| `uploaded_by` | FK User | — | pk کاربر supplier |

**مقادیر `purpose`:**

| purpose | استفاده |
|---------|---------|
| `avatar` | آواتار user |
| `supplier_cover` | کاور supplier |
| `supplier_logo` | لوگو supplier |
| `supplier_gallery` | تصویر گالری |
| `service_image` | تصویر خدمت |
| `document` | سند |
| `other` | سایر |

**الگوی `storage_key`:**
```
uploads/YYYY/MM/{unique-name}.{ext}
```

**جریان crawler برای تصاویر:**
1. تصویر را از URL crawl کنید
2. فایل را در `media/{storage_key}` ذخیره کنید
3. رکورد `files.file` با metadata بسازید
4. FK مربوطه را در supplier/service/gallery ست کنید

---

### ۴.۹ `catalog.servicecategory`

| فیلد | نوع | max | یکتا | توضیح |
|------|-----|-----|------|-------|
| `name` | CharField | 120 | ✓ global | نام فارسی |
| `slug` | SlugField | 80 | ✓ global | |
| `parent` | FK self | — | — | null برای ریشه |
| `sort_order` | PositiveSmallInt | — | — | |
| `is_active` | Boolean | — | — | |

**دسته‌های پیش‌فرض seed (اگر در DB نیستند، ابتدا import کنید):**

| pk پیشنهادی | name | slug |
|-------------|------|------|
| 50001 | خدمات مو | khadamat-mo |
| 50002 | میکاپ و گریم | makeup-greem |
| 50003 | ناخن | nakhon |
| 50004 | ابرو و مژه | abro-o-moze |

---

### ۴.۱۰ `catalog.service`

| فیلد | نوع | max | یکتا | توضیح |
|------|-----|-----|------|-------|
| `supplier` | FK | — | — | |
| `category` | FK | — | — | servicecategory |
| `name` | CharField | 200 | — | |
| `slug` | SlugField | 100 | ✓ per supplier | یکتا **درون هر supplier** |
| `description` | TextField | — | — | |
| `price` | Decimal(10,2) | — | — | ریال — `"5000000.00"` |
| `duration_minutes` | PositiveSmallInt | — | — | مدت به دقیقه |
| `is_active` | Boolean | — | — | |
| `image` | FK File | — | — | `purpose=service_image` |
| `personnel` | FK SupplierPersonnel | — | — | null اگر نامشخص |
| `average_rating` | Decimal(3,1) | — | — | null یا `"4.5"` |
| `review_count` | PositiveInt | — | — | `0` |

**Constraint:** `UniqueConstraint(supplier, slug)`

---

### ۴.۱۱ `scheduling.weeklyday`

| فیلد | نوع | توضیح |
|------|-----|-------|
| `supplier` | FK | |
| `weekday` | int 0–6 | روز هفته (جدول زیر) |
| `is_enabled` | bool | آیا این روز فعال است |

**روزهای هفته (`weekday`):**

| مقدار | روز |
|-------|-----|
| 0 | دوشنبه (Monday) |
| 1 | سه‌شنبه |
| 2 | چهارشنبه |
| 3 | پنج‌شنبه |
| 4 | جمعه |
| 5 | شنبه |
| 6 | یکشنبه (Sunday) |

**Constraint:** `UniqueConstraint(supplier, weekday)`

---

### ۴.۱۲ `scheduling.weeklyinterval`

| فیلد | نوع | توضیح |
|------|-----|-------|
| `supplier` | FK | |
| `weekday` | int 0–6 | |
| `start_time` | time | `"09:00:00"` |
| `end_time` | time | `"21:00:00"` |

**Constraint:** `UniqueConstraint(supplier, weekday, start_time, end_time)`

---

### ۴.۱۳ `scheduling.weeklybreak` (اختیاری)

| فیلد | نوع | max | توضیح |
|------|-----|-----|-------|
| `supplier` | FK | — | |
| `weekday` | int 0–6 | — | |
| `start_time` | time | — | |
| `end_time` | time | — | |
| `label` | CharField | 120 | مثلاً `"ناهار"` |

---

### ۴.۱۴ `scheduling.dateclosure` (اختیاری)

| فیلد | نوع | max | توضیح |
|------|-----|-----|-------|
| `supplier` | FK | — | |
| `date` | date | — | `"2026-03-20"` |
| `reason` | CharField | 255 | |

**Constraint:** `UniqueConstraint(supplier, date)`

---

### ۴.۱۵ `scheduling.dateoverride` + `dateoverrideinterval` (اختیاری)

**dateoverride:**

| فیلد | نوع | توضیح |
|------|-----|-------|
| `supplier` | FK | |
| `date` | date | |
| `reason` | CharField 255 | |

**dateoverrideinterval:**

| فیلد | نوع | توضیح |
|------|-----|-------|
| `override` | FK → DateOverride | |
| `start_time` | time | |
| `end_time` | time | |

---

### ۴.۱۶ `scheduling.blockedperiod` (اختیاری)

| فیلد | نوع | توضیح |
|------|-----|-------|
| `supplier` | FK | |
| `starts_at` | datetime | |
| `ends_at` | datetime | |
| `reason` | CharField 255 | |

---

### ۴.۱۷ `bookings.booking` (فقط برای import نظرات)

| فیلد | نوع | توضیح |
|------|-----|-------|
| `customer` | FK User | مشتری (is_supplier=false) |
| `supplier` | FK | |
| `service` | FK | |
| `starts_at` | datetime | |
| `ends_at` | datetime | |
| `status` | enum | برای review: `"completed"` |
| `customer_note` | TextField | `""` |
| `supplier_note` | TextField | `""` |
| `approved_at` | datetime\|null | |
| `rejected_at` | datetime\|null | |
| `cancelled_at` | datetime\|null | |
| `completed_at` | datetime\|null | برای completed پر شود |
| `no_show_at` | datetime\|null | |

**status values:** `pending_approval`, `confirmed`, `rejected`, `cancelled`, `completed`, `no_show`

---

### ۴.۱۸ `reviews.servicereview` (اختیاری)

| فیلد | نوع | توضیح |
|------|-----|-------|
| `service` | FK | |
| `supplier` | FK | |
| `author` | FK User | همان customer |
| `booking` | FK Booking | booking با status=completed |
| `rating` | int 1–5 | |
| `comment` | TextField | |
| `status` | enum | `"approved"` برای نمایش عمومی |
| `approved_at` | datetime\|null | |
| `rejected_at` | datetime\|null | |
| `supplier_reply` | TextField | |
| `supplier_reply_at` | datetime\|null | |

**status values:** `pending`, `approved`, `rejected`

**Constraint:** یک نظر per `(service, author)` وقتی `deleted_at` null است.

---

## ۵. کدهای مکان ایران

**منبع:** `apps/helpers/data/iran_locations.json`

| فیلد | فرمت | مثال |
|------|------|------|
| `province_code` | 2 رقم | `"07"` = تهران |
| `city_code` | `{province}-{seq}` | `"07-001"` = تهران |

Agent باید نام شهر/استان crawl‌شده را به نزدیک‌ترین `code` در این فایل نگاشت کند.

**نمونه:**

| province_code | نام |
|---------------|-----|
| `07` | تهران |
| `19` | گیلان |
| `26` | قم |

| city_code | استان | نام |
|-----------|-------|-----|
| `07-001` | 07 | تهران |
| `07-002` | 07 | شمیرانات |
| `19-004` | 19 | رشت |
| `26-002` | 26 | قم |

---

## ۶. فرمت خروجی JSON (Django fixture)

```json
[
  {
    "model": "app_label.modelname",
    "pk": 12345,
    "fields": { }
  }
]
```

| قانون | توضیح |
|-------|-------|
| `pk` | integer داخلی؛ همه FKها به همین pk اشاره می‌کنند |
| `public_id` | UUID v4 — در هر رکورد BaseModel/User صریح ست شود |
| تاریخ‌ها | ISO 8601 با timezone: `"2026-06-23T12:00:00Z"` |
| Decimal | رشته: `"35.689200"`, `"5000000.00"` |
| FK | integer pk یا `null` |
| M2M | آرایه integer (فقط در user: `groups`, `user_permissions`) |

---

## ۷. ترتیب بارگذاری (وابستگی FK)

```
 1. catalog.servicecategory
 2. files.file
 3. accounts.user
 4. accounts.profile
 5. suppliers.supplier
 6. suppliers.supplierphone
 7. suppliers.suppliergalleryitem
 8. suppliers.supplierpersonnel
 9. catalog.service
10. scheduling.weeklyday
11. scheduling.weeklyinterval
12. scheduling.weeklybreak          (اختیاری)
13. scheduling.dateclosure          (اختیاری)
14. scheduling.dateoverride         (اختیاری)
15. scheduling.dateoverrideinterval (اختیاری)
16. scheduling.blockedperiod        (اختیاری)
17. accounts.user (مشتری)           (اختیاری — برای review)
18. bookings.booking                (اختیاری)
19. reviews.servicereview           (اختیاری)
```

---

## ۸. نگاشت داده crawl → مدل

| داده crawl | مدل/فیلد مقصد | نکته |
|------------|---------------|------|
| نام سالن | `supplier.display_name`, `profile.full_name` | |
| توضیحات | `supplier.bio` | |
| آدرس | `supplier.address_line` | |
| شهر/استان | `province_code`, `city_code` | از iran_locations.json |
| مختصات GPS | `latitude`, `longitude` | |
| تلفن اصلی | `user.phone` + `supplierphone` | هر دو را پر کنید |
| تلفن‌های اضافی | `supplierphone` (تا ۵) | |
| اینستاگرام | `supplier.instagram_url` | |
| تلگرام | `supplier.telegram_url` | |
| واتساپ | `supplier.whatsapp_url` | |
| وب‌سایت | `supplier.website_url` | |
| لوگو | `files.file` → `supplier.logo` | |
| کاور | `files.file` → `supplier.cover_image` | |
| گالری | `files.file` + `suppliergalleryitem` | تا ۳۰ |
| پرسنل | `supplierpersonnel` | |
| خدمات + قیمت | `catalog.service` | slug یکتا per supplier |
| تصویر خدمت | `files.file` → `service.image` | |
| ساعات کاری | `weeklyday` + `weeklyinterval` | |
| امتیاز کلی | `supplier.average_rating` | اختیاری |
| نظرات | `servicereview` + booking + user مشتری | زنجیره کامل لازم |

---

## ۹. نگاشت PK پیشنهادی (per supplier)

برای supplier با index `N` (شروع از 1):

| موجودیت | الگوی pk |
|---------|----------|
| User (supplier) | `10000 + N` |
| Profile | `30000 + N` |
| Supplier | `40000 + N` |
| Avatar file | `20000 + N` |
| Cover file | `20100 + N` |
| Logo file | `20200 + N` |
| Service image | `20300 + service_index` |
| Gallery file | `20400 + gallery_index` |
| Personnel | `70000 + index` |
| Service | `60000 + index` |
| Gallery item | `90000 + index` |
| Phone | `950000 + index` |
| WeeklyDay | `71000 + index` |
| WeeklyInterval | `80000 + index` |
| Customer user | `110000 + index` |
| Booking | `120000 + index` |
| Review | `130000 + index` |

---

## ۱۰. ساختار حداقلی per supplier

| # | model | تعداد | الزامی |
|---|-------|-------|--------|
| 1 | `files.file` | 1 | avatar |
| 2 | `accounts.user` | 1 | ✓ |
| 3 | `accounts.profile` | 1 | ✓ |
| 4 | `suppliers.supplier` | 1 | ✓ |
| 5 | `suppliers.supplierphone` | 1+ | ✓ (حداقل ۱) |
| 6 | `files.file` | 0–1 | cover |
| 7 | `files.file` | 0–1 | logo |
| 8 | `files.file` + `suppliergalleryitem` | 0–30 | |
| 9 | `supplierpersonnel` | 0–N | |
| 10 | `catalog.service` | 0–N | |
| 11 | `weeklyday` + `weeklyinterval` | per day | اگر ساعت کاری دارید |

---

## ۱۱. مثال کامل یک supplier (خلاصه)

```json
[
  {
    "model": "files.file",
    "pk": 20001,
    "fields": {
      "public_id": "a1a1a1a1-b1b1-c1c1-d1d1-e1e1e1e1e1e1",
      "created_at": "2026-06-06T12:00:00Z",
      "updated_at": "2026-06-06T12:00:00Z",
      "deleted_at": null,
      "storage_key": "uploads/2026/06/avatar-01.jpg",
      "original_name": "avatar-01.jpg",
      "mime_type": "image/jpeg",
      "size_bytes": 45000,
      "checksum": "",
      "purpose": "avatar",
      "uploaded_by": null
    }
  },
  {
    "model": "accounts.user",
    "pk": 10001,
    "fields": {
      "public_id": "d35a2a2a-d1d1-55ed-90a7-348c3da59deb",
      "password": "pbkdf2_sha256$1000000$QGBhU9Eq8XdEY3Br5zfDoI$5RkquEgn9xbmQIPetcxl1iqUiSbSMJo16lVmeeItPwg=",
      "last_login": null,
      "email": "salon1@example.ir",
      "phone": "+989120000001",
      "is_supplier": true,
      "is_onboarding": false,
      "avatar": 20001,
      "is_active": true,
      "is_staff": false,
      "is_superuser": false,
      "created_at": "2026-06-06T12:00:00Z",
      "updated_at": "2026-06-06T12:00:00Z",
      "groups": [],
      "user_permissions": []
    }
  },
  {
    "model": "accounts.profile",
    "pk": 30001,
    "fields": {
      "user": 10001,
      "full_name": "سالن زیبایی گلنار",
      "province_code": "07",
      "city_code": "07-001",
      "is_complete": true
    }
  },
  {
    "model": "suppliers.supplier",
    "pk": 40001,
    "fields": {
      "public_id": "9ff43924-6840-5fdd-af57-285193ac99b6",
      "created_at": "2026-06-06T12:00:00Z",
      "updated_at": "2026-06-06T12:00:00Z",
      "deleted_at": null,
      "user": 10001,
      "slug": "golzar-beauty-tehran",
      "display_name": "سالن زیبایی گلنار",
      "bio": "توضیحات سالن...",
      "cover_image": null,
      "logo": null,
      "address_line": "خیابان ولیعصر، پلاک ۱۲۰۰",
      "province_code": "07",
      "city_code": "07-001",
      "latitude": "35.689200",
      "longitude": "51.389000",
      "service_radius_km": 15,
      "timezone": "Asia/Tehran",
      "is_published": true,
      "is_verified": false,
      "instagram_url": "https://instagram.com/salon_example",
      "telegram_url": "",
      "whatsapp_url": "https://wa.me/989120000001",
      "website_url": "",
      "average_rating": null,
      "rated_service_count": 0
    }
  },
  {
    "model": "suppliers.supplierphone",
    "pk": 950001,
    "fields": {
      "public_id": "0d4ea217-7613-5202-b3c0-1288331e7b84",
      "created_at": "2026-06-06T12:00:00Z",
      "updated_at": "2026-06-06T12:00:00Z",
      "deleted_at": null,
      "supplier": 40001,
      "phone": "+989128513950",
      "label": "موبایل",
      "sort_order": 0
    }
  }
]
```

---

## ۱۲. دیاگرام وابستگی

```mermaid
erDiagram
    ServiceCategory ||--o{ Service : category
    User ||--|| Profile : has
    User ||--o| Supplier : supplier_profile
    User ||--o{ File : uploaded_by
    File ||--o| Supplier : cover_image
    File ||--o| Supplier : logo
    Supplier ||--o{ SupplierPhone : phones
    Supplier ||--o{ SupplierGalleryItem : gallery_items
    Supplier ||--o{ SupplierPersonnel : personnel
    Supplier ||--o{ Service : catalog_services
    Supplier ||--o{ WeeklyDay : weekly_days
    Supplier ||--o{ WeeklyInterval : weekly_intervals
    File ||--o{ SupplierGalleryItem : image
    File ||--o{ Service : image
    SupplierPersonnel ||--o{ Service : services
    User ||--o{ Booking : customer
    Supplier ||--o{ Booking : bookings
    Service ||--o{ Booking : bookings
    Booking ||--o{ ServiceReview : reviews
```

---

## ۱۳. محدودیت‌های business logic

| محدودیت | مقدار | منبع |
|---------|-------|------|
| حداکثر تصاویر گالری | 30 | `MAX_GALLERY_ITEMS` |
| حداکثر شماره تلفن | 5 | `MAX_PHONES` |
| امتیاز review | 1–5 | DB constraint |
| slug supplier | یکتا global | DB unique |
| slug service | یکتا per supplier | DB constraint |
| email/phone user | یکی الزامی | DB constraint |
| purpose فایل | باید با usage مطابقت داشته باشد | application logic |

---

## ۱۴. چک‌لیست agent

- [ ] `servicecategory`ها یک‌بار در ابتدای فایل (یا از DB موجود استفاده شود)
- [ ] هر supplier = 1 user (`is_supplier=true`) + 1 profile + 1 supplier
- [ ] `is_onboarding=false` برای userهای seed
- [ ] فایل‌های media در `media/{storage_key}` کپی شوند
- [ ] تلفن‌ها در `supplierphone` **و** `user.phone` (اصلی)
- [ ] تلفن‌ها فرمت E.164
- [ ] `province_code` / `city_code` معتبر از `iran_locations.json`
- [ ] `slug` supplier یکتا در کل فایل
- [ ] `slug` service یکتا درون هر supplier
- [ ] گالری: ابتدا `files.file` سپس `suppliergalleryitem`
- [ ] `public_id` UUID برای همه رکوردهای BaseModel و User
- [ ] ترتیب FK رعایت شود (بخش ۷)
- [ ] نظرات: نیاز به user مشتری + booking completed + servicereview approved
- [ ] `SupplierNotificationRule` import **نشود** — سیستم خودش می‌سازد

---

## ۱۵. Import در پروژه Booking

```bash
# 1. فایل‌های تصویر را در media/ کپی کنید
cp -r crawler_output/images/* media/uploads/

# 2. fixture را load کنید
python manage.py loaddata path/to/suppliers_seed.json
```

---

## ۱۶. فایل‌های مرجع در کدبیس

| فایل | محتوا |
|------|-------|
| `apps/suppliers/models.py` | Supplier, SupplierPhone, SupplierGalleryItem, SupplierPersonnel, ConsultationRequest |
| `apps/accounts/models.py` | User, Profile |
| `apps/files/models.py` | File, FilePurpose |
| `apps/catalog/models.py` | ServiceCategory, Service |
| `apps/scheduling/models.py` | WeeklyDay, WeeklyInterval, WeeklyBreak, DateClosure, DateOverride, BlockedPeriod |
| `apps/bookings/models.py` | Booking |
| `apps/reviews/models.py` | ServiceReview |
| `apps/notifications/models.py` | SupplierNotificationRule |
| `apps/core/models.py` | BaseModel mixins |
| `apps/helpers/data/iran_locations.json` | کدهای استان و شهر ایران |
| `docs/import/suppliers-seed-schema.md` | نسخه تفصیلی با مثال‌های بیشتر |

---

## ۱۷. دستورالعمل برای agent تحلیل‌گر

1. **ورودی:** داده خام crawl (JSON/HTML/API response از سایت منبع)
2. **تحلیل:** فیلدهای منبع را با جدول نگاشت (بخش ۸) تطبیق دهید
3. **تولید UUID:** برای هر entity جدید `public_id` بسازید
4. **تولید slug:** از نام انگلیسی/finglish با `slugify` — یکتا بودن را بررسی کنید
5. **تصاویر:** دانلود → ذخیره در media → رکورد file → FK
6. **مکان:** نام شهر/استان → نزدیک‌ترین code در iran_locations.json
7. **خروجی:** یک آرایه JSON مرتب‌شده طبق ترتیب بخش ۷
8. **اعتبارسنجی:** چک‌لیست بخش ۱۴
