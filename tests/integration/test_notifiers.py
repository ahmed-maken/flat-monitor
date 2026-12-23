import smtplib
import ssl
from email.message import EmailMessage
from typing import Self

import httpx
import pytest
import respx

from flat_monitor.adapters.notifiers.base import NotifierError
from flat_monitor.adapters.notifiers.email_smtp import EmailNotifier
from flat_monitor.adapters.notifiers.slack import SlackNotifier
from flat_monitor.domain.models import Listing

_WEBHOOK_URL = "https://hooks.slack.com/services/T000/B000/TEST"


def _listing() -> Listing:
    return Listing(
        source="IBW",
        url="https://www.gewobag.de/objekt/1",
        title="Sample Street 1 <Balkon & Loggia>",
        rooms=2.0,
        sqm=50.0,
        kalt_eur=450.0,
        plz="10319",
        has_wbs=True,
    )


def test_slack_notifier_posts_escaped_payload(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.post(_WEBHOOK_URL).mock(
        return_value=httpx.Response(200, text="ok")
    )

    with httpx.Client() as client:
        notifier = SlackNotifier(
            client,
            webhook_url=_WEBHOOK_URL,
            commute_destination="Berlin Alexanderplatz",
        )
        notifier.send(_listing())

    assert route.called
    body = route.calls.last.request.content.decode("utf-8")
    assert "&lt;Balkon &amp; Loggia&gt;" in body
    assert "9.00" in body
    assert "Apply / Listing" in body
    assert "Transit Check" in body


def test_slack_notifier_wraps_http_errors(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(_WEBHOOK_URL).mock(return_value=httpx.Response(502))

    with httpx.Client() as client:
        notifier = SlackNotifier(
            client,
            webhook_url=_WEBHOOK_URL,
            commute_destination="Berlin Alexanderplatz",
        )
        with pytest.raises(NotifierError, match="Slack alert failed"):
            notifier.send(_listing())


def test_email_notifier_sends_multipart_message_via_starttls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_messages: list[EmailMessage] = []
    events: list[str] = []

    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: float = 10.0) -> None:
            events.append(f"connect:{host}:{port}")

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def ehlo(self) -> None:
            events.append("ehlo")

        def starttls(self, *, context: ssl.SSLContext | None = None) -> None:
            assert context is not None
            events.append("starttls")

        def login(self, user: str, password: str) -> None:
            events.append(f"login:{user}")

        def send_message(self, msg: EmailMessage) -> None:
            sent_messages.append(msg)

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)

    notifier = EmailNotifier(
        host="smtp.gmail.com",
        port=587,
        username="alerts@example.com",
        password="app-password",
        sender="alerts@example.com",
        recipient="me@example.com",
        commute_destination="Berlin Alexanderplatz",
    )
    notifier.send(_listing())

    assert "connect:smtp.gmail.com:587" in events
    assert "starttls" in events
    assert "login:alerts@example.com" in events
    assert len(sent_messages) == 1

    msg = sent_messages[0]
    assert msg["To"] == "me@example.com"
    assert "[IBW]" in str(msg["Subject"])
    raw = msg.as_string()
    assert "&lt;Balkon &amp; Loggia&gt;" in raw
    assert "Apply / Listing" in raw
    assert "Transit Check" in raw


def test_email_notifier_supports_implicit_ssl_on_port_465(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_messages: list[EmailMessage] = []

    class FakeSMTPSSL:
        def __init__(
            self,
            host: str,
            port: int,
            timeout: float = 10.0,
            context: ssl.SSLContext | None = None,
        ) -> None:
            assert port == 465
            assert context is not None

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def login(self, user: str, password: str) -> None:
            return None

        def send_message(self, msg: EmailMessage) -> None:
            sent_messages.append(msg)

    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTPSSL)

    notifier = EmailNotifier(
        host="smtp.gmail.com",
        port=465,
        username="alerts@example.com",
        password="app-password",
        sender="alerts@example.com",
        recipient="me@example.com",
        commute_destination="Berlin Alexanderplatz",
    )
    notifier.send(_listing())

    assert len(sent_messages) == 1


def test_email_notifier_wraps_smtp_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    class FailingSMTP:
        def __init__(self, host: str, port: int, timeout: float = 10.0) -> None:
            raise smtplib.SMTPConnectError(421, b"service unavailable")

    monkeypatch.setattr(smtplib, "SMTP", FailingSMTP)

    notifier = EmailNotifier(
        host="smtp.gmail.com",
        port=587,
        username="alerts@example.com",
        password="app-password",
        sender="alerts@example.com",
        recipient="me@example.com",
        commute_destination="Berlin Alexanderplatz",
    )
    with pytest.raises(NotifierError, match="Email alert failed"):
        notifier.send(_listing())
