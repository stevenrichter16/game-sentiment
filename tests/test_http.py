"""Phase 1: shared HTTP client with retry/backoff.

Retry policy: 429 / 5xx / connection / timeout are retryable with
exponential backoff; every other 4xx (notably YouTube 403 quota) is
terminal and fails fast. `sleep` is injected so tests assert the schedule
without real delays.
"""
import pytest
import requests
import responses

from gamesent.http import FetchError, get_json

URL = "https://example.test/api"


def _session():
    return requests.Session()


@responses.activate
def test_happy_path_returns_json_no_sleep():
    responses.add(responses.GET, URL, json={"ok": 1}, status=200)
    calls = []
    assert get_json(_session(), URL, sleep=calls.append) == {"ok": 1}
    assert calls == []


@responses.activate
def test_retries_on_500_then_succeeds():
    responses.add(responses.GET, URL, status=500)
    responses.add(responses.GET, URL, json={"ok": 2}, status=200)
    calls = []
    assert get_json(_session(), URL, backoff_base=0.5, sleep=calls.append) == {"ok": 2}
    assert calls == [0.5]


@responses.activate
def test_429_honors_retry_after_header():
    responses.add(responses.GET, URL, status=429, headers={"Retry-After": "7"})
    responses.add(responses.GET, URL, json={"ok": 3}, status=200)
    calls = []
    assert get_json(_session(), URL, sleep=calls.append) == {"ok": 3}
    assert calls == [7.0]


@responses.activate
def test_exhausts_retries_raises_with_backoff_schedule():
    for _ in range(4):
        responses.add(responses.GET, URL, status=503)
    calls = []
    with pytest.raises(FetchError):
        get_json(_session(), URL, retries=3, backoff_base=0.5, sleep=calls.append)
    assert calls == [0.5, 1.0, 2.0]  # exponential, one fewer than total attempts


@responses.activate
def test_terminal_4xx_fails_fast_no_retry():
    responses.add(responses.GET, URL, status=403)
    calls = []
    with pytest.raises(FetchError) as ei:
        get_json(_session(), URL, sleep=calls.append)
    assert "403" in str(ei.value)
    assert calls == []


@responses.activate
def test_connection_error_is_retried():
    responses.add(responses.GET, URL, body=requests.ConnectionError("boom"))
    responses.add(responses.GET, URL, json={"ok": 4}, status=200)
    calls = []
    assert get_json(_session(), URL, sleep=calls.append) == {"ok": 4}
    assert len(calls) == 1


@responses.activate
def test_retries_zero_single_attempt():
    responses.add(responses.GET, URL, status=503)
    calls = []
    with pytest.raises(FetchError):
        get_json(_session(), URL, retries=0, sleep=calls.append)
    assert calls == []
    assert len(responses.calls) == 1


@responses.activate
def test_invalid_json_is_terminal():
    responses.add(responses.GET, URL, body="<html>not json</html>", status=200)
    calls = []
    with pytest.raises(FetchError):
        get_json(_session(), URL, sleep=calls.append)
    assert calls == []
