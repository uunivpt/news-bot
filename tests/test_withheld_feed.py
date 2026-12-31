"""Ensure editorial withdrawals survive public feed rebuilds and provider outages."""

import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import build_hindi_feed as hindi
from scripts import offline_snapshot as english

WITHHELD = "https://example.org/news/withheld"
KEPT = "https://example.org/news/published"


def is_withheld(url):
    return url == WITHHELD


class WithheldFeedTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "feed.json"
        self.now = datetime.now(timezone.utc)
        self.saved = [
            {"id": 1, "url": WITHHELD, "category": "india", "published_at": self.now.isoformat()},
            {"id": 2, "url": KEPT, "category": "india", "published_at": self.now.isoformat()},
        ]
        self.path.write_text(json.dumps(self.saved), encoding="utf-8")

    def test_reject_withheld_source_before_it_can_consume_feed_capacity(self):
        common = dict(url=WITHHELD, published_at=self.now.isoformat(), source_name="Fixture RSS",
                      source_type="rss", public_source=True, category="india",
                      summary="A source report explains a public decision made after discussion.")
        article = SimpleNamespace(**common, title="A valid public headline for this test")
        with patch.object(english, "source_withheld", side_effect=is_withheld):
            self.assertIsNone(english.public_story(article, self.now))
            article.url = KEPT
            self.assertIsNotNone(english.public_story(article, self.now))
        article = SimpleNamespace(**common, title="भारत में नागरिक सेवाओं पर नया निर्देश जारी")
        with patch.object(hindi, "source_withheld", side_effect=is_withheld):
            self.assertIsNone(hindi.story_from_rss(article, self.now))
            article.url = KEPT
            self.assertIsNotNone(hindi.story_from_rss(article, self.now))

    def test_remove_withdrawn_english_story_when_all_providers_are_unavailable(self):
        with (
            patch.object(english, "OUTPUT", self.path),
            patch.object(english, "load_sources", return_value={}),
            patch.object(english, "load_mobile_reviewed", return_value=[]),
            patch.object(english, "source_withheld", side_effect=is_withheld),
            patch.object(english, "retain_public_records") as archive,
            patch.dict("os.environ", {"GITHUB_STEP_SUMMARY": ""}),
        ):
            english.main()
            self.assertTrue(all(row["url"] == KEPT for row in archive.call_args.args[0]))
        rows = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual([row["id"] for row in rows], [2])
        self.assertEqual(rows[0]["published_at"], self.saved[1]["published_at"])

    def test_remove_withdrawn_hindi_story_without_a_clean_replacement(self):
        rows = [dict(row, category="hindi") for row in self.saved]
        self.path.write_text(json.dumps(rows), encoding="utf-8")
        with (
            patch.object(hindi, "OUT", self.path),
            patch.object(hindi, "load_sources", return_value={"hindi_rss": [
                {"name": "Quiet RSS", "public_source": True}]}),
            patch.object(hindi, "collect_rss_candidates", return_value=[]),
            patch.object(english, "source_withheld", side_effect=is_withheld),
        ):
            hindi.main()
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), rows[1:])


if __name__ == "__main__":
    unittest.main()
