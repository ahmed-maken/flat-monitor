from pydantic import BaseModel, ConfigDict, Field, field_validator


class Listing(BaseModel):
    """Validated data contract for a single scraped apartment listing."""

    model_config = ConfigDict(frozen=True)

    source: str = Field(min_length=1)
    url: str
    title: str = Field(min_length=1)
    rooms: float | None = Field(default=None, gt=0)
    sqm: float | None = Field(default=None, gt=0)
    kalt_eur: float | None = Field(default=None, ge=0)
    plz: str | None = Field(default=None, pattern=r"^\d{5}$")
    has_wbs: bool = False
    raw_text: str = ""

    @field_validator("url")
    @classmethod
    def validate_http_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned.startswith(("http://", "https://")):
            raise ValueError("url must start with http:// or https://")
        return cleaned

    @property
    def eur_per_sqm(self) -> float | None:
        """Return cold rent per square meter rounded to 2 decimals, if computable."""
        if self.kalt_eur is None or self.sqm is None:
            return None
        return round(self.kalt_eur / self.sqm, 2)


class FilterCriteria(BaseModel):
    """Typed search preferences loaded from environment configuration."""

    model_config = ConfigDict(frozen=True)

    min_rooms: float | None = Field(default=None, gt=0)
    max_rooms: float | None = Field(default=None, gt=0)
    max_kalt_eur: float | None = Field(default=None, ge=0)
    require_wbs: bool = True
    wbs_tier: int = Field(default=140, ge=100)
    skip_besonderer_wohnbedarf: bool = True
    berlin_only: bool = True
    excluded_plz: frozenset[str] = Field(default_factory=frozenset)


class FilterDecision(BaseModel):
    """Auditable outcome of evaluating a listing against FilterCriteria."""

    model_config = ConfigDict(frozen=True)

    is_match: bool
    reason: str
