import math
import re
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx
from bs4 import BeautifulSoup, Tag
from pydantic import ValidationError

from flat_monitor.adapters.portals.base import PortalFetchError
from flat_monitor.adapters.portals.ibw import DEFAULT_HEADERS
from flat_monitor.domain.models import Listing
from flat_monitor.domain.parsing import (
    detect_wbs,
    extract_metrics,
    parse_german_number,
)

GCP_URL = "https://www.grandcityproperty.de/mieten/wohnungssuche/wohnung-berlin"

_MAX_CARD_CHARS = 1400
_STOP_TAGS: frozenset[str] = frozenset({"html", "body", "[document]"})
_LISTING_PATH_RE = re.compile(
    r"^/mieten/wohnungssuche/(?P<city>[^/]+)/(?P<street>[^/]+)/(?P<unit_id>[^/]+)$",
    re.IGNORECASE,
)
_M2_SPLIT_RE = re.compile(r"(?<![A-Za-zÄÖÜäöüß])m\s+2(?=\s|$)", re.IGNORECASE)
_CARD_METRIC_RE = re.compile(r"\b(?:fläche|zimmer)\b", re.IGNORECASE)
_SQM_LABEL_RE = re.compile(r"Fläche\s+(\d+(?:[.,]\d+)?)\s*m²", re.IGNORECASE)
_ROOMS_LABEL_RE = re.compile(
    r"\bZimmer\s+(\d+(?:[.,]\d+)?)(?!\d|[.,]\d|\s*(?:m²|m2|qm|€))",
    re.IGNORECASE,
)
_MONTHLY_KALT_RE = re.compile(
    r"(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?|\d{3,4}(?:[.,]\d{1,2})?)"
    r"\s*€\s*/\s*(?:pro\s*)?Monat",
    re.IGNORECASE,
)
_KALT_RE = re.compile(r"(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?|\d{3,4}(?:[.,]\d{1,2})?)\s*€")
_LEADING_WOHNUNG_RE = re.compile(r"^Wohnung\s+", re.IGNORECASE)


def _normalize_card_text(raw: str) -> str:
    collapsed = " ".join(raw.split())
    return _M2_SPLIT_RE.sub("m²", collapsed)


def _positive_or_none(value: float | None) -> float | None:
    if value is None or not math.isfinite(value) or value <= 0:
        return None
    return value


def _normalize_listing_url(
    raw_href: str,
    *,
    base_url: str,
    city_slug: str | None,
) -> str | None:
    cleaned_href = raw_href.strip()
    if not cleaned_href:
        return None

    resolved = urljoin(base_url, cleaned_href)
    parts = urlsplit(resolved)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return None

    normalized_path = parts.path.rstrip("/")
    match = _LISTING_PATH_RE.match(normalized_path)
    if match is None:
        return None

    if (
        city_slug is not None
        and match.group("city").lower() != city_slug.strip().lower()
    ):
        return None

    return urlunsplit((parts.scheme, parts.netloc, normalized_path, "", ""))


def _find_card_container(anchor: Tag) -> tuple[Tag, str] | None:
    """Return the smallest tag at or above anchor containing rent and area/rooms."""
    current: Tag | None = anchor
    for _ in range(7):
        if current is None or current.name in _STOP_TAGS:
            break
        text = _normalize_card_text(current.get_text(" ", strip=True))
        if "€" in text and _CARD_METRIC_RE.search(text) and len(text) < _MAX_CARD_CHARS:
            return current, text
        parent = current.parent
        current = parent if isinstance(parent, Tag) else None
    return None


def _extract_title(card: Tag, normalized_text: str) -> str:
    heading = card.find(["h2", "h3", "h4"])
    if isinstance(heading, Tag):
        heading_text = _normalize_card_text(heading.get_text(" ", strip=True))
        if heading_text:
            return heading_text

    kalt_match = _MONTHLY_KALT_RE.search(normalized_text) or _KALT_RE.search(
        normalized_text
    )
    if kalt_match:
        before_price = normalized_text[: kalt_match.start()].strip(" -|:,")
        before_price = _LEADING_WOHNUNG_RE.sub("", before_price).strip()
        if before_price:
            return before_price

    return normalized_text[:85] or "Untitled listing"


def parse_gcp_html(
    page_html: str,
    *,
    base_url: str = GCP_URL,
    city_slug: str | None = "berlin",
) -> list[Listing]:
    """Parse apartment listing cards from a Grand City Property search HTML page."""
    soup = BeautifulSoup(page_html, "html.parser")
    best_cards: dict[str, tuple[Tag, str]] = {}

    for anchor in soup.find_all("a", href=True):
        if not isinstance(anchor, Tag):
            continue
        raw_href = anchor.get("href")
        if not isinstance(raw_href, str):
            continue

        url = _normalize_listing_url(raw_href, base_url=base_url, city_slug=city_slug)
        if url is None:
            continue

        found = _find_card_container(anchor)
        if found is None:
            continue

        card, text = found
        existing = best_cards.get(url)
        if existing is None or len(text) > len(existing[1]):
            best_cards[url] = (card, text)

    listings: list[Listing] = []
    for url, (card, text) in best_cards.items():
        metrics = extract_metrics(text)

        sqm_match = _SQM_LABEL_RE.search(text)
        sqm = (
            _positive_or_none(parse_german_number(sqm_match.group(1)))
            if sqm_match
            else _positive_or_none(metrics.sqm)
        )

        rooms_match = _ROOMS_LABEL_RE.search(text)
        rooms = (
            _positive_or_none(parse_german_number(rooms_match.group(1)))
            if rooms_match
            else _positive_or_none(metrics.rooms)
        )

        kalt_match = _MONTHLY_KALT_RE.search(text) or _KALT_RE.search(text)
        kalt_eur = (
            _positive_or_none(parse_german_number(kalt_match.group(1)))
            if kalt_match
            else _positive_or_none(metrics.kalt_eur)
        )

        try:
            listings.append(
                Listing(
                    source="GCP",
                    url=url,
                    title=_extract_title(card, text),
                    rooms=rooms,
                    sqm=sqm,
                    kalt_eur=kalt_eur,
                    plz=metrics.plz,
                    has_wbs=detect_wbs(text),
                    raw_text=text,
                )
            )
        except ValidationError:
            continue

    return listings


class GcpAdapter:
    """HTTP adapter for fetching apartment listings from grandcityproperty.de."""

    def __init__(
        self,
        client: httpx.Client,
        *,
        url: str = GCP_URL,
        city_slug: str | None = "berlin",
        timeout_sec: float = 20.0,
    ) -> None:
        self._client = client
        self._url = url
        self._city_slug = city_slug
        self._timeout_sec = timeout_sec

    @property
    def name(self) -> str:
        return "GCP"

    def fetch_listings(self) -> list[Listing]:
        try:
            response = self._client.get(
                self._url,
                headers=DEFAULT_HEADERS,
                follow_redirects=True,
                timeout=self._timeout_sec,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise PortalFetchError(f"GCP fetch failed: {exc}") from exc

        return parse_gcp_html(
            response.text,
            base_url=self._url,
            city_slug=self._city_slug,
        )
