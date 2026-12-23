import pytest
from pydantic import ValidationError

from flat_monitor.domain.filters import evaluate_listing
from flat_monitor.domain.models import FilterCriteria, FilterDecision, Listing


def make_listing(
    *,
    source: str = "IBW",
    url: str = "https://www.gewobag.de/objekt/123",
    title: str = "2-Zimmer-Wohnung mit WBS 140",
    rooms: float | None = 2.0,
    sqm: float | None = 55.0,
    kalt_eur: float | None = 455.71,
    plz: str | None = "10319",
    has_wbs: bool = True,
    raw_text: str = "2 Zi. 55 m² 455,71 € WBS 140 10319 Berlin",
) -> Listing:
    return Listing(
        source=source,
        url=url,
        title=title,
        rooms=rooms,
        sqm=sqm,
        kalt_eur=kalt_eur,
        plz=plz,
        has_wbs=has_wbs,
        raw_text=raw_text,
    )


def default_criteria() -> FilterCriteria:
    return FilterCriteria(
        min_rooms=2.0,
        max_rooms=3.0,
        max_kalt_eur=580.0,
        require_wbs=True,
        wbs_tier=140,
        skip_besonderer_wohnbedarf=True,
        berlin_only=True,
        excluded_plz=frozenset({"12623"}),
    )


# --- Data Contract Tests (models.py) -----------------------------------------


def test_listing_computes_eur_per_sqm() -> None:
    listing = make_listing(kalt_eur=455.71, sqm=52.99)
    assert listing.eur_per_sqm == 8.6


def test_listing_eur_per_sqm_is_none_when_metrics_missing() -> None:
    assert make_listing(kalt_eur=None).eur_per_sqm is None
    assert make_listing(sqm=None).eur_per_sqm is None


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"url": "not-a-valid-url"},
        {"rooms": 0.0},
        {"sqm": -10.0},
        {"kalt_eur": -1.0},
        {"plz": "1031"},
        {"plz": "ABCDE"},
    ],
)
def test_listing_rejects_invalid_contract_data(bad_kwargs: dict[str, object]) -> None:
    payload: dict[str, object] = {
        "source": "IBW",
        "url": "https://example.com/1",
        "title": "Test",
        "rooms": 2.0,
        "sqm": 50.0,
        "kalt_eur": 450.0,
        "plz": "10319",
        **bad_kwargs,
    }
    with pytest.raises(ValidationError):
        Listing.model_validate(payload)


def test_listing_is_immutable() -> None:
    listing = make_listing()
    with pytest.raises(ValidationError):
        listing.kalt_eur = 999.0  # type: ignore[misc]


# --- Filter Engine Tests (filters.py) ----------------------------------------


@pytest.mark.parametrize(
    ("listing", "expected"),
    [
        # Valid matches (including boundary values & combined/higher WBS tiers)
        (
            make_listing(rooms=2.0, kalt_eur=580.0),
            FilterDecision(is_match=True, reason="MATCH"),
        ),
        (
            make_listing(
                rooms=3.0,
                kalt_eur=418.55,
                raw_text="WBS 100, 120 oder 140 erforderlich, 12681 Berlin",
            ),
            FilterDecision(is_match=True, reason="MATCH"),
        ),
        (
            make_listing(raw_text="2 Zi. mit WBS bis 160% 10319 Berlin"),
            FilterDecision(is_match=True, reason="MATCH"),
        ),
        (
            # Conservative fail-open when a portal omits metrics on the overview card
            make_listing(rooms=None, sqm=None, kalt_eur=None, plz=None),
            FilterDecision(is_match=True, reason="MATCH"),
        ),
        # Rejections
        (
            make_listing(has_wbs=False, raw_text="Frei finanzierte 2-Zi-Wohnung"),
            FilterDecision(is_match=False, reason="no WBS tag"),
        ),
        (
            make_listing(raw_text="WBS 140 mit besonderer Wohnbedarf erforderlich"),
            FilterDecision(is_match=False, reason="besonderer Wohnbedarf"),
        ),
        (
            make_listing(raw_text="Neubau gefördert nach WFB 2019, WBS nötig"),
            FilterDecision(is_match=False, reason="WFB 2019 (WBS 100 only)"),
        ),
        (
            make_listing(raw_text="2 Zi. Neubau WBS 100 erforderlich, 10319 Berlin"),
            FilterDecision(is_match=False, reason="WBS 100 only"),
        ),
        (
            make_listing(
                plz="15366",
                raw_text=(
                    "Neuenhagen bei Berlin, "
                    "Wohnberechtigungsschein für Brandenburg erforderlich!"
                ),
            ),
            FilterDecision(is_match=False, reason="Brandenburg listing"),
        ),
        (
            make_listing(plz="15366", raw_text="WBS 140 2 Zimmer"),
            FilterDecision(is_match=False, reason="outside Berlin PLZ 15366"),
        ),
        (
            make_listing(plz="12623"),
            FilterDecision(is_match=False, reason="excluded PLZ 12623"),
        ),
        (
            make_listing(rooms=1.0),
            FilterDecision(is_match=False, reason="rooms=1.0 < 2.0"),
        ),
        (
            make_listing(rooms=4.0),
            FilterDecision(is_match=False, reason="rooms=4.0 > 3.0"),
        ),
        (
            make_listing(kalt_eur=580.01),
            FilterDecision(is_match=False, reason="kalt=580.01 > 580.0"),
        ),
    ],
)
def test_evaluate_listing_default_wbs140(
    listing: Listing,
    expected: FilterDecision,
) -> None:
    assert evaluate_listing(listing, default_criteria()) == expected


def test_wbs100_holder_accepts_wbs100_and_wfb2019() -> None:
    criteria = FilterCriteria(wbs_tier=100, require_wbs=True)
    listing = make_listing(raw_text="Neubau WFB 2019, WBS 100 erforderlich")
    expected = FilterDecision(is_match=True, reason="MATCH")
    assert evaluate_listing(listing, criteria) == expected


def test_non_wbs_listing_allowed_when_wbs_not_required() -> None:
    criteria = FilterCriteria(require_wbs=False)
    listing = make_listing(has_wbs=False, raw_text="2 Zi. 55 m² 500 € 10319 Berlin")
    expected = FilterDecision(is_match=True, reason="MATCH")
    assert evaluate_listing(listing, criteria) == expected


@pytest.mark.parametrize(
    "raw_text",
    [
        (
            "3 Zimmer / 74,67 m² – WBS 100/140 mit besonderem Wohnbedarf "
            "_Ehrenfelder Str. 12, EG LI"
        ),
        "WBS 140 für besonderen Wohnbedarf erforderlich",
        "2 Zi. WBS 140 mit bes. Wohnbedarf, 10319 Berlin",
    ],
)
def test_rejects_inflected_besonderer_wohnbedarf(raw_text: str) -> None:
    listing = make_listing(raw_text=raw_text)
    assert evaluate_listing(listing, default_criteria()) == FilterDecision(
        is_match=False, reason="besonderer Wohnbedarf"
    )
