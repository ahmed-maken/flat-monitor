import httpx
import pytest

from flat_monitor.adapters.portals.gcp import GcpAdapter
from flat_monitor.adapters.portals.ibw import IbwAdapter
from flat_monitor.adapters.portals.vonovia import VonoviaAdapter
from flat_monitor.cli import PORTAL_REGISTRY, build_parser, build_portals


def test_cli_sources_defaults_to_ibw_vonovia_and_gcp() -> None:
    args = build_parser().parse_args([])

    assert args.sources == ("ibw", "vonovia", "gcp")
    assert set(PORTAL_REGISTRY) == {"ibw", "vonovia", "gcp"}


@pytest.mark.parametrize(
    ("raw_arg", "expected"),
    [
        ("ibw", ("ibw",)),
        ("vonovia", ("vonovia",)),
        ("gcp", ("gcp",)),
        (" IBW , Vonovia , GCP , ibw ", ("ibw", "vonovia", "gcp")),
    ],
)
def test_cli_sources_parses_and_deduplicates(
    raw_arg: str,
    expected: tuple[str, ...],
) -> None:
    args = build_parser().parse_args(["--sources", raw_arg])
    assert args.sources == expected


@pytest.mark.parametrize("raw_arg", ["unknown", "ibw,bogus", " , "])
def test_cli_sources_exits_cleanly_on_invalid_value(
    raw_arg: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exc_info:
        build_parser().parse_args(["--sources", raw_arg])

    assert exc_info.value.code == 2
    stderr = capsys.readouterr().err
    assert "ibw" in stderr
    assert "vonovia" in stderr
    assert "gcp" in stderr


def test_build_portals_instantiates_registered_adapters() -> None:
    args = build_parser().parse_args([])
    with httpx.Client() as client:
        portals = build_portals(client, args.sources)

    assert [type(portal) for portal in portals] == [
        IbwAdapter,
        VonoviaAdapter,
        GcpAdapter,
    ]
    assert [portal.name for portal in portals] == ["IBW", "VONOVIA", "GCP"]


def test_cli_sources_gcp_only_builds_only_gcp_adapter() -> None:
    args = build_parser().parse_args(["--sources", "gcp"])
    with httpx.Client() as client:
        portals = build_portals(client, args.sources)

    assert len(portals) == 1
    assert isinstance(portals[0], GcpAdapter)
    assert portals[0].name == "GCP"
