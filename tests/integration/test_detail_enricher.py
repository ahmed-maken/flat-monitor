import httpx
import respx

from flat_monitor.adapters.portals.enricher import HttpDetailEnricher
from flat_monitor.adapters.storage.sqlite_store import SqliteStateStore
from flat_monitor.domain.models import FilterCriteria, Listing
from flat_monitor.pipeline import MonitorPipeline


class _SinglePortal:
    def __init__(self, listings: list[Listing], *, name: str = "IBW") -> None:
        self._listings = listings
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    def fetch_listings(self) -> list[Listing]:
        return list(self._listings)


class _SpyNotifier:
    def __init__(self) -> None:
        self.sent: list[Listing] = []

    def send(self, listing: Listing) -> None:
        self.sent.append(listing)


def _candidate(url: str = "https://stadtundland.de/wohnungssuche/1") -> Listing:
    return Listing(
        source="IBW",
        url=url,
        title="Ehrenfelder Straße 12, 12524, Treptow-Köpenick",
        rooms=3.0,
        sqm=74.67,
        kalt_eur=575.63,
        plz="12524",
        has_wbs=True,
        raw_text=(
            "Zimmeranzahl: 3,0 Wohnfläche: 74,67 m² "
            "Kaltmiete: 575,63 € WBS: erforderlich"
        ),
    )


def test_pipeline_filters_disqualifier_found_on_detail_page(
    respx_mock: respx.MockRouter,
) -> None:
    listing = _candidate()
    detail_html = """
    <html>
      <head><title>3 Zimmer – WBS 100/140 mit besonderem Wohnbedarf</title></head>
      <body>
        <nav>Menu</nav>
        <main><h1>WBS 100/140 mit besonderem Wohnbedarf</h1></main>
        <footer>Impressum</footer>
      </body>
    </html>
    """
    route = respx_mock.get(listing.url).mock(
        return_value=httpx.Response(200, text=detail_html)
    )
    spy = _SpyNotifier()

    with httpx.Client() as client, SqliteStateStore(":memory:") as store:
        pipeline = MonitorPipeline(
            portals=[_SinglePortal([listing])],
            store=store,
            criteria=FilterCriteria(
                min_rooms=2.0,
                max_rooms=3.0,
                max_kalt_eur=580.0,
                require_wbs=True,
            ),
            notifiers=[spy],
            enricher=HttpDetailEnricher(client),
        )
        metrics = pipeline.run_once()

    assert route.called
    assert spy.sent == []
    assert metrics[0].matches == 0
    assert metrics[0].notified == 0


def test_enricher_falls_back_gracefully_on_http_error(
    respx_mock: respx.MockRouter,
) -> None:
    listing = _candidate("https://stadtundland.de/wohnungssuche/2")
    respx_mock.get(listing.url).mock(return_value=httpx.Response(503))

    with httpx.Client() as client:
        enriched = HttpDetailEnricher(client).enrich(listing)

    assert enriched == listing


def test_pipeline_enriches_vonovia_card_and_discovers_wbs_on_detail_page(
    respx_mock: respx.MockRouter,
) -> None:
    listing = Listing(
        source="VONOVIA",
        url=(
            "https://www.vonovia.de/zuhause-finden/immobilien/"
            "berlin-beispielallee-44-10002"
        ),
        title="Gemütliche 2,5-Zimmer-Wohnung in ruhiger Lage - Beispielallee 44",
        rooms=2.5,
        sqm=64.8,
        kalt_eur=645.0,
        plz="13599",
        has_wbs=False,
        raw_text=(
            "Gemütliche 2,5-Zimmer-Wohnung in ruhiger Lage | "
            "Beispielallee 44 | 13599 | Berlin | 2.5 Zimmer | 64.8 m² | 645 €"
        ),
    )
    detail_html = """
    <html>
      <head><title>2,5-Zimmer-Wohnung in Berlin</title></head>
      <body>
        <main><p>Für diese Wohnung ist ein WBS 140 erforderlich.</p></main>
      </body>
    </html>
    """
    route = respx_mock.get(listing.url).mock(
        return_value=httpx.Response(200, text=detail_html)
    )
    spy = _SpyNotifier()

    with httpx.Client() as client, SqliteStateStore(":memory:") as store:
        pipeline = MonitorPipeline(
            portals=[_SinglePortal([listing], name="VONOVIA")],
            store=store,
            criteria=FilterCriteria(
                min_rooms=2.0,
                max_rooms=3.0,
                max_kalt_eur=700.0,
                require_wbs=True,
            ),
            notifiers=[spy],
            enricher=HttpDetailEnricher(client),
        )
        metrics = pipeline.run_once()

    assert route.called
    assert len(spy.sent) == 1
    assert spy.sent[0].has_wbs is True
    assert "WBS 140 erforderlich" in spy.sent[0].raw_text
    assert metrics[0].matches == 1
    assert metrics[0].notified == 1


def test_pipeline_skips_detail_fetch_when_wbs_explicitly_negated(
    respx_mock: respx.MockRouter,
) -> None:
    listing = Listing(
        source="IBW",
        url="https://www.degewo.de/de/properties/2.html",
        title="Elsbeerenweg 19, 14089, Spandau",
        rooms=3.0,
        sqm=71.3,
        kalt_eur=521.55,
        plz="14089",
        has_wbs=False,
        raw_text=(
            "Zimmeranzahl: 3,0 Wohnfläche: 71,30 m² "
            "Kaltmiete: 521,55 € WBS: nicht erforderlich"
        ),
    )
    route = respx_mock.get(listing.url).mock(
        return_value=httpx.Response(200, text="<main>Should not be fetched</main>")
    )
    spy = _SpyNotifier()

    with httpx.Client() as client, SqliteStateStore(":memory:") as store:
        pipeline = MonitorPipeline(
            portals=[_SinglePortal([listing])],
            store=store,
            criteria=FilterCriteria(
                min_rooms=2.0,
                max_rooms=3.0,
                max_kalt_eur=700.0,
                require_wbs=True,
            ),
            notifiers=[spy],
            enricher=HttpDetailEnricher(client),
        )
        metrics = pipeline.run_once()

    assert not route.called
    assert spy.sent == []
    assert metrics[0].matches == 0


def test_pipeline_skips_detail_fetch_for_overpriced_card_without_wbs(
    respx_mock: respx.MockRouter,
) -> None:
    listing = Listing(
        source="VONOVIA",
        url=(
            "https://www.vonovia.de/zuhause-finden/immobilien/berlin-parkring-88-10003"
        ),
        title="Moderne 3-Zimmer-Neubauwohnung - Parkring 88",
        rooms=3.0,
        sqm=84.0,
        kalt_eur=1480.0,
        plz="10405",
        has_wbs=False,
        raw_text="Moderne 3-Zimmer-Neubauwohnung | Parkring 88 | 10405 | Berlin",
    )
    route = respx_mock.get(listing.url).mock(
        return_value=httpx.Response(200, text="<main>Should not be fetched</main>")
    )
    spy = _SpyNotifier()

    with httpx.Client() as client, SqliteStateStore(":memory:") as store:
        pipeline = MonitorPipeline(
            portals=[_SinglePortal([listing], name="VONOVIA")],
            store=store,
            criteria=FilterCriteria(
                min_rooms=2.0,
                max_rooms=3.0,
                max_kalt_eur=700.0,
                require_wbs=True,
            ),
            notifiers=[spy],
            enricher=HttpDetailEnricher(client),
        )
        metrics = pipeline.run_once()

    assert not route.called
    assert spy.sent == []
    assert metrics[0].matches == 0
