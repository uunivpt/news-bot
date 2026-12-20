from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from heapq import nlargest
from typing import Any
from urllib.parse import urlsplit

import feedparser
from .models import NewsItem
from .source_http import fetch_source, public_http_url
from .source_text import source_text


HEADERS = {"User-Agent": "PoliticsHubNewsBot/1.0 (+public-source-collector)"}


def parse_date(value: Any) -> datetime | None:
    if not value:
        return None
    raw = str(value).strip()
    try:
        stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        try:
            stamp = parsedate_to_datetime(raw)
        except (TypeError, ValueError, IndexError, OverflowError):
            return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    try:
        return stamp.astimezone(timezone.utc)
    except OverflowError:
        return None


def _image(entry: Any) -> str | None:
    for key in ("media_content", "media_thumbnail", "enclosures"):
        media = entry.get(key) or []
        for item in media[:8] if isinstance(media, list) else []:
            if not isinstance(item, dict):
                continue
            candidate = item.get("url") or item.get("href")
            if public_http_url(candidate):
                return candidate
    return None


def rss_limit(source: dict[str, Any]) -> int:
    return min(max(int(source.get("max_items", 50)), 1), 200)


def collect_rss(source: dict[str, Any]) -> list[NewsItem]:
    return _read_rss(source, rss_limit(source))


def collect_rss_candidates(source: dict[str, Any], now: datetime) -> list[NewsItem]:
    """Read one bounded pool for publication filtering before the source quota."""
    return _read_rss(source, 200, now)


def _read_rss(source, limit, now=None):
    url = str(source.get("url") or "").strip()
    if not url:
        return []

    timeout = min(max(int(source.get("timeout_seconds", 12)), 3), 30)
    allowed_hosts = source.get("allowed_hosts") or [(urlsplit(url).hostname or "").removeprefix("www.")]
    response = fetch_source(url, headers=HEADERS, timeout=timeout, allowed_hosts=allowed_hosts)
    feed = feedparser.parse(response.content)
    if not feed.entries and (getattr(feed, "bozo", False) or not getattr(feed, "version", "")):
        raise ValueError("Source did not return a valid RSS or Atom feed")

    items: list[NewsItem] = []
    # Feed order is publisher-specific. Rank metadata before cleaning excerpts.
    # Keep the database collector's original ordering and undated items.
    if now is None:
        entries = feed.entries[:limit]
    else:
        latest = now + timedelta(minutes=30)

        def rank(entry):
            stamp = parse_date(entry.get("published") or entry.get("updated"))
            return stamp if stamp and stamp <= latest else datetime.min.replace(tzinfo=timezone.utc)

        entries = nlargest(limit, feed.entries, key=rank)
    for entry in entries:
        title = source_text(entry.get("title"))
        item_url = str(entry.get("link") or "").strip()
        if not title or not public_http_url(item_url):
            continue
        published = entry.get("published") or entry.get("updated")
        summary = source_text(entry.get("summary"))
        external_id = entry.get("id") or entry.get("guid") or item_url
        items.append(
            NewsItem(
                source_name=source["name"],
                source_type=source.get("source_class", "rss"),
                title=title,
                url=item_url,
                published_at=published,
                summary=summary,
                external_id=str(external_id),
                category=source.get("category", "general"),
                image_url=_image(entry),
                public_source=source.get("public_source") is True,
            )
        )
    return items
