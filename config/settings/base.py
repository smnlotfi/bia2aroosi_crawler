import os
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-insecure-change-me")

DEBUG = os.environ.get("DJANGO_DEBUG", "False").lower() in ("true", "1", "yes")

ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "django_celery_results",
    "django_celery_beat",
    "apps.core",
    "apps.crawling",
    "apps.salons",
    "apps.export",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": dj_database_url.config(
        default="postgres://salon:salon@localhost:5433/salons",
        conn_max_age=600,
    )
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "fa-ir"
TIME_ZONE = "Asia/Tehran"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Celery
CELERY_BROKER_URL = os.environ["CELERY_BROKER_URL"]
CELERY_RESULT_BACKEND = os.environ.get("CELERY_RESULT_BACKEND", CELERY_BROKER_URL)
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TASK_TIME_LIMIT = 120
CELERY_TASK_SOFT_TIME_LIMIT = 90
CELERY_TASK_DEFAULT_RETRY_DELAY = 30
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_ACKS_LATE = True
# Link discovery paginates two full listing sites with throttled HTTP — needs much
# more time than a single scrape. Override via env if a city has very large listings.
DISCOVERY_TASK_SOFT_TIME_LIMIT = int(os.environ.get("DISCOVERY_TASK_SOFT_TIME_LIMIT", "900"))
DISCOVERY_TASK_TIME_LIMIT = int(os.environ.get("DISCOVERY_TASK_TIME_LIMIT", "960"))
CELERY_TASK_ANNOTATIONS = {
    "apps.crawling.tasks.discover_links_task": {
        "soft_time_limit": DISCOVERY_TASK_SOFT_TIME_LIMIT,
        "time_limit": DISCOVERY_TASK_TIME_LIMIT,
    },
}
CELERY_TASK_ROUTES = {
    "apps.crawling.tasks.scrape_profile": {"queue": "scraping"},
    "apps.crawling.tasks.run_matching_task": {"queue": "default"},
    "apps.crawling.tasks.discover_links_task": {"queue": "default"},
    "apps.crawling.tasks.finalize_scrape_phase": {"queue": "default"},
}

# Scraper
SCRAPER_USER_AGENT = os.environ.get(
    "SCRAPER_USER_AGENT", "SalonCrawler/1.0 (+contact@example.com)"
)
SCRAPER_REQUEST_DELAY_SECONDS = float(os.environ.get("SCRAPER_REQUEST_DELAY_SECONDS", "1.5"))
SCRAPER_CONCURRENCY = int(os.environ.get("SCRAPER_CONCURRENCY", "4"))
