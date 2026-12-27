import httpx
import pytest

from flat_monitor.cli import PORTAL_REGISTRY, build_parser, build_portals


def test_cli_sources_defaults_to_ibw_and_vonovia() -> None:
    args = build_parser().parse_args([])

    assert args.sources == ("ibw", "vonovia")
    assert set(PORTAL_REGISTRY) == {"ibw", "vonovia"}


@pytest.mark.parametrize(
    ("raw_arg", "expected"),
    [
        ("ibw", ("ibw",)),
        ("vonovia", ("vonovia",)),
        (" IBW , Vonovia , ibw ", ("ibw", "vonovia")),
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


def test_build_portals_instantiates_registered_adapters() -> None:
    with httpx.Client() as client:
        portals = build_portals(client, ("ibw", "vonovia"))

    assert [portal.name for portal in portals] == ["IBW", "VONOVIA"]
