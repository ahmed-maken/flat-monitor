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
    commute_destination: str = "City Center"

    db_path: Path = Path("data/flat_monitor.db")
    poll_min_sec: int = Field(default=90, ge=10)
    poll_max_sec: int = Field(default=140, ge=10)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    telegram_bot_token: SecretStr = SecretStr("")
    telegram_chat_id: str = ""

    @field_validator("excluded_plz")
    @classmethod
    def validate_excluded_plz(cls, value: str) -> str:
        items = [part.strip() for part in value.split(",") if part.strip()]
        for plz in items:
            if not _PLZ_RE.fullmatch(plz):
                raise ValueError(f"Invalid 5-digit PLZ in EXCLUDED_PLZ: {plz!r}")
        return ",".join(items)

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
    def telegram_enabled(self) -> bool:
        return bool(
            self.telegram_bot_token.get_secret_value().strip()
            and self.telegram_chat_id.strip()
        )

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
