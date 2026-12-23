import pytest

from flat_monitor.adapters.notifiers.base import NotifierError
from flat_monitor.adapters.portals.base import PortalFetchError
from flat_monitor.adapters.storage.sqlite_store import SqliteStateStore
from flat_monitor.domain.models import FilterCriteria, Listing
from flat_monitor.pipeline import MonitorPipeline


class FakePortal:
    def __init__(
        self,
        name: str,
        listings: list[Listing] | None = None,
        *,
        fail: bool = False,
    ) -> None:
        self._name = name
        self._listings = listings or []
        self._fail = fail

    @property
    def name(self) -> str:
        return self._name

    def fetch_listings(self) -> list[Listing]:
        if self._fail:
            raise PortalFetchError(f"{self._name} timeout")
        return list(self._listings)


class SpyNotifier:
    def __init__(self, *, fail: bool = False) -> None:
        self.sent: list[Listing] = []
        self._fail = fail

    def send(self, listing: Listing) -> None:
        if self._fail:
            raise NotifierError("channel down")
        self.sent.append(listing)


def _listing(
    url: str,
    *,
    rooms: float | None = 2.0,
    kalt_eur: float | None = 450.0,
    has_wbs: bool = True,
) -> Listing:
    return Listing(
        source="IBW",
        url=url,
        title="Sample Flat",
        rooms=rooms,
        sqm=55.0,
        kalt_eur=kalt_eur,
        plz="10319",
        has_wbs=has_wbs,
        raw_text="2 Zi. 55 m² 450 € WBS 140 10319",
    )


def _criteria() -> FilterCriteria:
    return FilterCriteria(
        min_rooms=2.0,
        max_rooms=3.0,
        max_kalt_eur=580.0,
        require_wbs=True,
    )


def test_pipeline_notifies_only_new_matches_and_deduplicates() -> None:
    match = _listing("https://example.com/match", kalt_eur=450.0)
    too_expensive = _listing("https://example.com/high", kalt_eur=950.0)
    spy = SpyNotifier()

    with SqliteStateStore(":memory:") as store:
        pipeline = MonitorPipeline(
            portals=[FakePortal("IBW", [match, too_expensive])],
            store=store,
            criteria=_criteria(),
            notifiers=[spy],
        )

        first_run = pipeline.run_once()
        second_run = pipeline.run_once()

        assert store.count() == 2

    assert len(spy.sent) == 1
    assert spy.sent[0].url == match.url
    assert first_run[0].new_listings == 2
    assert first_run[0].matches == 1
    assert first_run[0].notified == 1
    assert first_run[0].schema_drift is False
    assert second_run[0].new_listings == 0
    assert second_run[0].notified == 0


def test_pipeline_init_only_seeds_without_notifying() -> None:
    spy = SpyNotifier()
    with SqliteStateStore(":memory:") as store:
        pipeline = MonitorPipeline(
            portals=[FakePortal("IBW", [_listing("https://example.com/1")])],
            store=store,
            criteria=_criteria(),
            notifiers=[spy],
        )
        metrics = pipeline.run_once(init_only=True)
        assert store.count() == 1

    assert spy.sent == []
    assert metrics[0].new_listings == 1
    assert metrics[0].notified == 0


def test_pipeline_debug_mode_does_not_persist_or_notify(
    capsys: pytest.CaptureFixture[str],
) -> None:
    spy = SpyNotifier()
    with SqliteStateStore(":memory:") as store:
        pipeline = MonitorPipeline(
            portals=[FakePortal("IBW", [_listing("https://example.com/1")])],
            store=store,
            criteria=_criteria(),
            notifiers=[spy],
        )
        pipeline.run_once(debug=True)
        assert store.count() == 0

    assert spy.sent == []
    assert "[MATCH]" in capsys.readouterr().out


def test_pipeline_isolates_portal_and_notifier_failures() -> None:
    good_listing = _listing("https://example.com/good")
    broken_notifier = SpyNotifier(fail=True)
    healthy_notifier = SpyNotifier()

    with SqliteStateStore(":memory:") as store:
        pipeline = MonitorPipeline(
            portals=[
                FakePortal("BROKEN", fail=True),
                FakePortal("IBW", [good_listing]),
            ],
            store=store,
            criteria=_criteria(),
            notifiers=[broken_notifier, healthy_notifier],
        )
        metrics = pipeline.run_once()

    assert metrics[0].error is not None
    assert metrics[1].error is None
    assert len(healthy_notifier.sent) == 1


def test_pipeline_flags_schema_drift_on_empty_or_null_heavy_fetches() -> None:
    broken_card = _listing(
        "https://example.com/null",
        rooms=None,
        kalt_eur=None,
    )
    with SqliteStateStore(":memory:") as store:
        pipeline = MonitorPipeline(
            portals=[
                FakePortal("EMPTY", []),
                FakePortal("DRIFT", [broken_card]),
            ],
            store=store,
            criteria=_criteria(),
            notifiers=[],
        )
        metrics = pipeline.run_once()

    assert metrics[0].schema_drift is True
    assert metrics[1].schema_drift is True
    assert metrics[1].null_rate_kalt == 1.0
    assert metrics[1].null_rate_rooms == 1.0
