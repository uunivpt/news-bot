import unittest
from unittest.mock import patch
from bs4 import BeautifulSoup

from api import index
from app import commons_photos as photos


class EditionPhotos(unittest.TestCase):
    def test_reviewed_photos_have_complete_rights(self):
        import json
        catalog = json.loads(photos.REVIEWED.read_text())
        for name, item in catalog.items():
            with self.subTest(name=name):
                self.assertTrue(photos.valid_photo(item))
        self.assertFalse(photos.valid_photo(dict(catalog["Narendra Modi"], image_license_url="https://example.org/")))

    def test_multilingual_and_ambiguous_headlines(self):
        self.assertEqual(photos.topic_for("देवेंद्र फडणवीस यांचे भाषण", "maharashtra"), "Devendra Fadnavis")
        self.assertEqual(photos.topic_for("सुप्रीम कोर्ट ने सुनाया फैसला", "hindi"), "Supreme Court of India")
        self.assertIsNone(photos.topic_for("US Supreme Court decision", "india"))
        self.assertIsNone(photos.topic_for("Amit Shah and Rahul Gandhi speak in Pune", "india"))
        self.assertIsNone(photos.topic_for("Pune to Mumbai traffic", "india"))

    def test_article_and_search_metadata_even_without_snapshot(self):
        row = dict(id=43, status="published", title="Bank of Maharashtra announces changes", category="india",
                   url="https://example.org/report", source_name="Publisher", bot_article="Local news update.")
        with patch.object(photos, "snapshot_photo_index", return_value={}), index.app.test_request_context("/"):
            item = index._publicize(row)
            doc = BeautifulSoup(index._article_html(item), "html.parser")
            self.assertIn("wikimedia.org", item["image_url"])
            self.assertEqual(doc.select_one("figure.ahero img")["src"], item["image_url"])
            self.assertEqual(doc.select_one('[property="og:image"]')["content"], item["image_url"])
            self.assertNotIn("image_url", row)
            empty = dict(row, title="Committee reviews new local proposal")
            self.assertFalse(index._publicize(empty)["image_url"])
            self.assertNotIn("class='ahero'", index._article_html(empty))
