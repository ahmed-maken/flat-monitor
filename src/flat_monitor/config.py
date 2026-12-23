import re
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from flat_monitor.domain.models import FilterCriteria

_PLZ_RE = re.compile(r"^\d{5}$")


class Settings(BaseSettings):
    """Typed, validated application settings loaded from .env and environment."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    min_rooms: float | None = Field(default=2.0, gt=0)
    max_rooms: float | None = Field(default=3.0, gt=0)
    max_kalt_eur: float | None = Field(default=700.0, ge=0)
    require_wbs: bool = True
    wbs_tier: int = Field(default=140, ge=100)
    skip_besonderer_wohnbedarf: bool = True
    berlin_only: bool = True
    excluded_plz: str = ""
    commute_destination: str = "Berlin Alexanderplatz"

    db_path: Path = Path("data/flat_monitor.db")
    poll_min_sec: int = Field(default=90, ge=10)
    poll_max_sec: int = Field(default=140, ge=10)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    slack_webhook_url: SecretStr = SecretStr("")

    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    email_from: str = ""
    email_to: str = ""

    @field_validator("excluded_plz")
    @classmethod
    def validate_excluded_plz(cls, value: str) -> str:
        items = [part.strip() for part in value.split(",") if part.strip()]
        for plz in items:
            if not _PLZ_RE.fullmatch(plz):
                raise ValueError(f"Invalid 5-digit PLZ in EXCLUDED_PLZ: {plz!r}")
        return ",".join(items)

    @field_validator("slack_webhook_url")
    @classmethod
    def validate_slack_webhook(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        if raw and not raw.startswith("https://"):
            raise ValueError("SLACK_WEBHOOK_URL must start with https://")
        return SecretStr(raw)

    @model_validator(mode="after")
    def validate_ranges(self) -> Self:
        if (
            self.min_rooms is not None
            and self.max_rooms is not None
            and self.min_rooms > self.max_rooms
        ):
            raise ValueError("min_rooms must be <= max_rooms")
        if self.poll_min_sec > self.poll_max_sec:
            raise ValueError("poll_min_sec must be <= poll_max_sec")
        return self

    @property
    def slack_enabled(self) -> bool:
        return bool(self.slack_webhook_url.get_secret_value().strip())

    @property
    def email_enabled(self) -> bool:
        return bool(
            self.smtp_host.strip()
            and self.smtp_username.strip()
            and self.smtp_password.get_secret_value().strip()
            and self.email_to.strip()
        )

    @property
    def resolved_email_from(self) -> str:
        return self.email_from.strip() or self.smtp_username.strip()

    def to_filter_criteria(self) -> FilterCriteria:
        plz_set = frozenset(
            part.strip() for part in self.excluded_plz.split(",") if part.strip()
        )
        return FilterCriteria(
            min_rooms=self.min_rooms,
            max_rooms=self.max_rooms,
            max_kalt_eur=self.max_kalt_eur,
            require_wbs=self.require_wbs,
            wbs_tier=self.wbs_tier,
            skip_besonderer_wohnbedarf=self.skip_besonderer_wohnbedarf,
            berlin_only=self.berlin_only,
            excluded_plz=plz_set,
        )
