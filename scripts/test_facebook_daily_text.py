import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from scripts import fetch_and_update as fetch, social_tracking as tracking
from scripts.facebook_daily_text import facebook_text


ROOT = Path(__file__).resolve().parents[1]
TODAY = date.today().isoformat()
TEXT = [
    'Podle výpočtů obvykle zanikne signál jednotlivých dvojic černých děr v pozadí gravitačních vln.',
    'Autoři srovnávali, co by šlo rozlišit při laserovém měření vzdálenosti Měsíce a družic.',
]
ITEM = {
    'id': '2612.00204', 'title': 'Černé díry skryté v pozadí gravitačních vln',
    'summary': ('Podle výpočtů laserové měření zřejmě nerozliší signál jednotlivých dvojic černých děr. '
                'Studie pracuje např. s daty o Měsíci.\n\nProč je to zajímavé: '
                'Kolektivní signál by mohl pomoci prověřit původ pozadí gravitačních vln.'),
    'lang': 'cs', 'inserted_at': TODAY + 'T08:20:00', 'daily_card_selected': True,
}
LINK = 'https://kosmonovinky.cz/clanky/clanek-261200204.html?utm_source=facebook'


class FacebookDailyTests(unittest.TestCase):
    def test_generated_and_fallback_stay_grounded_and_end_with_the_link(self):
        self.assertEqual(' '.join(TEXT) + '\n\n' + LINK,
                         facebook_text({**ITEM, 'facebook_cs': TEXT}, LINK))
        expected = (ITEM['summary'].split('. ')[0] + '. '
                    'Kolektivní signál by mohl pomoci prověřit původ pozadí gravitačních vln.\n\n' + LINK)
        for invalid in (None, 'starý formát', [TEXT[0], {}], ['My to víme.', TEXT[1]],
                        [ITEM['title'] + '.', TEXT[1]], ['Klikněte na https://example.com.', TEXT[1]],
                        ['Dvě věty. Jedna je navíc.', TEXT[1]], ['The team tested the model.', 'It used new data.']):
            with self.subTest(invalid=invalid):
                self.assertEqual(expected, facebook_text({**ITEM, 'facebook_cs': invalid}, LINK))

    def test_existing_translation_request_supplies_the_optional_field(self):
        response = dict(title_cs=ITEM['title'], summary_cs=ITEM['summary'], facebook_cs=TEXT)
        client = Mock()
        client.chats.create.return_value.send_message.return_value.text = json.dumps(response)
        with patch.object(fetch, 'translation_glossary', return_value=''):
            self.assertEqual(response, fetch.summarize_czech(client, 'Original title', 'Abstract', LINK, facebook=True))
            chat = client.chats.create.return_value
            chat.send_message.assert_called_once()
            self.assertIn('"facebook_cs"', chat.send_message.call_args.args[0])
            chat.send_message.reset_mock()
            result = fetch.summarize_czech(client, 'Original title', 'Abstract', LINK)
            self.assertNotIn('facebook_cs', result)
            self.assertNotIn('"facebook_cs"', chat.send_message.call_args.args[0])

    def test_workflow_uses_same_article_tracking_preview_and_receipt(self):
        workflow = (ROOT / '.github/workflows/daily-cosmo.yml').read_text(encoding='utf-8')
        step = workflow.split('- name: Post daily link to Facebook via Buffer', 1)[1]
        script = dedent(step.split("python3 << 'EOF'\n", 1)[1].split('          EOF', 1)[0])
        item = {**ITEM, 'facebook_cs': TEXT}
        other = {**ITEM, 'id': '99', 'inserted_at': TODAY + 'T08:21:00', 'daily_card_selected': False}
        items = [other, item]
        target = tracking.article_url(item, items)
        key = tracking.post_key('facebook', 'daily', TODAY)
        mock_post = {'id': 'buffer-test-id', 'status': 'sent'}
        mock_response = SimpleNamespace(status_code=200, text='', raise_for_status=lambda: None,
                                        json=lambda: {'data': {'createPost': {'post': mock_post}}})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'news.json'
            path.write_text(json.dumps(items), encoding='utf-8')
            with patch('requests.post', return_value=mock_response) as post, \
                 patch.dict(os.environ, {'BUFFER_API_KEY': 'offline-fixture'}), \
                 patch('pathlib.Path', side_effect=lambda name: path if name == 'data/news.json' else Path(name)), \
                 patch.object(tracking, 'SPOOL', Path(tmp) / 'receipt.jsonl'), patch.object(tracking, 'recheck_pending'):
                exec(compile(script, 'facebook workflow', 'exec'), {})
                post.assert_called_once()
                payload = post.call_args.kwargs['json']['variables']['input']
                self.assertEqual(payload['mode'], 'shareNow')
                self.assertEqual(payload['assets'], [])
                link = payload['metadata']['facebook']['linkAttachment']['url']
                self.assertEqual(link, tracking.tracked_url(target, 'facebook', 'daily', key))
                self.assertEqual(parse_qs(urlsplit(link).query)['utm_content'], [key])
                self.assertEqual(payload['text'], ' '.join(TEXT) + '\n\n' + link)
                record = json.loads(tracking.SPOOL.read_text(encoding='utf-8'))
                self.assertEqual((record['key'], record['platform_id'], record['target'], record['status']),
                                 (key, 'buffer-test-id', target, 'sent'))


if __name__ == '__main__':
    unittest.main()
