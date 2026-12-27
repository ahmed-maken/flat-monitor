from pathlib import Path

import httpx
import pytest
import respx

from flat_monitor.adapters.portals.base import PortalAdapter, PortalFetchError
from flat_monitor.adapters.portals.gcp import GCP_URL, GcpAdapter
from flat_monitor.adapters.portals.ibw import DEFAULT_HEADERS

FIXTURE_PATH = Path(__file__).parents[1] / "fixtures" / "gcp_sample.html"


def test_gcp_adapter_fetches_and_parses_listings(
    respx_mock: respx.MockRouter,
) -> None:
    html = FIXTURE_PATH.read_text(encoding="utf-8")
    route = respx_mock.get(GCP_URL).mock(return_value=httpx.Response(200, text=html))

    with httpx.Client() as client:
        adapter: PortalAdapter = GcpAdapter(client)
        listings = adapter.fetch_listings()

    assert route.called
    assert adapter.name == "GCP"
    assert len(listings) == 2
    assert all(item.source == "GCP" for item in listings)

    request_headers = route.calls[0].request.headers
    assert request_headers["User-Agent"] == DEFAULT_HEADERS["User-Agent"]
    assert request_headers["Accept"] == DEFAULT_HEADERS["Accept"]
    assert request_headers["Accept-Language"] == DEFAULT_HEADERS["Accept-Language"]


def test_gcp_adapter_allows_all_cities_when_city_slug_is_none(
    respx_mock: respx.MockRouter,
) -> None:
    html = FIXTURE_PATH.read_text(encoding="utf-8")
    respx_mock.get(GCP_URL).mock(return_value=httpx.Response(200, text=html))

    with httpx.Client() as client:
        listings = GcpAdapter(client, city_slug=None).fetch_listings()

    assert len(listings) == 3


@pytest.mark.parametrize(
    "outcome",
    [
        httpx.Response(429),
        httpx.Response(500),
        httpx.Response(503),
        httpx.ReadTimeout("timed out"),
    ],
)
def test_gcp_adapter_wraps_http_and_timeout_errors(
    respx_mock: respx.MockRouter,
    outcome: httpx.Response | Exception,
) -> None:
    route = respx_mock.get(GCP_URL)
    if isinstance(outcome, Exception):
        route.mock(side_effect=outcome)
    else:
        route.mock(return_value=outcome)

    with httpx.Client() as client:
        adapter = GcpAdapter(client)
        with pytest.raises(PortalFetchError, match="GCP fetch failed"):
            adapter.fetch_listings()
