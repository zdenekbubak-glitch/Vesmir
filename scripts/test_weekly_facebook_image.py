import json
from contextlib import chdir
from io import BytesIO
import os
from datetime import date, datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

import weekly_facebook_image as weekly
import social_tracking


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

    def test_january_window_and_pilot_boundary(self):
        start = date(2026, 12, 6)
        zone = ZoneInfo('Europe/Prague')
        for enabled in (True, False):
            self.assertEqual(3, weekly.scheduled_index(start, datetime(2026, 12, 27, 19, 15, tzinfo=zone), enabled))
        for day in range(1, 32):
            for hour, minute in ((19, 14), (19, 15), (21, 14), (21, 15)):
                now = datetime(2027, 1, day, hour, minute, tzinfo=zone)
                expected = {3: 4, 10: 5, 17: 6, 24: 7}.get(day) if (hour, minute) in ((19, 15), (21, 14)) else None
                self.assertEqual(expected, weekly.scheduled_index(start, now, True))
                self.assertIsNone(weekly.scheduled_index(start, now, False))

    def test_eight_distinct_gallery_targets_and_native_image_payloads(self):
        keys = set()
        for index in range(8):
            item, key, target, _, payload = weekly.plan(index)
            self.assertTrue(target.endswith('#img-' + item['id']))
            self.assertIn('utm_content=' + key, payload['text'])
            self.assertEqual({'facebook': {'type': 'post'}}, payload['metadata'])
            self.assertEqual(1, len(payload['assets']))
            self.assertIn('image', payload['assets'][0])
            keys.add(key)
        self.assertEqual(8, len(keys))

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
                    weekly.publish(4, datetime.now(ZoneInfo('Europe/Prague')))
                weekly.publish(4, datetime.now(ZoneInfo('Europe/Prague')))
                send.assert_called_once()
            self.assertEqual('attempt_reserved', json.loads(path.read_text())[0]['status'])

    def test_buffer_acceptance_retains_pending_status(self):
        with patch.object(weekly, 'read_ledger', return_value=[]), patch.object(weekly, 'record') as record, patch.object(weekly, 'verify_public_asset'), \
             patch.dict(os.environ, {'BUFFER_API_KEY': 'offline'}), \
             patch.object(weekly, 'buffer_post', return_value={'id': 'test', 'status': 'scheduled',
                                                               'assets': [{'mimeType': 'image/jpeg'}]}):
            weekly.publish(4, datetime.now(ZoneInfo('Europe/Prague')))
        self.assertEqual(['attempt_reserved', 'scheduled'], [call.args[0]['status'] for call in record.call_args_list])

    def test_known_post_id_is_saved_and_rechecked_until_image_and_publication_are_confirmed(self):
        now = datetime.now(ZoneInfo('Europe/Prague'))
        created = {'id': 'known-id', 'status': 'scheduled', 'assets': []}
        response = BytesIO(json.dumps({'data': {'createPost': {'post': created}}}).encode())
        with patch.object(weekly, 'read_ledger', return_value=[]), patch.object(weekly, 'record') as record, patch.object(weekly, 'verify_public_asset'), \
             patch.dict(os.environ, {'BUFFER_API_KEY': 'offline'}), \
             patch.object(weekly, 'urlopen', return_value=response):
            weekly.publish(0, now)
        pending = record.call_args.args[0]
        self.assertEqual(('known-id', 'scheduled', 'attachment_pending', 'pending'), tuple(
            pending[key] for key in ('platform_id', 'buffer_status', 'status', 'attachment_status')))

        with tempfile.TemporaryDirectory() as tmp:
            with chdir(tmp), patch.dict(os.environ, {'BUFFER_API_KEY': 'offline'}):
                ledger = Path('data/social_posts.json')
                ledger.parent.mkdir()
                for assets, buffer_status, expected in (
                    ([], 'sent', 'attachment_pending'),
                    ([{'mimeType': 'image/jpeg'}], 'scheduled', 'scheduled'),
                    ([{'mimeType': 'image/jpeg'}], 'sent', 'sent'),
                ):
                    ledger.write_text(json.dumps([pending]), encoding='utf-8')
                    reply = {'data': {'post': dict(created, status=buffer_status, assets=assets)}}
                    with patch.object(social_tracking, '_rechecked', False), \
                         patch('urllib.request.urlopen', return_value=BytesIO(json.dumps(reply).encode())) as lookup:
                        social_tracking.recheck_pending()
                    self.assertIn('assets { mimeType }', json.loads(lookup.call_args.args[0].data)['query'])
                    rows = social_tracking.SPOOL.read_text(encoding='utf-8').splitlines()
                    updated = json.loads(rows[-1])
                    self.assertEqual(expected, updated['status'])
                    self.assertEqual(buffer_status, updated['buffer_status'])
                    self.assertEqual('confirmed' if assets else 'pending', updated['attachment_status'])
                    self.assertEqual('known-id', updated['platform_id'])
