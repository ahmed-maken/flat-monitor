import re

from flat_monitor.domain.models import FilterCriteria, FilterDecision, Listing

_BESONDERER_WOHN_RE = re.compile(
    r"\bbesonder(?:er|em|en|e)?\s+wohnbedarf\b|\bbes\.\s*wohnbedarf\b"
)
_WBS_100_RE = re.compile(r"\bwbs\s*100\b")
_HIGHER_WBS_TIERS = (140, 160, 180, 220)
_BRANDENBURG_WBS_RE = re.compile(
    r"(?:wbs|wohnberechtigungsschein)[^.\n]{0,25}brandenburg"
)
_BERLIN_PLZ_PREFIXES = ("10", "12", "13", "14")


def _allows_tier(text_lower: str, user_tier: int) -> bool:
    """Return True if text mentions the user's WBS tier or a higher accepted tier."""
    eligible_tiers = {tier for tier in _HIGHER_WBS_TIERS if tier >= user_tier}
    eligible_tiers.add(user_tier)
    pattern = "|".join(str(tier) for tier in sorted(eligible_tiers))
    return re.search(rf"\b(?:{pattern})\b", text_lower) is not None


def _check_disqualifiers(listing: Listing, criteria: FilterCriteria) -> str | None:
    text_lower = listing.raw_text.lower()

    if criteria.skip_besonderer_wohnbedarf and _BESONDERER_WOHN_RE.search(text_lower):
        return "besonderer Wohnbedarf"

    if criteria.wbs_tier > 100:
        if "wfb 2019" in text_lower and not _allows_tier(text_lower, criteria.wbs_tier):
            return "WFB 2019 (WBS 100 only)"
        if _WBS_100_RE.search(text_lower) and not _allows_tier(
            text_lower, criteria.wbs_tier
        ):
            return "WBS 100 only"

    if criteria.berlin_only:
        if _BRANDENBURG_WBS_RE.search(text_lower) or (
            "brandenburg" in text_lower and "berlin" not in text_lower
        ):
            return "Brandenburg listing"
        if listing.plz and not listing.plz.startswith(_BERLIN_PLZ_PREFIXES):
            return f"outside Berlin PLZ {listing.plz}"

    if listing.plz and listing.plz in criteria.excluded_plz:
        return f"excluded PLZ {listing.plz}"

    return None


def evaluate_listing(listing: Listing, criteria: FilterCriteria) -> FilterDecision:
    """Evaluate a listing deterministically against the configured criteria."""
    if criteria.require_wbs and not listing.has_wbs:
        return FilterDecision(is_match=False, reason="no WBS tag")

    disqualifier = _check_disqualifiers(listing, criteria)
    if disqualifier is not None:
        return FilterDecision(is_match=False, reason=disqualifier)

    if listing.rooms is not None:
        if criteria.min_rooms is not None and listing.rooms < criteria.min_rooms:
            return FilterDecision(
                is_match=False,
                reason=f"rooms={listing.rooms} < {criteria.min_rooms}",
            )
        if criteria.max_rooms is not None and listing.rooms > criteria.max_rooms:
            return FilterDecision(
                is_match=False,
                reason=f"rooms={listing.rooms} > {criteria.max_rooms}",
            )

    if (
        criteria.max_kalt_eur is not None
        and listing.kalt_eur is not None
        and listing.kalt_eur > criteria.max_kalt_eur
    ):
        return FilterDecision(
            is_match=False,
            reason=f"kalt={listing.kalt_eur} > {criteria.max_kalt_eur}",
        )

    return FilterDecision(is_match=True, reason="MATCH")
