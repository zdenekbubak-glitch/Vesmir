"""Checks for the opt-in Kosmopedie bibliography."""
import unittest

from build_explainery import numbered_sources, render_body, render_numbered_sources, search_record


class ExplainerNotesTests(unittest.TestCase):
    def test_existing_markdown(self):
        self.assertEqual(render_body('[1] [Detail](https://example.com/)'),
                         '<p>[1] <a href="https://example.com/">Detail</a></p>')
        entry = {'_slug': 'test', 'sections': [{'heading': 'Zdroje', 'body': 'Skrytý zdroj'}]}
        self.assertNotIn('Skrytý zdroj', search_record(entry)['blocks'])

    def test_render_and_search(self):
        entry = {'_slug': 'test', 'numbered_notes': True, 'sections': [
            {'heading': 'Výklad', 'body': '<script> [1] [Detail](https://example.com/)'},
            {'heading': 'Vysvětlivky a zdroje', 'body': '- 1. [Zdroj](https://example.com/)'},
        ]}
        notes = numbered_sources(entry)
        body = render_body(entry['sections'][0]['body'], lambda n: f'<a href="#poznamka-{n}">[{n}]</a>')
        self.assertIn('&lt;script&gt;', body)
        self.assertIn('href="#poznamka-1"', body)
        self.assertIn('href="https://example.com/"', body)
        sources = render_numbered_sources(notes, {'1': ['odkaz-1-1', 'odkaz-1-2']})
        self.assertIn('id="poznamka-1"', sources)
        self.assertIn('href="#odkaz-1-1"', sources)
        self.assertIn('href="#odkaz-1-2"', sources)
        self.assertNotIn('Zdroj', search_record(entry)['blocks'])

    def test_duplicate_and_invalid_numbers(self):
        for body in ('- 1. A\n- 1. B', '- 01. A', '- 2. A'):
            with self.subTest(body=body), self.assertRaises(ValueError):
                numbered_sources({'sections': [{'heading': 'Vysvětlivky a zdroje', 'body': body}]})
