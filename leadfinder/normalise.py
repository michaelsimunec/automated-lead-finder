"""Domain and name normalisation, so the same business matches across sources."""
from __future__ import annotations

import re
from urllib.parse import urlparse

_SUFFIXES = {"inc", "incorporated", "ltd", "limited", "llc", "co", "corp", "corporation", "company", "the"}


def normalise_domain(value: str) -> str:
    """'https://www.Example.test:8080/a' -> 'example.test'. Empty when nothing usable."""
    value = value.strip().lower()
    if not value:
        return ""
    if "://" not in value:
        value = "//" + value
    host = urlparse(value).hostname or ""
    host = host.rstrip(".")
    return host[4:] if host.startswith("www.") else host


def domain_matches(domain: str, listed: set[str] | list[str]) -> bool:
    """True when domain equals a listed domain or is a subdomain of one."""
    return any(domain == d or domain.endswith("." + d) for d in listed)


def normalise_name(value: str) -> str:
    """Lowercase words with punctuation and company suffixes removed: 'Smith & Sons Roofing, Inc.' -> 'smith and sons roofing'."""
    value = value.lower().replace("&", " and ")
    words = re.findall(r"[a-z0-9]+", value)
    return " ".join(w for w in words if w not in _SUFFIXES)
