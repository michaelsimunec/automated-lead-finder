"""Pass 2: contact details from each business's own site, inside a run-wide fetch budget."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .config import ICP, Market, Settings
from .discover import Counters
from .extract import Contacts, extract, pick_followup
from .fetch import Fetcher
from .filtering import chain_reason
from .htmlparse import parse_page
from .models import Business
from .scoring import Scorer


@dataclass
class EnrichResult:
    enriched: list[Business] = field(default_factory=list)
    chains: list[str] = field(default_factory=list)  # names dropped after reading their site
    dropped_keys: list[str] = field(default_factory=list)
    left: list[Business] = field(default_factory=list)  # discovered-only: carried over
    stop_reason: str = ""


class Enricher:
    def __init__(self, market: Market, icp: ICP, settings: Settings, fetcher: Fetcher, scorer: Scorer,
                 counters: Counters, this_year: int, progress: Callable[[str], None] = lambda _: None):
        self.market, self.icp, self.settings, self.fetcher = market, icp, settings, fetcher
        self.scorer, self.counters, self.this_year, self.progress = scorer, counters, this_year, progress
        self.budget = settings.fetch_budget
        self.result = EnrichResult()

    def order(self, businesses: list[Business]) -> list[Business]:
        """Owner-operated signals first, then the most ICP terms in the search snippet, then name."""
        def likelihood(b: Business) -> int:
            return sum(t.lower() in b.snippet.lower() for t in self.icp.good_terms)
        return sorted(businesses, key=lambda b: (-b.owner_score, -likelihood(b), b.name.lower()))

    def _fetch(self, url: str) -> str | None:
        self.budget -= 1
        self.counters.fetches += 1
        return self.fetcher.fetch(url)

    def _read(self, business: Business, url: str) -> tuple[Contacts, str, str] | None:
        """(contacts, a contact or about page to try next, why the page reads like a chain or '')."""
        html = self._fetch(url)
        if html is None:
            return None
        page = parse_page(html)
        contacts = extract(page, business.domain, self.market.trade, self.market.places, self.icp.good_terms,
                           self.settings.free_mail, self.this_year)
        return contacts, pick_followup(page.links, url), chain_reason(page.text, self.settings)

    @staticmethod
    def _merge(business: Business, c: Contacts) -> None:
        business.email = business.email or (c.emails[0] if c.emails else "")
        business.phone = business.phone or (c.phones[0] if c.phones else "")
        business.contact_name = business.contact_name or c.contact_name
        business.years = business.years if business.years is not None else c.years
        for area in c.areas:
            if area not in business.areas:
                business.areas.append(area)
        for signal in c.owner_signals:
            if signal not in business.owner_signals:
                business.owner_signals.append(signal)
        for term in c.matched_terms:
            if term not in business.matched_terms:
                business.matched_terms.append(term)

    def enrich(self, business: Business) -> bool:
        """Read the home page, then one contact or about page when no email was found. False when the
        site turned out to be a chain and the business was dropped."""
        if not business.url:
            business.notes.append(f"social page only, no website to read: {business.social_url}")
        else:
            home = self._read(business, business.url)
            if home is None:
                business.notes.append("website could not be read")
            else:
                contacts, follow, reason = home
                if reason:
                    self.result.chains.append(f"{business.name} ({reason})")
                    self.result.dropped_keys.append(business.key)
                    return False
                self._merge(business, contacts)
                form_url = business.url if contacts.has_form else ""
                if not business.email and follow and self.budget > 0:
                    second = self._read(business, follow)
                    if second:
                        self._merge(business, second[0])
                        form_url = follow if second[0].has_form else form_url or follow
                if not business.email:
                    business.contact_form = form_url
                    business.notes.append("no email published" + (f"; contact page: {form_url}" if form_url else ""))
        business.status = "enriched"
        self.scorer.score(business)
        return True

    def run(self, businesses: list[Business], liked: Callable[[], int]) -> None:
        """Enrich in priority order until the budget or the target is reached; the rest stay discovered-only.
        `liked` returns how many yes and maybe leads exist so far."""
        pending = self.order(businesses)
        for i, business in enumerate(pending):
            if liked() >= self.settings.target:
                self.result.stop_reason = "target reached"
                self.result.left.extend(pending[i:])
                return
            if business.url and self.budget < 1:
                self.result.stop_reason = "fetch budget spent"
                self.result.left.extend(pending[i:])
                return
            if self.enrich(business):
                self.result.enriched.append(business)
