"""Minimal, zero-dependency Buttondown API client for Libraries Hacked."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

BUTTONDOWN_API_BASE = "https://api.buttondown.com/v1"
DEFAULT_TIMEOUT_SECONDS = 15


class ButtondownError(RuntimeError):
    """Raised when a Buttondown API request fails cleanly (safe to retry)."""


class ButtondownAmbiguousError(RuntimeError):
    """Raised when a send outcome is uncertain after a network interruption."""


def _request(
    method: str,
    path: str,
    api_key: str,
    payload: dict[str, Any] | None = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    if not api_key or not api_key.strip():
        raise ButtondownError("BUTTONDOWN_API_KEY is missing or empty.")

    url = f"{BUTTONDOWN_API_BASE}{path}"
    headers = {
        "Authorization": f"Token {api_key.strip()}",
        "Accept": "application/json",
        "User-Agent": "LibrariesHacked-Publisher/1.0",
    }
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        # Never include request/response bodies that might echo tokens or PII
        raise ButtondownError(
            f"Buttondown API HTTP {exc.code} on {method} {path}"
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ButtondownError(
            f"Buttondown API network error on {method} {path}: {type(exc).__name__}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise ButtondownError(
            f"Invalid JSON returned by Buttondown on {method} {path}"
        ) from exc


def get_active_subscriber_count(
    api_key: str, timeout: int = DEFAULT_TIMEOUT_SECONDS
) -> int:
    """Return only the aggregate count of active ('regular') subscribers."""
    data = _request("GET", "/subscribers?type=regular", api_key, timeout=timeout)
    count = data.get("count")
    if not isinstance(count, int) or count < 0:
        raise ButtondownError("Buttondown response missing valid integer 'count'.")
    return count


def find_sent_email_by_subject(
    api_key: str, subject: str, timeout: int = DEFAULT_TIMEOUT_SECONDS
) -> str | None:
    """Check recent sent emails for a matching subject to resolve ambiguous timeouts."""
    encoded = urllib.parse.quote(subject)
    data = _request(
        "GET", f"/emails?status=sent&q={encoded}", api_key, timeout=timeout
    )
    for item in data.get("results", []):
        if isinstance(item, dict) and item.get("subject") == subject:
            email_id = item.get("id")
            if email_id:
                return str(email_id)
    return None


def send_email(
    api_key: str,
    subject: str,
    body: str,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> str:
    """Create and send an email via Buttondown. Returns the Buttondown email ID."""
    if not api_key or not api_key.strip():
        raise ButtondownError("BUTTONDOWN_API_KEY is missing or empty.")

    # Guard against Buttondown rejecting bodies that begin with YAML front matter
    clean_body = body.lstrip()
    if clean_body.startswith("---"):
        clean_body = "\n" + clean_body

    payload = {
        "subject": subject,
        "body": clean_body,
        "status": "sent",
        "email_type": "public",
    }

    url = f"{BUTTONDOWN_API_BASE}/emails"
    headers = {
        "Authorization": f"Token {api_key.strip()}",
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "LibrariesHacked-Publisher/1.0",
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            parsed = json.loads(raw) if raw else {}
            email_id = parsed.get("id")
            if not email_id:
                raise ButtondownAmbiguousError(
                    "Buttondown returned 2xx without an email id."
                )
            return str(email_id)
    except urllib.error.HTTPError as exc:
        # 4xx/5xx from Buttondown means the email was not accepted/sent
        raise ButtondownError(
            f"Buttondown send failed with HTTP {exc.code}"
        ) from exc
    except (TimeoutError, urllib.error.URLError, OSError) as exc:
        # Network interruption after POST: check if Buttondown actually created it
        try:
            existing_id = find_sent_email_by_subject(api_key, subject, timeout=10)
            if existing_id:
                return existing_id
        except ButtondownError:
            pass
        raise ButtondownAmbiguousError(
            f"Network interruption while sending '{subject}': {type(exc).__name__}"
        ) from exc
