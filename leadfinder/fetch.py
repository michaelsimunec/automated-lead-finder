"""Page fetchers: a folder of saved sites for the demo, and a polite HTTP fetcher."""
from __future__ import annotations

import threading
import time
import urllib.error
import urllib.request
import urllib.robotparser
from pathlib import Path
from typing import Protocol
from urllib.parse import urlparse

from .normalise import normalise_domain


class Fetcher(Protocol):
    def fetch(self, url: str) -> str | None:
        """Return the page's HTML, or None when it is missing, blocked or too odd to read."""
        ...


class FolderFetcher:
    """Reads saved pages: https://host/a/b -> <root>/host/a/b.html, and https://host/ -> <root>/host/index.html."""

    def __init__(self, root: str | Path):
        self.root = Path(root)

    def fetch(self, url: str) -> str | None:
        parsed = urlparse(url)
        host = normalise_domain(url)
        path = parsed.path.strip("/") or "index"
        if not host or ".." in path.split("/"):
            return None
        for name in (path + ".html", path + "/index.html"):
            file = self.root / host / name
            if file.is_file():
                return file.read_text(encoding="utf-8", errors="replace")
        return None


class HttpFetcher:
    """Plain urllib fetches: robots.txt honoured, size capped, one request per host at a time, paced."""

    def __init__(self, user_agent: str, timeout: float = 15.0, max_bytes: int = 400_000, pause: float = 1.5):
        self.user_agent, self.timeout, self.max_bytes, self.pause = user_agent, timeout, max_bytes, pause
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._last: dict[str, float] = {}
        self._guard = threading.Lock()

    def _lock(self, host: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(host, threading.Lock())

    def _read(self, url: str) -> bytes | None:
        request = urllib.request.Request(url, headers={"User-Agent": self.user_agent, "Accept": "text/html,text/plain"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                if _bare_host(urlparse(response.geturl()).netloc) != _bare_host(urlparse(url).netloc):
                    return None  # redirected to another site: not the business's own page
                kind = response.headers.get("Content-Type", "")
                if "html" not in kind and "text" not in kind:
                    return None
                return response.read(self.max_bytes)
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            return None

    def _robots_for(self, base: str) -> urllib.robotparser.RobotFileParser | None:
        """None means nothing is forbidden; 401 or 403 on robots.txt forbids everything, as the stdlib parser does."""
        parser = urllib.robotparser.RobotFileParser()
        request = urllib.request.Request(base + "/robots.txt", headers={"User-Agent": self.user_agent})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read(self.max_bytes)
        except urllib.error.HTTPError as e:
            e.close()
            if e.code in (401, 403):
                parser.disallow_all = True
                return parser
            return None
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            return None
        parser.parse(body.decode("utf-8", "replace").splitlines())
        return parser

    def _allowed(self, url: str) -> bool:
        parsed = urlparse(url)
        base = f"{parsed.scheme}://{parsed.netloc}"
        if base not in self._robots:
            self._robots[base] = self._robots_for(base)
        parser = self._robots[base]
        return parser is None or parser.can_fetch(self.user_agent, url)

    def fetch(self, url: str) -> str | None:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return None
        with self._lock(parsed.netloc):
            if not self._allowed(url):
                return None
            wait = self._last.get(parsed.netloc, 0.0) + self.pause - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            body = self._read(url)
            self._last[parsed.netloc] = time.monotonic()
        return None if body is None else body.decode("utf-8", "replace")


def _bare_host(netloc: str) -> str:
    host = netloc.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host
