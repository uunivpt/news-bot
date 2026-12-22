"""SEO contract: canonical pages, HTTP content, quality gates, sitemap XML."""
import json
import re
import unittest
from sqlite3 import OperationalError
from tempfile import TemporaryDirectory
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

from api import index as api
from app.seo_indexing import (
    SITE_ORIGIN, canonical_path, eligible_articles,
    is_indexable, news_sitemap_xml, google_news_sitemap_xml, sitemap_index_xml, static_sitemap_xml,
)


def example():
    return {
        "id": 44, "title": "India Parliament passes a significant new public services law",
        "category": "india", "status": "published", "public_source": True,
        "source_type": "newsdata", "url": "https://example.org/news/44",
        "source_name": "Source News",
        "published_at": (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(),
        "summary": "Official sources report changes to public services after discussion in Parliament. " * 2,
        "bot_summary": "Official sources report changes to public services after discussion in Parliament. " * 2,
        "bot_article": "Official sources described the parliamentary debate and changes to public services. " * 8,
    }


class SEOIndexingTests(unittest.TestCase):
    def test_paper_clipping_is_crawlable_and_only_for_indexable_stories(self):
        from io import BytesIO
        from PIL import Image
        from bs4 import BeautifulSoup
        from app.seo_indexing import clipping_url

        row = example()
        url = clipping_url(row)
        page = BeautifulSoup(api._article_html(row), "html.parser")
        image = page.select_one("img[data-paper-clip]")
        self.assertEqual(SITE_ORIGIN + image["src"], url)
        self.assertIn(row["title"], image["alt"])
        sitemap = ET.fromstring(news_sitemap_xml([row]))
        self.assertEqual(sitemap.findtext(".//{http://www.google.com/schemas/sitemap-image/1.1}loc"), url)
        client = api.app.test_client()
        with patch.object(api, "_resolve_news_id", return_value=row["id"]), \
             patch.object(api, "_public_row_by_id", return_value=row):
            response = client.get(image["src"])
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.mimetype, "image/png")
            self.assertNotIn("noindex", response.headers.get("X-Robots-Tag", ""))
            self.assertEqual(Image.open(BytesIO(response.data)).size, (1080, 1350))
            self.assertEqual(client.get(image["src"], headers={"If-None-Match": response.headers["ETag"]}).status_code, 304)
            row["status"] = "draft"
            self.assertEqual(client.get(image["src"]).status_code, 404)
            self.assertNotIn("data-paper-clip", api._article_html(row))
            self.assertNotIn(url, news_sitemap_xml([row]))

    def test_valid_source_story_and_canonical(self):
        row=example()
        self.assertTrue(is_indexable(row))
        self.assertEqual(canonical_path(row),"/india/"+__import__("app.news_numbers",fromlist=["news_number"]).news_number(row))
        xml=news_sitemap_xml([row,row])
        root=ET.fromstring(xml)
        self.assertEqual(len(list(root)),1)
        self.assertEqual(root[0][0].text,SITE_ORIGIN+canonical_path(row))

    def test_rss_brief_gets_web_discovery_without_news_promotion(self):
        original = example()
        original["source_type"] = "rss"
        original["bot_article"] = ""
        self.assertTrue(is_indexable(original))
        self.assertIn(canonical_path(original), news_sitemap_xml([original]))
        self.assertNotIn(canonical_path(original), google_news_sitemap_xml([original]))
        original["bot_article"] = example()["bot_article"]
        self.assertNotIn(canonical_path(original), google_news_sitemap_xml([original]))
        original["editorial_value"] = True
        self.assertTrue(is_indexable(original))
        original["editorial_value"] = False
        original["fact_check_status"] = "reviewed"
        self.assertTrue(is_indexable(original))

    def test_reviewed_rss_indexability_survives_public_projection(self):
        original = dict(example(), source_type="rss", fact_check_status="reviewed")
        with api.app.test_request_context("/"):
            public = api._publicize(original)
        self.assertNotIn("fact_check_status", public)
        self.assertTrue(public["seo_reviewed"])
        self.assertTrue(is_indexable(public))
        self.assertIn("max-image-preview:large", api._article_html(public))
        self.assertNotIn('noindex,follow', api._article_html(public))

        unreviewed = dict(original, fact_check_status="pending")
        with api.app.test_request_context("/"):
            public_unreviewed = api._publicize(unreviewed)
        self.assertFalse(public_unreviewed["seo_reviewed"])
        self.assertTrue(is_indexable(public_unreviewed))
        self.assertNotIn("noindex,follow", api._article_html(public_unreviewed))

    def test_excludes_thin_future_unsourced_and_telegram(self):
        row=example()
        mutations=(
            {"bot_article":"","summary":"","bot_summary":""}, {"public_source":False},
            {"source_type":"telegram"},{"url":"http://example.org/news"},
            {"title":""}, {"published_at":(datetime.now(timezone.utc)+timedelta(days=2)).isoformat()},
            {"status":"pending"},
        )
        for change in mutations:
            with self.subTest(change=change):
                self.assertFalse(is_indexable(dict(row,**change)))
        self.assertEqual(eligible_articles([dict(row,public_source=False)]),[])

    def test_plural_sitemap_alias_is_one_hop_to_canonical(self):
        config=json.loads(Path("vercel.json").read_text())
        self.assertIn({"source":"/sitemaps.xml","destination":"/sitemap.xml","permanent":True},config["redirects"])

    def test_static_sitemaps_use_only_apex_canonical(self):
        index=ET.fromstring(sitemap_index_xml())
        static=ET.fromstring(static_sitemap_xml())
        self.assertEqual(len(index),4)
        self.assertIn(SITE_ORIGIN+"/explainers-sitemap.xml", [x[0].text for x in index])
        for loc in [x[0].text for x in index]+[x[0].text for x in static]:
            self.assertTrue(loc.startswith("https://politicshub.in/"),loc)
        self.assertIn("https://politicshub.in/",[x[0].text for x in static])
        self.assertIn("https://politicshub.in/topics/",[x[0].text for x in static])
        self.assertIn("https://politicshub.in/guides/verify-political-claims.html",[x[0].text for x in static])

    def test_served_static_sitemap_matches_generator_exactly(self):
        # Vercel serves this file directly; changing only the Python generator
        # does NOT update the URLs actually seen by crawlers.
        served=Path("public/static-sitemap.xml").read_text(encoding="utf-8").strip()
        generated=static_sitemap_xml()
        self.assertEqual(served,generated)
        self.assertEqual(len(ET.fromstring(served)),14)
        self.assertNotIn(SITE_ORIGIN+"/explainers.html", [node[0].text for node in ET.fromstring(served)])

    def test_active_category_landings_are_discoverable_but_retired_desks_are_not(self):
        from app.seo_indexing import STATIC_PAGES
        locations={node[0].text for node in ET.fromstring(static_sitemap_xml())}
        for path in ("/india/", "/politics/", "/world/", "/hindi/", "/maharashtra/"):
            self.assertIn(path,STATIC_PAGES)
            self.assertIn(SITE_ORIGIN+path,locations)
        for desk in ("business","technology","sports","entertainment","science","health"):
            self.assertNotIn(SITE_ORIGIN+"/"+desk+"/",locations)

    def test_marathi_maharashtra_landing_has_source_links_and_correct_schema(self):
        page=Path("public/maharashtra/index.html").read_text(encoding="utf-8")
        self.assertIn('lang="mr"',page)
        self.assertIn('rel="canonical" href="'+SITE_ORIGIN+'/maharashtra/"',page)
        self.assertIn("TV9 मराठी",page)
        self.assertIn("ABP माझा",page)
        self.assertIn("www.tv9marathi.com/maharashtra",page)
        self.assertIn("marathi.abplive.com/news/maharashtra",page)
        self.assertIn('data-i18n="regionIntroBody"',page)
        self.assertNotIn("LocalBusiness",page)
        match=re.search(r'<script type="application/ld\+json">([\s\S]*?)</script>',page)
        self.assertIsNotNone(match)
        structured=json.loads(match.group(1))
        page_nodes=[node for node in structured["@graph"] if node["@type"]=="CollectionPage"]
        self.assertEqual(len(page_nodes),1)
        self.assertEqual(page_nodes[0]["url"],SITE_ORIGIN+"/maharashtra/")
        self.assertEqual(page_nodes[0]["inLanguage"],["mr","en"])

    def test_google_news_language_is_not_hardcoded_to_english(self):
        now=datetime.now(timezone.utc)
        english=example()
        hindi=dict(example(),id=45,url="https://example.org/news/45",category="hindi",
                   title="Latest India government minister policy news report")
        marathi=dict(example(),id=46,url="https://example.org/news/46",source_name="TV9 Marathi",
                     title="महाराष्ट्रातील आजच्या महत्त्वाच्या बातम्या शहरातील राजकीय घडामोडी")
        xml=google_news_sitemap_xml([english,hindi,marathi],now=now)
        root=ET.fromstring(xml)
        ns={"u":"http://www.sitemaps.org/schemas/sitemap/0.9",
            "n":"http://www.google.com/schemas/sitemap-news/0.9"}
        all_languages=[node.find("n:news/n:publication/n:language",ns).text
                       for node in root.findall("u:url",ns)]
        self.assertCountEqual(all_languages,["en","hi","mr"])

    def test_article_and_sitemap_fallback_on_postgres_error(self):
        from psycopg import OperationalError
        row = example()
        with patch.object(api, "db", side_effect=OperationalError("temporary outage")), \
             patch.object(api, "_snapshot_rows", return_value=[row]), \
             patch.object(api, "_archive_rows", return_value=[]), \
             patch.object(api, "_hindi_rows", return_value=[]), \
             patch.object(api, "_official_exam_rows", return_value=[]):
            self.assertEqual(len(api._published_sitemap_rows()), 1)
            with api.app.test_request_context("/"):
                found = api._public_row_by_id(row["id"])
            self.assertIsNotNone(found)
            self.assertEqual(found["id"], row["id"])

    def test_flask_html_and_status_codes(self):
        client=api.app.test_client()
        row=example()
        with patch.object(api,"_public_row_by_id",return_value=row):
            canonical=canonical_path(row)
            resp=client.get("/api/seo-article"+canonical)
            self.assertEqual(resp.status_code,200,resp.data[:300])
            self.assertIn("<h1>",resp.get_data(as_text=True))
            self.assertIn('rel="canonical" href="'+SITE_ORIGIN+canonical+'"',resp.get_data(as_text=True))
            self.assertIn('"@type": "NewsArticle"',resp.get_data(as_text=True))
            self.assertNotIn('name="robots" content="noindex',resp.get_data(as_text=True))
            resp2=client.get("/api/seo-article/india/44-incorrect-slug")
            self.assertEqual(resp2.status_code,301)
            self.assertEqual(resp2.headers["Location"],SITE_ORIGIN+canonical)
        with patch.object(api,"_public_row_by_id",return_value=dict(row,bot_article="short",public_source=False)):
            noindex=client.get("/api/seo-article"+canonical)
            self.assertIn('noindex,follow',noindex.get_data(as_text=True))
            self.assertNotIn("pagead2.googlesyndication.com",noindex.get_data(as_text=True))
            self.assertIn("not an independently reported",noindex.get_data(as_text=True))

    def test_sitemap_overflow_and_exact_boundary(self):
        client = api.app.test_client()
        rows = [dict(example(), id=i, url=f"https://example.org/{i}") for i in range(1, 4)]
        with patch.object(api, "SITEMAP_PAGE_SIZE", 2), patch.object(api, "_published_sitemap_rows", return_value=rows):
            index = client.get("/api/seo-sitemap-index").get_data(as_text=True)
            self.assertIn("/news-sitemap-2.xml", index)
            self.assertNotIn("/news-sitemap-3.xml", index)
            first = ET.fromstring(client.get("/api/seo-news-sitemap").data)
            second = ET.fromstring(client.get("/api/seo-news-sitemap/2").data)
            self.assertEqual((len(first), len(second)), (2, 1))
            self.assertEqual(len({item[0].text for item in [*first, *second]}), 3)
            rows.pop()
            self.assertNotIn(b"news-sitemap-2.xml", client.get("/sitemap.xml").data)
            self.assertEqual(client.get("/news-sitemap-2.xml").status_code, 404)
            rows.clear()
            self.assertEqual(client.get("/sitemap.xml").status_code, 503)

    def test_static_pages_canonical_match_sitemap(self):
        from app.seo_indexing import STATIC_PAGES
        for path in STATIC_PAGES:
            if path=="/archive/":
                continue  # Server-rendered dynamic archive, not a static HTML file.
            if path in {"/india/", "/politics/", "/world/", "/hindi/", "/data/"}:
                with patch.object(api, "_public_rows_for_section", return_value=[]):
                    response=api.app.test_client().get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn('<link rel="canonical" href="'+SITE_ORIGIN+path+'">', response.get_data(as_text=True))
                continue
            source_path = "public/index.html" if path=="/" else "public"+path
            if source_path.endswith("/"):
                source_path += "index.html"
            source=Path(source_path).read_text(encoding="utf-8")
            expected='<link rel="canonical" href="'+SITE_ORIGIN+path+'">'
            with self.subTest(path=path):
                self.assertIn(expected,source)

    def test_search_results_focus_on_home_and_news_not_support_pages(self):
        from app.seo_indexing import STATIC_PAGES
        homepage=Path("public/index.html").read_text(encoding="utf-8")
        self.assertIn("<title>PoliticsHub.in | Latest India, World &amp; Politics News</title>",homepage)
        self.assertIn('<meta name="robots" content="index,follow,max-image-preview:large">',homepage)
        self.assertIn('"@type":"WebPage"',homepage)
        self.assertIn('"@id":"https://politicshub.in/#website"',homepage)
        homepage_xml=ET.fromstring(static_sitemap_xml())
        urls=[entry[0].text for entry in homepage_xml]
        self.assertIn(SITE_ORIGIN+"/",urls)
        for desk in ("/india/", "/politics/", "/world/", "/maharashtra/", "/hindi/", "/exams/"):
            self.assertIn(SITE_ORIGIN+desk,urls)
        support=(
            "/about.html", "/contact.html", "/editorial-policy.html", "/corrections.html",
            "/privacy.html", "/cookies.html", "/terms.html", "/disclaimer.html",
            "/newsletter.html", "/data-rights.html", "/licenses.html", "/sources.html",
            "/library/",
        )
        for path in support:
            with self.subTest(path=path):
                self.assertNotIn(path,STATIC_PAGES)
                self.assertNotIn(SITE_ORIGIN+path,urls)
                disk="public"+path+("index.html" if path.endswith("/") else "")
                markup=Path(disk).read_text(encoding="utf-8")
                self.assertIn('<meta name="robots" content="noindex,follow">',markup)
                self.assertIn('rel="canonical" href="'+SITE_ORIGIN+path+'"',markup)
        # Visible editorial attribution remains available to humans, but this
        # shallow bio is not a separate Google search landing page.
        author=api.app.test_client().get("/author/politicshub-news-desk")
        self.assertEqual(author.status_code,200)
        self.assertIn('<meta name="robots" content="noindex,follow">',author.get_data(as_text=True))
        self.assertEqual(author.headers.get("X-Robots-Tag"),"noindex, follow")
        self.assertIn('href="/"',author.get_data(as_text=True))

    def test_eligible_news_articles_remain_searchable(self):
        row=example()
        self.assertTrue(is_indexable(row))
        url=SITE_ORIGIN+canonical_path(row)
        self.assertIn(url,news_sitemap_xml([row]))
        html_page=api._article_html(row)
        self.assertNotIn('content="noindex,follow',html_page)

    def test_long_headline_sitemap_matches_rendered_page_canonical(self):
        row=example()
        row["title"]="World News Finnish Envoy Praises the Courage of the Air Crew During an International Flight Incident and Says That Every Human Life Saved Is Highly Appreciated"
        with api.app.test_request_context("/api/seo-news-sitemap"):
            displayed=api._publicize(row)
            expected=SITE_ORIGIN+canonical_path(displayed)
        with patch.object(api,"_published_sitemap_rows",return_value=[row]):
            response=api.app.test_client().get("/api/seo-news-sitemap")
            self.assertEqual(response.status_code,200)
            nodes=ET.fromstring(response.data)
            self.assertEqual(len(nodes),1)
            self.assertEqual(nodes[0][0].text,expected)
        with patch.object(api,"_public_row_by_id",return_value=displayed):
            page=api.app.test_client().get("/api/seo-article"+canonical_path(displayed))
            self.assertEqual(page.status_code,200)
            self.assertIn('<link rel="canonical" href="'+expected+'">',page.get_data(as_text=True))

    def test_archive_works_without_long_form_articles(self):
        with patch.object(api,"_published_sitemap_rows",return_value=[]):
            response=api.app.test_client().get("/api/seo-archive")
        self.assertEqual(response.status_code,200)
        page=response.get_data(as_text=True)
        self.assertNotIn('href="/nana-patekar-tribute.html"',page)
        self.assertIn("noindex,follow",page)
        self.assertNotIn("pagead2.googlesyndication.com",page)

    def test_archive_discovery_links_match_article_canonicals(self):
        one=example()
        second=dict(one,id=45,url="https://example.org/news/45",title="India announces public school infrastructure investment for rural districts")
        with patch.object(api,"_published_sitemap_rows",return_value=[one,second,dict(one,id=46,url="https://example.org/news/46",bot_article="short")]):
            response=api.app.test_client().get("/api/seo-archive")
            self.assertEqual(response.status_code,200)
            html_text=response.get_data(as_text=True)
            self.assertIn('<link rel="canonical" href="'+SITE_ORIGIN+'/archive/">',html_text)
            self.assertIn('<h1>News Archive</h1>',html_text)
            self.assertIn('href="'+canonical_path(one)+'"',html_text)
            self.assertIn('href="'+canonical_path(second)+'"',html_text)
            self.assertNotIn("/46-",html_text)
            self.assertEqual(api.app.test_client().get("/api/seo-archive?page=2").status_code,404)
        self.assertIn("href=\"/archive/\"",Path("public/index.html").read_text())
        config=json.loads(Path("vercel.json").read_text())
        self.assertIn({"source":"/archive/","destination":"/api/seo-archive"},config["rewrites"])
        self.assertNotIn("href=\"/nana-patekar-tribute.html\"",html_text)
        sm=static_sitemap_xml()
        self.assertIn(SITE_ORIGIN+"/archive/",sm)

    def test_google_news_sitemap_fresh_only_with_required_tags(self):
        now=datetime(2026,10,8,10,0,tzinfo=timezone.utc)
        row=example()
        row["published_at"]="2026-10-08T08:00:00+00:00"
        xml=google_news_sitemap_xml([row],now=now)
        root=ET.fromstring(xml)
        self.assertEqual(len(root),1)
        self.assertEqual(root.attrib.get("xmlns:news"),None)  # Namespace parsed by ElementTree.
        ns={"s":"http://www.sitemaps.org/schemas/sitemap/0.9","n":"http://www.google.com/schemas/sitemap-news/0.9"}
        titles=[x.text for x in root.findall(".//n:title",ns)]
        self.assertIn(row["title"],titles)
        self.assertNotIn("Nana Patekar dies at 75 in Goa, leaving a lasting cinema legacy",titles)
        self.assertEqual(len(root.findall(".//n:publication_date",ns)),1)
        self.assertEqual(len(root.findall(".//n:name",ns)),1)
        self.assertEqual(len(root.findall(".//n:language",ns)),1)
        later=google_news_sitemap_xml([row],now=now+timedelta(days=4))
        self.assertEqual(len(ET.fromstring(later)),0)

    def test_google_news_filters_out_of_window_duplicates_before_deduplication(self):
        now = datetime(2026, 10, 8, 10, 0, tzinfo=timezone.utc)
        recent = dict(example(), published_at=(now - timedelta(hours=48)).isoformat())
        expired = dict(recent, id=52, published_at=(now - timedelta(hours=48, seconds=1)).isoformat())
        future = dict(recent, id=53, published_at=(now + timedelta(minutes=31)).isoformat())
        locs = [node[0].text for node in ET.fromstring(google_news_sitemap_xml([expired, future, recent], now=now))]
        self.assertEqual(locs, [SITE_ORIGIN + canonical_path(recent)])

    def test_withheld_reports_are_not_promoted_or_in_sitemaps(self):
        for name in ('nana-patekar-tribute.html', 'elon-musk-ambani-starlink.html'):
            page = Path('public', name).read_text()
            self.assertIn('noindex,follow', page)
            self.assertNotIn('NewsArticle', page)
            self.assertNotIn(name, Path('public/index.html').read_text())
            with patch.object(api, '_published_sitemap_rows', return_value=[example()]):
                for path in ('/api/seo-news-sitemap', '/api/seo-google-news'):
                    response = api.app.test_client().get(path)
                    self.assertEqual(response.status_code, 200)
                    self.assertNotIn(name, response.get_data(as_text=True))
        feed = Path('public/assets/site.js').read_text()
        self.assertNotIn('const NANA_TRIBUTE=', feed)
        self.assertNotIn('const MUSK_STARLINK=', feed)

    def test_production_routes_and_snapshot_sitemap(self):
        config=json.loads(Path("vercel.json").read_text())
        rewrites={(r["source"],r["destination"]) for r in config["rewrites"]}
        self.assertIn(("/news-sitemap.xml","/api/seo-news-sitemap"),rewrites)
        self.assertIn(("/india/:story","/api/seo-article/india/:story"),rewrites)
        self.assertNotIn(("/india/:path*","/index.html"),rewrites)
        row=example()
        with patch.object(api,"_published_sitemap_rows",return_value=[row,dict(row,public_source=False)]):
            resp=api.app.test_client().get("/api/seo-news-sitemap")
            self.assertEqual(resp.status_code,200)
            parsed=ET.fromstring(resp.data)
            self.assertEqual(len(parsed),1)
            self.assertEqual(parsed[0][0].text,SITE_ORIGIN+canonical_path(row))


    def test_server_rendered_homepage_and_metadata(self):
        config=json.loads(Path("vercel.json").read_text(encoding="utf-8"))
        self.assertNotIn({"source":"/","destination":"/api/seo-home"}, config["rewrites"])
        with patch.object(api,"_public_rows_for_section",return_value=[example()]):
            response=api.app.test_client().get("/api/seo-home")
        self.assertEqual(response.status_code,200)
        page=response.get_data(as_text=True)
        self.assertIn("<h1>",page)
        self.assertIn('<link rel="canonical" href="'+SITE_ORIGIN+'/"',page)
        self.assertIn('type="application/ld+json"',page)
        self.assertIn('"CollectionPage"',page)
        description=re.search(r'<meta name="description" content="([^"]+)"',page)
        self.assertIsNotNone(description)
        self.assertGreater(len(description.group(1)),70)

    def test_static_home_fallback_and_article_logo(self):
        source=Path("public/index.html").read_text(encoding="utf-8")
        self.assertIn("<h1",source)
        self.assertIn('property="og:image"',source)
        self.assertIn('type="application/ld+json"',source)
        with patch.object(api,"_public_row_by_id",return_value=example()):
            response=api.app.test_client().get("/api/seo-article"+canonical_path(example()))
        self.assertEqual(response.status_code,200)
        self.assertIn('"ImageObject"',response.get_data(as_text=True))



