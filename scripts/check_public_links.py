"""Verify that the bundled public feeds resolve to unambiguous story identities."""

import argparse
import gzip
import json
import os
from pathlib import Path
import subprocess

from app.live_publication import publication_key
from app.news_numbers import news_number

ARCHIVE = "app/data/public-archive.json.gz"
ROLLING_FEEDS = (
    "public/news-data.json",
    "public/hindi-news.json",
    "app/data/official-exams.json",
    "public/exam-notices.json",
)
FEEDS = (ARCHIVE, *ROLLING_FEEDS)
MAX_BROWSER_ID = (1 << 53) - 1


def checked_id(value, location):
    if type(value) is not int or not 0 < value <= MAX_BROWSER_ID:
        raise ValueError(f"{location} has an invalid public story ID")
    return value


def read_rows(root, filename):
    opener = gzip.open if filename.endswith(".gz") else open
    with opener(root / filename, "rt", encoding="utf-8") as stream:
        return unpack_rows(json.load(stream), filename)


def unpack_rows(rows, filename):
    if filename.endswith(("official-exams.json", "exam-notices.json")) and isinstance(rows, dict):
        rows = rows.get("items")
    if not isinstance(rows, list):
        raise ValueError(f"{filename} must contain a list of public stories")
    return rows


def verify_links(root):
    """Check raw IDs, public numbers and archive aliases in one URL namespace."""
    stories, aliases = {}, {}
    total = 0
    for filename in FEEDS:
        for index, row in enumerate(read_rows(root, filename), 1):
            location = f"{filename} row {index}"
            if not isinstance(row, dict) or not isinstance(row.get("url"), str) or not row["url"].strip():
                raise ValueError(f"{location} must have a source URL")
            story_id = checked_id(row.get("id"), location)
            number = news_number(row)
            if "news_number" in row and row["news_number"] != number:
                raise ValueError(f"{location} has a stale news number for story {story_id}")
            key = publication_key(row)
            if story_id in stories and stories[story_id][0] != key:
                raise ValueError(f"Story ID {story_id} has different sources in {stories[story_id][1]} and {location}")
            stories.setdefault(story_id, (key, location, number))
            total += 1
            if filename != ARCHIVE:
                continue
            legacy_ids = row.get("legacy_ids", [])
            if not isinstance(legacy_ids, list):
                raise ValueError(f"{location} has invalid archive aliases")
            for value in legacy_ids:
                alias = checked_id(value, location)
                if alias == story_id or (alias in aliases and aliases[alias] != story_id):
                    raise ValueError(f"Archive alias {alias} has an ambiguous destination at {location}")
                aliases[alias] = story_id

    claimed = {}

    def claim(token, target):
        existing = claimed.setdefault(str(token), target)
        if existing != target:
            raise ValueError(f"Public URL identity {token} resolves to both story {existing} and {target}")

    for story_id, (key, location, number) in stories.items():
        target = aliases.get(story_id, story_id)
        if target != story_id and (location.startswith(ARCHIVE + " ") or stories[target][0] != key):
            raise ValueError(f"Archive alias {story_id} conflicts with a current story in {location}")
        claim(story_id, target)
        claim(number, target)
    for alias, target in aliases.items():
        claim(alias, target)
        claim(news_number({"id": alias}), target)
    return total, len(claimed)


def new_feed_stories(root, previous_ref):
    """Return public numbers for identities newly present in the rolling feeds."""
    def git(*arguments):
        return subprocess.check_output(["git", *arguments], cwd=root, text=True)

    previous = git("rev-parse", "--verify", "--end-of-options", previous_ref + "^{commit}").strip()
    old_ids = set()
    for filename in ROLLING_FEEDS:
        rows = unpack_rows(json.loads(git("show", f"{previous}:{filename}")), filename)
        old_ids.update(row["id"] for row in rows)
    new = {}
    for filename in ROLLING_FEEDS:
        for row in read_rows(root, filename):
            if row["id"] not in old_ids:
                new.setdefault(news_number(row), row)
    return new


def report_new_stories(total, sampled, omissions):
    missing = sum(map(len, omissions.values()))
    lines = ["### New feed stories in the offline web sitemap",
             f"{total - missing} of {total} new feed identities appear in the sitemap. "
             f"Checked {sampled} of those article routes."]
    for reason, numbers in sorted(omissions.items()):
        examples = ", ".join(numbers[:5])
        lines.append(f"- {reason} ({len(numbers)}). Example public numbers {examples}.")
    return "\n".join(lines)


def main():
    from scripts.check_public_article_routes import verify_routes

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous-ref", help="Compare rolling feeds with this local Git commit")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        rows, identities = verify_links(root)
        new_stories = new_feed_stories(root, args.previous_ref) if args.previous_ref else {}
        articles, redirects, new_articles, omissions = verify_routes(new_stories)
    except (OSError, ValueError, EOFError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Public link check failed: {error}") from None
    print(f"Validated {rows:,} feed and archive rows across {identities:,} public URL identities.")
    print(f"Checked {articles} canonical article responses and {redirects} archive redirects offline.")
    if args.previous_ref:
        report = report_new_stories(len(new_stories), new_articles, omissions)
        print(report)
        if summary_path := os.getenv("GITHUB_STEP_SUMMARY"):
            with open(summary_path, "a", encoding="utf-8") as summary:
                summary.write("\n" + report + "\n")


if __name__ == "__main__":
    main()
