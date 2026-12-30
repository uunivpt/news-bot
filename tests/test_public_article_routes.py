"""Regression coverage for the offline release route checks."""

import unittest
from unittest.mock import Mock

from flask import Response
from app.news_numbers import news_number
from app.seo_indexing import SITE_ORIGIN
from scripts.check_public_article_routes import article_sample, sitemap_omissions, spread, verify_article, verify_redirect

URL = SITE_ORIGIN + "/india/123456789012"


def page(canonical=URL, *, status=200, robots="index,follow"):
    return Response(
        f'<html><head><link rel="canonical" href="{canonical}">'
        f'<meta name="robots" content="{robots}"></head></html>',
        status=status,
    )


class PublicArticleRouteTests(unittest.TestCase):
    def test_sample_covers_both_ends_of_the_sitemap(self):
        self.assertEqual(spread(list(range(20)), 4), [0, 6, 12, 19])

    def test_new_feed_links_join_the_sample_without_replacing_historical_coverage(self):
        paths = [f"{SITE_ORIGIN}/india/{number}" for number in range(40)]
        desks = {"india": paths}
        original, _ = article_sample(desks, set())
        selected, new_count = article_sample(desks, {"3", "9", "100"})
        self.assertEqual(selected[:2], [paths[3], paths[9]])
        self.assertEqual(new_count, 2)
        self.assertTrue(set(original).issubset(selected))
        self.assertEqual(len(set(selected)), len(selected))

    def test_new_feed_sample_is_bounded_and_does_not_duplicate_regular_sample(self):
        urls = [f"{SITE_ORIGIN}/india/{number}" for number in range(40)]
        sample, count = article_sample({"india": urls}, {str(number) for number in range(40)})
        self.assertEqual(len(sample), 8)
        self.assertEqual(count, 8)

    def test_omissions_distinguish_policy_alias_and_existing_source(self):
        ordinary = {"id": 10, "title": "Fixture report", "summary": "Fixture text",
                    "url": "https://example.org/news/10", "published_at": "2026-10-01T08:00:00Z",
                    "public_source": True, "status": "published"}
        rows = [ordinary, dict(ordinary, id=11), dict(ordinary, id=12, published_at="invalid"),
                dict(ordinary, id=13, url="https://example.org/withheld"), dict(ordinary, id=14),
                dict(ordinary, id=15, url="https://example.org/another")]
        numbers = [news_number(row) for row in rows]
        indexed = {numbers[0]: f"{SITE_ORIGIN}/india/{numbers[0]}"}
        result = sitemap_omissions(
            dict(zip(numbers, rows)), indexed,
            resolve=lambda number: ordinary if number == numbers[1] else None,
            project=dict,
            withheld=lambda url: url.endswith("/withheld"),
            indexed_sources={ordinary["url"]},
        )
        self.assertEqual(result, {
            "Redirects to a canonical archive story": [numbers[1]],
            "Missing or invalid publication date": [numbers[2]],
            "Source withheld": [numbers[3]],
            "Source URL is already represented": [numbers[4]],
            "No matching entry in the generated sitemap": [numbers[5]],
        })

    def test_sitemap_location_must_be_the_actual_canonical(self):
        client = Mock()
        client.get.return_value = page()
        verify_article(client, URL)
        client.get.assert_called_once_with("/india/123456789012", follow_redirects=False)
        client.get.return_value = page(SITE_ORIGIN + "/world/123456789012")
        with self.assertRaisesRegex(ValueError, "different canonical"):
            verify_article(client, URL)

    def test_redirect_and_noindex_cannot_pass_as_indexable_articles(self):
        client = Mock()
        client.get.return_value = page(status=301)
        with self.assertRaisesRegex(ValueError, "expected 200"):
            verify_article(client, URL)
        client.get.return_value = page(robots="noindex,follow")
        with self.assertRaisesRegex(ValueError, "marked noindex"):
            verify_article(client, URL)

    def test_alias_must_redirect_directly_to_the_sitemap_url(self):
        client = Mock()
        client.get.return_value = Response(status=301, headers={"Location": URL})
        verify_redirect(client, "/india/101-old-title", URL)
        client.get.return_value = Response(status=301, headers={"Location": SITE_ORIGIN + "/india/102"})
        with self.assertRaisesRegex(ValueError, "redirect directly"):
            verify_redirect(client, "/india/101-old-title", URL)


if __name__ == "__main__":
    unittest.main()
