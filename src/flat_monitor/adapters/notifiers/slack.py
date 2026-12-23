import httpx

from flat_monitor.adapters.notifiers.base import (
    NotifierError,
    build_transit_url,
    format_listing_summary,
)
from flat_monitor.domain.models import Listing


def _escape_mrkdwn(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class SlackNotifier:
    """Posts formatted match alerts to a Slack channel via Incoming Webhook."""

    def __init__(
        self,
        client: httpx.Client,
        *,
        webhook_url: str,
        commute_destination: str,
        timeout_sec: float = 10.0,
    ) -> None:
        self._client = client
        self._webhook_url = webhook_url
        self._commute_destination = commute_destination
        self._timeout_sec = timeout_sec

    def send(self, listing: Listing) -> None:
        summary = format_listing_summary(listing)
        maps_url = build_transit_url(listing, self._commute_destination)
        safe_title = _escape_mrkdwn(listing.title)
        safe_source = _escape_mrkdwn(listing.source)
        safe_summary = _escape_mrkdwn(summary)

        payload = {
            "text": f"[{listing.source}] {listing.title} — {summary}",
            "blocks": [
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": (
                            f"*[{safe_source}] {safe_title}*\n"
                            f"{safe_summary}\n"
                            f"<{listing.url}|Apply / Listing>  |  "
                            f"<{maps_url}|Transit Check>"
                        ),
                    },
                }
            ],
        }
        try:
            response = self._client.post(
                self._webhook_url,
                json=payload,
                timeout=self._timeout_sec,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise NotifierError(f"Slack alert failed: {exc}") from exc
