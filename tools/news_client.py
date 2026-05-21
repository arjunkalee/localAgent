"""Headlines from public RSS feeds — no API key required."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.error import URLError
from urllib.request import Request, urlopen

USER_AGENT = "LocalAgent/1.0 (+https://github.com/local-agent)"
DEFAULT_FEEDS: tuple[tuple[str, str], ...] = (
    ("Top stories", "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en"),
    ("BBC World", "http://feeds.bbci.co.uk/news/world/rss.xml"),
    ("Tech", "https://feeds.bbci.co.uk/news/technology/rss.xml"),
)
TIMEOUT_SEC = 12


@dataclass
class NewsItem:
    title: str
    link: str
    source: str
    published: str
    summary: str


def _strip_html(text: str) -> str:
    text = unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _parse_pub_date(raw: str) -> str:
    if not raw:
        return ""
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone().isoformat()
    except (TypeError, ValueError, OverflowError):
        return raw.strip()


def _local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _child_text(parent: ET.Element, name: str) -> str:
    for child in parent:
        if _local_tag(child.tag) == name:
            return (child.text or "").strip()
    return ""


def _parse_rss_channel(channel: ET.Element, feed_label: str) -> list[NewsItem]:
    items: list[NewsItem] = []
    for node in channel:
        if _local_tag(node.tag) != "item":
            continue

        title = _strip_html(_child_text(node, "title"))
        link = _child_text(node, "link")
        pub = _parse_pub_date(_child_text(node, "pubDate"))
        summary = _strip_html(_child_text(node, "description"))

        source = feed_label
        for child in node:
            if _local_tag(child.tag) == "source":
                source = _strip_html(child.text or feed_label)
                break

        if title and link:
            items.append(
                NewsItem(
                    title=title[:300],
                    link=link,
                    source=source[:80],
                    published=pub,
                    summary=summary[:400],
                )
            )
    return items


def _fetch_feed(url: str, label: str) -> list[NewsItem]:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=TIMEOUT_SEC) as resp:
        data = resp.read()

    root = ET.fromstring(data)
    channel = root.find("channel")
    if channel is not None:
        return _parse_rss_channel(channel, label)

    # Atom-style fallback
    items: list[NewsItem] = []
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for entry in root.findall("atom:entry", ns):
        title = _strip_html(entry.findtext("atom:title", default="", namespaces=ns))
        link_el = entry.find("atom:link", ns)
        link = link_el.get("href", "") if link_el is not None else ""
        updated = _parse_pub_date(entry.findtext("atom:updated", default="", namespaces=ns))
        summary = _strip_html(
            entry.findtext("atom:summary", default="", namespaces=ns)
            or entry.findtext("atom:content", default="", namespaces=ns)
        )
        if title and link:
            items.append(
                NewsItem(title=title[:300], link=link, source=label, published=updated, summary=summary[:400])
            )
    return items


def fetch_headlines(*, limit: int = 12, per_feed: int = 6) -> list[NewsItem]:
    """Merge headlines from default RSS feeds, dedupe by title, newest first."""
    seen: set[str] = set()
    merged: list[NewsItem] = []

    for label, url in DEFAULT_FEEDS:
        try:
            batch = _fetch_feed(url, label)[:per_feed]
        except (URLError, ET.ParseError, TimeoutError, OSError):
            continue
        for item in batch:
            key = item.title.lower()
            if key in seen:
                continue
            seen.add(key)
            merged.append(item)

    def sort_key(item: NewsItem) -> datetime:
        if not item.published:
            return datetime.min.replace(tzinfo=timezone.utc)
        try:
            return datetime.fromisoformat(item.published)
        except ValueError:
            return datetime.min.replace(tzinfo=timezone.utc)

    merged.sort(key=sort_key, reverse=True)
    return merged[:limit]
