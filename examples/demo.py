"""Runs the whole tool on the invented demo town: no network, no key, no model.

    python3 examples/demo.py

Writes the CSV, the notes file and runs.log to examples/output/.
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))

from leadfinder.cli import main  # noqa: E402

OUT = ROOT / "output"


def demo(extra: list[str] | None = None) -> int:
    return main([
        "--market", str(ROOT / "market.json"), "--icp", str(ROOT / "icp.json"),
        "--provider", "mock", "--results", str(ROOT / "results"),
        "--fetcher", "folder", "--sites", str(ROOT / "sites"),
        "--known", str(ROOT / "known-companies.csv"), "--history", str(ROOT / "outreach-history.csv"),
        "--no-model", "--fetch-budget", "16", "--out", str(OUT), "--state", str(OUT / "state.json"),
        "--today", "2026-12-15", *(extra or [])])


if __name__ == "__main__":
    shutil.rmtree(OUT, ignore_errors=True)
    sys.exit(demo(sys.argv[1:]))
