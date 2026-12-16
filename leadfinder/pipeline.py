"""The whole run: resume carry-over, discover, enrich, save state."""
from __future__ import annotations

from datetime import date
from typing import Callable

from .config import ICP, Market, Settings
from .dedupe import Dedupe
from .discover import Counters, Discoverer
from .enrich import Enricher
from .export import RunSummary
from .fetch import Fetcher
from .models import Business
from .scoring import Scorer
from .search import SearchProvider
from .state import State


def run(market: Market, icp: ICP, settings: Settings, search: SearchProvider, fetcher: Fetcher, scorer: Scorer,
        dedupe: Dedupe, state: State, today: date, progress: Callable[[str], None] = lambda _: None) -> RunSummary:
    counters = Counters()
    enricher = Enricher(market, icp, settings, fetcher, scorer, counters, today.year, progress)

    def liked() -> int:
        return sum(1 for b in enricher.result.enriched if b.fit in ("yes", "maybe"))

    carried = [b for b in state.pending if b.key not in state.done and not dedupe.reason(b)]
    if carried:
        progress(f"resume: {len(carried)} discovered-only businesses from the last run, enriched first")
    enricher.run(carried, liked)
    left = list(enricher.result.left)

    discovery = None
    skipped = ""
    new: list[Business] = []
    if left:
        skipped = f"carry-over was not finished ({enricher.result.stop_reason})"
    elif liked() >= settings.target:
        skipped = "carry-over already reached the target"
    elif enricher.budget < 1:
        skipped = "fetch budget spent on carry-over"
    else:
        known = state.done | {b.key for b in carried}
        discoverer = Discoverer(market, settings, search, fetcher, counters,
                                lambda b: dedupe.reason(b), known, progress)
        discovery = discoverer.run()
        new = discovery.businesses
        progress(f"discovery: {len(new)} new independents; enriching")
        enricher.run(new, liked)
        left = list(enricher.result.left)

    done = state.done | {b.key for b in enricher.result.enriched} | set(enricher.result.dropped_keys)
    state.save(left, done)
    progress(f"enrichment: {len(enricher.result.enriched)} read, {len(left)} left discovered-only")
    return RunSummary(
        trade=market.trade, town=market.town, day=today, mode=settings.mode, searches=counters.searches,
        fetches=counters.fetches, discovered=len(new), carried_in=len(carried), discovery=discovery,
        discovery_skipped=skipped, chains=enricher.result.chains,
        businesses=[*enricher.result.enriched, *left], stop_reason=enricher.result.stop_reason)
