from typing import Protocol

from flat_monitor.domain.models import Listing


class PortalFetchError(RuntimeError):
    """Raised when a portal cannot be fetched or returns an unexpected response."""


class PortalAdapter(Protocol):
    """Common interface implemented by every housing portal adapter."""

    @property
    def name(self) -> str: ...

    def fetch_listings(self) -> list[Listing]: ...
