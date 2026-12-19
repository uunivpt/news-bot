import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from app.rss import collect_rss_candidates, parse_date, rss_limit
from app.source_http import SourceDocument
from scripts import build_hindi_feed, offline_snapshot
from scripts.check_sources import inspect_source

NOW = datetime(2026, 12, 19, 18, tzinfo=timezone.utc)
SOURCE = {"name": "Example", "url": "https://example.org/rss", "public_source": True, "max_items": 2}
TITLE = "A new timetable for the city's winter bus service"
HINDI = "भारत में नई घोषणा को लेकर बड़ी जानकारी"
SUMMARY = "The transport office published its revised timetable on Friday morning."


def entry(path, date, title=TITLE, summary=SUMMARY):
    return (f"<item><title>{title}</title><link>https://example.org/{path}</link>"
            f"<pubDate>{date}</pubDate><description>{summary}</description></item>")


def feed(*entries):
    xml = '<rss version="2.0"><channel><title>Example</title>' + ''.join(entries) + '</channel></rss>'
    return patch("app.rss.fetch_source", return_value=SourceDocument(
        SOURCE["url"], xml.encode(), "application/rss+xml"))


class PublicRSSSelectionTests(unittest.TestCase):
    def test_newest_distinct_eligible_stories_win_after_filtering(self):
        with feed(entry("older", "2026-12-19T10:00:00Z"),
                  entry("bad", "not a date"),
                  entry("too-soon", "2026-12-19T18:31:00Z"),
                  entry("short", "2026-12-19T18:00:00Z", summary="Too short"),
                  entry("a#other", "2026-12-19T17:00:00Z"),
                  entry("b", "2026-12-19T16:00:00Z"),
                  entry("a", "Sat, 19 Dec 2026 23:00:00 +0530")) as fetch:
            items = collect_rss_candidates(SOURCE, NOW)
            stories = offline_snapshot.select_stories(items, NOW, offline_snapshot.public_story, 2)
        fetch.assert_called_once()
        self.assertEqual([s["url"] for s in stories], ["https://example.org/a", "https://example.org/b"])
        self.assertEqual(stories[0]["published_at"], "2026-12-19T17:30:00+00:00")

    def test_bounded_pool_includes_late_entries_and_preserves_tie_order(self):
        with feed(*(entry(n, "2026-12-19T09:00:00Z") for n in range(205)),
                  entry("newest", "2026-12-19T18:00:00Z")):
            items = collect_rss_candidates(SOURCE, NOW)
        self.assertEqual(len(items), 200)
        self.assertEqual([i.url.split("/")[-1] for i in items[:3]], ["newest", "0", "1"])
        self.assertEqual(rss_limit({"max_items": 700}), 200)
        self.assertIsNone(parse_date("0001-01-01T00:00:00+05:30"))

    def test_diagnostics_use_each_publication_window_and_ignore_future_outliers(self):
        with feed(entry("future", "2026-12-21T17:00:00Z", HINDI),
                  entry("older", "2026-12-17T10:00:00Z", HINDI)):
            main = inspect_source(SOURCE, NOW)
            hindi = inspect_source(SOURCE, NOW, "hindi_rss")
        self.assertEqual((main["status"], main["eligible"]), ("stale", 0))
        self.assertEqual((hindi["status"], hindi["eligible"], hindi["future_items"]), ("available", 1, 1))
        self.assertEqual(hindi["latest_eligible_at"], "2026-12-17T10:00:00+00:00")

    def test_diagnostics_distinguish_empty_and_rejected(self):
        for data, status in [
            ([], "empty"), ([entry("a", "bad date")], "undated"),
            ([entry("a", "2026-12-20T18:00:00Z")], "future-dated"),
            ([entry("a", NOW.isoformat(), summary="Short")], "ineligible"),
        ]:
            with self.subTest(status=status), feed(*data):
                self.assertEqual(inspect_source(SOURCE, NOW)["status"], status)

    def test_hindi_filters_before_limit_and_keeps_last_good_file(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(
            build_hindi_feed, "OUT", Path(temp) / "hi.json"
        ) as out, patch.object(build_hindi_feed, "load_sources", return_value={
            "hindi_rss": [dict(SOURCE, max_items=1)]
        }), patch.object(build_hindi_feed, "datetime") as clock:
            clock.now.return_value = NOW
            with feed(entry("en", NOW.isoformat()), entry("hi", "2026-12-19T17:00:00Z", HINDI)):
                build_hindi_feed.main()
            saved = out.read_bytes()
            self.assertEqual([r["title"] for r in json.loads(saved)], [HINDI])
            with feed():
                build_hindi_feed.main()
            self.assertEqual(out.read_bytes(), saved)

    def test_main_reports_empty_sources_and_requires_boolean_permission(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(
            offline_snapshot, "OUTPUT", Path(temp) / "news.json"
        ) as out, patch.object(offline_snapshot, "load_sources", return_value={
            "rss": [SOURCE, dict(SOURCE, public_source="false")]
        }), patch.object(offline_snapshot, "load_mobile_reviewed", return_value=[]), patch.object(
            offline_snapshot, "retain_public_records"
        ), patch.dict(os.environ, GITHUB_STEP_SUMMARY=str(Path(temp) / "report")), feed() as fetch:
            offline_snapshot.main()
            fetch.assert_called_once()
            self.assertFalse(out.exists())
            self.assertIn("Sources responding: 1; with eligible stories: 0", (Path(temp) / "report").read_text())
