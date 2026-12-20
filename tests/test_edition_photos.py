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

    def test_projected_licensed_photo_survives_article_rendering(self):
        row = dict(id=55, status="published", title="Pune prepares a new municipal budget", category="india",
                   source_name="Publisher", source_type="manual", url="https://example.org/report",
                   image_url="https://example.org/photo.jpg", image_source="article-source",
                   image_credit="Original photographer", image_license="licensed")
        with index.app.test_request_context("/"):
            item = index._publicize(row)
            self.assertEqual(item["image_url"], "/api/image/55")
            with patch.object(photos, "article_photo", side_effect=AssertionError("Unexpected substitution")):
                doc = BeautifulSoup(index._article_html(item), "html.parser")
            self.assertEqual(doc.select_one("figure.ahero img")["src"], "/api/image/55")
            self.assertIn("Original photographer", doc.select_one("figure.ahero figcaption").text)
            self.assertFalse(index._projected_photo_path(dict(item, id=56)))
            self.assertFalse(index._projected_photo_path(dict(item, status="draft")))

    def test_inflected_names_indian_courts_and_conflicting_subjects(self):
        for title, expected in (
            ("अजित पवारांकडून सूचना", "Ajit Pawar"),
            ("शरद पवारांमुळेच बदल", "Sharad Pawar"),
            ("राहुल गांधींनी मांडला प्रस्ताव", "Rahul Gandhi"),
            ("एकनाथ शिंदेंच्या भेटीनंतर नितीन गडकरींची प्रतिक्रिया", None),
            ("शरद पवारांशी रोहित पवारांची भेट", None),
            ("पवारांची नवी योजना", None),
            ("U.S. Supreme Court hears appeal", None),
            ("Madras   HC considers request", "Madras High Court"),
            ("High Court of Kerala issues directions", "Kerala High Court"),
            ("केरल हाईकोर्ट का आदेश", "Kerala High Court"),
            ("Kerala HC and Madras HC discuss filing", None),
            ("सुप्रीम कोर्टाने दिला निर्णय", "Supreme Court of India"),
            ("अमित शाहीर यांचे भाषण", None),
        ):
            with self.subTest(title=title):
                self.assertEqual(photos.topic_for(title, "india"), expected)
