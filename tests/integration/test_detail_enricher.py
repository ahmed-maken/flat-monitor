import httpx
import respx

from flat_monitor.adapters.portals.enricher import HttpDetailEnricher
from flat_monitor.adapters.storage.sqlite_store import SqliteStateStore
from flat_monitor.domain.models import FilterCriteria, Listing
from flat_monitor.pipeline import MonitorPipeline


class _SinglePortal:
    def __init__(self, listings: list[Listing]) -> None:
        self._listings = listings

    @property
    def name(self) -> str:
        return "IBW"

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
