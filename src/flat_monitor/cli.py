import argparse
import random
import time
from collections.abc import Sequence

import httpx
import structlog

from flat_monitor.adapters.notifiers.base import Notifier
from flat_monitor.adapters.notifiers.desktop import DesktopNotifier
from flat_monitor.adapters.notifiers.email_smtp import EmailNotifier
from flat_monitor.adapters.notifiers.slack import SlackNotifier
from flat_monitor.adapters.portals.enricher import HttpDetailEnricher
from flat_monitor.adapters.portals.ibw import IbwAdapter
from flat_monitor.adapters.storage.sqlite_store import SqliteStateStore
from flat_monitor.config import Settings
from flat_monitor.observability import configure_logging
from flat_monitor.pipeline import MonitorPipeline

logger = structlog.get_logger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="flat-monitor",
        description="Automated apartment listing monitor with schema-drift checks.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--debug",
        action="store_true",
        help="Print parsed cards and filter verdicts without saving or notifying.",
    )
    mode.add_argument(
        "--init",
        action="store_true",
        help="Seed the SQLite database with current listings without notifying.",
    )
    mode.add_argument(
        "--once",
        action="store_true",
        help="Run one poll cycle and exit (recommended for systemd timers).",
    )
    return parser


def _build_notifiers(client: httpx.Client, settings: Settings) -> list[Notifier]:
    notifiers: list[Notifier] = [
        DesktopNotifier(commute_destination=settings.commute_destination)
    ]
    if settings.slack_enabled:
        notifiers.append(
            SlackNotifier(
                client,
                webhook_url=settings.slack_webhook_url.get_secret_value(),
                commute_destination=settings.commute_destination,
            )
        )
    if settings.email_enabled:
        notifiers.append(
            EmailNotifier(
                host=settings.smtp_host,
                port=settings.smtp_port,
                username=settings.smtp_username,
                password=settings.smtp_password.get_secret_value(),
                sender=settings.resolved_email_from,
                recipient=settings.email_to,
                commute_destination=settings.commute_destination,
            )
        )
    return notifiers


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings()
    configure_logging(settings.log_level)

    with (
        httpx.Client() as client,
        SqliteStateStore(settings.db_path) as store,
    ):
        pipeline = MonitorPipeline(
            portals=[IbwAdapter(client)],
            store=store,
            criteria=settings.to_filter_criteria(),
            notifiers=_build_notifiers(client, settings),
            enricher=HttpDetailEnricher(client),
        )

        if args.debug or args.init or args.once:
            metrics = pipeline.run_once(init_only=args.init, debug=args.debug)
            if args.init:
                total = sum(m.new_listings for m in metrics)
                print(f"Seeded {total} new listings into {settings.db_path}.")
            return 0

        logger.info(
            "monitor_loop_started",
            poll_min_sec=settings.poll_min_sec,
            poll_max_sec=settings.poll_max_sec,
        )
        try:
            while True:
                pipeline.run_once()
                sleep_sec = random.uniform(settings.poll_min_sec, settings.poll_max_sec)
                time.sleep(sleep_sec)
        except KeyboardInterrupt:
            logger.info("monitor_loop_stopped")
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
