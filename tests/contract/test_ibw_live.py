import httpx
import pytest

from flat_monitor.adapters.portals.ibw import IbwAdapter


@pytest.mark.live
def test_ibw_live_contract_returns_valid_listings() -> None:
    """Verify live inberlinwohnen.de HTML still parses into valid Listing objects."""
    with httpx.Client() as client:
        listings = IbwAdapter(client).fetch_listings()

    assert len(listings) > 0, "Expected at least 1 listing card from live IBW page"

    with_rooms = sum(1 for item in listings if item.rooms is not None)
    with_kalt = sum(1 for item in listings if item.kalt_eur is not None)
    with_sqm = sum(1 for item in listings if item.sqm is not None)
    with_plz = sum(1 for item in listings if item.plz is not None)

    print(
        f"\n[LIVE IBW] parsed={len(listings)} rooms={with_rooms} "
        f"kalt={with_kalt} sqm={with_sqm} plz={with_plz}"
    )
    for item in listings[:5]:
        print(
            f"  {item.rooms} Zi | {item.sqm} m² | {item.kalt_eur} € | "
            f"PLZ {item.plz} | WBS={item.has_wbs} | {item.title}"
        )

    assert with_rooms > 0, "Schema drift: no room counts parsed on live IBW page"
    assert with_kalt > 0, "Schema drift: no cold rent parsed on live IBW page"
    assert with_sqm > 0, "Schema drift: no area (m²) parsed on live IBW page"
