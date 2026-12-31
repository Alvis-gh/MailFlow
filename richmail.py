"""Shared message formatting for local and hosted mail."""
import re
from html import escape
from html.parser import HTMLParser

import nh3

from engine import address

TAGS = set("p br div span b strong em i u strike s del ul ol li a blockquote pre code hr h1 h2 h3 h4 h5 h6 table thead tbody tfoot tr td th sub sup".split())


def clean(value):
    return nh3.clean(value, tags=TAGS, attributes={"a": {"href"}},
                     url_schemes={"https", "http"}, link_rel="noopener noreferrer",
                     attribute_filter=lambda tag, attr, v: v if re.match(r"^https?://", v, re.I) else None)


class Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.url = ""

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.url = dict(attrs).get("href", "")
        if tag in ("br", "hr", "li"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("p", "div", "blockquote", "tr", "pre", "h1", "h2", "h3", "h4", "h5", "h6"):
            self.parts.append("\n")
        if tag in ("th", "td"):
            self.parts.append("\t")
        if tag == "a" and self.url:
            self.parts.append("<" + self.url + ">")
            self.url = ""

    def handle_data(self, data):
        self.parts.append(data)


def plain(html):
    parser = Plain()
    parser.feed(html)
    parser.close()
    return "".join(parser.parts).strip()


def recipients(*fields):
    seen = set()
    groups = []
    for field in fields:
        if re.search(r"[\x00-\x1f\x7f]", field):
            raise ValueError()
        group = []
        for item in re.split(r"[,;，；、\s]+", field):
            key = item.lower()
            if not key or key in seen:
                continue
            if not address(key) or len(seen) >= 50:
                raise ValueError()
            seen.add(key)
            group.append(item)
        groups.append(group)
    if not groups[0]:
        raise ValueError()
    return groups


def format_message(body, html, signature="", quote=""):
    def lines(text):
        return escape(text).replace("\n", "<br>")

    markup = clean(html) if html else ""
    if signature:
        markup = (markup or lines(body)) + "<br><br>" + clean(signature)
        body += "\n\n" + plain(signature)
    if quote:
        if markup:
            markup += "<blockquote>" + lines(quote) + "</blockquote>"
        body += "\n\n" + quote
    return body, markup
