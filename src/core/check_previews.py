from __future__ import annotations

from hashlib import sha1
from urllib.parse import quote

from src.core.config import settings
from src.core.models import Check


def public_base_url() -> str | None:
    raw_value = getattr(settings, "PUBLIC_BASE_URL", None)
    if raw_value is None:
        return None

    base_url = str(raw_value).strip().rstrip("/")
    return base_url or None


def check_preview_version(check: Check) -> str:
    payload = "|".join(
        (
            check.token,
            str(check.amount),
            str(check.currency_id),  # type: ignore
            str(check.activations_left),
            check.description or "",
            check.image_file_id or "",
        )
    )
    return sha1(payload.encode("utf-8")).hexdigest()[:12]


def build_check_preview_url(token: str, *, version: str | None = None) -> str | None:
    base_url = public_base_url()
    if base_url is None:
        return None

    encoded_token = quote(token, safe="")
    url = f"{base_url}/checks/{encoded_token}"
    if version:
        url = f"{url}?v={quote(version, safe='')}"
    return url


def build_check_preview_image_url(
    token: str, *, version: str | None = None
) -> str | None:
    base_url = public_base_url()
    if base_url is None:
        return None

    encoded_token = quote(token, safe="")
    url = f"{base_url}/checks/{encoded_token}/image"
    if version:
        url = f"{url}?v={quote(version, safe='')}"
    return url