if __name__=="__main__":
    unittest.main()


class CivicsPublishingTests(unittest.TestCase):
    def test_generated_pages_are_current_and_discoverable(self):
        from scripts.build_explainers import documents
        for path, expected in documents().items():
            self.assertEqual(path.read_text(), expected, str(path))
        client = api.app.test_client()
        with client.get("/explainers-sitemap.xml") as response:
            self.assertEqual(response.status_code, 200)
            urls = [node[0].text for node in ET.fromstring(response.data)]
        from scripts.build_explainers import ORIGIN, INDEX, load_catalog, path
        catalog = load_catalog()
        self.assertGreaterEqual(len(catalog), 113)
        self.assertEqual(len(urls), len(set(urls)))
        self.assertEqual(set(urls), {ORIGIN + INDEX, ORIGIN + "/fieldbook.html", *(ORIGIN + path(g) for g in catalog)})
        for url in urls:
            with client.get(url.removeprefix(SITE_ORIGIN)) as response:
                self.assertEqual(response.status_code, 200)
                page = response.get_data(as_text=True)
                self.assertIn(f'rel="canonical" href="{url}"', page)
                if "/explainers/" in url:
                    self.assertIn('property="og:image"', page)
                    self.assertIn('Official references', page)
                    self.assertIn('"@type": "Article"', page)

    def test_section_uses_saved_feed_on_database_error(self):
        with patch.object(api, "hosted_enabled", return_value=False), \
             patch.object(api, "db", side_effect=api.PostgresError("offline")), \
             patch.object(api, "_snapshot_rows", return_value=[{"id": 1, "title": "Saved report"}]):
            self.assertEqual(api._public_rows_for_section()[0]["title"], "Saved report")

    def test_news_fronts_never_wait_for_database_archive_or_upstreams(self):
        india = example()
        world = dict(india, id=45, category="world", title="World leaders reach an international agreement",
                     url="https://example.org/news/45")
        hidden = dict(india, id=46, status="pending", title="Unpublished fixture report to hide")
        withheld = dict(india, id=47, url="https://example.org/withdrawn", title="Withdrawn fixture report to hide")
        hindi = dict(india, id=48, category="hindi", title="भारत में आज नई नीति की घोषणा",
                     url="https://example.org/news/48")
        def local_feed(path):
            return [hindi] if path.name=="hindi-news.json" else [india, world, hidden, withheld]

        forbidden = AssertionError("A news front attempted a backend request")
        with patch.object(api, "db", side_effect=forbidden), \
             patch.object(api, "_published_sitemap_rows", side_effect=forbidden), \
             patch.object(api, "remote_rows", side_effect=forbidden), \
             patch("app.live_publication.read_feed", side_effect=forbidden), \
             patch("app.live_publication.source_withheld", side_effect=lambda url: url==withheld["url"]), \
             patch.object(api, "read_json_rows", side_effect=local_feed):
            client = api.app.test_client()
            for route, canonical, row in (
                ("/latest/", "/latest/", india), ("/india/", "/india/", india), ("/politics/", "/politics/", india),
                ("/world/", "/world/", world), ("/hindi/", "/hindi/", hindi),
                ("/api/seo-section/india", "/india/", india),
            ):
                with self.subTest(route=route):
                    response = client.get(route)
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(canonical_path(row), response.text)
                    self.assertIn(f'<link rel="canonical" href="{SITE_ORIGIN}{canonical}">', response.text)
                    self.assertNotIn(hidden["title"], response.text)
                    self.assertNotIn(withheld["title"], response.text)

    def test_small_snapshot_index_skips_archive_normalization(self):
        with patch.object(api, "db", side_effect=RuntimeError("feed only")), \
             patch.object(api, "_discovery_feed", return_value=[example()]), \
             patch.object(api.public_archive, "_load", return_value=(example(),)), \
             patch.object(api, "_archive_rows") as archive:
            response = api.app.test_client().get("/sitemap.xml")
            self.assertEqual(response.status_code, 200)
            self.assertIn(b"/news-sitemap.xml", response.data)
            archive.assert_not_called()

    def test_sitemap_article_opens_with_locked_sqlite_and_keeps_canonical(self):
        archived = example()
        with patch.object(api, "hosted_enabled", return_value=False), \
             patch.object(api, "db", side_effect=OperationalError("database is locked")), \
             patch.object(api, "_snapshot_rows", return_value=[]), \
             patch.object(api, "_hindi_rows", return_value=[]), \
             patch.object(api, "_official_exam_rows", return_value=[]), \
             patch.object(api.public_archive, "_load", return_value=(archived,)):
            client = api.app.test_client()
            index = client.get("/news-sitemap.xml")
            self.assertEqual(index.status_code, 200)
            link = ET.fromstring(index.data)[0][0].text
            path = link.removeprefix(SITE_ORIGIN)
            self.assertEqual(path, canonical_path(archived))
            page = client.get(path)
            self.assertEqual(page.status_code, 200)
            self.assertIn(f'<link rel="canonical" href="{link}">', page.text)
            self.assertNotIn('name="robots" content="noindex', page.text)
            self.assertIn(archived["url"], page.text)
            alias = client.get("/world/" + path.rsplit("/", 1)[-1] + "-old-headline")
            self.assertEqual((alias.status_code, alias.location), (301, link))
            detail = client.get("/api/news/" + path.rsplit("/", 1)[-1])
            self.assertEqual(detail.status_code, 200)
            self.assertEqual(detail.json["id"], archived["id"])

    def test_healthy_database_still_blocks_missing_and_pending_snapshot_stories(self):
        from app.database import NewsDatabase
        row = example()
        with TemporaryDirectory() as folder, \
             patch.object(api, "hosted_enabled", return_value=False), \
             patch.object(api, "_snapshot_rows", return_value=[row]), \
             patch.object(api, "_hindi_rows", return_value=[]), \
             patch.object(api, "_official_exam_rows", return_value=[]), \
             patch.object(api.public_archive, "_load", return_value=()):
            def connect():
                return NewsDatabase(str(Path(folder) / "fixture.db"))
            with patch.object(api, "db", side_effect=connect):
                client = api.app.test_client()
                path = canonical_path(row)
                detail = "/api/news/" + path.rsplit("/", 1)[-1]
                self.assertEqual(client.get(path).status_code, 404)
                self.assertEqual(client.get(detail).status_code, 404)
                db = connect()
                try:
                    db.conn.execute(
                        "INSERT INTO news_items (id,source_name,source_type,title,url,normalized_url,"
                        "url_hash,title_hash,collected_at,status) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (row["id"], "Fixture", "rss", "Editorial review required", row["url"], row["url"],
                         "fixture-url", "fixture-title", row["published_at"], "pending"))
                    db.conn.commit()
                finally:
                    db.close()
                self.assertEqual(client.get(path).status_code, 404)
                self.assertEqual(client.get(detail).status_code, 404)

    def test_google_news_skips_historical_normalization_and_keeps_web_discovery(self):
        now = datetime.now(timezone.utc)
        recent = example()
        expired = dict(recent, id=47, url="https://example.org/news/47",
                       published_at=(now - timedelta(days=3)).isoformat())
        link_only = dict(recent, id=48, url="https://example.org/news/48", source_type="rss")
        with patch.object(api, "hosted_enabled", return_value=False), \
             patch.object(api, "db", side_effect=api.DatabaseUnavailable("offline fixture")), \
             patch.object(api, "_discovery_feed", return_value=[]), \
             patch.object(api.public_archive, "_load", return_value=(expired, recent, link_only)), \
             patch.object(api, "_discovery_row", wraps=api._discovery_row) as normalize:
            client = api.app.test_client()
            news = client.get("/google-news.xml")
            self.assertEqual(news.status_code, 200)
            self.assertEqual([node[0].text for node in ET.fromstring(news.data)],
                             [SITE_ORIGIN + canonical_path(recent)])
            self.assertEqual([call.args[0]["id"] for call in normalize.call_args_list], [44, 48])
            web = client.get("/news-sitemap.xml")
            self.assertEqual(web.status_code, 200)
            self.assertEqual({node[0].text for node in ET.fromstring(web.data)},
                             {SITE_ORIGIN + canonical_path(row) for row in (expired, recent, link_only)})

    def test_missing_feed_only_article_is_not_a_database_outage(self):
        with patch.dict("os.environ", {"POLITICSHUB_GITHUB_FEED_ONLY":"1"}), \
             patch.object(api, "hosted_enabled", return_value=False), \
             patch.object(api, "_resolve_news_id", return_value=1234), \
             patch.object(api, "_public_row_by_id", return_value=None), \
             patch.object(api, "_snapshot_rows", return_value=[example()]), \
             patch.object(api.public_archive, "_load", return_value=(example(),)) as archive, \
             patch.object(api, "db", side_effect=RuntimeError("unavailable")):
            client = api.app.test_client()
            self.assertEqual(client.get("/india/1234").status_code, 404)
            archive.return_value = ()
            self.assertEqual(client.get("/india/1234").status_code, 503)
