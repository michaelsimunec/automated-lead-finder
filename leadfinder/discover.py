"""Pass 1: names and domains only. No business site is opened here, only directory list pages."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .config import Market, Settings
from .directories import is_list_page, parse_list_page
from .fetch import Fetcher
from .filtering import business_name, classify, make_business
from .models import Business, SearchResult
from .normalise import normalise_domain, normalise_name
from .planner import angle_ladder, geography_ladder, render
from .search import SearchProvider

Progress = Callable[[str], None]
Skip = Callable[[Business], str]  # returns '' to keep, else the reason to skip


@dataclass
class Counters:
    searches: int = 0
    fetches: int = 0


@dataclass
class Discovery:
    """What the discovery pass found and the evidence for how far it went."""
    businesses: list[Business] = field(default_factory=list)
    dropped: dict[str, list[str]] = field(default_factory=dict)  # kind -> names
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (name, reason)
    seen_before: int = 0
    geography_log: list[tuple[str, str, int]] = field(default_factory=list)  # (kind, query, new)
    directory_log: list[tuple[str, int, int]] = field(default_factory=list)  # (url, entries, new)
    round_log: list[tuple[str, int, int]] = field(default_factory=list)  # (angle, searches, new)
    geography_covered: bool = False
    directories_exhausted: bool = False
    saturated: bool = False
    stop_reason: str = ""


class Discoverer:
    def __init__(self, market: Market, settings: Settings, search: SearchProvider, fetcher: Fetcher,
                 counters: Counters, skip: Skip, known_keys: set[str], progress: Progress = lambda _: None):
        self.market, self.settings, self.search, self.fetcher = market, settings, search, fetcher
        self.counters, self.skip, self.progress = counters, skip, progress
        self.known_keys = set(known_keys)  # keys finished or carried over in earlier runs
        self.result = Discovery()
        self._by_domain: dict[str, Business] = {}
        self._by_name: dict[str, Business] = {}
        self._queue: list[str] = []
        self._queued: set[str] = set()
        self._skipped: set[str] = set()
        self._new = 0

    # intake -------------------------------------------------------------------------------------------

    def _drop(self, kind: str, name: str) -> None:
        self.result.dropped.setdefault(kind, []).append(name)

    def _add(self, business: Business) -> None:
        """Register one candidate: merge with an earlier sighting, skip a known one, or count it as new."""
        name_key = normalise_name(business.name)
        existing = self._by_domain.get(business.domain) if business.domain else None
        existing = existing or self._by_name.get(name_key)
        if existing:
            for signal in business.owner_signals:
                if signal not in existing.owner_signals:
                    existing.owner_signals.append(signal)
            if business.domain and not existing.domain:  # a social-only sighting that now has a website
                existing.domain, existing.url, existing.source = business.domain, business.url, business.source
                self._by_domain[existing.domain] = existing
            return
        if business.key in self.known_keys or "name:" + name_key in self.known_keys:
            self.result.seen_before += 1
            return
        if name_key in self._skipped:
            return
        reason = self.skip(business)
        if reason:
            self._skipped.add(name_key)
            self.result.skipped.append((business.name, reason))
            return
        self.result.businesses.append(business)
        self._by_name[name_key] = business
        if business.domain:
            self._by_domain[business.domain] = business
        self._new += 1

    def _take(self, result: SearchResult, found_by: str, source: str = "search") -> None:
        if is_list_page(result, self.market):
            if result.url not in self._queued:
                self._queued.add(result.url)
                self._queue.append(result.url)
            return
        kind = classify(result, self.market, self.settings)
        name = business_name(result.title)
        if kind in ("chain", "aggregator", "directory"):
            self._drop(kind, name)
        elif kind == "social":
            self._add(make_business(name, result.url, found_by, "social", result.snippet))
        else:
            root = f"https://{normalise_domain(result.url)}/"
            self._add(make_business(name, root, found_by, source, result.snippet))

    def _search(self, query: str) -> bool:
        if self.counters.searches >= self.settings.max_searches:
            return False
        self.counters.searches += 1
        for result in self.search.search(query):
            self._take(result, query)
        return True

    # directories --------------------------------------------------------------------------------------

    def _drain_directories(self) -> None:
        pages = len(self.result.directory_log)
        while self._queue and pages < self.settings.directory_page_cap:
            url = self._queue.pop(0)
            pages += 1
            self.counters.fetches += 1
            html = self.fetcher.fetch(url)
            before = self._new
            entries, next_url = parse_list_page(html, url) if html else ([], "")
            for entry in entries:
                self._take(SearchResult(entry.name, entry.url), "directory:" + normalise_domain(url), "directory")
            self.result.directory_log.append((url, len(entries), self._new - before))
            if next_url and next_url not in self._queued:
                self._queued.add(next_url)
                self._queue.insert(0, next_url)
        self.result.directories_exhausted = not self._queue

    # the ladders --------------------------------------------------------------------------------------

    def run(self) -> Discovery:
        res, market = self.result, self.market
        places = geography_ladder(market, self.settings.mode)
        angles = angle_ladder(market)
        self.progress(f"discovery: {len(places)} places, {len(angles)} angles")
        res.geography_covered = True
        for place in places:
            query = render(angles[0], market, place)
            before = self._new
            if not self._search(query):
                res.geography_covered, res.stop_reason = False, "search cap reached during the geography ladder"
                break
            res.geography_log.append((place.kind, query, self._new - before))
        self._drain_directories()
        self.progress(f"discovery: geography and directories done, {len(res.businesses)} found")
        if res.geography_covered and self.settings.mode == "deep":
            self._angle_rounds(places, angles[1:])
        elif self.settings.mode != "deep":
            res.stop_reason = res.stop_reason or "quick run: geography ladder only"
        return res

    def _angle_rounds(self, places: list, angles: list) -> None:
        res, empty = self.result, 0
        for angle in angles:
            before, searches = self._new, 0
            for place in places:
                if not self._search(render(angle, self.market, place)):
                    res.stop_reason = "search cap reached during the angle rounds"
                    return
                searches += 1
            self._drain_directories()
            gained = self._new - before
            res.round_log.append((angle.name, searches, gained))
            empty = 0 if gained else empty + 1
            if empty >= self.settings.fresh_rounds and res.directories_exhausted:
                res.saturated = True
                res.stop_reason = f"{empty} fresh angle rounds in a row found no new business"
                return
        res.stop_reason = "every angle was used and the last rounds still found new businesses" if empty < self.settings.fresh_rounds \
            else "directory page cap reached before the directories were exhausted"
