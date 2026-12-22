import re
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag
from pydantic import ValidationError

from flat_monitor.adapters.portals.base import PortalFetchError
from flat_monitor.domain.models import Listing
from flat_monitor.domain.parsing import detect_wbs, extract_metrics

IBW_URL = "https://www.inberlinwohnen.de/wohnungsfinder"

IBW_LANDLORD_HINTS: tuple[str, ...] = (
    "degewo.de",
    "gewobag.de",
    "howoge.de",
    "stadtundland.de",
    "wbm.de",
    "gesobau.de",
    "wohnungshelden.de",
    "immomio.com",
    "/wohnungsfinder/",
)

DEFAULT_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "de-DE,de;q=0.9,en;q=0.5",
}

_AREA_UNIT_RE = re.compile(r"m[²2]|qm\b", re.IGNORECASE)
_ADDRESS_RE = re.compile(
    r"Adresse:\s*(.+?)(?=\s+(?:Zimmeranzahl|Wohnfläche|Kaltmiete|WBS)\s*:|$)"
)
_MAX_CARD_CHARS = 1400


def _normalize_whitespace(raw: str) -> str:
    return " ".join(raw.split())


def _find_card_container(anchor: Tag) -> Tag | None:
    """Return the smallest tag at or above anchor containing rent and area."""
    current: Tag | None = anchor
    for _ in range(7):
        if current is None:
            break
        text = _normalize_whitespace(current.get_text(" ", strip=True))
        if "€" in text and _AREA_UNIT_RE.search(text) and len(text) < _MAX_CARD_CHARS:
            return current
        parent = current.parent
        current = parent if isinstance(parent, Tag) else None
    return None


def _extract_title(card: Tag, text: str) -> str:
    heading = card.find(["h2", "h3", "h4"])
    if isinstance(heading, Tag):
        heading_text = _normalize_whitespace(heading.get_text(" ", strip=True))
        if heading_text:
            return heading_text

    address_match = _ADDRESS_RE.search(text)
    if address_match:
        return address_match.group(1).strip()

    return text[:85] or "Untitled listing"


def parse_ibw_html(page_html: str, *, base_url: str = IBW_URL) -> list[Listing]:
    """Parse listing cards from an inberlinwohnen.de/wohnungsfinder HTML page."""
    soup = BeautifulSoup(page_html, "html.parser")
    seen_urls: set[str] = set()
    listings: list[Listing] = []
    normalized_base = base_url.rstrip("/")

    for anchor in soup.find_all("a", href=True):
        if not isinstance(anchor, Tag):
            continue
        raw_href = anchor.get("href")
        if not isinstance(raw_href, str):
            continue

        href = urljoin(base_url, raw_href.strip())
        if not any(hint in href.lower() for hint in IBW_LANDLORD_HINTS):
            continue
        if href.rstrip("/") == normalized_base or href in seen_urls:
            continue

        card = _find_card_container(anchor)
        if card is None:
            continue

        text = _normalize_whitespace(card.get_text(" ", strip=True))
        seen_urls.add(href)
        metrics = extract_metrics(text)

        try:
            listings.append(
                Listing(
                    source="IBW",
                    url=href,
                    title=_extract_title(card, text),
                    rooms=metrics.rooms,
                    sqm=metrics.sqm,
                    kalt_eur=metrics.kalt_eur,
                    plz=metrics.plz,
                    has_wbs=detect_wbs(text),
                    raw_text=text,
                )
            )
        except ValidationError:
            continue

    return listings


class IbwAdapter:
    """HTTP adapter for fetching page 1 of inberlinwohnen.de/wohnungsfinder."""

    def __init__(
        self,
        client: httpx.Client,
        *,
        url: str = IBW_URL,
        timeout_sec: float = 20.0,
    ) -> None:
        self._client = client
        self._url = url
        self._timeout_sec = timeout_sec

    @property
    def name(self) -> str:
        return "IBW"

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
            raise PortalFetchError(f"IBW fetch failed: {exc}") from exc

        return parse_ibw_html(response.text, base_url=self._url)
