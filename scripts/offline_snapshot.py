"""DB-independent emergency public feed from enabled, attribution-safe sources.

Writes public/news-data.json; GitHub Actions deploys it only after valid new stories.
No scraper bypasses, fabricated articles, unlicensed image copies, or DB credentials.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from app.public_archive import retain_public_records
from app.collector import load_sources
from app.news_api import collect_newsdata
from app.category_routing import normalize_category
from app.rss import collect_rss_candidates, parse_date, rss_limit
from app.source_text import source_text, complete_excerpt, reader_headline, HONORIFIC
from app.normalize import normalize_url
from app.live_publication import source_withheld

OUTPUT = Path("public/news-data.json")
MOBILE_REVIEWED = Path("public/mobile-reviewed.json")
MAX_STORIES = 140
MAX_AGE = timedelta(hours=48)
ARCHIVE_AGE = timedelta(days=5)
log = logging.getLogger("offline_feed")

# Source providers sometimes return their own 404/unavailable page as a news
# headline. Such placeholders must not enter (or remain in) the public feed.
SOURCE_ERROR_PAGE_TITLE = re.compile(
    r"^(?:the page you requested cannot be found|page (?:unavailable|not found)|"
    r"(?:404[ \t]*[:-]?[ \t]*)?not found|access denied|error[ \t]*404)"
    r"(?:[.!])?$",
    re.IGNORECASE,
)


def is_source_error_page(title):
    return bool(SOURCE_ERROR_PAGE_TITLE.fullmatch(clean_text(title).strip()))



def clean_text(value):
    return source_text(value)


def valid_url(value):
    try:
        parsed = urlsplit(str(value or ""))
        return parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username
    except ValueError:
        return False


def without_withheld_stories(rows):
    """Remove editorially withheld sources while preserving other saved rows."""
    return [row for row in rows if not isinstance(row, dict) or not source_withheld(row.get("url"))]


def public_story(item, now):
    title = clean_text(item.title)
    summary = clean_text(item.summary)
    published = parse_date(item.published_at)
    if not valid_url(item.url) or source_withheld(item.url) or not published or is_source_error_page(title):
        return None
    if published > now + timedelta(minutes=30) or now - published > MAX_AGE:
        return None
    if not 20 <= len(title) <= 210 or not 55 <= len(summary) <= 4200:
        return None
    # End public excerpts at a real sentence boundary; no chopped news copy.
    summary = complete_excerpt(summary)
    title = reader_headline(title, summary)
    if not summary.endswith((".", "!", "?", "।")) and item.source_type != "rss":
        return None
    # RSS standfirsts often intentionally omit a final full stop. Preserve the
    # entire short source excerpt rather than discard today's feed as a fragment.
    # Explicitly clipped excerpts still stay out of the public feed.
    if summary.endswith(("...", "…", "[read more]", "[Read more]")):
        return None
    if len(summary) < 55:
        return None
    source = clean_text(item.source_name)[:90] or "Original source"
    story_id = 1000000000 + int(hashlib.sha256(item.url.encode("utf-8")).hexdigest()[:11], 16)
    stamp = published.isoformat()
    return {
        "id": story_id,
        "source_name": source,
        "source_type": str(item.source_type or "rss"),
        "title": title,
        "url": item.url,
        "published_at": stamp,
        "published_at_site": stamp,
        "summary": summary,
        "bot_summary": summary,
        "bot_article": "",
        "category": normalize_category(item.category or "india", title, summary),
        "image_url": None,
        "public_source": True,
    }


def select_stories(items, now, make_story, limit):
    """Only distinct, publishable URLs consume the per-source quota."""
    selected = {}
    for item in items:
        story = make_story(item, now)
        if story:
            selected.setdefault(normalize_url(story["url"]), story)
            if len(selected) >= limit:
                break
    return list(selected.values())


def build(current, collected, now):
    return merge_stories(current, (public_story(item, now) for item in collected), now)


def newer_rss_brief(old, story):
    """Refresh only a changed, unedited brief from the same publisher."""
    if old.get("source_type") != "rss" or story["source_type"] != "rss":
        return False
    if any(old.get(field) for field in ("bot_article", "article", "status", "phone_public_id",
                                        "canonical_public_id", "editorial_featured", "approved_at")):
        return False
    if any(old.get(field) != story[field] for field in ("id", "url", "source_name")):
        return False
    if old.get("summary") != old.get("bot_summary"):
        return False
    previous = parse_date(old.get("published_at"))
    return (previous is not None and previous == parse_date(old.get("published_at_site"))
            and parse_date(story["published_at"]) > previous
            and (old.get("title"), old.get("summary")) != (story["title"], story["summary"]))


def merge_stories(current, stories, now):
    from app.live_publication import publication_key

    indexed = {}
    fresh = 0
    for row in current:
        if not isinstance(row, dict) or not valid_url(row.get("url")):
            continue
        if is_source_error_page(row.get("title")):
            fresh += 1  # Repair already-published error-page placeholders.
            continue
        published = parse_date(row.get("published_at") or row.get("published_at_site"))
        if not published or published > now + timedelta(minutes=30) or now - published > ARCHIVE_AGE:
            continue
        key = publication_key(row)
        row = dict(row)
        repaired = False
        for field in ("summary", "bot_summary"):
            if row.get(field):
                cleaned = clean_text(row[field])
                if cleaned != row[field]:
                    row[field] = cleaned
                    repaired = True
        if repaired:
            fresh += 1
        row["category"] = normalize_category(row.get("category"), row.get("title"), row.get("summary") or row.get("bot_summary"))
        indexed[key] = row

    for story in stories:
        if not story:
            continue
        key = publication_key(story)
        if key in indexed:
            # Repair older incomplete emergency excerpts without duplicating stories.
            old = indexed[key]
            if newer_rss_brief(old, story):
                for field in ("title", "summary", "bot_summary", "published_at", "published_at_site", "category"):
                    old[field] = story[field]
                fresh += 1
            elif HONORIFIC.search(old.get("summary") or ""):
                old.update(summary=story["summary"], bot_summary=story["summary"])
                fresh += 1
            elif old.get("source_type") == "newsdata" and old.get("summary") != story["summary"]:
                # A refreshed article excerpt must not erase a separately
                # licensed, credited image previously attached to this URL.
                if (old.get("image_source") == "article-source"
                    and valid_url(old.get("image_url"))
                    and str(old.get("image_license") or "").lower() in {"cc0", "pdm", "licensed", "rights-owned"}
                    and str(old.get("image_credit") or "").strip()):
                    for field in ("image_url", "image_source", "image_license", "image_credit", "image_source_url"):
                        story[field] = old.get(field)
                story.update(id=old["id"], url=old["url"])
                indexed[key] = story
                fresh += 1
            continue
        indexed[key] = story
        fresh += 1

    result = sorted(
        indexed.values(),
        key=lambda x: parse_date(x.get("published_at") or x.get("published_at_site")) or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )[:MAX_STORIES]
    return result, fresh


def mobile_reviewed_story(row, now):
    """Validate phone-exported records again before any public exposure."""
    if not isinstance(row, dict):
        return None
    if row.get("status") != "published" or row.get("public_source") is not True:
        return None
    if not row.get("approved_at") or str(row.get("fact_check_status") or "").lower() not in {"passed", "verified", "approved", "reviewed"}:
        return None
    url = str(row.get("url") or "")
    if not valid_url(url) or source_withheld(url):
        return None
    try:
        story_id = int(row.get("canonical_public_id") or row.get("phone_public_id") or row.get("id"))
    except (TypeError, ValueError):
        return None
    if not 0 < story_id < 2**53:
        return None
    title = clean_text(row.get("title"))
    source = clean_text(row.get("source_name"))
    summary = clean_text(row.get("bot_summary") or row.get("summary"))
    published = parse_date(row.get("published_at") or row.get("published_at_site"))
    if not (title and source and 1 <= len(title) <= 500 and 1 <= len(summary) <= 6000 and published):
        return None
    if published > now + timedelta(minutes=30):
        return None
    stamp = published.isoformat()
    body = source_text(row.get("bot_article") or row.get("article") or "", paragraphs=True)
    licensed_image = bool(row.get("image_url") and row.get("image_credit") and
                          str(row.get("image_license") or "").lower() in {"cc0", "pdm", "licensed", "rights-owned"})
    return {
        **{key:row[key] for key in ("phone_public_id","canonical_public_id","editorial_featured","editorial_featured_at") if key in row},
        "id": story_id,
        "title": title,
        "url": url,
        "source_name": source[:90],
        "source_type": str(row.get("source_type") or "rss")[:30],
        "published_at": str(row.get("published_at") or stamp),
        "published_at_site": stamp,
        "summary": summary,
        "bot_summary": summary,
        "bot_article": body,
        "category": normalize_category(row.get("category") or "india", title, summary),
        "image_url": row.get("image_url") if licensed_image else None,
        "image_license": row.get("image_license") if licensed_image else None,
        "image_credit": row.get("image_credit") if licensed_image else None,
        "public_source": True,
        "status": "published",
    }


def merge_mobile_reviewed(current, incoming, now):
    """Merge verified phone exports without deleting or renumbering public stories."""
    from app.live_publication import publication_key
    indexed = {publication_key(row): dict(row) for row in current
               if isinstance(row, dict) and valid_url(row.get("url"))}
    identities = {str(row.get("id")): key for key, row in indexed.items()}
    changed = 0
    for raw in incoming:
        story = mobile_reviewed_story(raw, now)
        if story is None:
            continue
        key = publication_key(story)
        if key in indexed:
            # Keep the canonical public identity while publishing reviewed edits.
            # A summary-only export must not erase an existing full manuscript.
            previous = indexed[key]
            if previous.get("bot_article") and not story.get("bot_article"):
                continue
            story["id"] = previous["id"]
            if previous != story:
                indexed[key] = story
                changed += 1
            continue
        if identities.get(str(story["id"]), key) != key:
            log.warning("Mobile feed ID conflict; skipping story %s", story["id"])
            continue
        indexed[key] = story
        changed += 1
        identities[str(story["id"])] = key
    featured=max((row for row in indexed.values() if row.get("editorial_featured")),key=lambda row:str(row.get("editorial_featured_at") or ""),default=None)
    for row in indexed.values():
        if row is not featured:row.pop("editorial_featured",None);row.pop("editorial_featured_at",None)
    result = sorted(indexed.values(),
                    key=lambda row: (bool(row.get("editorial_featured")),str(row.get("editorial_featured_at") or ""),parse_date(row.get("published_at_site") or row.get("published_at"))
                    or datetime.min.replace(tzinfo=timezone.utc)),
                    reverse=True)[:MAX_STORIES]
    return result, changed


def load_mobile_reviewed(path=MOBILE_REVIEWED):
    if not path.exists():
        return []
    try:
        if path.stat().st_size > 2_000_000:
            raise ValueError("Mobile reviewed feed too large")
        rows = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(rows, list) or len(rows) > 1000:
            raise ValueError("Invalid reviewed feed format")
        return rows
    except (ValueError, OSError) as exc:
        raise RuntimeError("Invalid reviewed feed; existing snapshot preserved") from exc

def published_hindi_briefs(path):
    """Retain public Hindi links alongside the main feed on archive refresh."""
    from app.source_http import public_http_url
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(rows, list):
        return []
    result = []
    for row in rows:
        if not isinstance(row, dict) or row.get("category") != "hindi":
            continue
        if row.get("public_source") is not True or row.get("status") != "published" or row.get("source_type") != "rss":
            continue
        url = row.get("url")
        if not isinstance(url, str) or not valid_url(url) or not public_http_url(url):
            continue
        expected = 1_000_000_000_000 + int(hashlib.sha256(url.encode("utf-8")).hexdigest()[:11], 16)
        if row.get("id") == expected and row.get("title") and row.get("summary"):
            result.append(row)
    return result


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sources = load_sources()
    now = datetime.now(timezone.utc)
    collected = []
    responded = 0
    productive = 0
    failed = []
    # Only providers whose APIs/feed metadata are explicitly enabled.
    # Private sites and Telegram scraping are intentionally excluded.
    for source_type in ("newsdata", "rss"):
        for source in sources.get(source_type, []):
            if not source.get("enabled", True) or source.get("public_source") is not True:
                continue
            try:
                if source_type == "rss":
                    items = collect_rss_candidates(source, now)
                    limit = rss_limit(source)
                else:
                    items = collect_newsdata(source)
                    limit = len(items)
                stories = select_stories(items, now, public_story, limit)
                collected.extend(stories)
                responded += 1
                productive += bool(stories)
                log.info("%s: candidates=%s eligible=%s", source.get("name"), len(items), len(stories))
            except Exception as exc:
                failed.append(str(source.get("name") or source_type))
                log.warning("Feed source unavailable: %s (%s)", source.get("name"), type(exc).__name__)

    current = []
    if OUTPUT.exists():
        try:
            value = json.loads(OUTPUT.read_text(encoding="utf-8"))
            if isinstance(value, list):
                current = value
        except (OSError, ValueError) as exc:
            log.warning("Ignoring corrupt local snapshot (%s)", type(exc).__name__)

    allowed = without_withheld_stories(current)
    removed = len(current) - len(allowed)
    current = allowed
    mobile = load_mobile_reviewed()
    if not responded and not any(mobile_reviewed_story(row, now) for row in mobile):
        if not removed:
            log.error("All offline feed sources failed; preserving last published snapshot")
            raise SystemExit(1)
        # Apply the explicit withdrawal and retain every other saved story.
        result, fresh = current, 0
    else:
        result, fresh = merge_stories(current, collected, now)
        result, mobile_changes = merge_mobile_reviewed(result, mobile, now)
        fresh += mobile_changes
    if removed:
        log.info("Removed %d editorially withheld stories from the public snapshot", removed)
    retain_public_records(published_hindi_briefs(OUTPUT.with_name("hindi-news.json")) + current + result)
    newest = max((stamp for row in result if (stamp := parse_date(row.get("published_at")))), default=None)
    age_minutes = max(0, int((now - newest).total_seconds() / 60)) if newest else None
    log.info("Feed freshness: newest=%s age_minutes=%s; responded=%s with_eligible=%s failed=%s",
             newest, age_minutes, responded, productive, len(failed))
    report_path = os.getenv("GITHUB_STEP_SUMMARY")
    if report_path:
        with open(report_path, "a", encoding="utf-8") as report:
            report.write(f"\n### Public feed freshness\nSources responding: {responded}; with eligible stories: {productive}; failed sources: {len(failed)}; new/updated stories: {fresh}.\n\nNewest source story: {newest.isoformat() if newest else 'none'}; age: {age_minutes} minutes.\n")
    if age_minutes is None or age_minutes > 180:
        log.warning("No source story within the last three hours; check provider delay and source availability")
        if os.getenv("GITHUB_ACTIONS"):
            print("::warning::Public feed is stale: no eligible source story within the last three hours.")
    # Apply editorial recategorization even when the source offers no fresh item.
    changed_categories = any(
        isinstance(row, dict)
        and normalize_category(row.get("category"), row.get("title"), row.get("summary") or row.get("bot_summary")) != str(row.get("category") or "india").strip().lower()
        for row in current
    )
    if fresh == 0 and not changed_categories and not removed:
        log.info("No newly eligible stories or editorial changes; public snapshot unchanged")
        return

    from app.news_numbers import news_number, number_index
    number_index(result)
    for row in result: row['news_number'] = news_number(row)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    log.info("Published %s new source-linked articles to emergency snapshot (%s retained)", fresh, len(result))


if __name__ == "__main__":
    main()
