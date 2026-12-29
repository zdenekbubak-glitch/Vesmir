import unittest

from editorial import inline, markdown


class EditorialInlineTests(unittest.TestCase):
    def test_italics_and_bold(self):
        self.assertEqual(
            inline('**Galaxie** má *z* = 14,44 (*Little Red Dots*).'),
            '<strong>Galaxie</strong> má <em>z</em> = 14,44 (<em>Little Red Dots</em>).',
        )

    def test_links_keep_urls_literal(self):
        self.assertEqual(
            inline('**[*Název*](https://example.org/a*b*c?x=**y**&a=1)**'),
            '<strong><a href="https://example.org/a*b*c?x=**y**&amp;a=1"><em>Název</em></a></strong>',
        )
        self.assertEqual(inline('https://example.org/a*b*c'), 'https://example.org/a*b*c')
        self.assertEqual(inline('[*Text*](javascript:alert)'), '<em>Text</em>')

    def test_notes_and_html_remain_safe(self):
        self.assertEqual(
            markdown('*<b>text</b>* [1] [2]', ('1',)),
            '<p><em>&lt;b&gt;text&lt;/b&gt;</em> <a href="#poznamka-1" aria-label="Poznámka 1">[1]</a> [2]</p>',
        )
        self.assertIn('id="poznamka-1" tabindex="-1"', markdown('- 1. Zdroj', note_targets=True))

    def test_unmatched_markers_stay_literal(self):
        self.assertEqual(inline('3 * 4 * 5 a **nedokončeno'), '3 * 4 * 5 a **nedokončeno')
