import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from flat_monitor.adapters.portals.base import PortalAdapter, PortalFetchError
from flat_monitor.adapters.portals.vonovia import (
    VONOVIA_EXPOSE_BASE_URL,
    VONOVIA_LIST_URL,
    VONOVIA_TOKEN_URL,
    VonoviaAdapter,
)

FIXTURE_PATH = Path(__file__).parents[1] / "fixtures" / "vonovia_sample.json"


def _sample_payload() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    return data


def test_vonovia_adapter_fetches_token_and_parses_listings(
    respx_mock: respx.MockRouter,
) -> None:
    token_route = respx_mock.get(VONOVIA_TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"token": "tok-123", "ttl": 900})
    )
    list_route = respx_mock.get(VONOVIA_LIST_URL).mock(
        return_value=httpx.Response(200, json=_sample_payload())
    )

    with httpx.Client() as client:
        adapter: PortalAdapter = VonoviaAdapter(client)
        listings = adapter.fetch_listings()

    assert adapter.name == "VONOVIA"
    assert token_route.call_count == 1
    assert list_route.call_count == 1
    assert len(listings) == 3
    assert listings[0].source == "VONOVIA"

    token_headers = token_route.calls[0].request.headers
    assert token_headers["Accept"] == "application/json, text/plain, */*"
    assert token_headers["Referer"] == VONOVIA_EXPOSE_BASE_URL
    assert token_headers["Origin"] == "https://www.vonovia.de"
    assert token_headers["X-Requested-With"] == "XMLHttpRequest"

    list_request = list_route.calls[0].request
    assert list_request.headers["X-VON-Search-Token"] == "tok-123"
    assert list_request.headers["Accept"] == "application/json, text/plain, */*"
    assert list_request.headers["Referer"] == VONOVIA_EXPOSE_BASE_URL
    assert list_request.headers["Origin"] == "https://www.vonovia.de"
    assert list_request.headers["X-Requested-With"] == "XMLHttpRequest"

    params = list_request.url.params
    assert params["rentType"] == "miete"
    assert params["city"] == "Berlin"
    assert params["immoType"] == "wohnung"
    assert params["subsidizedHousingPermit"] == "egal"
    assert params["offset"] == "0"
    assert params["limit"] == "30"


def test_vonovia_adapter_caches_token_within_ttl_and_refreshes_after_buffer(
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [1000.0]
    monkeypatch.setattr(
        "flat_monitor.adapters.portals.vonovia.time.monotonic",
        lambda: now[0],
    )
    token_route = respx_mock.get(VONOVIA_TOKEN_URL).mock(
        side_effect=[
            httpx.Response(200, json={"token": "tok-1", "ttl": 900}),
            httpx.Response(200, json={"token": "tok-2", "ttl": 900}),
        ]
    )
    list_route = respx_mock.get(VONOVIA_LIST_URL).mock(
        return_value=httpx.Response(200, json=_sample_payload())
    )

    with httpx.Client() as client:
        adapter = VonoviaAdapter(client)
        adapter.fetch_listings()

        now[0] = 1839.0
        adapter.fetch_listings()

        now[0] = 1841.0
        adapter.fetch_listings()

    assert token_route.call_count == 2
    assert list_route.call_count == 3
    assert list_route.calls[0].request.headers["X-VON-Search-Token"] == "tok-1"
    assert list_route.calls[1].request.headers["X-VON-Search-Token"] == "tok-1"
    assert list_route.calls[2].request.headers["X-VON-Search-Token"] == "tok-2"


def test_vonovia_adapter_refreshes_token_once_on_401(
    respx_mock: respx.MockRouter,
) -> None:
    token_route = respx_mock.get(VONOVIA_TOKEN_URL).mock(
        side_effect=[
            httpx.Response(200, json={"token": "stale-tok", "ttl": 900}),
            httpx.Response(200, json={"token": "fresh-tok", "ttl": 900}),
        ]
    )
    list_route = respx_mock.get(VONOVIA_LIST_URL).mock(
        side_effect=[
            httpx.Response(401),
            httpx.Response(200, json=_sample_payload()),
        ]
    )

    with httpx.Client() as client:
        adapter = VonoviaAdapter(client)
        listings = adapter.fetch_listings()

    assert token_route.call_count == 2
    assert list_route.call_count == 2
    assert list_route.calls[0].request.headers["X-VON-Search-Token"] == "stale-tok"
    assert list_route.calls[1].request.headers["X-VON-Search-Token"] == "fresh-tok"
    assert len(listings) == 3


def test_vonovia_adapter_fails_after_single_401_retry(
    respx_mock: respx.MockRouter,
) -> None:
    token_route = respx_mock.get(VONOVIA_TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"token": "tok", "ttl": 900})
    )
    list_route = respx_mock.get(VONOVIA_LIST_URL).mock(return_value=httpx.Response(401))

    with httpx.Client() as client:
        adapter = VonoviaAdapter(client)
        with pytest.raises(PortalFetchError, match="Vonovia fetch failed"):
            adapter.fetch_listings()

    assert token_route.call_count == 2
    assert list_route.call_count == 2


@pytest.mark.parametrize(
    "token_outcome",
    [
        httpx.Response(429),
        httpx.Response(500),
        httpx.Response(503),
        httpx.ReadTimeout("timed out"),
        httpx.Response(200, text="<html>not json</html>"),
        httpx.Response(200, json={"ttl": 900}),
        httpx.Response(200, json={"token": "   ", "ttl": 900}),
        httpx.Response(200, json=["not-a-dict"]),
    ],
)
def test_vonovia_adapter_wraps_token_endpoint_errors(
    respx_mock: respx.MockRouter,
    token_outcome: httpx.Response | Exception,
) -> None:
    route = respx_mock.get(VONOVIA_TOKEN_URL)
    if isinstance(token_outcome, Exception):
        route.mock(side_effect=token_outcome)
    else:
        route.mock(return_value=token_outcome)

    with httpx.Client() as client:
        adapter = VonoviaAdapter(client)
        with pytest.raises(PortalFetchError, match="Vonovia fetch failed"):
            adapter.fetch_listings()


@pytest.mark.parametrize(
    "list_outcome",
    [
        httpx.Response(429),
        httpx.Response(500),
        httpx.Response(503),
        httpx.ReadTimeout("timed out"),
        httpx.Response(200, text="<html>not json</html>"),
        httpx.Response(200, json=["not-a-dict"]),
        httpx.Response(200, json={"paging": {}}),
    ],
)
def test_vonovia_adapter_wraps_list_endpoint_errors(
    respx_mock: respx.MockRouter,
    list_outcome: httpx.Response | Exception,
) -> None:
    respx_mock.get(VONOVIA_TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"token": "tok-ok", "ttl": 900})
    )
    route = respx_mock.get(VONOVIA_LIST_URL)
    if isinstance(list_outcome, Exception):
        route.mock(side_effect=list_outcome)
    else:
        route.mock(return_value=list_outcome)

    with httpx.Client() as client:
        adapter = VonoviaAdapter(client)
        with pytest.raises(PortalFetchError, match="Vonovia fetch failed"):
            adapter.fetch_listings()
