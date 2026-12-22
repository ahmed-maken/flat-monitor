import re
from dataclasses import dataclass

_THOUSANDS_RE = re.compile(r"\d{1,3}(?:\.\d{3})+")
_EUR_AMOUNT = r"(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d{3,4}(?:[.,]\d{1,2})?)\s*€"
_KALT_LABEL_RE = re.compile(
    rf"(?:Netto)?Kaltmiete\s*:?\s*{_EUR_AMOUNT}",
    re.IGNORECASE,
)
_KALT_FALLBACK_RE = re.compile(_EUR_AMOUNT)
_SQM_RE = re.compile(r"(\d{2,3}(?:[.,]\d{1,2})?)\s*(?:m²|m2\b|qm\b)", re.IGNORECASE)
_ROOMS_NUMBER_FIRST_RE = re.compile(
    r"\b(\d(?:[.,]\d)?)\s*-?\s*(?:Zi\.?(?=\s|\||$)|Zimmer|Räume)",
    re.IGNORECASE,
)
_ROOMS_LABEL_FIRST_RE = re.compile(
    r"\b(?:Zimmeranzahl|Zimmer|Räume)\s*:?\s*(\d(?:[.,]\d)?)(?!\d|\s*(?:m²|m2|qm|€))",
    re.IGNORECASE,
)
_PLZ_RE = re.compile(r"\b(\d{5})\b")
_WBS_NEGATED_RE = re.compile(
    r"\b(?:wbs|wohnberechtigungsschein)\s*:?\s*"
    r"(?:nicht\s+(?:erforderlich|nötig|notwendig)|nein)\b"
    r"|\b(?:ohne|kein(?:en)?)\s+(?:wbs|wohnberechtigungsschein)\b"
    r"|\bwbs-frei\b",
    re.IGNORECASE,
)
_WBS_RE = re.compile(r"\bwbs(?:\b|\d)|wohnberechtigungsschein", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class ParsedMetrics:
    """Structured numerical metrics extracted from raw German listing text."""

    rooms: float | None
    sqm: float | None
    kalt_eur: float | None
    plz: str | None


def parse_german_number(raw: str | float | int | None) -> float | None:
    """Parse German ('1.050,00', '1.200', '56,55') and dot ('45.93') numbers."""
    if raw is None:
        return None
    if isinstance(raw, int | float):
        return float(raw)

    cleaned = raw.strip()
    if not cleaned:
        return None

    if "," in cleaned and "." in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")
    elif _THOUSANDS_RE.fullmatch(cleaned):
        cleaned = cleaned.replace(".", "")

    try:
        return float(cleaned)
    except ValueError:
        return None


def extract_metrics(text: str) -> ParsedMetrics:
    """Extract rooms, area (m²), cold rent (EUR), and 5-digit PLZ from listing text."""
    kalt_match = _KALT_LABEL_RE.search(text) or _KALT_FALLBACK_RE.search(text)
    sqm_match = _SQM_RE.search(text)
    rooms_match = _ROOMS_NUMBER_FIRST_RE.search(text) or _ROOMS_LABEL_FIRST_RE.search(
        text
    )
    plz_match = _PLZ_RE.search(text)

    return ParsedMetrics(
        rooms=parse_german_number(rooms_match.group(1)) if rooms_match else None,
        sqm=parse_german_number(sqm_match.group(1)) if sqm_match else None,
        kalt_eur=parse_german_number(kalt_match.group(1)) if kalt_match else None,
        plz=plz_match.group(1) if plz_match else None,
    )


def detect_wbs(text: str) -> bool:
    """Return True if listing text indicates WBS is required (ignoring negations)."""
    if _WBS_NEGATED_RE.search(text):
        return False
    return _WBS_RE.search(text) is not None
