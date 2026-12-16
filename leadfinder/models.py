"""Plain data shapes shared by every stage."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .normalise import normalise_name


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str = ""


@dataclass
class Business:
    name: str
    domain: str = ""
    url: str = ""
    found_by: str = ""
    source: str = "search"  # search, directory or social
    snippet: str = ""
    social_url: str = ""
    owner_signals: list[str] = field(default_factory=list)
    matched_terms: list[str] = field(default_factory=list)
    email: str = ""
    phone: str = ""
    contact_name: str = ""
    years: int | None = None
    areas: list[str] = field(default_factory=list)
    contact_form: str = ""
    fit: str = ""
    reason: str = ""
    notes: list[str] = field(default_factory=list)
    status: str = "discovered"  # discovered or enriched

    @property
    def key(self) -> str:
        """Identity used for dedupe: the domain when there is one, else the normalised name."""
        return self.domain or "name:" + normalise_name(self.name)

    @property
    def owner_score(self) -> int:
        return len(self.owner_signals)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Business":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})
