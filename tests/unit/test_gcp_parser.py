from pathlib import Path

from flat_monitor.adapters.portals.gcp import GCP_URL, parse_gcp_html

FIXTURE_PATH = Path(__file__).parents[1] / "fixtures" / "gcp_sample.html"


def test_parse_gcp_html_extracts_berlin_cards_deduplicates_and_normalizes_m2() -> None:
    html = FIXTURE_PATH.read_text(encoding="utf-8")

    listings = parse_gcp_html(html, base_url=GCP_URL)

    assert len(listings) == 2

    first = listings[0]
    assert first.source == "GCP"
    assert (
        first.url == "https://www.grandcityproperty.de/mieten/wohnungssuche/"
        "berlin/marzahner-chaussee-5/6002_00231_001_0006"
    )
    assert first.title == "Großzügige Altbauwohnung in Alt-Friedrichsfeld"
    assert first.rooms == 4.0
    assert first.sqm == 99.0
    assert first.kalt_eur == 953.0
    assert first.plz is None
    assert first.has_wbs is False
    assert "m²" in first.raw_text

    second = listings[1]
    assert second.source == "GCP"
    assert (
        second.url == "https://www.grandcityproperty.de/mieten/wohnungssuche/"
        "berlin/beispielstrasse-12/6002_00450_002_0001"
    )
    assert (
        second.title == "Helle 2,5-Zimmer-Wohnung mit WBS 140 Beispielstraße 12, Berlin"
    )
    assert second.rooms == 2.5
    assert second.sqm == 58.5
    assert second.kalt_eur == 590.0
    assert second.plz is None
    assert second.has_wbs is True


def test_parse_gcp_html_includes_suburbs_when_city_slug_is_none() -> None:
    html = FIXTURE_PATH.read_text(encoding="utf-8")

    listings = parse_gcp_html(html, city_slug=None)

    assert len(listings) == 3
    suburb = listings[2]
    assert "/rudersdorf-bei-berlin/" in suburb.url
    assert suburb.title == "Ruhige 3-Zimmer-Wohnung am Park"
    assert suburb.rooms == 3.0
    assert suburb.sqm == 60.0
    assert suburb.kalt_eur == 663.0


def test_parse_gcp_html_returns_empty_list_for_empty_page() -> None:
    assert parse_gcp_html("<html><body><p>Keine Angebote</p></body></html>") == []


def test_parse_gcp_html_maps_zero_metrics_to_none_without_crashing() -> None:
    html = """
    <html>
      <body>
        <article>
          <a href="/mieten/wohnungssuche/berlin/nullweg-1/unit-zero">
            Wohnung Testwohnung Nullweg 1, Berlin
            0 € / pro Monat kalt
            Fläche 0 m<sup>2</sup>
            Zimmer 0
          </a>
        </article>
      </body>
    </html>
    """

    listings = parse_gcp_html(html)

    assert len(listings) == 1
    assert listings[0].rooms is None
    assert listings[0].sqm is None
    assert listings[0].kalt_eur is None
    assert listings[0].plz is None


def test_parse_gcp_html_fallbacks_for_unlabeled_metrics_and_price_first_title() -> None:
    html = """
    <html>
      <body>
        <div>
          <a href="/mieten/wohnungssuche/berlin/test-1/u1">
            2 Zimmer 52 m 2 im 2 Stock 480 € 12681 Berlin
          </a>
        </div>
        <div>
          <a href="/mieten/wohnungssuche/berlin/test-2/u2">
            953 € Fläche 99 m 2 Zimmer 4
          </a>
        </div>
      </body>
    </html>
    """

    listings = parse_gcp_html(html)

    assert len(listings) == 2

    first = listings[0]
    assert first.rooms == 2.0
    assert first.sqm == 52.0
    assert first.kalt_eur == 480.0
    assert first.plz == "12681"
    assert "im 2 Stock" in first.raw_text

    second = listings[1]
    assert second.title == "953 € Fläche 99 m² Zimmer 4"
    assert second.rooms == 4.0
    assert second.sqm == 99.0
    assert second.kalt_eur == 953.0


def test_parse_gcp_html_keeps_richest_container_when_rich_appears_first() -> None:
    html = """
    <html>
      <body>
        <article>
          <a href="/mieten/wohnungssuche/berlin/muster-1/u9/">
            <h3>Schöne 3-Zimmer-Wohnung</h3>
            <p>Musterstraße 1, Berlin 720 € Fläche 72 m<sup>2</sup> Zimmer 3 Balkon</p>
          </a>
        </article>
        <div class="short-dup">
          <a href="/mieten/wohnungssuche/berlin/muster-1/u9?utm=1 ">
            720 € Zimmer 3
          </a>
        </div>
      </body>
    </html>
    """

    listings = parse_gcp_html(html)

    assert len(listings) == 1
    assert listings[0].title == "Schöne 3-Zimmer-Wohnung"
    assert listings[0].sqm == 72.0
    assert listings[0].rooms == 3.0
    assert listings[0].kalt_eur == 720.0


def test_parse_gcp_html_ignores_promo_voucher_euro_amounts_in_title() -> None:
    html = """
    <html>
      <body>
        <article>
          <a href="/mieten/wohnungssuche/berlin/dachweg-10/u-promo-1">
            Wohnung *1.000 € Gutschein! Neubau-Dachgeschosswohnung
            Dachweg 10, Berlin
            2.150 € / pro Monat kalt
            Fläche 122 m<sup>2</sup>
            Zimmer 4
          </a>
        </article>
        <article>
          <a href="/mieten/wohnungssuche/berlin/umzugweg-5/u-promo-2">
            <h3>*500 € Umzugsgutschein! Helle 3-Zimmer-Wohnung</h3>
            <p>Umzugweg 5, Berlin</p>
            <p>1.450,50 € / pro Monat kalt</p>
            <p>Fläche 78 m<sup>2</sup> Zimmer 3</p>
          </a>
        </article>
      </body>
    </html>
    """

    listings = parse_gcp_html(html)

    assert len(listings) == 2

    first = listings[0]
    assert first.kalt_eur == 2150.0
    assert first.sqm == 122.0
    assert first.rooms == 4.0
    assert "Neubau-Dachgeschosswohnung" in first.title

    second = listings[1]
    assert second.kalt_eur == 1450.5
    assert second.sqm == 78.0
    assert second.rooms == 3.0
