import json
from pathlib import Path
from typing import Any

import pytest

from flat_monitor.adapters.portals.vonovia import parse_vonovia_payload

FIXTURE_PATH = Path(__file__).parents[1] / "fixtures" / "vonovia_sample.json"


def test_parse_vonovia_payload_extracts_valid_items_and_deduplicates() -> None:
    payload: dict[str, Any] = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))

    listings = parse_vonovia_payload(payload)

    assert len(listings) == 3

    first = listings[0]
    assert first.source == "VONOVIA"
    assert (
        first.url == "https://www.vonovia.de/zuhause-finden/immobilien/"
        "berlin-musterstrasse-12-10001"
    )
    assert (
        first.title == "Helle 2-Zimmer-Wohnung mit Balkon und WBS 140 - Musterstraße 12"
    )
    assert first.rooms == 2.0
    assert first.sqm == 58.25
    assert first.kalt_eur == 540.5
    assert first.plz == "12681"
    assert first.has_wbs is True

    second = listings[1]
    assert second.source == "VONOVIA"
    assert (
        second.url == "https://www.vonovia.de/zuhause-finden/immobilien/"
        "berlin-beispielallee-44-10002"
    )
    assert (
        second.title
        == "Gemütliche 2,5-Zimmer-Wohnung in ruhiger Lage - Beispielallee 44"
    )
    assert second.rooms == 2.5
    assert second.sqm == 64.8
    assert second.kalt_eur == 645.0
    assert second.plz == "13599"
    assert second.has_wbs is False
    assert "wbs" not in second.raw_text.lower()

    third = listings[2]
    assert third.source == "VONOVIA"
    assert (
        third.url
        == "https://www.vonovia.de/zuhause-finden/immobilien/berlin-parkring-88-10003"
    )
    assert third.rooms == 3.0
    assert third.sqm == 84.0
    assert third.kalt_eur == 1480.0
    assert third.plz == "10405"
    assert third.has_wbs is False


def test_parse_vonovia_payload_returns_empty_list_for_empty_results() -> None:
    payload: dict[str, Any] = {
        "paging": {"info": {"count": 0, "limit": 30}},
        "results": [],
    }
    assert parse_vonovia_payload(payload) == []


def test_parse_vonovia_payload_skips_missing_blank_slug_and_malformed_entries() -> None:
    payload: dict[str, Any] = {
        "results": [
            {"titel": "Missing slug", "preis": 500.0},
            {"titel": "Empty slug", "slug": ""},
            {"titel": "Slash-only slug", "slug": " / "},
            {"titel": "None slug", "slug": None},
            "not-a-dict",
            {
                "titel": "Valid entry",
                "strasse": "Testweg 1",
                "plz": "10115",
                "ort": "Berlin",
                "preis": 600.0,
                "groesse": 55.0,
                "anzahl_zimmer": 2,
                "slug": "valid-entry-1",
            },
        ]
    }

    listings = parse_vonovia_payload(payload)

    assert len(listings) == 1
    assert (
        listings[0].url
        == "https://www.vonovia.de/zuhause-finden/immobilien/valid-entry-1"
    )


def test_parse_vonovia_payload_maps_invalid_numeric_and_plz_fields_to_none() -> None:
    payload: dict[str, Any] = {
        "results": [
            {
                "titel": "Zero values listing",
                "strasse": "Nullweg 0",
                "plz": "123",
                "ort": "Berlin",
                "preis": 0,
                "groesse": 0,
                "anzahl_zimmer": 0,
                "slug": "zero-values-1",
            },
            {
                "titel": "Bad types listing",
                "strasse": "Fehlerweg 9",
                "plz": "Berlin",
                "ort": "Berlin",
                "preis": -100,
                "groesse": "bad",
                "anzahl_zimmer": True,
                "slug": "bad-types-2",
            },
        ]
    }

    listings = parse_vonovia_payload(payload)

    assert len(listings) == 2
    for listing in listings:
        assert listing.rooms is None
        assert listing.sqm is None
        assert listing.kalt_eur is None
        assert listing.plz is None


def test_parse_vonovia_payload_handles_title_fallbacks() -> None:
    payload: dict[str, Any] = {
        "results": [
            {"titel": "Nur Titel", "strasse": "", "slug": "only-title"},
            {"titel": "", "strasse": "Nur Straße 5", "slug": "only-street"},
            {"titel": "", "strasse": "", "slug": "fallback-slug"},
        ]
    }

    listings = parse_vonovia_payload(payload)

    assert [item.title for item in listings] == [
        "Nur Titel",
        "Nur Straße 5",
        "fallback-slug",
    ]


@pytest.mark.parametrize("payload", [{}, {"results": "not-a-list"}])
def test_parse_vonovia_payload_raises_on_invalid_results_container(
    payload: dict[str, Any],
) -> None:
    with pytest.raises(ValueError, match="results"):
        parse_vonovia_payload(payload)
