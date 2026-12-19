import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from api import index as api
from app import public_archive
from app.news_numbers import news_number
from app.seo_indexing import is_indexable, google_news_sitemap_xml, canonical_path
from scripts.offline_snapshot import published_hindi_briefs


def story(key, category='hindi'):
    return dict(id=key, title='भारत संसद की बैठक में नया प्रस्ताव',
                summary='लोकसभा में नए प्रस्ताव पर चर्चा हुई।', category=category,
                status='published', public_source=True, source_name='Desk',
                source_type='rss', url=f'https://example.org/{key}', published_at='2026-01-01T02:00:00Z')


class DiscoveryCoverage(unittest.TestCase):
    def setUp(self):
        self.client = api.app.test_client()
        self.enterContext(patch.object(api, 'db', side_effect=RuntimeError('offline')))
        self.enterContext(patch.object(api, '_snapshot_rows', return_value=[]))
        self.enterContext(patch.object(api, '_hindi_rows', return_value=[]))
        self.enterContext(patch.object(api, '_official_exam_rows', return_value=[]))
        self.enterContext(patch.object(public_archive, '_load', return_value=()))

    def test_all_search_includes_every_desk_and_number(self):
        rows = [story(201), dict(story(202, 'politics'), title='Election report', summary='Public update')]
        with patch.object(public_archive, '_load', return_value=tuple(rows)):
            for row in rows:
                query = news_number(row)
                with patch.object(public_archive, 'by_id', wraps=public_archive.by_id) as lookup:
                    response = self.client.get('/api/search?q=' + query)
                    self.assertEqual([item['id'] for item in response.json], [row['id']])
                    lookup.assert_called_with(query)
            self.assertEqual(self.client.get('/api/search?q=भारत').headers['X-Search-Total'], '1')
            self.assertEqual(self.client.get('/api/search?q=भारत&category=world').json, [])

    def test_hindi_archive_rotation_and_legacy_redirects(self):
        row = story(500)
        row['id'] = 1_000_000_000_000 + int(hashlib.sha256(row['url'].encode()).hexdigest()[:11], 16)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'feed.json'
            path.write_text(json.dumps([row, dict(row, public_source=False), dict(row, status='pending'), story(44)]))
            saved = published_hindi_briefs(path)
            self.assertEqual(saved, [row])
            with patch.object(api, '_hindi_rows', return_value=saved):
                self.assertIn(canonical_path(row), self.client.get('/news-sitemap.xml').text)
            archive = Path(tmp) / 'archive.gz'
            public_archive.retain_public_records(saved, archive)
            import gzip
            records = json.loads(gzip.decompress(archive.read_bytes()))
            records[0]['legacy_ids'] = [11]
            with patch.object(public_archive, '_load', return_value=tuple(records)), patch.object(api, '_snapshot_rows', return_value=[story(11)]):
                self.assertEqual(self.client.get(canonical_path(row)).status_code, 200)
                xml = self.client.get('/news-sitemap.xml').text
                self.assertIn(canonical_path(row), xml)
                self.assertNotIn(canonical_path(story(11)), xml)

    def test_undated_notice_has_no_invented_publication_time(self):
        row = dict(story(31, 'india'), source_type='official_exam', published_at=None, url='https://nta.ac.in/notice.pdf')
        self.assertTrue(is_indexable(row))
        for change in ({'source_type':'rss'}, {'url':'https://example.org/notice.pdf'}, {'published_at':'bad'}):
            self.assertFalse(is_indexable(dict(row, **change)))
        self.assertNotIn(canonical_path(row), google_news_sitemap_xml([row]))
        with api.app.test_request_context('/'):
            page = api._article_html(row)
        self.assertNotIn('datePublished', page)
        self.assertNotIn('noindex,follow', page)

    def test_archive_jump_links_and_invalid_page(self):
        rows = [story(i) for i in range(1, 1002)]
        with patch.object(api, '_published_sitemap_rows', return_value=rows):
            page = self.client.get('/archive/').text
            self.assertIn('Page 1 of 11', page)
            for i in [2, 6, 11]:
                self.assertIn(f'href="/archive/?page={i}"', page)
            self.assertEqual(self.client.get('/archive/?page=²').status_code, 404)

    def test_hindi_publication_filters_and_cloud_withdrawal(self):
        row = story(51)
        self.assertEqual(api._validated_hindi_rows([row, dict(row, public_source=False)]), [row])
        with patch('app.live_publication.source_withheld', return_value=True):
            self.assertEqual(api._validated_hindi_rows([row]), [])
        with patch.object(api, 'db', return_value=unittest.mock.Mock()), patch.object(api, 'hosted_enabled', return_value=True), patch.object(api, '_hindi_rows', return_value=[row]), patch('app.hosted_publication.overlay', return_value=[]):
            self.assertEqual(self.client.get('/api/search?q=भारत&category=hindi').json, [])
            self.assertNotIn(canonical_path(row), self.client.get('/news-sitemap.xml').text)
