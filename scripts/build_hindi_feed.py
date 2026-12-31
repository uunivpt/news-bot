"""Build an hourly Hindi headline/link feed independently of the live database.

Source-controlled RSS URLs only. Publish attribution, a brief excerpt and
the original publisher link; do not scrape or republish full articles/images.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.collector import load_sources
from app.live_publication import source_withheld
from app.normalize import normalize_url
from app.rss import collect_rss_candidates, rss_limit
from scripts.offline_snapshot import clean_text, parse_date, select_stories, valid_url, without_withheld_stories

OUT = Path("public/hindi-news.json")
AGE = timedelta(hours=72)
MAX_ROWS = 100
HINDI = re.compile(r"[\u0900-\u097f]")
log = logging.getLogger(__name__)


def story_from_rss(item, now):
    if getattr(item, "public_source", False) is not True:
        return None
    title = clean_text(item.title)
    if not 15 <= len(title) <= 220 or not HINDI.search(title) or not valid_url(item.url) or source_withheld(item.url):
        return None
    stamp = parse_date(item.published_at)
    if stamp is None or stamp > now + timedelta(minutes=30) or now - stamp > AGE:
        return None
    # RSS excerpts only; the full report remains on the source website.
    description = clean_text(item.summary)
    summary = description[:240].rsplit(" ", 1)[0] if len(description) > 240 else description
    if len(description) > 240 and summary:
        summary += "…"
    if not summary:
        summary = title
    return {
        "id": 1_000_000_000_000 + int(hashlib.sha256(item.url.encode("utf-8")).hexdigest()[:11], 16),
        "title": title,
        "summary": summary,
        "bot_summary": summary,
        "source_name": str(item.source_name)[:100],
        "source_type": "rss",
        "url": item.url,
        "published_at": stamp.isoformat(),
        "published_at_site": stamp.isoformat(),
        "category": "hindi",
        "status": "published",
        "public_source": True,
        "image_url": None,
        "bot_article": "",
    }


def write_feed(rows):
    content = json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
    if not OUT.exists() or OUT.read_text(encoding="utf-8") != content:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(content, encoding="utf-8")


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    now = datetime.now(timezone.utc)
    current = []
    if OUT.exists():
        try:
            current = json.loads(OUT.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            log.warning("Previous Hindi feed was invalid; rebuilding")
    current = current if isinstance(current, list) else []
    allowed = without_withheld_stories(current)
    removed = len(current) - len(allowed)
    by_url = {}
    for record in allowed:
        if not isinstance(record, dict) or record.get("category") != "hindi":
            continue
        stamp = parse_date(record.get("published_at"))
        if record.get("id") and stamp and now - AGE <= stamp <= now + timedelta(minutes=30) and valid_url(record.get("url")):
            by_url.setdefault(normalize_url(record["url"]), record)
    successful = 0
    productive = 0
    for source in load_sources().get("hindi_rss", []):
        if not source.get("enabled", True) or source.get("public_source") is not True:
            continue
        try:
            items = collect_rss_candidates(source, now)
            stories = select_stories(items, now, story_from_rss, rss_limit(source))
            for story in stories:
                key = normalize_url(story["url"])
                previous = by_url.get(key)
                if previous:
                    if parse_date(previous["published_at"]) > parse_date(story["published_at"]):
                        continue
                    # Keep existing public links and their URL-derived IDs together.
                    story.update(url=previous["url"], id=previous["id"])
                by_url[key] = story
            productive += bool(stories)
            log.info("%s: candidates=%s eligible=%s", source.get("name"), len(items), len(stories))
            successful += 1
        except Exception as exc:
            log.warning("Hindi source %s unavailable: %s", source.get("name"), type(exc).__name__)
    if not productive and removed:
        # Apply the explicit withdrawal even if the upstream feed is quiet.
        write_feed(allowed)
        log.info("Removed %d editorially withheld stories from the Hindi feed", removed)
        return
    if not successful:
        if by_url:
            log.warning("No Hindi source responded; preserving recent existing stories")
            return
        raise SystemExit("No Hindi sources responded, cannot produce feed")
    if not productive:
        log.warning("No eligible Hindi source stories; preserving existing feed")
        return
    rows = sorted(by_url.values(), key=lambda x: parse_date(x["published_at"]), reverse=True)[:MAX_ROWS]
    write_feed(rows)
    log.info("Hindi source checks responded=%s; with_eligible=%s; stories=%s", successful, productive, len(rows))


if __name__ == "__main__":
    main()
