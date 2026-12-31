"""Offline replay of the actual daily reader, translation and news writing."""
import json
from contextlib import redirect_stdout
from io import StringIO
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
    def replay(self, article, reply, *, confirmed_method=None, public_runner=False, unsafe_dir=False):
        client = Mock()
        rating = dict(id='0', accessibility=5, wow=5, technicality=1, hype_risk=1,
                      evidence_type='observation', topic_tag='dark matter and energy', reason='Měření')
        client.models.generate_content.return_value = SimpleNamespace(text=json.dumps([rating]), usage_metadata=None)
        send = client.chats.create.return_value.send_message
        send.return_value = SimpleNamespace(text=json.dumps(reply))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            site = root / 'site'
            data_file = site / 'data/news.json'
            data_file.parent.mkdir(parents=True)
            local = site if unsafe_dir else root / 'profile'
            outbox = local / 'KN-redakce'
            outbox.mkdir(parents=True)
            data_file.write_text(json.dumps([LEGACY]), encoding='utf-8')
            data_file.with_name('glossary_cs.json').write_text('[]', encoding='utf-8')
            environment = {'GEMINI_API_KEY': 'offline', 'DRY_RUN': '0', 'CI': '',
                           'GITHUB_ACTIONS': 'true' if public_runner else '',
                           'LOCALAPPDATA': str(local), 'KN_PRIVATE_RESEARCH_OUTBOX': str(outbox)}
            logs = StringIO()
            with patch('socket.socket.connect', side_effect=AssertionError('No network in offline test')), \
                 patch.dict(os.environ, environment), redirect_stdout(logs), \
                 patch.object(fetch, 'DATA_FILE', data_file), patch.object(fetch.time, 'sleep'), \
                 patch.object(fetch.genai, 'Client', return_value=client), \
                 patch.object(fetch, 'fetch_arxiv', side_effect=lambda ids, **kwargs:
                              [article] if article['source'] == 'arXiv' and article['id'] not in ids else []), \
                 patch.object(fetch, 'fetch_rss', side_effect=lambda ids:
                              [article] if article['source'] == 'RSS' and article['id'] not in ids else []), \
                 patch.object(fetch, 'load_editorial_candidates', return_value=([], set())):
                fetch.main()
                if confirmed_method is not None:
                    posts = fetch.load_history()
                    posts[0]['research_method'] = confirmed_method
                    fetch.save_history(posts)
                    before = data_file.read_bytes()
                    fetch.main()
                    self.assertEqual(data_file.read_bytes(), before)
                    confirmed = fetch.load_history()
                    posts[0].pop('research_method')
                    fetch.save_history(posts)
                    before = data_file.read_bytes()
                    fetch.main()
                    self.assertEqual(data_file.read_bytes(), before)
                    self.assertNotIn('research_method', fetch.load_history()[0])
                result = confirmed if confirmed_method is not None else fetch.load_history()
            raw_public = data_file.read_text(encoding='utf-8')
            self.assertNotIn('internal_research_suggestion', raw_public)
            self.assertNotIn('research_method_evidence', raw_public)
            evidence = reply.get('research_method_evidence')
            if evidence:
                self.assertNotIn(evidence, raw_public)
                self.assertNotIn(evidence, logs.getvalue())
            self.assertEqual({'news.json', 'glossary_cs.json'}, {p.name for p in site.rglob('*.json')})
            suggestions = [json.loads(p.read_text(encoding='utf-8')) for p in outbox.glob('*.json')]
        self.assertEqual(send.call_count, 1)
        self.assertEqual(client.models.generate_content.call_count, 1)
        self.assertEqual(result[1], LEGACY)
        self.assertEqual(result[0]['lang'], 'cs')
        self.assertEqual(result[0]['facebook_cs'], REPLY['facebook_cs'])
        return result[0], send.call_args.args[0], suggestions

    def test_primary_abstract_supplies_one_method_in_existing_call(self):
        post, prompt, suggestions = self.replay(ARTICLE, REPLY)
        self.assertIn('research_method_evidence', prompt)
        self.assertNotIn('research_method', post)
        self.assertEqual(suggestions, [dict(article_id=ARTICLE['id'], source_url=ARTICLE['url'],
                                            method='observation', evidence=REPLY['research_method_evidence'])])
        self.assertNotIn('publication_status', post)
        self.assertNotIn('publication_status_source', post)

    def test_missing_ambiguous_and_unsupported_method_do_not_retry_or_block(self):
        for reply in (
            dict(REPLY, research_method=None),
            dict(REPLY, research_method=['observation', 'modeling']),
            dict(REPLY, research_method='theory'),
            dict(REPLY, research_method='lecture'),
            dict(REPLY, research_method_evidence='This text was never in the supplied abstract.'),
            dict(REPLY, research_method_evidence=None),
        ):
            with self.subTest(method=reply['research_method'], evidence=reply['research_method_evidence']):
                post, _, suggestions = self.replay(ARTICLE, reply)
                self.assertNotIn('research_method', post)
                self.assertNotIn('research_method_evidence', post)
                self.assertEqual(suggestions, [])

    def test_secondary_source_and_lookalike_domain_stay_unlabeled(self):
        for article in (
            dict(ARTICLE, source='RSS', url='https://example.org/media'),
            dict(ARTICLE, url='https://arxiv.org.invalid/abs/2612.11111v1'),
        ):
            with self.subTest(url=article['url']):
                post, prompt, suggestions = self.replay(article, REPLY)
                self.assertNotIn('research_method_evidence', prompt)
                self.assertNotIn('research_method', post)
                self.assertEqual(suggestions, [])

    def test_editorial_correction_survives_repeat(self):
        for method, label in (('modeling', 'Modelování'), ('lecture', 'Přednáška')):
            with self.subTest(method=method):
                post, _, suggestions = self.replay(ARTICLE, REPLY, confirmed_method=method)
                self.assertEqual(post['research_method'], method)
                markup, _ = article_metadata(post, 'Datum')
                self.assertIn(f'/stitky.html#{method}', markup)
                self.assertIn(label, markup)
                self.assertEqual(len(suggestions), 1)

    def test_public_actions_and_site_outboxes_are_disabled(self):
        for options in ({'public_runner': True}, {'unsafe_dir': True}):
            with self.subTest(**options):
                post, prompt, suggestions = self.replay(ARTICLE, REPLY, **options)
                self.assertNotIn('research_method_evidence', prompt)
                self.assertNotIn('research_method', post)
                self.assertEqual(suggestions, [])

    def test_real_quote_with_wrong_category_stays_off_public_page(self):
        for article_id, evidence in (
            ('2612.02659v1', 'We investigated whether they can be used to obtain precise estimates'),
            ('2612.03771v1', 'This study presents a systematic assessment of the relativistic effects anticipated during the SCOPE mission.'),
            ('test-modeling', 'The mechanism may affect future surveys in several ways.'),
        ):
            with self.subTest(article_id=article_id):
                paper_id = ARTICLE['url'].rsplit('/', 1)[-1] if article_id.startswith('test-') else article_id
                abstract = 'We simulate a population of stars using a synthetic survey. ' + evidence if article_id.startswith('test-') else evidence
                article = dict(ARTICLE, id=article_id, url='https://arxiv.org/abs/' + paper_id, abstract=abstract)
                reply = dict(REPLY, research_method='observation', research_method_evidence=evidence)
                post, _, suggestions = self.replay(article, reply)
                self.assertNotIn('research_method', post)
                self.assertEqual(suggestions[0]['method'], 'observation')
                self.assertEqual(suggestions[0]['evidence'], evidence)
                self.assertNotIn('research-label', article_metadata(post, 'Zdroj: arXiv')[0])

    def test_publication_requires_editorial_provenance_and_is_independent(self):
        article = {'research_method': ['modeling'], 'publication_status': 'preprint'}
        meta = 'Zdroj: arXiv'
        self.assertEqual(article_metadata(article, meta), ('<p class="meta">Zdroj: arXiv</p>', ''))
        article['publication_status_source'] = 'https://arxiv.org/abs/2612.11111v1'
        html, _ = article_metadata(article, meta)
        self.assertIn('href="/stitky.html#preprint">Preprint</a>', html)
        self.assertNotIn('class="research-label"', html)


if __name__ == '__main__':
    unittest.main()
