import math
import re
import time
from typing import Any

import httpx
from pydantic import ValidationError

from flat_monitor.adapters.portals.base import PortalFetchError
from flat_monitor.adapters.portals.ibw import DEFAULT_HEADERS
from flat_monitor.domain.models import Listing
from flat_monitor.domain.parsing import detect_wbs, parse_german_number

VONOVIA_TOKEN_URL = "https://www.vonovia.de/api/real-estate/search-token"
VONOVIA_LIST_URL = "https://www.vonovia.de/api/real-estate/list"
VONOVIA_EXPOSE_BASE_URL = "https://www.vonovia.de/zuhause-finden/immobilien"

_TOKEN_BUFFER_SEC = 60.0
_DEFAULT_TTL_SEC = 900.0
_PLZ_RE = re.compile(r"^\d{5}$")

_API_HEADERS: dict[str, str] = {
    **DEFAULT_HEADERS,
    "Accept": "application/json, text/plain, */*",
    "Referer": VONOVIA_EXPOSE_BASE_URL,
    "Origin": "https://www.vonovia.de",
    "X-Requested-With": "XMLHttpRequest",
}


def _clean_str(raw: object) -> str:
    if not isinstance(raw, str):
        return ""
    return " ".join(raw.split())


def _parse_positive_float(raw: object) -> float | None:
    if isinstance(raw, bool) or not isinstance(raw, int | float | str):
        return None
    value = parse_german_number(raw)
    if value is None or not math.isfinite(value) or value <= 0:
        return None
    return value


def _parse_plz(raw: object) -> str | None:
    if isinstance(raw, bool) or raw is None:
        return None
    cleaned = str(raw).strip()
    return cleaned if _PLZ_RE.fullmatch(cleaned) else None


def _build_title(titel: str, strasse: str, slug: str) -> str:
    if titel and strasse:
        if strasse.lower() in titel.lower():
            return titel
        return f"{titel} - {strasse}"
    return titel or strasse or slug


def parse_vonovia_payload(payload: dict[str, Any]) -> list[Listing]:
    """Parse apartment listings from a Vonovia /api/real-estate/list JSON payload."""
    raw_results = payload.get("results")
    if not isinstance(raw_results, list):
        raise ValueError("Vonovia payload missing 'results' list")

    seen_urls: set[str] = set()
    listings: list[Listing] = []

    for item in raw_results:
        if not isinstance(item, dict):
            continue

        raw_slug = item.get("slug")
        if not isinstance(raw_slug, str):
            continue
        slug = raw_slug.strip().lstrip("/")
        if not slug:
            continue

        url = f"{VONOVIA_EXPOSE_BASE_URL}/{slug}"
        if url in seen_urls:
            continue
        seen_urls.add(url)

        titel = _clean_str(item.get("titel"))
        strasse = _clean_str(item.get("strasse"))
        ort = _clean_str(item.get("ort"))
        plz = _parse_plz(item.get("plz"))
        rooms = _parse_positive_float(item.get("anzahl_zimmer"))
        sqm = _parse_positive_float(item.get("groesse"))
        kalt_eur = _parse_positive_float(item.get("preis"))

        raw_parts = [part for part in (titel, strasse, plz or "", ort) if part]
        if rooms is not None:
            raw_parts.append(f"{rooms:g} Zimmer")
        if sqm is not None:
            raw_parts.append(f"{sqm:g} m²")
        if kalt_eur is not None:
            raw_parts.append(f"{kalt_eur:g} €")
        raw_text = " | ".join(raw_parts)

        try:
            listings.append(
                Listing(
                    source="VONOVIA",
                    url=url,
                    title=_build_title(titel, strasse, slug),
                    rooms=rooms,
                    sqm=sqm,
                    kalt_eur=kalt_eur,
                    plz=plz,
                    has_wbs=detect_wbs(raw_text),
                    raw_text=raw_text,
                )
            )
        except ValidationError:
            continue

    return listings


class VonoviaAdapter:
    """HTTP adapter for fetching apartment listings from vonovia.de."""

    def __init__(
        self,
        client: httpx.Client,
        *,
        city: str = "Berlin",
        limit: int = 30,
        timeout_sec: float = 20.0,
        token_url: str = VONOVIA_TOKEN_URL,
        list_url: str = VONOVIA_LIST_URL,
    ) -> None:
        self._client = client
        self._city = city
        self._limit = limit
        self._timeout_sec = timeout_sec
        self._token_url = token_url
        self._list_url = list_url
        self._token_cache: tuple[str, float] | None = None

    @property
    def name(self) -> str:
        return "VONOVIA"

    def _get_token(self, *, force_refresh: bool = False) -> str:
        now = time.monotonic()
        if not force_refresh and self._token_cache is not None:
            cached_token, expires_at = self._token_cache
            if now < expires_at:
                return cached_token

        response = self._client.get(
            self._token_url,
            headers=_API_HEADERS,
            follow_redirects=True,
            timeout=self._timeout_sec,
        )
        response.raise_for_status()

        payload: Any = response.json()
        if not isinstance(payload, dict):
            raise PortalFetchError(
                "Vonovia fetch failed: token response must be a JSON object"
            )

        token = payload.get("token")
        if not isinstance(token, str) or not token.strip():
            raise PortalFetchError(
                "Vonovia fetch failed: missing or empty search token"
            )

        raw_ttl = payload.get("ttl", _DEFAULT_TTL_SEC)
        if (
            not isinstance(raw_ttl, bool)
            and isinstance(raw_ttl, int | float)
            and math.isfinite(raw_ttl)
            and raw_ttl > 0
        ):
            ttl_sec = float(raw_ttl)
        else:
            ttl_sec = 0.0

        expires_at = time.monotonic() + max(0.0, ttl_sec - _TOKEN_BUFFER_SEC)
        self._token_cache = (token, expires_at)
        return token

    def _fetch_list_response(self, token: str) -> httpx.Response:
        return self._client.get(
            self._list_url,
            headers={**_API_HEADERS, "X-VON-Search-Token": token},
            params={
                "rentType": "miete",
                "city": self._city,
                "immoType": "wohnung",
                "subsidizedHousingPermit": "egal",
                "offset": 0,
                "limit": self._limit,
            },
            follow_redirects=True,
            timeout=self._timeout_sec,
        )

    def fetch_listings(self) -> list[Listing]:
        try:
            token = self._get_token()
            response = self._fetch_list_response(token)
            if response.status_code == 401:
                self._token_cache = None
                token = self._get_token(force_refresh=True)
                response = self._fetch_list_response(token)
                if response.status_code == 401:
                    self._token_cache = None
            response.raise_for_status()

            payload: Any = response.json()
            if not isinstance(payload, dict):
                raise ValueError("Vonovia list response must be a JSON object")
            return parse_vonovia_payload(payload)
        except PortalFetchError:
            raise
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            raise PortalFetchError(f"Vonovia fetch failed: {exc}") from exc
