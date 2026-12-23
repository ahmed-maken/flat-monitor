import logging
import sys

import structlog
from pydantic import BaseModel, ConfigDict

from flat_monitor.domain.models import Listing

_LEVEL_MAP: dict[str, int] = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
}


class PortalRunMetrics(BaseModel):
    """Per-portal execution and data-quality metrics for a single poll."""

    model_config = ConfigDict(frozen=True)

    run_id: str
    portal: str
    fetched: int = 0
    new_listings: int = 0
    matches: int = 0
    notified: int = 0
    null_rate_rooms: float = 0.0
    null_rate_kalt: float = 0.0
    latency_ms: float = 0.0
    schema_drift: bool = False
    error: str | None = None


def configure_logging(level: str = "INFO") -> None:
    """Configure structured JSON logging on stderr for systemd/journalctl."""
    min_level = _LEVEL_MAP.get(level.upper(), logging.INFO)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(min_level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=False,
    )


def compute_null_rates(listings: list[Listing]) -> tuple[float, float]:
    """Return (null_rate_rooms, null_rate_kalt) across scraped listings."""
    if not listings:
        return 0.0, 0.0
    total = len(listings)
    missing_rooms = sum(1 for item in listings if item.rooms is None)
    missing_kalt = sum(1 for item in listings if item.kalt_eur is None)
    return round(missing_rooms / total, 3), round(missing_kalt / total, 3)


def is_schema_drift(
    fetched: int,
    null_rate_rooms: float,
    null_rate_kalt: float,
    *,
    max_null_rate: float = 0.5,
) -> bool:
    """Flag potential DOM/API drift when 0 cards or >50% missing core fields."""
    if fetched == 0:
        return True
    return null_rate_rooms > max_null_rate or null_rate_kalt > max_null_rate
