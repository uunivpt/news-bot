"""Regression coverage for the offline release route checks."""

import unittest
from unittest.mock import Mock

from flask import Response
from app.seo_indexing import SITE_ORIGIN
from scripts.check_public_article_routes import spread, verify_article, verify_redirect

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
