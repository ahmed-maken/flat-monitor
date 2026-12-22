from pathlib import Path

import httpx
import pytest
import respx

from flat_monitor.adapters.portals.base import PortalAdapter, PortalFetchError
from flat_monitor.adapters.portals.ibw import IBW_URL, IbwAdapter

FIXTURE_PATH = Path(__file__).parents[1] / "fixtures" / "ibw_sample.html"


def test_ibw_adapter_fetches_and_parses_listings(
    respx_mock: respx.MockRouter,
) -> None:
    html = FIXTURE_PATH.read_text(encoding="utf-8")
    route = respx_mock.get(IBW_URL).mock(return_value=httpx.Response(200, text=html))

    with httpx.Client() as client:
        adapter: PortalAdapter = IbwAdapter(client)
        listings = adapter.fetch_listings()

    assert route.called
    assert adapter.name == "IBW"
    assert len(listings) == 3


@pytest.mark.parametrize("status_code", [429, 500, 503])
def test_ibw_adapter_wraps_http_status_errors(
    respx_mock: respx.MockRouter,
    status_code: int,
) -> None:
    respx_mock.get(IBW_URL).mock(return_value=httpx.Response(status_code))

    with httpx.Client() as client:
        adapter = IbwAdapter(client)
        with pytest.raises(PortalFetchError, match="IBW fetch failed"):
            adapter.fetch_listings()


def test_ibw_adapter_wraps_network_timeouts(
    respx_mock: respx.MockRouter,
) -> None:
    respx_mock.get(IBW_URL).mock(side_effect=httpx.ReadTimeout("timed out"))

    with httpx.Client() as client:
        adapter = IbwAdapter(client)
        with pytest.raises(PortalFetchError, match="IBW fetch failed"):
            adapter.fetch_listings()
