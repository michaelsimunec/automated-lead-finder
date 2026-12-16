"""Directory list pages: the cheapest source of names and domains. Only list pages are parsed."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

from .config import Market
from .htmlparse import absolute, parse_page
from .models import SearchResult
from .normalise import domain_matches, normalise_domain

PROFILE_MARKERS = ("/biz/", "/profile/", "/profiles/", "/company/", "/business/")
_BEST_N = re.compile(r"\b(?:top|best)\s+\d+\b|\b\d+\s+(?:top|best)\b", re.I)


@dataclass
class Entry:
    name: str
    url: str


def is_profile_page(url: str) -> bool:
    path = urlparse(url).path.lower()
    return any(m in path for m in PROFILE_MARKERS)


def is_list_page(result: SearchResult, market: Market) -> bool:
    """A listed directory domain, or an 'N best' article, and never a single-business profile page."""
    if is_profile_page(result.url):
        return False
    domain = normalise_domain(result.url)
    return domain_matches(domain, market.directories) or bool(_BEST_N.search(result.title))


def parse_list_page(html: str, page_url: str) -> tuple[list[Entry], str]:
    """Entries (outbound links to other sites) and the next list page's URL ('' when there is none).

    Links back to the directory's own host are profile or navigation links and are ignored.
    """
    page = parse_page(html)
    host = normalise_domain(page_url)
    entries: list[Entry] = []
    seen: set[str] = set()
    next_url = ""
    for link in page.links:
        target = absolute(page_url, link.href)
        if urlparse(target).scheme not in ("http", "https"):
            continue
        domain = normalise_domain(target)
        if domain == host:
            if "next" in link.rel.lower().split() and not next_url:
                next_url = target
            continue
        if domain in seen or not link.text:
            continue
        seen.add(domain)
        entries.append(Entry(link.text, f"{urlparse(target).scheme}://{urlparse(target).netloc}/"))
    return entries, next_url
