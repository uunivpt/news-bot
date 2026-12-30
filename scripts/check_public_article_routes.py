"""Check sitemap-to-reader routes against the bundled snapshot, without network access."""

from collections import defaultdict
import os
from urllib.parse import urlsplit
from unittest.mock import patch
from xml.etree import ElementTree as ET

from bs4 import BeautifulSoup

from app.news_numbers import news_number
from app.seo_indexing import SITE_ORIGIN, web_index_exclusion


def spread(items, limit):
    """Include the newest and oldest items, with even coverage between them."""
    if len(items) <= limit:
        return items
    return [items[index * (len(items) - 1) // (limit - 1)] for index in range(limit)]


def site_path(url):
    parts = urlsplit(url)
    if parts.scheme + "://" + parts.netloc != SITE_ORIGIN or not parts.path.startswith("/") or parts.query or parts.fragment:
        raise ValueError(f"Sitemap URL is not a canonical PoliticsHub path: {url}")
    return parts.path


def sitemap_locations(client, path):
    response = client.get(path)
    if response.status_code != 200:
        raise ValueError(f"{path} returned HTTP {response.status_code}")
    try:
        return [element.text for element in ET.fromstring(response.data).findall("./*/{*}loc")
                if element.text]
    except ET.ParseError as error:
        raise ValueError(f"{path} returned invalid sitemap XML") from error


def verify_article(client, url):
    path = site_path(url)
    response = client.get(path, follow_redirects=False)
    if response.status_code != 200:
        raise ValueError(f"Sitemap article {path} returned HTTP {response.status_code}; expected 200")
    head = BeautifulSoup(response.data, "html.parser").head
    if head is None:
        raise ValueError(f"Sitemap article {path} has no HTML head")
    canonicals = [tag.get("href") for tag in head.select('link[rel="canonical"]')]
    if canonicals != [url]:
        raise ValueError(f"Sitemap article {path} declares a different canonical")
    directives = [response.headers.get("X-Robots-Tag", "")]
    directives.extend(tag.get("content", "") for tag in head.select('meta[name="robots"]'))
    if any("noindex" in value.lower() for value in directives):
        raise ValueError(f"Sitemap article {path} is marked noindex")


def verify_redirect(client, alias, url):
    response = client.get(alias, follow_redirects=False)
    if response.status_code != 301 or response.headers.get("Location") != url:
        raise ValueError(f"Archive alias {alias} fails to redirect directly to {site_path(url)}")


def article_sample(by_desk, new_numbers):
    """Keep historical coverage and add up to eight new sitemap URLs per desk."""
    sample = set()
    priority = set()
    for urls in by_desk.values():
        fresh = [url for url in urls if url.rsplit("/", 1)[-1] in new_numbers]
        priority.update(spread(fresh, 8))
        sample.update(spread(urls, 8))
    # A title may be in both samples. Check that URL once, with priority first.
    selected = sorted(priority) + sorted(sample - priority)
    return selected, sum(url.rsplit("/", 1)[-1] in new_numbers for url in selected)


def sitemap_omissions(new_stories, indexed, *, resolve, project, withheld, indexed_sources):
    """Group omitted public feed identities by a verified reason."""
    reasons = defaultdict(list)
    for number, story in sorted(new_stories.items()):
        if number in indexed:
            continue
        if withheld(story.get("url")):
            reason = "Source withheld"
        else:
            archived = resolve(number)
            if archived and news_number(archived) != number:
                reason = ("Redirects to a canonical archive story" if news_number(archived) in indexed
                          else "Redirects to a story absent from the web sitemap")
            else:
                row = project(archived or story)
                reason = web_index_exclusion(row)
                if reason is None:
                    reason = ("Source URL is already represented" if str(row.get("url") or "").strip() in indexed_sources
                              else "No matching entry in the generated sitemap")
        reasons[reason].append(number)
    return dict(reasons)


def verify_routes(new_stories=None):
    new_stories = new_stories or {}
    from api import index as api

    environment = {"DATABASE_URL": "", "DATABASE_3URL": "", "VERCEL": "",
                   "POLITICSHUB_GITHUB_FEED_ONLY": "1"}
    with (
        patch.dict(os.environ, environment),
        patch.object(api, "db", side_effect=api.DatabaseUnavailable("Offline article route check")),
        patch.object(api, "hosted_enabled", return_value=False),
        patch.object(api, "_proxy_public", return_value=None),
        patch.object(api, "remote_rows", side_effect=AssertionError("Unexpected upstream feed request")),
        patch.object(api, "_hindi_feed_cache", {"until": 0.0, "payload": []}),
        patch("app.live_publication.enabled", return_value=False),
    ):
        client = api.app.test_client()
        children = [site_path(url) for url in sitemap_locations(client, "/sitemap.xml")
                    if url.startswith(SITE_ORIGIN + "/news-sitemap")]
        if not children:
            raise ValueError("Sitemap index has no article sitemap")
        by_desk = {}
        for child in (children if new_stories else spread(children, 2)):
            for url in sitemap_locations(client, child):
                path = site_path(url)
                by_desk.setdefault(path.split("/")[1], []).append(url)
        if not by_desk:
            raise ValueError("Article sitemap has no canonical URLs to check")

        sampled, new_articles = article_sample(by_desk, new_stories)
        for url in sampled:
            verify_article(client, url)

        indexed = {site_path(url).rsplit("/", 1)[-1]: url
                   for urls in by_desk.values() for url in urls}
        candidates = []
        indexed_sources = {row["url"].strip() for number, row in new_stories.items() if number in indexed}
        for row in api.public_archive._load():
            legacy = row.get("legacy_ids")
            if not legacy and not new_stories:
                continue
            canonical = indexed.get(news_number(row))
            if not canonical:
                continue
            if new_stories:
                indexed_sources.add(str(row.get("url") or "").strip())
            if legacy:
                candidates.append((legacy[0], canonical))
        redirects = 0
        for alias, url in spread(candidates, 6):
            verify_article(client, url)
            desk = site_path(url).split("/")[1]
            verify_redirect(client, f"/{desk}/{alias}-archived-headline", url)
            old_number = news_number({"id": alias})
            verify_redirect(client, f"/{desk}/{old_number}", url)
            redirects += 2
        from app.live_publication import source_withheld
        omissions = sitemap_omissions(new_stories, indexed, resolve=api.public_archive.by_id,
                                      project=api._discovery_row, withheld=source_withheld,
                                      indexed_sources=indexed_sources)
        return len(sampled), redirects, new_articles, omissions
