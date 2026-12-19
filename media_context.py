"""نموذج موحّد لسياق الوسائط المرسل من إضافة المتصفح إلى التطبيق.

هذا الملف لا يتصل بالشبكة ولا يخزّن بيانات جلسة. وظيفته فقط التحقق من
البيانات المؤقتة القادمة من الجسر المحلي وتوحيد شكلها قبل أن تستعملها الواجهة.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse


MAX_URL_LENGTH = 16_384
MAX_HEADER_COUNT = 24
MAX_HEADER_VALUE_LENGTH = 8_192
MAX_METADATA_VALUE_LENGTH = 2_048
VALID_CAPTURE_KINDS = frozenset({"media", "page", "subtitle", "playlist"})
ALLOWED_METADATA_FIELDS = frozenset({"title", "thumbnail", "duration"})


class MediaContextError(ValueError):
    """بيانات الجسر لا تمثل سياق وسائط صالحاً."""


def _require_http_url(value: Any, field_name: str, allow_magnet: bool = False) -> str:
    if not isinstance(value, str):
        raise MediaContextError(f"{field_name} must be a URL")
    url = value.strip()
    if (
        allow_magnet
        and url.lower().startswith("magnet:?")
        and "xt=urn:bt" in url.lower()
        and len(url) <= MAX_URL_LENGTH
    ):
        return url
    parsed = urlparse(url)
    if (
        not url
        or len(url) > MAX_URL_LENGTH
        or parsed.scheme not in {"http", "https"}
        or not parsed.netloc
    ):
        raise MediaContextError(f"Invalid {field_name}")
    return url


def _optional_http_url(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    return _require_http_url(value, "URL")


def _clean_headers(raw_headers: Any) -> dict[str, str]:
    if not isinstance(raw_headers, dict):
        return {}
    headers: dict[str, str] = {}
    for raw_name, raw_value in raw_headers.items():
        if not isinstance(raw_name, str) or not isinstance(raw_value, str):
            continue
        name = raw_name.strip()
        value = raw_value.strip()
        if (
            not name
            or not value
            or len(name) > 128
            or len(value) > MAX_HEADER_VALUE_LENGTH
            or "\r" in name
            or "\n" in name
            or "\r" in value
            or "\n" in value
        ):
            continue
        headers[name] = value
        if len(headers) >= MAX_HEADER_COUNT:
            break
    return headers


def _clean_metadata(raw_metadata: Any) -> dict[str, str]:
    if not isinstance(raw_metadata, dict):
        return {}
    metadata: dict[str, str] = {}
    for key in ALLOWED_METADATA_FIELDS:
        value = raw_metadata.get(key)
        if isinstance(value, str) and value.strip():
            metadata[key] = value.strip()[:MAX_METADATA_VALUE_LENGTH]
    return metadata


@dataclass(frozen=True)
class MediaContext:
    """السياق المحايد لنوع الرابط؛ يدعم الشكل الجديد والعميل الأقدم."""

    url: str
    referer: str
    headers: dict[str, str]
    capture_kind: str
    media_type: str
    quality: str
    source: str
    page_url: str
    page_metadata: dict[str, str]
    context_version: int
    content_type: str = ""

    @classmethod
    def from_bridge_payload(cls, payload: Any) -> "MediaContext":
        if not isinstance(payload, dict):
            raise MediaContextError("Bridge payload must be an object")

        # النسخة الثانية تفصل بيانات الوسيط عن بيانات الصفحة، بينما تبقى
        # النسخة الأولى مدعومة لتجنب كسر الإضافات المثبتة قبل التحديث.
        raw_media = payload.get("media")
        media = raw_media if isinstance(raw_media, dict) else payload
        raw_page = payload.get("page")
        page = raw_page if isinstance(raw_page, dict) else {}

        url = _require_http_url(media.get("url", payload.get("url")), "media URL", allow_magnet=True)
        capture_kind = str(payload.get("kind", media.get("captureKind", "media"))).strip().lower()
        if capture_kind not in VALID_CAPTURE_KINDS:
            capture_kind = "media"

        referer = _optional_http_url(media.get("referer", payload.get("referer", "")))
        headers = _clean_headers(media.get("headers", payload.get("headers", {})))
        header_referer = next(
            (value for name, value in headers.items() if name.lower() == "referer"),
            "",
        )
        if not referer and header_referer:
            referer = _optional_http_url(header_referer)

        if capture_kind in {"page", "playlist"}:
            referer = ""
            headers = {}

        raw_metadata = page.get("metadata", payload.get("pageMetadata", {}))
        page_url = _optional_http_url(page.get("url", ""))
        if not page_url and referer:
            page_url = referer

        try:
            context_version = int(payload.get("contextVersion", 1))
        except (TypeError, ValueError):
            context_version = 1

        return cls(
            url=url,
            referer=referer,
            headers=headers,
            capture_kind=capture_kind,
            media_type=str(media.get("mediaType", media.get("type", ""))).strip()[:160],
            quality=str(media.get("quality", "")).strip()[:80],
            source=str(media.get("source", "browser-extension")).strip()[:80],
            page_url=page_url,
            page_metadata=_clean_metadata(raw_metadata),
            context_version=max(1, context_version),
            content_type=str(media.get("contentType", payload.get("contentType", ""))).strip()[:120],
        )

    def as_app_payload(self) -> dict[str, Any]:
        """شكل داخلي متوافق مع التطبيق الحالي مع الاحتفاظ بالسياق الجديد."""
        return {
            "url": self.url,
            "referer": self.referer,
            "headers": self.headers,
            "kind": self.capture_kind,
            "pageMetadata": self.page_metadata,
            "mediaContext": {
                "version": self.context_version,
                "mediaType": self.media_type,
                "quality": self.quality,
                "source": self.source,
                "pageUrl": self.page_url,
                "contentType": self.content_type,
            },
        }
