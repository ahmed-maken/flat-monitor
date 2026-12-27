import httpx
import pytest

from flat_monitor.adapters.portals.gcp import GcpAdapter


@pytest.mark.live
def test_gcp_live_contract_returns_valid_berlin_listings() -> None:
    """Verify live grandcityproperty.de HTML parses into valid Berlin listings."""
    with httpx.Client() as client:
        listings = GcpAdapter(client).fetch_listings()

    assert len(listings) > 0, "Expected at least 1 listing from live GCP page"
    assert all("/berlin/" in item.url.lower() for item in listings), (
        "Expected all default GCP listings to have /berlin/ in their URL"
    )

    with_rooms = sum(1 for item in listings if item.rooms is not None)
    with_kalt = sum(1 for item in listings if item.kalt_eur is not None)
    with_sqm = sum(1 for item in listings if item.sqm is not None)
    with_plz = sum(1 for item in listings if item.plz is not None)

    print(
        f"\n[LIVE GCP] parsed={len(listings)} rooms={with_rooms} "
        f"kalt={with_kalt} sqm={with_sqm} plz={with_plz}"
    )
    for item in listings[:5]:
        print(
            f"  {item.rooms} Zi | {item.sqm} m² | {item.kalt_eur} € | "
            f"PLZ {item.plz} | WBS={item.has_wbs} | {item.title}"
        )

    assert with_rooms > 0, "Schema drift: no room counts parsed from live GCP page"
    assert with_kalt > 0, "Schema drift: no cold rent parsed from live GCP page"
    assert with_sqm > 0, "Schema drift: no area (m²) parsed from live GCP page"
