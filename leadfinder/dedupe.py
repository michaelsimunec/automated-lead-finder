"""Skip companies already known, and anyone contacted inside the re-contact window."""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from .models import Business
from .normalise import normalise_domain, normalise_name


def _read_rows(path: str | Path | None) -> list[dict[str, str]]:
    if not path:
        return []
    with open(path, newline="", encoding="utf-8") as handle:
        return [{(k or "").strip().lower(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(handle)]


def _keys(row: dict[str, str]) -> set[str]:
    keys = set()
    domain = normalise_domain(row.get("site") or row.get("website") or row.get("domain") or "")
    name = normalise_name(row.get("business") or row.get("company") or row.get("name") or "")
    if domain:
        keys.add(domain)
    if name:
        keys.add("name:" + name)
    return keys


def _parse_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


@dataclass
class Dedupe:
    """`known` holds every key of the known-companies file (any state skips). `contacted` maps a key to the
    last contact date from the outreach history, a row with no readable date counting as just contacted."""
    today: date
    window_days: int
    known: set[str] = field(default_factory=set)
    contacted: dict[str, date] = field(default_factory=dict)

    @classmethod
    def load(cls, today: date, window_days: int, known_csv: str | Path | None, history_csv: str | Path | None) -> "Dedupe":
        d = cls(today, window_days)
        for row in _read_rows(known_csv):
            d.known |= _keys(row)
        for row in _read_rows(history_csv):
            when = _parse_date(row.get("contacted_on") or row.get("date") or "") or today
            for key in _keys(row):
                d.contacted[key] = max(when, d.contacted.get(key, date.min))
        return d

    def reason(self, business: Business) -> str:
        """'' when the business may be included, else why it is skipped."""
        keys = {business.key, "name:" + normalise_name(business.name)}
        if keys & self.known:
            return "already a known company"
        cutoff = self.today - timedelta(days=self.window_days)
        for key in keys:
            last = self.contacted.get(key)
            if last and last > cutoff:
                return f"contacted on {last.isoformat()}, inside the {self.window_days} day window"
        return ""
