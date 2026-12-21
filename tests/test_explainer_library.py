import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from bs4 import BeautifulSoup

from scripts.build_explainers import INDEX, ORIGIN, PUBLIC, load_catalog, path, read_guide


class ExplainerLibraryTests(unittest.TestCase):
    def test_index_links_and_reader_content_match(self):
        catalog = load_catalog()
        urls = {path(item) for item in catalog}
        index = BeautifulSoup((PUBLIC / INDEX[1:]).read_text(), "html.parser")
        index_links = {a["href"] for a in index.select('a[href^="/explainers/"]')}
        self.assertEqual({link.split("#")[0] for link in index_links}, urls)
        self.assertEqual({link for link in index_links if link.endswith("#challenge")},
                         {url + "#challenge" for url in urls})
        listing = json.loads(index.select_one('script[type="application/ld+json"]').string)["mainEntity"]
        self.assertEqual(listing["numberOfItems"], len(urls))
        self.assertEqual({item["url"] for item in listing["itemListElement"]}, {ORIGIN + u for u in urls})
        for anchor in ("house", "vote", "court", "city"):
            self.assertIsNotNone(index.find(id=anchor))
        for guide in catalog:
            with self.subTest(slug=guide["slug"]):
                page = BeautifulSoup((PUBLIC / path(guide)[1:]).read_text(), "html.parser")
                self.assertIn(page.select_one("#challenge")["data-next"], index_links)
                self.assertEqual(page.h1.get_text(), guide["title"])
                self.assertTrue(page.select_one('meta[name="robots"]')["content"].startswith("index,follow"))
                self.assertTrue(page.select_one('a[href="/explainers.html"]'))
                schema = json.loads(page.select_one('script[type="application/ld+json"]').string)
                self.assertEqual(schema["url"], ORIGIN + path(guide))
                parts = page.select(".civics-body > section[id]")
                self.assertEqual([a["href"] for a in page.select(".civics-contents a")],
                                 ["#" + p["id"] for p in parts])
                count = sum(len(p.get_text().split()) for p in page.select(".civics-body section[id] p"))
                self.assertEqual(schema["wordCount"], count)
                self.assertGreaterEqual(count, 1200)
                self.assertLessEqual(count + len(guide["intro"].split()), 1500)
                self.assertGreaterEqual(len(parts), 4)
                self.assertTrue(page.select(".civics-reference a[href^='https://']"))
                links = {a["href"] for a in page.select('.civics-body a[href^="/explainers/"]')}
                self.assertEqual(len(links), 3)
                self.assertTrue(links <= urls - {path(guide)})

    def test_short_body_cannot_be_padded_with_a_long_intro(self):
        with TemporaryDirectory() as folder:
            draft = Path(folder) / "draft.txt"
            draft.write_text("Title\nLaw | house | constitution\n" + "word " * 1200 +
                             "".join(f"\n## Heading {i}\nShort answer." for i in range(5)))
            with self.assertRaisesRegex(ValueError, "body words"):
                read_guide(draft)
