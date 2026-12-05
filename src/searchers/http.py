"""Shared HTTP access for the searchers: bounded, redacted, failures surfaced."""

import requests

from src import config
from src.security import redact


class SearchError(Exception):
    """A source could not be queried.  The message never contains API keys.

    Raising (instead of silently yielding nothing) matters: an unreachable
    database must not look like "no similar papers found".
    """


def get(url: str, *, params: dict, headers: dict | None = None,
        timeout: int = 15, secret: str = "") -> requests.Response:
    """GET with a response-size cap.  Requests carrying a key never follow redirects."""
    try:
        resp = requests.get(url, params=params, headers=headers, timeout=timeout,
                            stream=True, allow_redirects=not secret)
        body = bytearray()
        try:
            for chunk in resp.iter_content(65536):
                body += chunk
                if len(body) > config.MAX_RESPONSE_BYTES:
                    raise SearchError("response too large")
        finally:
            resp.close()
    except requests.RequestException as e:
        raise SearchError(redact(e, secret)[:300]) from None
    if resp.status_code != 200:
        raise SearchError(f"HTTP {resp.status_code}")
    resp._content = bytes(body)
    resp._content_consumed = True
    return resp


def get_json(url: str, **kwargs) -> dict:
    try:
        data = get(url, **kwargs).json()
    except ValueError:
        raise SearchError("invalid JSON response") from None
    if not isinstance(data, dict):
        raise SearchError("unexpected response format")
    return data
