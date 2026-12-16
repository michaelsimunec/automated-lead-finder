"""Search providers. Any search API can be plugged in by implementing `search`."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Protocol

from .models import SearchResult


class SearchProvider(Protocol):
    def search(self, query: str) -> list[SearchResult]:
        """Return ranked results for one query; an empty list when nothing matches."""
        ...


def _result(item: object) -> SearchResult | None:
    if not isinstance(item, dict) or not item.get("url") or not item.get("title"):
        return None
    return SearchResult(str(item["title"]), str(item["url"]), str(item.get("snippet", "")))


class MockSearch:
    """Answers from saved JSON files. Each file holds {"rules": [...]}, and a rule is either
    {"query": "exact query", "results": [...]} or {"when": [words], "results": [...]}.

    A `when` rule matches a query containing every word. The best match wins: an exact query first, then the
    `when` rule with the most words.
    """

    def __init__(self, folder: str | Path):
        self.exact: dict[str, list[SearchResult]] = {}
        self.rules: list[tuple[list[str], list[SearchResult]]] = []
        for path in sorted(Path(folder).glob("*.json")):
            for rule in json.loads(path.read_text(encoding="utf-8")).get("rules", []):
                results = [r for r in map(_result, rule.get("results", [])) if r]
                if rule.get("query"):
                    self.exact[str(rule["query"]).lower()] = results
                else:
                    self.rules.append(([str(w).lower() for w in rule.get("when", [])], results))

    def search(self, query: str) -> list[SearchResult]:
        q = query.lower()
        if q in self.exact:
            return list(self.exact[q])
        best: tuple[int, list[SearchResult]] = (0, [])
        for words, results in self.rules:
            if words and all(w in q for w in words) and len(words) > best[0]:
                best = (len(words), results)
        return list(best[1])


class BraveSearch:
    """Brave Search API over urllib. The key comes from the BRAVE_API_KEY environment variable."""

    ENDPOINT = "https://api.search.brave.com/res/v1/web/search"

    def __init__(self, user_agent: str, pause: float = 1.0, timeout: float = 15.0, count: int = 20):
        self.key = os.environ.get("BRAVE_API_KEY", "")
        if not self.key:
            raise RuntimeError("BRAVE_API_KEY is not set; use --provider mock for the demo")
        self.user_agent, self.pause, self.timeout, self.count = user_agent, pause, timeout, count
        self._last = 0.0

    def search(self, query: str) -> list[SearchResult]:
        wait = self._last + self.pause - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        url = f"{self.ENDPOINT}?{urllib.parse.urlencode({'q': query, 'count': self.count})}"
        request = urllib.request.Request(url, headers={
            "Accept": "application/json", "X-Subscription-Token": self.key, "User-Agent": self.user_agent})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read(2_000_000).decode("utf-8", "replace"))
        except (urllib.error.URLError, TimeoutError, ValueError):
            return []
        finally:
            self._last = time.monotonic()
        items = (data.get("web") or {}).get("results") or [] if isinstance(data, dict) else []
        found = (_result({"title": i.get("title"), "url": i.get("url"), "snippet": i.get("description", "")})
                 for i in items if isinstance(i, dict))
        return [r for r in found if r]
