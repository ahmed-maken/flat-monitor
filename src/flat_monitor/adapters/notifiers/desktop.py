import shutil
import subprocess
import sys

from flat_monitor.adapters.notifiers.base import (
    build_transit_url,
    format_listing_summary,
)
from flat_monitor.domain.models import Listing


class DesktopNotifier:
    """Prints alerts to stdout and fires notify-send when available."""

    def __init__(
        self,
        *,
        commute_destination: str,
        enable_bell: bool = True,
    ) -> None:
        self._commute_destination = commute_destination
        self._enable_bell = enable_bell

    def send(self, listing: Listing) -> None:
        summary = format_listing_summary(listing)
        maps_url = build_transit_url(listing, self._commute_destination)
        bell = "\a" if self._enable_bell else ""

        sys.stdout.write(
            f"{bell}\n[NEW MATCH · {listing.source}] {listing.title}\n"
            f"  {summary}\n"
            f"  Apply:   {listing.url}\n"
            f"  Transit: {maps_url}\n"
        )
        sys.stdout.flush()

        notify_bin = shutil.which("notify-send")
        if notify_bin is not None:
            subprocess.run(
                [
                    notify_bin,
                    "-u",
                    "critical",
                    "-a",
                    f"Flat Monitor ({listing.source})",
                    f"[{listing.source}] {listing.title}",
                    f"{summary}\n{listing.url}",
                ],
                check=False,
            )
