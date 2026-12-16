"""The query plan: a geography ladder, then an angle ladder crossed with it."""
from __future__ import annotations

from dataclasses import dataclass

from .config import Market


@dataclass(frozen=True)
class Place:
    kind: str  # core, neighbourhood, nearby or postal
    label: str
    term: str  # the words used in a query


@dataclass(frozen=True)
class Angle:
    name: str
    template: str  # may use {trade}, {place}, {keyword} and {site}


def geography_ladder(market: Market, mode: str = "deep") -> list[Place]:
    """Town core, then each listed neighbourhood; deep runs add nearby towns and postal-prefix areas."""
    ladder = [Place("core", market.town, market.town)]
    ladder += [Place("neighbourhood", n, f"{n} {market.town}") for n in market.neighbourhoods]
    if mode == "deep":
        ladder += [Place("nearby", t, t) for t in market.nearby_towns]
        ladder += [Place("postal", p, p) for p in market.postal_prefixes]
    return ladder


def angle_ladder(market: Market) -> list[Angle]:
    """Base query first, then service keyword variants, best/top/reviews variants and social-only searches."""
    angles = [Angle("base", "{trade} {place}")]
    angles += [Angle(f"service: {kw}", "{keyword} {place}") for kw in market.service_keywords]
    angles += [
        Angle("best", "best {trade} {place}"),
        Angle("top rated", "top rated {trade} {place}"),
        Angle("reviews", "{trade} {place} reviews"),
    ]
    for site in market.social_sites:
        angles.append(Angle(f"social: {site}", "{trade} {place} site:{site}"))
    return angles


def render(angle: Angle, market: Market, place: Place) -> str:
    keyword = angle.name.split(": ", 1)[1] if angle.name.startswith("service: ") else market.trade
    site = angle.name.split(": ", 1)[1] if angle.name.startswith("social: ") else ""
    return angle.template.format(trade=market.trade, place=place.term, keyword=keyword, site=site)
