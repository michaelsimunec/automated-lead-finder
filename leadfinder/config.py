"""Market file, ICP profile and run settings. Every value here can be changed."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

SOCIAL_SITES = ["facebook.com", "instagram.com"]
SOCIAL_DOMAINS = ["facebook.com", "instagram.com", "linkedin.com", "x.com", "twitter.com", "tiktok.com", "youtube.com", "pinterest.com"]
FREE_MAIL = ["gmail.com", "outlook.com", "hotmail.com", "yahoo.com", "icloud.com", "proton.me", "protonmail.com"]


def _read_json(path: str | Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return data


@dataclass
class Market:
    """One trade in one town, and everything the search needs to know about the area."""
    trade: str
    town: str
    neighbourhoods: list[str] = field(default_factory=list)
    nearby_towns: list[str] = field(default_factory=list)
    postal_prefixes: list[str] = field(default_factory=list)
    service_keywords: list[str] = field(default_factory=list)
    directories: list[str] = field(default_factory=list)
    aggregators: list[str] = field(default_factory=list)
    chains: list[str] = field(default_factory=list)
    social_sites: list[str] = field(default_factory=lambda: list(SOCIAL_SITES))
    social_domains: list[str] = field(default_factory=lambda: list(SOCIAL_DOMAINS))

    @classmethod
    def from_file(cls, path: str | Path) -> "Market":
        data = _read_json(path)
        for required in ("trade", "town"):
            if not str(data.get(required, "")).strip():
                raise ValueError(f"{path}: '{required}' is required")
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})

    @property
    def places(self) -> list[str]:
        """Every place name the market file lists, used to spot service areas on a site."""
        return [self.town, *self.neighbourhoods, *self.nearby_towns]


@dataclass
class ICP:
    """The ideal customer profile. The model sees `description`; the rule scorer uses the lists."""
    description: str
    min_years: int = 3
    good_terms: list[str] = field(default_factory=list)
    bad_terms: list[str] = field(default_factory=list)
    yes_at: int = 4
    maybe_at: int = 2

    @classmethod
    def from_file(cls, path: str | Path) -> "ICP":
        data = _read_json(path)
        if not str(data.get("description", "")).strip():
            raise ValueError(f"{path}: 'description' is required")
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class Settings:
    mode: str = "deep"  # deep or quick
    target: int = 25  # stop enriching once this many yes and maybe leads exist
    fetch_budget: int = 50  # business-site fetches for the whole run
    directory_page_cap: int = 12  # directory list pages fetched per run
    max_searches: int = 120
    fresh_rounds: int = 2  # empty angle rounds in a row that count as saturated
    max_locations: int = 3  # more locations than this reads as a chain
    recontact_days: int = 90
    search_pause: float = 1.0  # seconds between live searches
    fetch_pause: float = 1.5  # seconds between live fetches
    max_bytes: int = 400_000
    timeout: float = 15.0
    user_agent: str = "automated-lead-finder/0.1 (read-only research tool; reads public pages only)"
    free_mail: list[str] = field(default_factory=lambda: list(FREE_MAIL))

    @classmethod
    def quick(cls, **overrides) -> "Settings":
        """A cheap sample: the town and its neighbourhoods, one angle, a small budget."""
        base = {"mode": "quick", "target": 8, "fetch_budget": 12, "directory_page_cap": 3, "max_searches": 12}
        base.update(overrides)
        return cls(**base)
