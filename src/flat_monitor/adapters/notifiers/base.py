from typing import Protocol
from urllib.parse import quote_plus

from flat_monitor.domain.models import Listing


class NotifierError(RuntimeError):
    """Raised when a notification channel fails to deliver an alert."""


class Notifier(Protocol):
    """Common interface implemented by alert delivery channels."""

    def send(self, listing: Listing) -> None: ...


def format_listing_summary(listing: Listing) -> str:
    """Format rooms, area, cold rent, €/m², and PLZ into a single summary line."""
    rooms = f"{listing.rooms:g} Zi." if listing.rooms is not None else "? Zi."
    sqm = f"{listing.sqm:.1f} m²" if listing.sqm is not None else "? m²"
    kalt = f"{listing.kalt_eur:.2f} €" if listing.kalt_eur is not None else "? €"
    ppm = (
        f" ({listing.eur_per_sqm:.2f} €/m²)" if listing.eur_per_sqm is not None else ""
    )
    plz = f"PLZ {listing.plz}" if listing.plz is not None else "PLZ ?"
    return f"{rooms} · {sqm} · {kalt}{ppm} · {plz}"


def build_transit_url(listing: Listing, destination: str) -> str:
    """Build a public transit directions link from the listing to destination."""
    if listing.plz is not None and listing.plz not in listing.title:
        origin_raw = f"{listing.plz} {listing.title}"
    else:
        origin_raw = listing.title
    return (
        "https://www.google.com/maps/dir/?api=1"
        f"&origin={quote_plus(origin_raw)}"
        f"&destination={quote_plus(destination)}"
        "&travelmode=transit"
    )
