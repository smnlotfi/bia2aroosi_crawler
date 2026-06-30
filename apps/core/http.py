import time

import httpx
from django.conf import settings
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

DEFAULT_HEADERS = {"User-Agent": settings.SCRAPER_USER_AGENT}


class ThrottledClient:
    def __init__(self, delay_seconds: float | None = None, timeout: float = 15.0):
        self.delay = delay_seconds if delay_seconds is not None else settings.SCRAPER_REQUEST_DELAY_SECONDS
        self._client = httpx.Client(
            headers=DEFAULT_HEADERS, timeout=timeout, follow_redirects=True
        )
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

    def close(self):
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
