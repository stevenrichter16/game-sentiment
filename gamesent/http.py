"""Shared HTTP client with retry + exponential backoff.

Used by the requests-based adapters (Steam, YouTube) so deep pagination
survives transient failures. Reddit goes through PRAW and does not use this.

Retry policy: HTTP 429 and 5xx, plus connection/timeout errors, are retried
with exponential backoff (honoring ``Retry-After`` when present). Every other
4xx is terminal and fails fast — notably YouTube's 403 quota-exceeded, which
must not burn the backoff budget. ``sleep`` is injectable for testing.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import requests

RETRY_AFTER_CAP = 60.0  # never honor an absurd Retry-After


class FetchError(Exception):
    """Raised when a request is terminal or all retries are exhausted."""


def _retry_after(resp: requests.Response) -> float | None:
    raw = resp.headers.get("Retry-After")
    if raw is None:
        return None
    try:
        return min(float(int(raw)), RETRY_AFTER_CAP)
    except (TypeError, ValueError):
        return None  # HTTP-date form: fall back to computed backoff


def get_json(
    session: requests.Session,
    url: str,
    *,
    params: dict | None = None,
    headers: dict | None = None,
    timeout: float = 20,
    retries: int = 3,
    backoff_base: float = 0.5,
    sleep: Callable[[float], Any] = time.sleep,
) -> dict:
    """GET ``url`` and return parsed JSON, retrying transient failures.

    Total attempts = ``retries`` + 1. Raises :class:`FetchError` on a
    terminal status, invalid JSON, or once retries are exhausted.
    """
    attempt = 0
    while True:
        wait: float | None = None
        try:
            resp = session.get(url, params=params, headers=headers, timeout=timeout)
            status = resp.status_code
            if status == 200:
                try:
                    return resp.json()
                except ValueError as e:
                    raise FetchError(f"{url}: invalid JSON ({e})") from e
            if status != 429 and not (500 <= status <= 599):
                raise FetchError(f"{url}: HTTP {status} (not retryable)")
            last_desc = f"HTTP {status}"
            wait = _retry_after(resp)
        except (requests.ConnectionError, requests.Timeout) as e:
            last_desc = repr(e)
        except requests.RequestException as e:  # other request errors: terminal
            raise FetchError(f"{url}: {e!r}") from e

        if attempt >= retries:
            raise FetchError(
                f"{url}: giving up after {attempt + 1} attempts ({last_desc})"
            )
        if wait is None:
            wait = backoff_base * (2 ** attempt)
        sleep(wait)
        attempt += 1
