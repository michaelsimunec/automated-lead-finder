"""Command line: python3 -m leadfinder --market market.json --icp icp.json [options]."""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from . import pipeline
from .config import ICP, Market, Settings
from .dedupe import Dedupe
from .export import RunSummary, append_log, notes_markdown, slug, sorted_rows, write_csv
from .fetch import FolderFetcher, HttpFetcher
from .scoring import Scorer, ask_model
from .search import BraveSearch, MockSearch
from .state import State

THIN_BELOW, THICK_FROM = 10, 60


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="leadfinder", description="Build a list of independent local service businesses "
                                "for one trade in one town. It reads public pages and never contacts anyone.")
    p.add_argument("--market", required=True, help="market JSON file (trade, town, places, directories)")
    p.add_argument("--icp", required=True, help="ideal customer profile JSON file")
    p.add_argument("--mode", choices=["deep", "quick"], default="deep")
    p.add_argument("--target", type=int, help="stop enriching once this many yes and maybe leads exist")
    p.add_argument("--fetch-budget", type=int, help="business-site fetches for the whole run")
    p.add_argument("--max-searches", type=int)
    p.add_argument("--fresh-rounds", type=int, help="empty angle rounds in a row that count as saturated")
    p.add_argument("--recontact-days", type=int, help="skip anyone contacted inside this window")
    p.add_argument("--provider", choices=["brave", "mock"], default="brave", help="search provider")
    p.add_argument("--results", default="examples/results", help="saved search results folder (mock provider)")
    p.add_argument("--fetcher", choices=["http", "folder"], default="http", help="how business pages are read")
    p.add_argument("--sites", default="examples/sites", help="saved sites folder (folder fetcher)")
    p.add_argument("--known", help="known-companies CSV: any state skips")
    p.add_argument("--history", help="outreach-history CSV: skips inside the re-contact window")
    p.add_argument("--no-model", action="store_true", help="score with the rule-based scorer instead of claude -p")
    p.add_argument("--out", default="out", help="folder for the CSV, notes and runs.jsonl")
    p.add_argument("--state", default="data/state.json", help="state file for carry-over between runs")
    p.add_argument("--today", help="run date as YYYY-MM-DD (default: today)")
    return p


def settings_from(args: argparse.Namespace) -> Settings:
    overrides = {k: v for k, v in {
        "target": args.target, "fetch_budget": args.fetch_budget, "max_searches": args.max_searches,
        "fresh_rounds": args.fresh_rounds, "recontact_days": args.recontact_days}.items() if v is not None}
    return Settings.quick(**overrides) if args.mode == "quick" else Settings(**overrides)


def market_read(discovered: int) -> str:
    return "thin" if discovered < THIN_BELOW else "thick" if discovered >= THICK_FROM else "healthy"


def summary_lines(s: RunSummary, csv_path: Path) -> list[str]:
    top = [b.name for b in sorted_rows(s.businesses) if b.status == "enriched" and b.fit == "yes"][:3]
    saturated = "saturated" if s.saturated else "not saturated"
    return [
        f"{s.trade} in {s.town}: {s.count('yes')} yes, {s.count('maybe')} maybe ({s.mode} run, {saturated}).",
        f"Market read: {market_read(s.discovered + s.carried_in)}.",
        "Top leads: " + (", ".join(top) if top else "none rated yes") + ".",
        f"File: {csv_path}",
        f"{len(s.carry_over)} discovered-only, resumed on the next run.",
    ]


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        market, icp = Market.from_file(args.market), ICP.from_file(args.icp)
        settings = settings_from(args)
        today = date.fromisoformat(args.today) if args.today else date.today()
        dedupe = Dedupe.load(today, settings.recontact_days, args.known, args.history)
        search = (MockSearch(args.results) if args.provider == "mock"
                  else BraveSearch(settings.user_agent, settings.search_pause, settings.timeout))
    except (OSError, ValueError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    fetcher = (FolderFetcher(args.sites) if args.fetcher == "folder"
               else HttpFetcher(settings.user_agent, settings.timeout, settings.max_bytes, settings.fetch_pause))
    scorer = Scorer(icp, market, None if args.no_model else ask_model)
    state = State(args.state, f"{slug(market.trade)}-{slug(market.town)}")
    print(f"start: {market.trade} in {market.town}, {settings.mode} run")
    summary = pipeline.run(market, icp, settings, search, fetcher, scorer, dedupe, state, today,
                           progress=lambda line: print(line))
    out = Path(args.out)
    csv_path = out / f"{slug(market.trade)}-{slug(market.town)}-{today.isoformat()}.csv"
    write_csv(csv_path, summary)
    csv_path.with_suffix(".notes.md").write_text(notes_markdown(summary), encoding="utf-8")
    append_log(out / "runs.jsonl", summary)
    print("\n".join(summary_lines(summary, csv_path)))
    return 0
