"""Run state for one market: businesses found but not yet enriched, and keys already finished."""
from __future__ import annotations

import json
from pathlib import Path

from .models import Business


class State:
    def __init__(self, path: str | Path | None, market_key: str):
        self.path = Path(path) if path else None
        self.market_key = market_key
        self.pending: list[Business] = []
        self.done: set[str] = set()
        self._all: dict = {}
        if self.path and self.path.is_file():
            try:
                self._all = json.loads(self.path.read_text(encoding="utf-8"))
            except ValueError:
                self._all = {}
            mine = self._all.get(market_key, {}) if isinstance(self._all, dict) else {}
            self.pending = [Business.from_dict(d) for d in mine.get("pending", []) if isinstance(d, dict)]
            self.done = {str(k) for k in mine.get("done", [])}

    def save(self, pending: list[Business], done: set[str]) -> None:
        if not self.path:
            return
        self._all[self.market_key] = {"pending": [b.to_dict() for b in pending], "done": sorted(done)}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._all, indent=2), encoding="utf-8")
