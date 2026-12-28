"""Offline regression tests for today's case and the fail-closed paths."""
import hashlib
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from compare_article_selection import CONFIG, select_for_card
import generate_x_card as generator
from social_tracking import pick_daily_link_item
from x_card_recheck import primary_study, recheck

TODAY = datetime.now(timezone.utc).date().isoformat()
URL = 'https://www.sciencedaily.com/releases/2026/12/261201005902.htm'
DOI = '10.3847/1538-4357/aeb9cc'
PAPER = 'Evolving Dark Energy Is Vacuum Energy After All'
POST = {'id': URL, 'inserted_at': TODAY + 'T09:00:00+00:00', 'lang': 'cs',
        'title': 'Fyzika držící pohromadě atomová jádra by mohla rozpínat vesmír',
        'summary': 'Vědci navrhují nové vysvětlení pro zrychlené rozpínání vesmíru.'}
ROW = {'id': URL, 'url': URL, 'score': 19,
       'original_title': 'The same physics that holds matter together could be driving the universe apart',
       'signals': {'math_per_100_words': 0},
       'rating': {'technicality': 2, 'accessibility': 4, 'hype_risk': 4, 'evidence_type': 'theory'}}
DRAFT = {'card_title': 'Mohla by fyzika atomových jader pomoci vysvětlit temnou energii?',
         'card_body': 'Vědci navrhují teoretické vysvětlení zrychleného rozpínání vesmíru.',
         'x_text': 'Mohla by fyzika atomových jader pomoci vysvětlit temnou energii? Studie představuje teoretický model zrychleného rozpínání vesmíru.'}
QUOTE = ('We investigate a physically motivated model of dynamical dark energy '
         'arising from the nonperturbative topological structure of the Quantum Chromodynamics vacuum.')
ABSTRACT = QUOTE + (' The model introduces no new fundamental field or propagating degree of freedom. '
                    'We compare its predictions with existing cosmological observations '
                    'and discuss important limits on the interpretation of the results from that particular dataset.')
CHECK = {'same_study': True, 'supported': True, 'uncertainty_preserved': True,
         'requires_qualification': True, 'hype_risk': 2, 'evidence': QUOTE}
STUDY = {'url': 'https://doi.org/' + DOI, 'title': PAPER, 'abstract': ABSTRACT}
CONF = json.loads(CONFIG.read_text(encoding='utf-8'))


class Response:
    def __init__(self, value):
        self.body = value.encode()
        self.status_code = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def iter_content(self, chunk_size):
        yield self.body


