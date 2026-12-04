"""Offline replay of the actual daily reader, translation and news writing."""
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import fetch_and_update as fetch
from research_labels import article_metadata

ARTICLE = {
    'id': 'test-research', 'original_title': 'New dark matter measurements',
    'abstract': 'We obtained new spectra during twelve nights of observation. ' * 10,
    'url': 'https://arxiv.org/abs/2612.11111v1', 'source': 'arXiv', 'published': '2026-12-03',
}
REPLY = {
    'title_cs': 'Nové měření temné hmoty',
    'summary_cs': 'Vědci měří rozložení temné hmoty v galaxii. Proč je to zajímavé: Výsledek zpřesňuje naše poznání.',
    'research_method': 'observation',
    'research_method_evidence': 'We obtained new spectra during twelve nights of observation.',
    'publication_status': 'peer_reviewed', 'publication_status_source': 'https://example.org/claimed',
    'facebook_cs': ['Vědci měří temnou hmotu.'],
}
LEGACY = {'id': 'old', 'title': 'Starší článek', 'inserted_at': '2026-09-10'}


class DailyResearchLabelsTests(unittest.TestCase):
    def replay(self, article, reply, *, edit_and_repeat=False):
        client = Mock()
        rating = dict(id='0', accessibility=5, wow=5, technicality=1, hype_risk=1,
                      evidence_type='observation', topic_tag='dark matter and energy', reason='Měření')
        client.models.generate_content.return_value = SimpleNamespace(text=json.dumps([rating]), usage_metadata=None)
        send = client.chats.create.return_value.send_message
        send.return_value = SimpleNamespace(text=json.dumps(reply))
        with tempfile.TemporaryDirectory() as tmp:
            data_file = Path(tmp) / 'news.json'
            data_file.write_text(json.dumps([LEGACY]), encoding='utf-8')
            data_file.with_name('glossary_cs.json').write_text('[]', encoding='utf-8')
            with patch('socket.socket.connect', side_effect=AssertionError('No network in offline test')), \
                 patch.dict(os.environ, {'GEMINI_API_KEY': 'offline', 'DRY_RUN': '0'}), \
                 patch.object(fetch, 'DATA_FILE', data_file), patch.object(fetch.time, 'sleep'), \
                 patch.object(fetch.genai, 'Client', return_value=client), \
                 patch.object(fetch, 'fetch_arxiv', side_effect=lambda ids, **kwargs:
                              [article] if article['source'] == 'arXiv' and article['id'] not in ids else []), \
                 patch.object(fetch, 'fetch_rss', side_effect=lambda ids:
                              [article] if article['source'] == 'RSS' and article['id'] not in ids else []), \
                 patch.object(fetch, 'load_editorial_candidates', return_value=([], set())):
                fetch.main()
                if edit_and_repeat:
                    posts = fetch.load_history()
                    posts[0]['research_method'] = 'modeling'
                    posts[0].pop('research_method_evidence')
                    fetch.save_history(posts)
                    before = data_file.read_bytes()
                    fetch.main()
                    self.assertEqual(data_file.read_bytes(), before)
                result = fetch.load_history()
        self.assertEqual(send.call_count, 1)
        self.assertEqual(client.models.generate_content.call_count, 1)
        self.assertEqual(result[1], LEGACY)
        self.assertEqual(result[0]['lang'], 'cs')
        self.assertEqual(result[0]['facebook_cs'], REPLY['facebook_cs'])
        return result[0], send.call_args.args[0]

    def test_primary_abstract_supplies_one_method_in_existing_call(self):
        post, prompt = self.replay(ARTICLE, REPLY)
        self.assertIn('research_method_evidence', prompt)
        self.assertEqual(post['research_method'], 'observation')
        self.assertEqual(post['research_method_evidence'], REPLY['research_method_evidence'])
        self.assertNotIn('publication_status', post)
        self.assertNotIn('publication_status_source', post)

    def test_missing_ambiguous_and_unsupported_method_do_not_retry_or_block(self):
        for reply in (
            dict(REPLY, research_method=None),
            dict(REPLY, research_method=['observation', 'modeling']),
            dict(REPLY, research_method='theory'),
            dict(REPLY, research_method_evidence='This text was never in the supplied abstract.'),
            dict(REPLY, research_method_evidence=None),
        ):
            with self.subTest(method=reply['research_method'], evidence=reply['research_method_evidence']):
                post, _ = self.replay(ARTICLE, reply)
                self.assertNotIn('research_method', post)
                self.assertNotIn('research_method_evidence', post)

    def test_secondary_source_and_lookalike_domain_stay_unlabeled(self):
        for article in (
            dict(ARTICLE, source='RSS', url='https://example.org/media'),
            dict(ARTICLE, url='https://arxiv.org.invalid/abs/2612.11111v1'),
        ):
            with self.subTest(url=article['url']):
                post, prompt = self.replay(article, REPLY)
                self.assertNotIn('research_method_evidence', prompt)
                self.assertNotIn('research_method', post)

    def test_editorial_correction_survives_repeat(self):
        post, _ = self.replay(ARTICLE, REPLY, edit_and_repeat=True)
        self.assertEqual(post['research_method'], 'modeling')
        self.assertIn('Modelování', article_metadata(post, 'Zdroj: arXiv')[0])

    def test_publication_requires_editorial_provenance_and_is_independent(self):
        article = {'research_method': ['modeling'], 'publication_status': 'preprint'}
        meta = 'Zdroj: arXiv'
        self.assertEqual(article_metadata(article, meta), ('<p class="meta">Zdroj: arXiv</p>', ''))
        article['publication_status_source'] = 'https://arxiv.org/abs/2612.11111v1'
        html, _ = article_metadata(article, meta)
        self.assertIn('Stav práce: Preprint', html)
        self.assertNotIn('class="research-label"', html)


if __name__ == '__main__':
    unittest.main()
