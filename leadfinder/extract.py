"""Contact details from a business's own pages. Nothing is guessed: no match means blank."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from html import unescape

from .filtering import text_signals
from .htmlparse import Link, Page, absolute
from .normalise import normalise_domain

EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")
PHONE = re.compile(r"(?<![\d])(?:\(?\d{3}\)?[\s.\-])?\d{3}[\s.\-]\d{4}(?![\d])")
_AT = re.compile(r"\s*[\[\(\{]\s*at\s*[\]\)\}]\s*", re.I)
_DOT = re.compile(r"\s*[\[\(\{]\s*dot\s*[\]\)\}]\s*", re.I)
_IMAGE_TLDS = {"png", "jpg", "jpeg", "gif", "svg", "webp", "css", "js"}
_PLACEHOLDER_LOCALS = {"you", "name", "email", "yourname", "your.name", "example", "user", "username", "noreply", "no-reply"}
_ROLE = r"owner|co-owner|founder|proprietor|president"
_NAME = r"([A-Z][a-z]+(?:[ \t][A-Z]\.)?[ \t][A-Z][a-z]+)"
_NAME_AFTER = re.compile(rf"(?i:\b(?:{_ROLE}|owned by|founded by|meet)\b)[ \t]*[:,\-]?[ \t]*{_NAME}")
_NAME_BEFORE = re.compile(rf"{_NAME},?[ \t]+(?i:\b(?:{_ROLE})\b)")
_NOT_NAMES = {"Operated", "Roofing", "Family", "Company", "Owned", "Contact", "Services", "Service", "Our", "Us", "The", "Team"}
_SINCE = re.compile(r"\b(?:since|established(?: in)?|founded(?: in)?|est\.?)\s+((?:19|20)\d\d)\b", re.I)
_YEARS = re.compile(r"\b(\d{1,2})\+?\s+years\b", re.I)


@dataclass
class Contacts:
    emails: list[str] = field(default_factory=list)
    phones: list[str] = field(default_factory=list)
    contact_name: str = ""
    years: int | None = None
    areas: list[str] = field(default_factory=list)
    has_form: bool = False
    owner_signals: list[str] = field(default_factory=list)
    matched_terms: list[str] = field(default_factory=list)


def deobfuscate(text: str) -> str:
    """'jo [at] shop [dot] example' -> 'jo@shop.example'. Only bracketed forms; plain 'at' is left alone."""
    return _DOT.sub(".", _AT.sub("@", unescape(text)))


def _valid_email(address: str, site: str, free_mail: list[str]) -> bool:
    local, _, domain = address.lower().rpartition("@")
    if domain.rsplit(".", 1)[-1] in _IMAGE_TLDS or local in _PLACEHOLDER_LOCALS:
        return False
    on_site = domain == site or domain.endswith("." + site) or site.endswith("." + domain)
    return on_site or domain in free_mail


def find_emails(page: Page, site: str, free_mail: list[str]) -> list[str]:
    """Emails published on this page that belong to the site (or are a free-mail address), mailto first.

    Addresses on other business domains (a web designer's credit, a partner) are ignored.
    """
    candidates = [deobfuscate(m).strip() for m in page.mailtos]
    candidates += EMAIL.findall(deobfuscate(page.text))
    out: list[str] = []
    for raw in candidates:
        match = EMAIL.search(raw)
        if not match:
            continue
        address = match.group(0).rstrip(".").lower()
        if address not in out and _valid_email(address, site, free_mail):
            out.append(address)
    return sorted(out, key=lambda a: a.rpartition("@")[2] in free_mail)  # own-domain addresses first


def find_phones(page: Page) -> list[str]:
    seen: list[str] = []
    for raw in [*page.tels, *PHONE.findall(page.text)]:
        match = PHONE.search(raw)
        if match:
            value = " ".join(match.group(0).split())
            if value not in seen:
                seen.append(value)
    return seen


def find_contact_name(text: str, avoid: set[str]) -> str:
    for pattern in (_NAME_AFTER, _NAME_BEFORE):
        for m in pattern.finditer(text):
            name = m.group(1)
            words = set(name.split())
            if not words & (_NOT_NAMES | avoid):
                return name
    return ""


def find_years(text: str, this_year: int) -> int | None:
    m = _SINCE.search(text)
    if m:
        return this_year - int(m.group(1)) if int(m.group(1)) <= this_year else None
    m = _YEARS.search(text)
    return int(m.group(1)) if m and 0 < int(m.group(1)) < 150 else None


def find_areas(text: str, places: list[str]) -> list[str]:
    low = text.lower()
    return [p for p in places if re.search(rf"\b{re.escape(p.lower())}\b", low)]


def extract(page: Page, site: str, trade: str, places: list[str], terms: list[str],
            free_mail: list[str], this_year: int) -> Contacts:
    avoid = {w.capitalize() for w in re.findall(r"[A-Za-z]+", trade)}  # a trade word is never a person's name
    low = page.text.lower()
    return Contacts(
        emails=find_emails(page, site, free_mail),
        phones=find_phones(page),
        contact_name=find_contact_name(page.text, avoid),
        years=find_years(page.text, this_year),
        areas=find_areas(page.text, places),
        has_form=page.has_form,
        owner_signals=text_signals(page.text),
        matched_terms=[t for t in terms if t.lower() in low],
    )


def pick_followup(links: list[Link], base_url: str) -> str:
    """One same-site contact page (preferred) or about page to fetch next, or ''."""
    site = normalise_domain(base_url)
    for word in ("contact", "about"):
        for link in links:
            target = absolute(base_url, link.href)
            if normalise_domain(target) != site or not target.startswith("http"):
                continue
            if word in link.href.lower() or word in link.text.lower():
                return target
    return ""
