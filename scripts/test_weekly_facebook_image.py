import json
import os
from datetime import date, datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

import weekly_facebook_image as weekly


class WeeklyImageTests(unittest.TestCase):
    def test_sunday_window_across_dst_and_end_of_pilot(self):
        zone = ZoneInfo('Europe/Prague')
        start = date(2026, 10, 18)
        for day, hour, minute, expected in (
            (18, 19, 14, None), (18, 19, 15, 0), (19, 19, 15, None),
            (25, 19, 15, 1), (25, 21, 15, None),
        ):
            self.assertEqual(expected, weekly.pilot_index(start, datetime(2026, 10, day, hour, minute, tzinfo=zone)))
        self.assertIsNone(weekly.pilot_index(start, datetime(2026, 11, 15, 19, 15, tzinfo=zone)))

    def test_four_distinct_gallery_targets_and_native_image_payloads(self):
        keys = set()
        for index in range(4):
            item, key, target, _, payload = weekly.plan(index)
            self.assertTrue(target.endswith('#img-' + item['id']))
            self.assertIn('utm_content=' + key, payload['text'])
            self.assertEqual({'facebook': {'type': 'post'}}, payload['metadata'])
            self.assertEqual(1, len(payload['assets']))
            self.assertIn('image', payload['assets'][0])
            keys.add(key)
        self.assertEqual(4, len(keys))

    def test_timeout_keeps_reservation_and_second_run_cannot_send(self):
        ledger = Path('data/social_posts.json')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'ledger.json'
            path.write_text('[]', encoding='utf-8')
            original_read = Path.read_text

            def read(file, *args, **kwargs):
                return original_read(path if file == ledger else file, *args, **kwargs)

            def save(row):
                path.write_text(json.dumps([row]), encoding='utf-8')

            with patch.object(Path, 'read_text', read), patch.object(weekly, 'record', side_effect=save), \
                 patch.dict(os.environ, {'BUFFER_API_KEY': 'offline'}), patch.object(weekly, 'verify_public_asset'), \
                 patch.object(weekly, 'buffer_post', side_effect=TimeoutError) as send:
                with self.assertRaises(TimeoutError):
                    weekly.publish(0, datetime.now(ZoneInfo('Europe/Prague')))
                weekly.publish(0, datetime.now(ZoneInfo('Europe/Prague')))
                send.assert_called_once()
            self.assertEqual('attempt_reserved', json.loads(path.read_text())[0]['status'])

    def test_buffer_acceptance_retains_pending_status(self):
        with patch.object(weekly, 'record') as record, patch.object(weekly, 'verify_public_asset'), \
             patch.dict(os.environ, {'BUFFER_API_KEY': 'offline'}), \
             patch.object(weekly, 'buffer_post', return_value={'id': 'test', 'status': 'scheduled'}):
            weekly.publish(0, datetime.now(ZoneInfo('Europe/Prague')))
        self.assertEqual(['attempt_reserved', 'scheduled'], [call.args[0]['status'] for call in record.call_args_list])
