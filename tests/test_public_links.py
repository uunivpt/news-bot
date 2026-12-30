import gzip
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app.news_numbers import news_number
from scripts.check_public_links import ARCHIVE, FEEDS, new_feed_stories, report_new_stories, verify_links


def story(story_id, url="https://example.org/story", **fields):
    return {"id": story_id, "url": url, **fields}


class PublicLinkTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for filename in FEEDS:
            self.write(filename, [])

    def write(self, filename, rows):
        path = self.root / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"items": rows} if filename.endswith(("official-exams.json", "exam-notices.json")) else rows
        opener = gzip.open if filename == ARCHIVE else open
        with opener(path, "wt", encoding="utf-8") as stream:
            json.dump(payload, stream)

    def test_legacy_route_keeps_resolving_after_feed_rotation(self):
        self.write(ARCHIVE, [story(20, legacy_ids=[10])])
        self.write("public/news-data.json", [story(10), story(20, news_number=news_number({"id": 20}))])
        self.assertEqual(verify_links(self.root), (3, 4))

    def test_git_baseline_detects_new_identities_across_desk_and_exam_feeds(self):
        def git(*args):
            subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

        self.write("public/news-data.json", [story(10), story(20)])
        git("init", "-q")
        git("add", ".")
        git("-c", "user.name=Fixture", "-c", "user.email=test@example.org", "commit", "-qm", "Old feeds")
        self.write("public/news-data.json", [story(10)])
        self.write("public/hindi-news.json", [story(20), story(30)])
        self.write("app/data/official-exams.json", [story(40)])
        self.write("public/exam-notices.json", [story(40)])
        self.assertEqual(set(new_feed_stories(self.root, "HEAD")),
                         {news_number({"id": number}) for number in (30, 40)})

    def test_release_report_separates_sitemap_membership_from_sampled_routes(self):
        report = report_new_stories(11, 3, {"Source withheld": ["123"]})
        self.assertIn("10 of 11 new feed identities appear in the sitemap", report)
        self.assertIn("Checked 3 of those article routes", report)
        self.assertIn("Source withheld (1). Example public numbers 123", report)

    def test_different_sources_cannot_claim_one_id_across_feeds(self):
        self.write("public/news-data.json", [story(10)])
        self.write("public/hindi-news.json", [story(10, "https://example.org/other")])
        with self.assertRaisesRegex(ValueError, "different sources"):
            verify_links(self.root)

    def test_archive_alias_cannot_shadow_new_story(self):
        self.write(ARCHIVE, [story(20, legacy_ids=[10])])
        self.write("public/hindi-news.json", [story(10, "https://example.org/other")])
        with self.assertRaisesRegex(ValueError, "alias 10 conflicts"):
            verify_links(self.root)

    def test_duplicate_archive_aliases_cannot_choose_arbitrary_destination(self):
        self.write(ARCHIVE, [story(20, legacy_ids=[10]), story(21, "https://example.org/other", legacy_ids=[10])])
        with self.assertRaisesRegex(ValueError, "ambiguous destination"):
            verify_links(self.root)

    def test_stale_exported_number_and_unsafe_raw_id_fail(self):
        for bad, message in (
            (story(10, news_number="123456789012"), "stale news number"),
            (story(2**53), "invalid public story ID"),
        ):
            with self.subTest(row=bad):
                self.write("public/news-data.json", [bad])
                with self.assertRaisesRegex(ValueError, message):
                    verify_links(self.root)

    def test_raw_and_public_numbers_share_one_route_namespace(self):
        first = story(10)
        self.write("public/news-data.json", [first])
        self.write("public/hindi-news.json", [story(int(news_number(first)), "https://example.org/other")])
        with self.assertRaisesRegex(ValueError, "resolves to both"):
            verify_links(self.root)

    def test_archive_public_number_cannot_collide_with_another_feed(self):
        self.write(ARCHIVE, [story(10)])
        self.write("public/hindi-news.json", [story(20, "https://example.org/other")])
        with patch("scripts.check_public_links.news_number", return_value="123456789012"), \
             self.assertRaisesRegex(ValueError, "resolves to both"):
            verify_links(self.root)


if __name__ == "__main__":
    unittest.main()
