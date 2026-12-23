import html
import smtplib
import ssl
from email.message import EmailMessage

from flat_monitor.adapters.notifiers.base import (
    NotifierError,
    build_transit_url,
    format_listing_summary,
)
from flat_monitor.domain.models import Listing


class EmailNotifier:
    """Sends plain-text + HTML listing alerts via SMTP (STARTTLS or SSL)."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        username: str,
        password: str,
        sender: str,
        recipient: str,
        commute_destination: str,
        timeout_sec: float = 15.0,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._sender = sender
        self._recipient = recipient
        self._commute_destination = commute_destination
        self._timeout_sec = timeout_sec

    def _build_message(self, listing: Listing) -> EmailMessage:
        summary = format_listing_summary(listing)
        maps_url = build_transit_url(listing, self._commute_destination)

        msg = EmailMessage()
        msg["Subject"] = f"[{listing.source}] New Match: {listing.title}"
        msg["From"] = self._sender
        msg["To"] = self._recipient

        msg.set_content(
            f"[{listing.source}] {listing.title}\n"
            f"{summary}\n\n"
            f"Apply / Listing: {listing.url}\n"
            f"Transit Check:   {maps_url}\n"
        )
        msg.add_alternative(
            f"<p><strong>[{html.escape(listing.source)}] "
            f"{html.escape(listing.title)}</strong></p>"
            f"<p>{html.escape(summary)}</p>"
            f'<p><a href="{html.escape(listing.url)}">Apply / Listing</a> | '
            f'<a href="{html.escape(maps_url)}">Transit Check</a></p>',
            subtype="html",
        )
        return msg

    def send(self, listing: Listing) -> None:
        msg = self._build_message(listing)
        context = ssl.create_default_context()
        try:
            if self._port == 465:
                with smtplib.SMTP_SSL(
                    self._host,
                    self._port,
                    timeout=self._timeout_sec,
                    context=context,
                ) as server:
                    server.login(self._username, self._password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(
                    self._host,
                    self._port,
                    timeout=self._timeout_sec,
                ) as server:
                    server.ehlo()
                    server.starttls(context=context)
                    server.ehlo()
                    server.login(self._username, self._password)
                    server.send_message(msg)
        except (smtplib.SMTPException, OSError) as exc:
            raise NotifierError(f"Email alert failed: {exc}") from exc