class RecheckTests(unittest.TestCase):
    def select(self, rows, posts, history=()):
        called = []
        chosen = select_for_card(rows, posts, history, TODAY, CONF,
                                 on_hype_only=lambda post, row: called.append(post['id']))
        return chosen, called

    def test_only_hype_may_request_one_new_assessment(self):
        self.assertEqual(self.select([ROW], [POST]), (None, [URL]))
        other = dict(POST, id='other')
        lower = dict(ROW, id='other', score=13)
        self.assertEqual(self.select([ROW, lower], [POST, other]), (None, [URL]))

    def test_not_if_normal_eligible_already_chosen_or_other_gate_failed(self):
        other = dict(POST, id='other')
        normal = dict(ROW, id='other', rating=dict(ROW['rating'], hype_risk=2))
        self.assertEqual(self.select([ROW, normal], [POST, other]), (other, []))
        self.assertEqual(self.select([ROW], [POST], [dict(POST, daily_card_selected=True)]), (None, []))
        for row, post in [(dict(ROW, score=11), POST),
                          (dict(ROW, rating=dict(ROW['rating'], technicality=4)), POST),
                          (ROW, dict(POST, lang='en')),
                          (ROW, dict(POST, summary='Vzorec f = 1 se nepoužívá.'))]:
            self.assertEqual(self.select([row], [post]), (None, []))

    def test_math_evidence_is_eligible_when_other_card_checks_pass(self):
        row = dict(ROW, score=22, rating=dict(ROW['rating'], evidence_type='mathematical', hype_risk=2))
        self.assertEqual(self.select([row], [POST]), (POST, []))

    def test_math_evidence_does_not_bypass_other_card_checks(self):
        row = dict(ROW, score=22, rating=dict(ROW['rating'], evidence_type='mathematical', hype_risk=2))
        for label, candidate, post in (
            ('accessibility', dict(row, rating=dict(row['rating'], accessibility=2)), POST),
            ('technicality', dict(row, rating=dict(row['rating'], technicality=4)), POST),
            ('score', dict(row, score=11), POST),
            ('abstract', dict(row, signals={'math_per_100_words': CONF['math_threshold']}), POST),
            ('title', row, dict(POST, title='Proč platí f = 1')),
            ('lead', row, dict(POST, summary='Platí f = 1.')),
            ('translation', row, dict(POST, needs_translation=True)),
        ):
            with self.subTest(check=label):
                self.assertEqual(self.select([candidate], [post]), (None, []))
        hype = dict(row, rating=dict(row['rating'], hype_risk=4))
        self.assertEqual(self.select([hype], [POST]), (None, [URL]))

    def test_source_for_actual_daily_story_uses_the_cited_doi(self):
        page = ('<strong>Journal Reference</strong>:</p><ol class="journal">'
                f'<li><strong>{PAPER}</strong><a href="http://dx.doi.org/{DOI}">DOI</a></li></ol>')
        def read(url, **options):
            self.assertFalse(options['allow_redirects'])
            if url == URL:
                return Response(page)
            self.assertEqual(url, 'https://api.crossref.org/works/' + DOI)
            return Response(json.dumps({'message': {'DOI': DOI, 'type': 'journal-article',
                                                     'title': [PAPER], 'abstract': ABSTRACT}}))
        self.assertEqual(primary_study(ROW, get=read), STUDY)
        self.assertIsNone(primary_study(dict(ROW, url='https://example.com/'), get=read))
        self.assertIsNone(primary_study(ROW, get=lambda *a, **k: Response(page.replace('Journal Reference', 'More reading'))))

    def evaluate(self, assessment=CHECK, draft=DRAFT, study=STUDY):
        calls = []
        def generate(**args):
            calls.append(args)
            return SimpleNamespace(text=json.dumps(draft if len(calls) == 1 else assessment))
        model = SimpleNamespace(models=SimpleNamespace(generate_content=generate))
        result = recheck(POST, ROW, client=model, model='test', find_study=lambda _: study)
        return result, calls

    def test_grounded_draft_passes_and_no_article_mutation(self):
        orig = dict(POST)
        copy, calls = self.evaluate()
        self.assertEqual(copy, DRAFT)
        self.assertEqual(len(calls), 2)
        self.assertEqual(POST, orig)
        self.assertIn('proposed_copy', json.loads(calls[1]['contents']))

    def test_fail_closed_on_unverified_or_overstated_copy(self):
        self.assertEqual(self.evaluate(study=None), (None, []))
        for check in (dict(CHECK, hype_risk=3), dict(CHECK, hype_risk=True),
                      dict(CHECK, evidence='A likely-looking but fabricated evidence statement.'),
                      dict(CHECK, uncertainty_preserved=False), dict(CHECK, same_study=False)):
            self.assertIsNone(self.evaluate(assessment=check)[0])
        self.assertIsNone(self.evaluate(draft=dict(DRAFT, card_title='Fyzika jader vysvětluje temnou energii.'))[0])
        self.assertIsNone(self.evaluate(draft=dict(DRAFT, x_text=DRAFT['x_text'] + ' https://example.com'))[0])

    def test_manifest_binds_x_copy_and_image_after_release_without_affecting_fb_bs(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            news, image, copy, manifest = (folder / f for f in ('news.json', 'daily.jpg', 'copy.json', 'manifest.json'))
            alternate = dict(POST, id='alternate', inserted_at=TODAY + 'T10:00:00+00:00')
            copy.write_text(json.dumps({'id': URL, 'day': TODAY, 'copy': DRAFT}), encoding='utf-8')
            news.write_text(json.dumps([POST, alternate]), encoding='utf-8')
            def render(item, out, *, require_full_copy):
                self.assertEqual(out, image)
                self.assertTrue(require_full_copy)
                self.assertEqual(item['title'], DRAFT['card_title'])
                self.assertEqual(item['summary'], DRAFT['card_body'])
                image.write_bytes(b'current card')
                return True
            with patch.dict(os.environ, {'KN_X_RECHECK_FILE': str(copy)}), \
                 patch.object(generator, 'NEWS_FILE', news), patch.object(generator, 'OUT_PATH', image), \
                 patch.object(generator, 'generate', side_effect=render):
                generator.generate_for_workflow(manifest)
                built = json.loads(manifest.read_text())
                self.assertEqual(built, {'id': URL, 'copy': DRAFT, 'day': TODAY,
                                         'sha256': hashlib.sha256(b'current card').hexdigest()})
                entries = json.loads(news.read_text())
                self.assertEqual(entries[0], POST)
                self.assertEqual(pick_daily_link_item(entries, TODAY), alternate)
                news.write_text(json.dumps([alternate]), encoding='utf-8')
                generator.generate_for_workflow(manifest)
                self.assertFalse(manifest.exists())


if __name__ == '__main__':
    unittest.main()
