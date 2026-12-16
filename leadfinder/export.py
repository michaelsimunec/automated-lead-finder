"""Outputs: the CSV, the run log line and the notes file beside the CSV."""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .discover import Discovery
from .models import Business

COLUMNS = ["fit", "business", "why", "email", "phone", "person", "site", "areas_served", "established_years",
           "trade", "town", "source", "notes"]
_ORDER = {"yes": 0, "maybe": 1, "": 2, "no": 3}  # discovered-only rows (no fit yet) sit between maybe and no


@dataclass
class RunSummary:
    trade: str
    town: str
    day: date
    mode: str
    searches: int
    fetches: int
    discovered: int
    carried_in: int
    discovery: Discovery | None
    discovery_skipped: str
    chains: list[str]
    businesses: list[Business] = field(default_factory=list)
    stop_reason: str = ""

    def count(self, fit: str) -> int:
        return sum(1 for b in self.businesses if b.status == "enriched" and b.fit == fit)

    @property
    def carry_over(self) -> list[Business]:
        return [b for b in self.businesses if b.status == "discovered"]

    @property
    def saturated(self) -> bool:
        return bool(self.discovery and self.discovery.saturated)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def sorted_rows(businesses: list[Business]) -> list[Business]:
    return sorted(businesses, key=lambda b: (_ORDER.get(b.fit if b.status == "enriched" else "", 2), -b.owner_score, b.name.lower()))


def row(business: Business, trade: str, town: str) -> dict[str, str]:
    notes = list(business.notes)
    if business.status == "discovered":
        notes.insert(0, "discovered-only: not enriched yet, resumed on the next run")
    return {
        "fit": business.fit if business.status == "enriched" else "", "business": business.name,
        "why": business.reason, "email": business.email, "phone": business.phone, "person": business.contact_name,
        "site": business.url.rstrip("/") if business.url else "", "areas_served": "; ".join(business.areas),
        "established_years": "" if business.years is None else str(business.years),
        "trade": trade, "town": town, "source": business.found_by, "notes": "; ".join(notes),
    }


def write_csv(path: Path, summary: RunSummary) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, quoting=csv.QUOTE_MINIMAL)
        writer.writeheader()
        for b in sorted_rows(summary.businesses):
            writer.writerow(row(b, summary.trade, summary.town))


def log_line(s: RunSummary) -> str:
    return json.dumps({"run": s.day.isoformat(), "market": f"{s.trade} / {s.town}", "mode": s.mode,
                       "fit": {"yes": s.count("yes"), "maybe": s.count("maybe")}, "new_names": s.discovered,
                       "carry_over": len(s.carry_over), "queries": s.searches, "pages_read": s.fetches,
                       "saturated": s.saturated})


def append_log(path: Path, summary: RunSummary) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(log_line(summary) + "\n")


def _unique(names: list[str]) -> list[str]:
    return list(dict.fromkeys(names))


def notes_markdown(s: RunSummary) -> str:
    lines = [f"# {s.trade} in {s.town}, {s.day.isoformat()}", "",
             f"Mode: {s.mode}. Searches: {s.searches}. Fetches: {s.fetches}. Discovered this run: {s.discovered}. "
             f"Carried in from the last run: {s.carried_in}.", "",
             "## Saturation evidence", ""]
    d = s.discovery
    if d is None:
        lines.append(f"Discovery did not run: {s.discovery_skipped}.")
    else:
        lines += [f"Geography ladder covered: {'yes' if d.geography_covered else 'no'}. "
                  f"Directories exhausted: {'yes' if d.directories_exhausted else 'no'}. "
                  f"Saturated: {'yes' if d.saturated else 'no'}. Stop reason: {d.stop_reason or 'none'}.", ""]
        lines += ["| Place type | Query | New businesses |", "| --- | --- | --- |"]
        lines += [f"| {k} | {q} | {n} |" for k, q, n in d.geography_log]
        if d.directory_log:
            lines += ["", "| Directory list page | Entries | New businesses |", "| --- | --- | --- |"]
            lines += [f"| {u} | {e} | {n} |" for u, e, n in d.directory_log]
        if d.round_log:
            lines += ["", "| Angle round | Searches | New businesses |", "| --- | --- | --- |"]
            lines += [f"| {a} | {n} | {g} |" for a, n, g in d.round_log]
    lines += ["", "## Filtered out", ""]
    dropped = (d.dropped if d else {})
    for kind in sorted(dropped):
        lines.append(f"- {kind}: {', '.join(_unique(dropped[kind]))}")
    if s.chains:
        lines.append(f"- chain (read on its own site): {', '.join(s.chains)}")
    if d and d.skipped:
        lines += ["", "## Skipped by dedupe", ""] + [f"- {n}: {r}" for n, r in d.skipped]
    lines += ["", "## Carry-over", ""]
    if s.carry_over:
        lines.append(f"{len(s.carry_over)} businesses are saved as discovered-only ({s.stop_reason or 'not reached'}). "
                     "The next run enriches them before any new search:")
        lines += [f"- {b.name} ({b.domain or 'social page only'})" for b in s.carry_over]
    else:
        lines.append("Nothing carried over.")
    return "\n".join(lines) + "\n"
