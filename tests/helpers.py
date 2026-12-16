"""Small fakes shared by the tests."""
from leadfinder.config import ICP, Market, Settings
from leadfinder.fetch import Fetcher
from leadfinder.models import SearchResult


class FakeSearch:
    def __init__(self, answers: dict[str, list[SearchResult]]):
        self.answers, self.queries = answers, []

    def search(self, query: str) -> list[SearchResult]:
        self.queries.append(query)
        return list(self.answers.get(query, []))


class FakeFetcher(Fetcher):
    def __init__(self, pages: dict[str, str]):
        self.pages, self.calls = pages, []

    def fetch(self, url: str) -> str | None:
        self.calls.append(url)
        return self.pages.get(url)


def market(**kw) -> Market:
    base = dict(trade="roofing", town="Fernhollow", neighbourhoods=["Millrace"], nearby_towns=["Ashbourne Falls"],
                postal_prefixes=["Q7A"], service_keywords=["roof repair"], directories=["lists.example"],
                aggregators=["quotes.example"], chains=["BigRoof"], social_sites=["social.example"],
                social_domains=["social.example"])
    base.update(kw)
    return Market(**base)


def icp(**kw) -> ICP:
    base = dict(description="owner-run roofing firm", good_terms=["emergency"], bad_terms=["handyman"])
    base.update(kw)
    return ICP(**base)


def home(name: str, body: str = "", extra: str = "") -> str:
    return f"<html><body><h1>{name}</h1><p>{body}</p>{extra}</body></html>"


def sr(title: str, url: str, snippet: str = "") -> SearchResult:
    return SearchResult(title, url, snippet)

