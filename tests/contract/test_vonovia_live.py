import httpx
import pytest

from flat_monitor.adapters.portals.vonovia import VonoviaAdapter


@pytest.mark.live
def test_vonovia_live_contract_returns_valid_listings() -> None:
    """Verify live vonovia.de API still parses into valid Berlin Listing objects."""
    with httpx.Client() as client:
        listings = VonoviaAdapter(client).fetch_listings()

    assert len(listings) > 0, "Expected at least 1 listing from live Vonovia API"

    with_rooms = sum(1 for item in listings if item.rooms is not None)
    with_kalt = sum(1 for item in listings if item.kalt_eur is not None)
    with_sqm = sum(1 for item in listings if item.sqm is not None)
    with_plz = sum(1 for item in listings if item.plz is not None)

    print(
        f"\n[LIVE VONOVIA] parsed={len(listings)} rooms={with_rooms} "
        f"kalt={with_kalt} sqm={with_sqm} plz={with_plz}"
    )
    for item in listings[:5]:
        print(
            f"  {item.rooms} Zi | {item.sqm} m² | {item.kalt_eur} € | "
            f"PLZ {item.plz} | WBS={item.has_wbs} | {item.title}"
        )

    assert with_rooms > 0, "Schema drift: no room counts parsed from live Vonovia API"
    assert with_kalt > 0, "Schema drift: no cold rent parsed from live Vonovia API"
    assert with_sqm > 0, "Schema drift: no area (m²) parsed from live Vonovia API"
    assert with_plz > 0, "Schema drift: no PLZ parsed from live Vonovia API"
