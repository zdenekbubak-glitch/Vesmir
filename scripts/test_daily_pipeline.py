"""Offline regression tests: python -m unittest discover -s scripts -p test_daily_pipeline.py"""
import base64
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PIL import Image

import fetch_and_update as fetch
import glossary_issues as glossary
import publish_daily_images as images
from assign_article_images import key_for

ROOT = Path(__file__).resolve().parents[1]


class OfflineTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch('socket.socket.connect', side_effect=AssertionError('Network forbidden in offline tests')).start()
        patch.dict(os.environ, {'GITHUB_STEP_SUMMARY': ''}).start()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.site = Path(self.temp.name)

    def write(self, name, data):
        path = self.site / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')

    def read(self, name):
        return json.loads((self.site / name).read_text(encoding='utf-8'))

    def entry(self, identity='photo'):
        entry = dict(id=identity, topic='temna-hmota', title='Temná hmota', alt='Ilustrace',
                     caption='Tematická ilustrace temné hmoty.', credit='Autor', license='CC BY 4.0',
                     source='https://example.org/photo', license_url='https://creativecommons.org/licenses/by/4.0/',
                     thumbnail=f'assets/article-images/thumbs/{identity}.webp')
        for path in (f'assets/article-images/{identity}.jpg', entry['thumbnail']):
            target = self.site / path
            target.parent.mkdir(parents=True, exist_ok=True)
            Image.new('RGB', (480, 240), '#123456').save(target)
        return entry

    def article(self, identity, **extra):
        return dict(id=identity, title='Temná hmota', summary='Česká zpráva.', lang='cs',
                    needs_translation=False, inserted_at='2026-01-01', **extra)

    def fixture(self, news, queue=None, assignments=None, catalog=None):
        self.write(images.NEWS, news)
        self.write(images.QUEUE, queue or [])
        self.write(images.ASSIGNMENTS, assignments or {})
        self.write('data/article_image_catalog.json', catalog or [self.entry()])

    def test_existing_content_and_cache_unchanged_new_article_gets_local_image(self):
        old, new = self.article('old'), self.article('new', daily_card_selected=True)
        cache = {key_for(old, 'news'): 'photo'}
        self.fixture([new, old], assignments=cache)
        with patch.dict(sys.modules, {'daily_image_selection': None, 'article_translation_review': None}):
            self.assertEqual((1, 0), images.assign_existing(self.site, [old]))
        self.assertEqual([new, old], self.read(images.NEWS))
        self.assertEqual('photo', self.read(images.ASSIGNMENTS)[key_for(new, 'news')])
        self.assertEqual('photo', self.read(images.ASSIGNMENTS)[key_for(old, 'news')])
        before = {name: (self.site / name).read_bytes() for name in (images.NEWS, images.QUEUE, images.ASSIGNMENTS)}
        images.assign_existing(self.site, [new, old])
        self.assertEqual(before, {name: (self.site / name).read_bytes() for name in before})

    def test_queue_recovers_once_with_publication_date_and_current_card_preferred(self):
        old, new = self.article('old'), self.article('new', daily_card_selected=True)
        queued = self.article('queued', daily_card_selected=True, daily_image_hold_reason='Starý důvod')
        self.fixture([new, old], queue=[queued, queued, old, new])
        self.assertEqual((2, 0), images.assign_existing(self.site, [old], now='2026-12-03T08:20:00Z'))
        published = self.read(images.NEWS)
        self.assertEqual(['new', 'queued', 'old'], [a['id'] for a in published])
        self.assertEqual('2026-12-03T08:20:00Z', published[1]['inserted_at'])
        self.assertNotIn(images.HOLD_REASON, published[1])
        self.assertNotIn('daily_card_selected', published[1])
        self.assertEqual([], self.read(images.QUEUE))

    def test_missing_thumbnail_holds_without_losing_article_then_recovers(self):
        article = self.article('new', daily_card_selected=True)
        entry = self.entry()
        self.fixture([article], catalog=[entry])
        (self.site / entry['thumbnail']).unlink()
        self.assertEqual((0, 1), images.assign_existing(self.site, []))
        waiting = self.read(images.QUEUE)[0]
        self.assertTrue(waiting['daily_card_selected'])
        self.assertTrue(waiting[images.HOLD_REASON])
        self.assertEqual(article, {k: v for k, v in waiting.items() if k != images.HOLD_REASON})
        self.entry()
        self.assertEqual((1, 0), images.assign_existing(self.site, [], now='2026-12-03'))

    def test_corrupt_main_and_missing_rights_are_not_published(self):
        for problem in ('corrupt', 'rights'):
            with self.subTest(problem=problem):
                entry = self.entry()
                if problem == 'corrupt':
                    (self.site / 'assets/article-images/photo.jpg').write_text('not an image')
                else:
                    del entry['license_url']
                self.fixture([self.article('new')], catalog=[entry])
                self.assertEqual((0, 1), images.assign_existing(self.site, []))

    def test_editorial_shared_override_beats_cache_and_preserves_catalog(self):
        article = self.article('new')
        base, replacement = self.entry(), self.entry('replacement')
        cache = {key_for(article, 'news'): 'photo'}
        self.fixture([article], assignments=cache, catalog=[base])
        self.write('data/article_image_shared_updates.json', {'catalog': [replacement], 'news': {'new': 'replacement'}})
        original_catalog = (self.site / 'data/article_image_catalog.json').read_bytes()
        self.assertEqual((1, 0), images.assign_existing(self.site, []))
        self.assertEqual(cache, self.read(images.ASSIGNMENTS))
        self.assertEqual(original_catalog, (self.site / 'data/article_image_catalog.json').read_bytes())
        (self.site / 'assets/article-images/replacement.jpg').unlink()
        self.assertEqual((0, 1), images.assign_existing(self.site, []))
        self.assertIn('replacement.jpg', self.read(images.QUEUE)[0][images.HOLD_REASON])

    def test_missing_published_article_fails_before_writes(self):
        self.fixture([self.article('new')])
        before = (self.site / images.NEWS).read_bytes()
        with self.assertRaises(ValueError):
            images.assign_existing(self.site, [self.article('old')])
        self.assertEqual(before, (self.site / images.NEWS).read_bytes())

    def run_fetch(self, response):
        source = dict(id='source', original_title='New dark matter measurements',
                      abstract='Astronomers studied the matter distribution. ' * 20,
                      url='https://example.org/study', source='RSS', published='2026-12-03')
        self.write('data/glossary_cs.json', [{'term': 'dark matter', 'preferred': 'temná hmota',
                                           'status': 'approved', 'variants': []}])
        client = Mock()
        client.models.generate_content.return_value = SimpleNamespace(text=json.dumps([dict(
            id='0', accessibility=5, wow=5, technicality=1, hype_risk=1,
            evidence_type='observation', topic_tag='dark matter and energy', reason='Měření')]), usage_metadata=None)
        if isinstance(response, Exception):
            client.chats.create.return_value.send_message.side_effect = response
        else:
            client.chats.create.return_value.send_message.return_value = SimpleNamespace(text=json.dumps(response))
        saved = Mock()
        with patch.object(fetch, 'DATA_FILE', self.site / 'data/news.json'), \
             patch.object(fetch, 'load_history', return_value=[]), \
             patch.object(fetch, 'fetch_arxiv', return_value=[]), \
             patch.object(fetch, 'fetch_rss', return_value=[source]), \
             patch.object(fetch, 'load_editorial_candidates', return_value=([], set())), \
             patch.object(fetch.genai, 'Client', return_value=client), \
             patch.object(fetch, 'save_history', saved), patch.object(fetch.time, 'sleep'), \
             patch.dict(os.environ, {'GEMINI_API_KEY': 'offline', 'DAILY_TRANSLATION_REVIEW': '1'}), \
             patch.dict(sys.modules, {'article_translation_review': None}):
            fetch.main()
        self.assertEqual(1, client.models.generate_content.call_count)  # Existing selection only.
        self.assertIn('dark matter', client.chats.create.return_value.send_message.call_args[0][0])
        return client, saved.call_args[0][0]

    def test_fetch_keeps_selection_first_translation_and_glossary_without_reviewer(self):
        client, news = self.run_fetch(dict(title_cs='Nové měření temné hmoty',
            summary_cs='Vědci měří rozložení temné hmoty v galaxii. Proč je to zajímavé: Výsledek zpřesňuje naše poznání.'))
        self.assertEqual(1, client.chats.create.return_value.send_message.call_count)
        self.assertEqual('cs', news[0]['lang'])
        self.assertTrue(news[0]['daily_card_selected'])

    def test_failed_first_translation_keeps_english_fallback_and_retry(self):
        client, news = self.run_fetch(ValueError('Invalid response'))
        self.assertEqual(2, client.chats.create.return_value.send_message.call_count)
        self.assertEqual('en', news[0]['lang'])
        self.assertTrue(news[0]['needs_translation'])

    def test_glossary_propose_and_owner_approval_still_work_offline(self):
        today = glossary.datetime.now(glossary.timezone.utc).date().isoformat()
        self.write('data/news.json', [dict(id='new', lang='cs', inserted_at=today,
            original_title='A halo', title='Výzkum hala', summary='Vědci zkoumají halo.')])
        row = dict(id='new', term='halo', preferred='halo', used='halo',
                   quote='Vědci zkoumají halo.', reason='Odborný pojem')
        client = Mock()
        client.models.generate_content.return_value = SimpleNamespace(text=json.dumps([row, row]))
        github = Mock(return_value='')
        old_cwd = Path.cwd()
        os.chdir(self.site)
        self.addCleanup(os.chdir, old_cwd)
        with patch.object(fetch.genai, 'Client', return_value=client), patch.object(glossary, 'gh', github), \
             patch.dict(os.environ, {'GEMINI_API_KEY': 'offline'}):
            glossary.propose('owner/repo', [])
        self.assertEqual(1, client.models.generate_content.call_count)
        creations = [c for c in github.call_args_list if c.kwargs.get('body')]
        self.assertEqual(1, len(creations))
        issue = dict(user={'login': glossary.BOT}, number=1, state='open', **creations[0].kwargs['body'])
        self.assertEqual(row, glossary.proposal(issue))
        event = dict(issue=issue, repository={'owner': {'login': 'owner'}},
                     comment={'user': {'login': 'owner'}, 'body': 'Schvaluji: galaktické halo'})
        self.write('event.json', event)
        self.write('data/glossary_cs.json', [])
        entries = []
        with patch.object(glossary, 'gh', return_value=json.dumps(issue)), patch.object(glossary, 'git'), \
             patch.dict(os.environ, {'GITHUB_EVENT_PATH': str(self.site / 'event.json')}):
            glossary.decision('owner/repo', entries)
        self.assertEqual('galaktické halo', self.read('data/glossary_cs.json')[0]['preferred'])
        self.assertEqual('approved', entries[0]['status'])


if __name__ == '__main__':
    unittest.main()
