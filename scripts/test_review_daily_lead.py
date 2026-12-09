"""Offline regression tests for the optional pre-card lead review."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from PIL import Image

import review_daily_lead as lead
from social_tracking import article_url

DAY = '2026-12-09'
ONE = {'id': '2612.13556v1', 'url': 'http://arxiv.org/abs/2612.13556v1',
       'original_title': 'A pulsar-timing limit on the nearest objects to the Solar System',
       'lang': 'cs', 'summary': 'Pozorování pulsarů stanovilo mez pro neviditelné kompaktní těleso.',
       'title': 'Časování pulsarů odhalilo nejbližší černou díru',
       'daily_card_selected': True, 'inserted_at': DAY + 'T08:20:00+00:00',
       'daily_image_fallback': {'reason': 'fallback'}}
OTHER = {**ONE, 'id': '2612.00001v1', 'daily_card_selected': False}
EVIDENCE = 'We find no evidence for a signal from a nearby unknown object.'
STUDY = {'url': ONE['url'].replace('http:', 'https:'), 'title': ONE['original_title'],
         'abstract': EVIDENCE}
BETTER = 'Časování pulsarů stanovilo mez pro blízké neviditelné těleso'
PROPOSED = {'title_problem': True, 'title': BETTER, 'image_problem': True, 'image': 'real-pulsars'}
VERIFIED = {'title_ok': True, 'image_ok': True, 'evidence': EVIDENCE}


class LeadTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.site = Path(tmp.name)
        self.key = lead.key_for(ONE, 'news')
        self.write(lead.NEWS, [ONE, OTHER])
        self.write(lead.ASSIGNMENTS, {self.key: 'wrong', lead.key_for(OTHER, 'news'): 'wrong'})
        self.write(lead.PREVIEWS, {ONE['id']: {'href': '/clanky/fixed.html', 'html': 'old'},
                                  OTHER['id']: {'href': '/clanky/other.html', 'html': 'other'}})
        catalog = []
        for identity, caption in [('wrong', 'Srážka neutronových hvězd'),
                                  ('real-pulsars', 'Časování pulsarů stanoví mez')]:
            thumb = f'assets/article-images/thumbs/{identity}.webp'
            self.make_image(thumb)
            self.make_image(f'assets/article-images/{identity}.jpg')
            catalog.append(dict(id=identity, title=caption, alt=caption, caption=caption,
                                kind='schéma', credit='KN', source='https://kosmonovinky.cz/',
                                license='CC BY 4.0', license_url='https://creativecommons.org/licenses/by/4.0/',
                                thumbnail=thumb))
        self.write('data/article_image_catalog.json', catalog)

    def write(self, name, data):
        file = self.site / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(data), encoding='utf-8')

    def make_image(self, name):
        file = self.site / name
        file.parent.mkdir(parents=True, exist_ok=True)
        Image.new('RGB', (100, 40)).save(file)

    def run_review(self, *answers, before=(), study=STUDY):
        model = Mock(side_effect=answers)
        return lead.review(self.site, before, DAY, ask=model, fetch=lambda ignored: study), model

    def snapshot(self):
        return [(self.site / k).read_bytes() for k in (lead.NEWS, lead.ASSIGNMENTS, lead.PREVIEWS)]

    def test_correct_verified_lead_only_and_keep_existing_url(self):
        result, model = self.run_review(PROPOSED, VERIFIED)
        self.assertIn('titulek i obrázek', result)
        self.assertEqual(model.call_count, 2)
        news = lead.read(self.site, lead.NEWS, [])
        self.assertEqual(news[0]['title'], BETTER)
        self.assertEqual(news[0]['permalink_title'], ONE['title'])
        self.assertEqual(news[0]['summary'], ONE['summary'])
        self.assertEqual(news[0]['daily_card_selected'], True)
        self.assertNotIn('daily_image_fallback', news[0])
        self.assertEqual(news[1], OTHER)
        self.assertEqual(article_url(news[0], news), article_url(ONE, [ONE, OTHER]))
        self.assertEqual(lead.read(self.site, lead.ASSIGNMENTS, {})[self.key], 'real-pulsars')
        previews = lead.read(self.site, lead.PREVIEWS, {})
        self.assertIn('real-pulsars.webp', previews[ONE['id']]['html'])
        self.assertEqual(previews[ONE['id']]['href'], '/clanky/fixed.html')
        self.assertEqual(previews[OTHER['id']]['html'], 'other')
        pics = model.call_args_list[0].args[2]
        self.assertEqual([x[0]['id'] for x in pics], ['wrong', 'real-pulsars'])
        self.assertTrue(all(x[1].startswith(b'\xff\xd8') for x in pics))

    def test_no_better_variant_does_not_change_any_file(self):
        original = self.snapshot()
        _, model = self.run_review({'title_problem': False, 'image_problem': True, 'image': 'made-up'})
        self.assertEqual(model.call_count, 1)
        self.assertEqual(self.snapshot(), original)

    def test_second_check_requires_real_evidence(self):
        original = self.snapshot()
        self.run_review(PROPOSED, {**VERIFIED, 'evidence': 'Invented findings about a completely different subject.'})
        self.assertEqual(self.snapshot(), original)

    def test_negative_verdict_can_confidently_change_only_one_part(self):
        original = self.snapshot()
        self.run_review(PROPOSED, {**VERIFIED, 'image_ok': False})
        self.assertEqual(self.snapshot()[1:], original[1:])
        self.assertEqual(lead.read(self.site, lead.NEWS, [])[0]['title'], BETTER)

    def test_http_and_unavailable_source_fall_back_without_edits(self):
        original = self.snapshot()
        _, model = self.run_review(study=None)
        model.assert_not_called()
        self.assertEqual(self.snapshot(), original)
        fetch = Mock(return_value=STUDY)
        lead.study_for(ONE, None, fetch)
        self.assertEqual(fetch.call_args.args[0]['url'], STUDY['url'])

    def test_does_not_edit_already_published_lead(self):
        original = self.snapshot()
        _, model = self.run_review(before=[ONE])
        model.assert_not_called()
        self.assertEqual(self.snapshot(), original)

    def test_editorial_override_is_not_replaced(self):
        self.write('data/article_image_editorial.json', {'news': {ONE['id']: 'wrong'}})
        before = self.snapshot()
        self.run_review(PROPOSED, VERIFIED)
        self.assertEqual(self.snapshot()[1:], before[1:])

    def test_model_failure_leaves_files_untouched(self):
        original = self.snapshot()
        with self.assertRaises(TimeoutError):
            self.run_review(PROPOSED, TimeoutError())
        self.assertEqual(self.snapshot(), original)

    def test_cli_degrades_even_on_failure(self):
        with patch.dict(lead.os.environ, {'GEMINI_API_KEY': 'dummy'}), \
             patch.object(lead.subprocess, 'check_output', return_value='[]'), \
             patch.object(lead, 'gemini_ask', side_effect=TimeoutError()):
            lead.main()


if __name__ == '__main__':
    unittest.main()
