import time
from collections.abc import Sequence
from uuid import uuid4

import structlog

from flat_monitor.adapters.notifiers.base import Notifier, NotifierError
from flat_monitor.adapters.portals.base import PortalAdapter, PortalFetchError
from flat_monitor.adapters.portals.enricher import ListingEnricher
from flat_monitor.adapters.storage.base import StateStore
from flat_monitor.domain.filters import evaluate_listing
from flat_monitor.domain.models import FilterCriteria, FilterDecision, Listing
from flat_monitor.observability import (
    PortalRunMetrics,
    compute_null_rates,
    is_schema_drift,
)

logger = structlog.get_logger(__name__)


class MonitorPipeline:
    """Orchestrates fetch -> drift check -> dedupe -> filter -> notify -> persist."""

    def __init__(
        self,
        *,
        portals: Sequence[PortalAdapter],
        store: StateStore,
        criteria: FilterCriteria,
        notifiers: Sequence[Notifier],
        enricher: ListingEnricher | None = None,
    ) -> None:
        self._portals = portals
        self._store = store
        self._criteria = criteria
        self._notifiers = notifiers
        self._enricher = enricher

    def _should_enrich(self, item: Listing, decision: FilterDecision) -> bool:
        if decision.is_match:
            return True
        if decision.reason != "no WBS tag" or "wbs" in item.raw_text.lower():
            return False
        hypothetical = item.model_copy(update={"has_wbs": True})
        return evaluate_listing(hypothetical, self._criteria).is_match

    def _evaluate_candidate(
        self,
        item: Listing,
        *,
        run_id: str,
        allow_enrich: bool,
    ) -> tuple[Listing, FilterDecision]:
        decision = evaluate_listing(item, self._criteria)
        if not allow_enrich or self._enricher is None:
            return item, decision
        if not self._should_enrich(item, decision):
            return item, decision

        enriched = self._enricher.enrich(item)
        final_decision = evaluate_listing(enriched, self._criteria)
        if not final_decision.is_match:
            logger.info(
                "detail_enrichment_filtered",
                run_id=run_id,
                url=item.url,
                reason=final_decision.reason,
            )
        elif not decision.is_match:
            logger.info(
                "detail_enrichment_matched",
                run_id=run_id,
                url=item.url,
            )
        return enriched, final_decision

    def _notify_all(self, listing: Listing, run_id: str) -> bool:
        delivered = False
        for notifier in self._notifiers:
            try:
                notifier.send(listing)
                delivered = True
            except NotifierError as exc:
                logger.warning(
                    "notifier_failed",
                    run_id=run_id,
                    notifier=type(notifier).__name__,
                    url=listing.url,
                    error=str(exc),
                )
        return delivered

    def _process_portal(
        self,
        portal: PortalAdapter,
        *,
        run_id: str,
        init_only: bool,
        debug: bool,
    ) -> PortalRunMetrics:
        started = time.perf_counter()
        try:
            listings = portal.fetch_listings()
        except PortalFetchError as exc:
            latency_ms = round((time.perf_counter() - started) * 1000, 1)
            logger.error(
                "portal_fetch_failed",
                run_id=run_id,
                portal=portal.name,
                latency_ms=latency_ms,
                error=str(exc),
            )
            return PortalRunMetrics(
                run_id=run_id,
                portal=portal.name,
                latency_ms=latency_ms,
                error=str(exc),
            )

        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        null_rooms, null_kalt = compute_null_rates(listings)
        drift = is_schema_drift(len(listings), null_rooms, null_kalt)

        if drift:
            logger.warning(
                "schema_drift_detected",
                run_id=run_id,
                portal=portal.name,
                fetched=len(listings),
                null_rate_rooms=null_rooms,
                null_rate_kalt=null_kalt,
            )

        new_count = 0
        match_count = 0
        notified_count = 0

        if debug:
            print(f"\n[{portal.name}] Parsed {len(listings)} cards ({latency_ms} ms)")
            for item in listings:
                item, decision = self._evaluate_candidate(
                    item, run_id=run_id, allow_enrich=True
                )
                if decision.is_match:
                    match_count += 1
                tag = "MATCH" if decision.is_match else f"SKIP ({decision.reason})"
                print(
                    f"  [{tag}] {item.rooms} Zi | {item.sqm} m² | "
                    f"{item.kalt_eur} € | PLZ {item.plz} | "
                    f"WBS={item.has_wbs} | {item.title}"
                )
        else:
            for item in listings:
                if self._store.has_seen(item.url):
                    continue
                new_count += 1
                item, decision = self._evaluate_candidate(
                    item, run_id=run_id, allow_enrich=not init_only
                )
                if decision.is_match:
                    match_count += 1

                was_notified = False
                if not init_only and decision.is_match:
                    was_notified = self._notify_all(item, run_id)
                    if was_notified:
                        notified_count += 1

                self._store.save_listing(item, decision, notified=was_notified)

        metrics = PortalRunMetrics(
            run_id=run_id,
            portal=portal.name,
            fetched=len(listings),
            new_listings=new_count,
            matches=match_count,
            notified=notified_count,
            null_rate_rooms=null_rooms,
            null_rate_kalt=null_kalt,
            latency_ms=latency_ms,
            schema_drift=drift,
        )
        logger.info("portal_poll_complete", **metrics.model_dump())
        return metrics

    def run_once(
        self,
        *,
        init_only: bool = False,
        debug: bool = False,
    ) -> list[PortalRunMetrics]:
        """Run a single poll across all configured portals."""
        run_id = uuid4().hex[:8]
        return [
            self._process_portal(
                portal,
                run_id=run_id,
                init_only=init_only,
                debug=debug,
            )
            for portal in self._portals
        ]
