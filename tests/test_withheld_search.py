"""Exercise editorial withdrawals across all public search inputs."""

import hashlib
import json
from pathlib import Path
from sqlite3 import OperationalError
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from api import index as api
from app import live_publication, public_archive
from app.news_numbers import news_number
from app.news_search import matching


def report(item_id, subject):
    return {
        "id": item_id, "title": f"Budget report {subject}", "url": f"https://example.org/news/{item_id}",
        "source_name": "Fixture journal", "source_type": "rss", "category": "india",
        "published_at": "2026-10-01T10:00:00Z", "public_source": True, "status": "published",
        "summary": "A source-linked budget report.",
    }


class WithheldSearchTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.withheld = [report(1001, "held in archive"), report(1002, "held in current feed")]
        self.allowed = [report(1003, "available in archive"), report(1004, "available in current feed")]
        path = Path(directory.name) / "withheld.json"
        path.write_text(json.dumps([
            hashlib.sha256(row["url"].encode()).hexdigest() for row in self.withheld
        ]), encoding="utf-8")
        self.enterContext(patch.object(live_publication, "_WITHHELD_PATH", path))
        self.enterContext(patch.object(public_archive, "_load", return_value=(self.withheld[0], self.allowed[0])))
        self.enterContext(patch.object(api, "_hindi_rows", return_value=[]))
        self.enterContext(patch.object(api, "_official_exam_rows", return_value=[]))
        snapshot = [self.withheld[1], self.allowed[1]]
        self.enterContext(patch.object(api, "_snapshot_rows", side_effect=lambda category, query: matching(snapshot, query)))
        self.client = api.app.test_client()

    def assert_search_results(self):
        first = self.client.get("/api/search?q=budget&limit=1")
        second = self.client.get("/api/search?q=budget&limit=1&offset=1")
        for response in (first, second):
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["X-Search-Total"], "2")
            self.assertEqual(len(response.json), 1)
        self.assertEqual({first.json[0]["id"], second.json[0]["id"]}, {1003, 1004})

    def test_sqlite_outage_filters_saved_search_and_numeric_lookup(self):
        with patch.object(api, "hosted_enabled", return_value=False), \
             patch.object(api, "db", side_effect=OperationalError("Fixture database locked")):
            self.assert_search_results()
            response = self.client.get("/api/search", query_string={"q": news_number(self.withheld[0])})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["X-Search-Total"], "0")
            self.assertEqual(response.json, [])

    def test_healthy_database_results_are_filtered_before_pagination(self):
        database = Mock()
        database.search_public.return_value = [self.withheld[1], self.allowed[1]]
        database.archive_overrides.return_value = []
        with patch.object(api, "hosted_enabled", return_value=False), patch.object(api, "db", return_value=database):
            self.assert_search_results()

    def test_hosted_overlay_cannot_reintroduce_withheld_search_results(self):
        with patch.object(api, "hosted_enabled", return_value=True), \
             patch.object(api, "db", return_value=Mock()), \
             patch("app.hosted_publication.overlay", return_value=self.withheld + self.allowed):
            self.assert_search_results()


if __name__ == "__main__":
    unittest.main()
