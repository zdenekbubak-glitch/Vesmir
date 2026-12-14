import unittest

from build_static import article_perex


class ArticlePerexTests(unittest.TestCase):
    def test_explicit_perex_takes_precedence_even_if_short(self):
        self.assertEqual(article_perex({'perex': 'Krátký redakční perex.', 'summary': 'Jiný text.'}),
                         'Krátký redakční perex.')

    def test_summary_adds_whole_sentences_to_reach_the_target(self):
        sentence = 'Astronomové porovnali měření ze dvou nezávislých souborů dat.'
        text = ' '.join([sentence] * 4)
        expected = ' '.join([sentence] * 3)
        self.assertGreaterEqual(len(expected), 180)
        self.assertEqual(article_perex({'summary': text}), expected)

    def test_long_explicit_perex_uses_only_its_complete_sentence_prefix(self):
        sentence = 'Redakce popsala výsledky studie včetně jejího kontextu.'
        text = ' '.join([sentence] * 8)
        expected = ' '.join([sentence] * (281 // (len(sentence) + 1)))
        self.assertEqual(article_perex({'perex': text, 'summary': 'Jiný text.'}), expected)

    def test_short_summary_avoids_takeaway_and_ignores_blank_perex(self):
        self.assertEqual(article_perex({'perex': ' ', 'summary': 'Krátká věta.\n\nProč je to zajímavé: Dovětek.'}),
                         'Krátká věta.')

    def test_overlong_first_sentence_is_trimmed_without_inventing_content(self):
        summary = 'Dlouhé souvětí ' + 'pokračuje ' * 45 + 'a končí.'
        result = article_perex({'summary': summary})
        self.assertLessEqual(len(result), 280)
        self.assertTrue(result.endswith('…'))
        self.assertTrue(summary.startswith(result[:-1] + ' '))

    def test_abbreviations_and_initials_do_not_split_sentences(self):
        first = 'Výsledek pomohla ověřit analýza, kterou provedl J. Novák.'
        second = 'K porovnání použil nezávislá data, např. Měření z katalogu, jehož první verzi vědci zveřejnili loni.'
        third = 'Závěr studie je třeba posuzovat podle dostupných dat, jejichž rozsah byl omezený.'
        summary = ' '.join((first, second, third, 'Další věta.'))
        self.assertEqual(article_perex({'summary': summary}), ' '.join((first, second, third)))
