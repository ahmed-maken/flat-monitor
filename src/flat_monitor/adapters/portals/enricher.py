from typing import Protocol

import httpx
import structlog
from bs4 import BeautifulSoup, Tag

from flat_monitor.adapters.portals.ibw import DEFAULT_HEADERS
from flat_monitor.domain.models import Listing
from flat_monitor.domain.parsing import detect_wbs

logger = structlog.get_logger(__name__)

_NOISE_TAGS: list[str] = ["script", "style", "noscript", "nav", "header", "footer"]


class ListingEnricher(Protocol):
    """Enriches candidate listings with supplemental detail-page text."""

    def enrich(self, listing: Listing) -> Listing: ...


def extract_detail_text(page_html: str, *, max_chars: int = 12_000) -> str:
    """Extract clean page title and main content text without nav/footer noise."""
    soup = BeautifulSoup(page_html, "html.parser")
    parts: list[str] = []

    if soup.title is not None:
        title_text = " ".join(soup.title.get_text(" ", strip=True).split())
        if title_text:
            parts.append(title_text)

    for tag in soup.find_all(_NOISE_TAGS):
        if isinstance(tag, Tag):
            tag.decompose()

    root: Tag = soup
    for candidate in (soup.find("main"), soup.find("article"), soup.body):
        if isinstance(candidate, Tag):
            root = candidate
            break

    body_text = " ".join(root.get_text(" ", strip=True).split())
    if body_text:
        parts.append(body_text)

    return " ".join(parts)[:max_chars]


class HttpDetailEnricher:
    """Fetches a listing's detail page to append exposé text before alerting."""

    def __init__(
        self,
        client: httpx.Client,
        *,
        timeout_sec: float = 15.0,
        max_chars: int = 12_000,
    ) -> None:
        self._client = client
        self._timeout_sec = timeout_sec
        self._max_chars = max_chars

    def enrich(self, listing: Listing) -> Listing:
        try:
            response = self._client.get(
                listing.url,
                headers=DEFAULT_HEADERS,
                follow_redirects=True,
                timeout=self._timeout_sec,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning(
                "detail_enrich_failed",
                url=listing.url,
                error=str(exc),
            )
            return listing

        detail_text = extract_detail_text(response.text, max_chars=self._max_chars)
        if not detail_text:
            return listing

        combined = f"{listing.raw_text}\n{detail_text}".strip()
        return listing.model_copy(
            update={
                "raw_text": combined,
                "has_wbs": listing.has_wbs or detect_wbs(detail_text),
            }
        )
