from typing import Protocol

from flat_monitor.domain.models import FilterDecision, Listing


class StateStore(Protocol):
    """Persistence contract for deduplicating and auditing seen listings."""

    def has_seen(self, url: str) -> bool: ...

    def save_listing(
        self,
        listing: Listing,
        decision: FilterDecision,
        *,
        notified: bool = False,
    ) -> bool: ...

    def count(self) -> int: ...
