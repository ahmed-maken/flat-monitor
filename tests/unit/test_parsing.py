import pytest

from flat_monitor.domain.parsing import (
    ParsedMetrics,
    detect_wbs,
    extract_metrics,
    parse_german_number,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1.050,00", 1050.0),
        ("1.200", 1200.0),
        ("56,55", 56.55),
        ("380,6", 380.6),
        ("45.93", 45.93),
        ("2.0", 2.0),
        (580, 580.0),
        (580.5, 580.5),
        ("  512,54  ", 512.54),
        ("", None),
        ("   ", None),
        ("k.A.", None),
        (None, None),
    ],
)
def test_parse_german_number(
    raw: str | float | int | None,
    expected: float | None,
) -> None:
    assert parse_german_number(raw) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Neubau 3.0 Zi. | 77,16 m² | 524,69 € Kaltmiete | 12439 Berlin",
            ParsedMetrics(rooms=3.0, sqm=77.16, kalt_eur=524.69, plz="12439"),
        ),
        (
            "2-Zimmer-Wohnung, 52,99 m2, 455,71 €, 10319 Berlin",
            ParsedMetrics(rooms=2.0, sqm=52.99, kalt_eur=455.71, plz="10319"),
        ),
        (
            "2 Zimmerwohnung 55,16 qm 1.050,00 € 12627 Berlin",
            ParsedMetrics(rooms=2.0, sqm=55.16, kalt_eur=1050.0, plz="12627"),
        ),
        (
            "2,5 Räume | 64 m² | 580 €",
            ParsedMetrics(rooms=2.5, sqm=64.0, kalt_eur=580.0, plz=None),
        ),
        (
            "Adresse: Daumstraße 54B, 13599, Spandau "
            "Zimmeranzahl: 3,0 Wohnfläche: 70,13 m² "
            "Kaltmiete: 806,50 € Nebenkosten: 210,39 € Gesamtmiete: 1.157,15 €",
            ParsedMetrics(rooms=3.0, sqm=70.13, kalt_eur=806.5, plz="13599"),
        ),
        (
            "Gesamtmiete: 840,25 € Nettokaltmiete 516,68 € Zimmer 2 54,02 m² 12683",
            ParsedMetrics(rooms=2.0, sqm=54.02, kalt_eur=516.68, plz="12683"),
        ),
        (
            "Allgemeine Information ohne Zahlen",
            ParsedMetrics(rooms=None, sqm=None, kalt_eur=None, plz=None),
        ),
    ],
)
def test_extract_metrics(text: str, expected: ParsedMetrics) -> None:
    assert extract_metrics(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Schöne Wohnung mit WBS 140 erforderlich", True),
        ("WBS: erforderlich Etage: 1", True),
        ("Wohnberechtigungsschein nötig", True),
        ("Neubau WBS140 in Lichtenberg", True),
        ("WBS-pflichtig, 2 Zimmer", True),
        ("WBS: nicht erforderlich Etage: 2", False),
        ("WBS: nein", False),
        ("2-Zimmer-Wohnung ohne WBS", False),
        ("Kein WBS erforderlich", False),
        ("WBS-frei ab sofort", False),
        ("Frei finanzierte 2-Zimmer-Wohnung", False),
        ("Weitere Infos auf unserer Webseite", False),
    ],
)
def test_detect_wbs(text: str, expected: bool) -> None:
    assert detect_wbs(text) is expected
