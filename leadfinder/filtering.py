"""Keep independents with their own domain; drop chains, franchises, aggregators and directories."""
from __future__ import annotations

import re

from .config import Market, Settings
from .models import Business, SearchResult
from .normalise import domain_matches, normalise_domain, normalise_name

CHAIN_WORDS = re.compile(r"\b(franchise[sd]?|franchisee|nationwide|coast to coast|national brand|find a location)\b", re.I)
LOCATION_COUNT = re.compile(r"\b(\d{1,4})\+?\s+(?:locations|branches|offices|branch offices)\b", re.I)
AGGREGATOR_WORDS = re.compile(r"\b(directory|compare quotes|get (?:free )?quotes|find a pro|find (?:a )?contractors?|match(?:ed)? with)\b", re.I)
OWNER_TEXT = re.compile(
    r"\b(family[- ]owned|family[- ]run|family business|owner[- ]operated|locally[- ]owned|locally[- ]operated|"
    r"owner[- ]run|independently owned)\b", re.I)
_NAME_SIGNAL = re.compile(r"\b[A-Z][a-z]+'s\b|(?:^|\s)(?:&|and)\s+(?:sons?|daughters?)\b|\bbrothers\b|\bfamily\b", re.I)


def name_signals(name: str) -> list[str]:
    """Owner-operated hints in the brand itself: a possessive name, 'and Sons', 'Brothers'."""
    return ["name:" + m.group(0).strip().lower() for m in _NAME_SIGNAL.finditer(name)][:1]


def text_signals(text: str) -> list[str]:
    found = {m.group(0).lower().replace("-", " ") for m in OWNER_TEXT.finditer(text)}
    return ["text:" + s for s in sorted(found)]


def is_chain_name(name: str, market: Market) -> bool:
    norm = normalise_name(name)
    return any(normalise_name(c) and normalise_name(c) in norm for c in market.chains)


def chain_reason(text: str, settings: Settings) -> str:
    """Why a snippet or page reads like a chain ('' when it does not)."""
    if CHAIN_WORDS.search(text):
        return "franchise or national wording"
    for m in LOCATION_COUNT.finditer(text):
        if int(m.group(1)) > settings.max_locations:
            return f"{m.group(1)} locations"
    return ""


def classify(result: SearchResult, market: Market, settings: Settings) -> str:
    """business, social, chain, aggregator or directory for one search result."""
    domain = normalise_domain(result.url)
    if not domain:
        return "aggregator"
    if domain_matches(domain, market.social_domains):
        return "social"
    if domain_matches(domain, market.directories):
        return "directory"
    if domain_matches(domain, market.aggregators):
        return "aggregator"
    text = f"{result.title} {result.snippet}"
    if is_chain_name(result.title, market) or chain_reason(text, settings):
        return "chain"
    if AGGREGATOR_WORDS.search(text):
        return "aggregator"
    return "business"


def business_name(title: str) -> str:
    """'Hartwell Roofing | Fernhollow roofers' -> 'Hartwell Roofing'."""
    first = re.split(r"\s[|\-:]\s|\s[\u2013\u2014]\s|\s·\s", title.strip())[0].strip()
    return first or title.strip()


def make_business(name: str, url: str, found_by: str, source: str, snippet: str = "") -> Business:
    domain = "" if source == "social" else normalise_domain(url)
    business = Business(name=name.strip(), domain=domain, url="" if source == "social" else url, found_by=found_by,
                        source=source, snippet=snippet, social_url=url if source == "social" else "")
    business.owner_signals = name_signals(name) + text_signals(snippet)
    return business
