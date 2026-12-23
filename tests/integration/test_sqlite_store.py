from pathlib import Path

from flat_monitor.adapters.storage.base import StateStore
from flat_monitor.adapters.storage.sqlite_store import SqliteStateStore
from flat_monitor.domain.models import FilterDecision, Listing


def _sample_listing(url: str = "https://www.gewobag.de/objekt/1") -> Listing:
    return Listing(
        source="IBW",
        url=url,
        title="Sample 2-room listing",
        rooms=2.0,
        sqm=55.0,
        kalt_eur=455.71,
        plz="10319",
        has_wbs=True,
        raw_text="2 Zi. 55 m² 455,71 € WBS 140 10319",
    )


def test_sqlite_store_deduplicates_idempotently() -> None:
    listing = _sample_listing()
    decision = FilterDecision(is_match=True, reason="MATCH")

    with SqliteStateStore(":memory:") as store:
        typed_store: StateStore = store
        assert typed_store.has_seen(listing.url) is False
        assert typed_store.count() == 0

        assert typed_store.save_listing(listing, decision, notified=True) is True
        assert typed_store.has_seen(listing.url) is True
        assert typed_store.count() == 1

        # Re-inserting the same URL must be a no-op
        assert typed_store.save_listing(listing, decision, notified=True) is False
        assert typed_store.count() == 1


def test_sqlite_store_creates_parent_dirs_and_persists(tmp_path: Path) -> None:
    db_file = tmp_path / "nested" / "flat_monitor.db"
    listing = _sample_listing("https://www.degewo.de/properties/42.html")
    decision = FilterDecision(is_match=False, reason="no WBS tag")

    with SqliteStateStore(db_file) as store:
        assert store.save_listing(listing, decision, notified=False) is True

    assert db_file.exists()

    with SqliteStateStore(db_file) as reopened:
        assert reopened.has_seen(listing.url) is True
        assert reopened.count() == 1
