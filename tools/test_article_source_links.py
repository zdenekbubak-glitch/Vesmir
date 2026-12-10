import unittest

from build_static import additional_source_links, article_summary_html, primary_source_links


REPORT = 'https://news.example.org/report'
PUBLISHED = 'https://doi.org/10.0000/example'
PREPRINT = 'https://arxiv.org/abs/1234.56789'


class ArticleSourceTests(unittest.TestCase):
    def test_explicit_pair_prefers_published_and_preserves_additional_links(self):
        item = {'url': REPORT, 'original_source_url': PUBLISHED, 'additional_sources': [
            {'title': 'Původní studie (preprint)', 'url': PREPRINT},
            {'title': 'Původní studie', 'url': PUBLISHED},
        ]}
        for detail in (False, True):
            links = primary_source_links(item, detail=detail)
            self.assertIn(f'href="{PUBLISHED}"', links)
            self.assertIn(f'href="{REPORT}"', links)
            self.assertIn('Původní studie →', links)
            self.assertIn('Zdroj zprávy →', links)
            self.assertNotIn(PREPRINT, links)
        self.assertIn(PREPRINT, additional_source_links(item))
        self.assertNotIn(PUBLISHED, additional_source_links(item))

    def test_explicit_preprint_and_ambiguous_pairs(self):
        item = {'url': REPORT, 'additional_sources': [
            {'title': 'Původní studie (preprint)', 'url': PREPRINT},
        ]}
        self.assertIn('Původní studie (preprint) →', primary_source_links(item))
        item['additional_sources'].append(
            {'title': 'Původní studie (preprint)', 'url': 'https://arxiv.org/abs/1234.56790'}
        )
        self.assertIn('Původní zdroj →', primary_source_links(item))

    def test_legacy_sources_keep_their_destinations(self):
        item = {'url': REPORT, 'original_source_url': PUBLISHED, 'additional_sources': [
            {'title': 'Navazující studie', 'url': PREPRINT},
        ]}
        self.assertIn(f'href="{REPORT}"', primary_source_links(item))
        self.assertIn(f'href="{PUBLISHED}"', primary_source_links(item, detail=True))
        self.assertIn(PREPRINT, additional_source_links(item))
        self.assertIn('Původní zdroj →', primary_source_links({'url': 'http://arxiv.org/abs/1234.56789'}))

    def test_only_exact_hubble_tension_forms_link_once(self):
        target = '/kosmopedie/co-je-hubbleovo-napeti.html'
        for phrase in ('Hubbleovo napětí', 'Hubbleova napětí', 'Hubbleovu napětí',
                       'Hubbleově napětí', 'Hubbleovým napětím'):
            with self.subTest(phrase=phrase):
                result = article_summary_html(f'{phrase}.\n\nProč je to zajímavé: {phrase}.')
                self.assertEqual(result.count(target), 1)
                self.assertIn(f'<a href="{target}">{phrase}</a>', result)
        self.assertNotIn(target, article_summary_html('Hubbleova konstanta, Hubbleově toku, Hubbleovou konstantou'))
