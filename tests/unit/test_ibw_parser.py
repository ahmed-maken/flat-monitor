from pathlib import Path

from flat_monitor.adapters.portals.ibw import parse_ibw_html

FIXTURE_PATH = Path(__file__).parents[1] / "fixtures" / "ibw_sample.html"


def test_parse_ibw_html_extracts_valid_cards_and_deduplicates() -> None:
    html = FIXTURE_PATH.read_text(encoding="utf-8")

    listings = parse_ibw_html(html)

    assert len(listings) == 3

    first = listings[0]
    assert first.source == "IBW"
    assert first.url == "https://www.gewobag.de/objekt/0100-02571"
    assert first.title == "2-Zimmer-Wohnung mit Balkon und WBS 140"
    assert first.rooms == 2.0
    assert first.sqm == 52.99
    assert first.kalt_eur == 455.71
    assert first.plz == "10319"
    assert first.has_wbs is True

    second = listings[1]
    assert second.url == "https://www.inberlinwohnen.de/wohnungsfinder/12345"
    assert second.rooms == 3.0
    assert second.sqm == 75.0
    assert second.kalt_eur == 510.0
    assert second.plz == "12681"
    assert second.has_wbs is True

    third = listings[2]
    assert third.url == "https://stadtundland.de/wohnungssuche/999"
    assert third.rooms == 2.5
    assert third.sqm == 68.5
    assert third.kalt_eur == 1050.0
    assert third.plz == "12555"
    assert third.has_wbs is False


def test_parse_ibw_html_returns_empty_list_for_empty_page() -> None:
    assert parse_ibw_html("<html><body><p>Keine Angebote</p></body></html>") == []


def test_parse_ibw_html_extracts_live_key_value_cards() -> None:
    html = """
    <div class="card">
      <a href="https://www.gewobag.de/mietangebote/1">Alle Details</a>
      <div>
        Adresse: Daumstraße 54B, 13599, Spandau
        Zimmeranzahl: 3,0
        Wohnfläche: 70,13 m²
        Kaltmiete: 806,50 €
        Gesamtmiete: 1.157,15 €
        WBS: erforderlich
      </div>
    </div>
    <div class="card">
      <a href="https://www.degewo.de/de/properties/2.html">Alle Details</a>
      <div>
        Adresse: Elsbeerenweg 19, 14089, Spandau
        Zimmeranzahl: 3,0
        Wohnfläche: 71,30 m²
        Kaltmiete: 521,55 €
        WBS: nicht erforderlich
      </div>
    </div>
    """

    listings = parse_ibw_html(html)

    assert len(listings) == 2
    assert listings[0].title == "Daumstraße 54B, 13599, Spandau"
    assert listings[0].rooms == 3.0
    assert listings[0].has_wbs is True

    assert listings[1].title == "Elsbeerenweg 19, 14089, Spandau"
    assert listings[1].rooms == 3.0
    assert listings[1].has_wbs is False
