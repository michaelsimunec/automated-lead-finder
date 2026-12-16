"""Small HTML readers built on html.parser: visible text, links and forms. Pages are untrusted input."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin

_SKIP = {"script", "style", "noscript", "template"}
_BLOCK = {"p", "div", "li", "br", "tr", "h1", "h2", "h3", "h4", "section", "article", "footer", "header", "ul", "ol", "td"}


@dataclass
class Link:
    href: str
    text: str
    rel: str = ""
    css: str = ""


@dataclass
class Page:
    text: str = ""
    links: list[Link] = field(default_factory=list)
    has_form: bool = False
    title: str = ""
    mailtos: list[str] = field(default_factory=list)
    tels: list[str] = field(default_factory=list)


class _Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self.links: list[Link] = []
        self.has_form = False
        self.title = ""
        self._skip = 0
        self._in_title = False
        self._open: Link | None = None

    def handle_starttag(self, tag: str, attrs: list) -> None:
        a = {k: (v or "") for k, v in attrs}
        if tag in _SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "form":
            self.has_form = True
        elif tag == "a" and a.get("href"):
            self._open = Link(a["href"].strip(), "", a.get("rel", ""), a.get("class", ""))
            self.links.append(self._open)
        if tag in _BLOCK:
            self.chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag == "a":
            self._open = None
        if tag in _BLOCK:
            self.chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        if self._in_title:
            self.title += data
        self.chunks.append(data)
        if self._open is not None:
            self._open.text += data


def parse_page(html: str) -> Page:
    reader = _Reader()
    try:
        reader.feed(html)
        reader.close()
    except Exception:  # html.parser can raise on malformed input; keep what was read
        pass
    text = re.sub(r"[ \t\r\f\v]+", " ", "".join(reader.chunks))
    text = re.sub(r"\s*\n\s*", "\n", text).strip()
    links = [Link(l.href, " ".join(l.text.split()), l.rel, l.css) for l in reader.links]
    mailtos = [l.href[7:].split("?")[0] for l in links if l.href.lower().startswith("mailto:")]
    tels = [l.href[4:] for l in links if l.href.lower().startswith("tel:")]
    return Page(text, links, reader.has_form, " ".join(reader.title.split()), mailtos, tels)


def absolute(base: str, href: str) -> str:
    return urljoin(base, href)
