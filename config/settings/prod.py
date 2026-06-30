from .base import *  # noqa: F401, F403

DEBUG = os.environ.get("DJANGO_DEBUG", "False").lower() in ("true", "1", "yes")  # noqa: F405
