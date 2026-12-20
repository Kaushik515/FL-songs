"""Shared HTTP helper: bounded retries with exponential backoff on transient errors."""
from __future__ import annotations

import logging
import time

import httpx

from .base import RecognitionError

log = logging.getLogger(__name__)
RETRY_STATUS = {429, 500, 502, 503, 504}


def post_with_retry(url: str, *, data: dict, files: dict, timeout: float,
                    attempts: int = 3, backoff: float = 1.0) -> httpx.Response:
    last_err: Exception | None = None
    for i in range(attempts):
        try:
            resp = httpx.post(url, data=data, files=files, timeout=timeout)
            if resp.status_code not in RETRY_STATUS:
                return resp
            last_err = RecognitionError(f"HTTP {resp.status_code}")
        except httpx.HTTPError as e:  # network/timeout
            last_err = e
        if i < attempts - 1:
            delay = backoff * (2 ** i)
            log.warning("recognizer request failed (%s); retrying in %.1fs", last_err, delay)
            time.sleep(delay)
    raise RecognitionError(f"request failed after {attempts} attempts: {last_err}")
