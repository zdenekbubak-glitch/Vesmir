import io
import os
from contextlib import redirect_stdout
from datetime import datetime, timezone
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import requests

import facebook_newsletter_pilot as pilot


class PilotTests(TestCase):
    def setUp(self):
        self.http = Mock()
        self.http.post.return_value = Mock(status_code=200)
        self.http.post.return_value.json.return_value = {
            'data': {'createPost': {'__typename': 'PostActionSuccess',
                                    'post': {'id': 'mock-id', 'status': 'sent'}}}}
        self.claim = Mock(return_value='claim')
        for p in (
            patch.object(pilot, 'Contents', return_value=self.claim),
            patch.object(pilot, 'verify_public_asset'),
            patch.dict(os.environ, dict(FB_NEWSLETTER_PILOT_ENABLED='true', BUFFER_API_KEY='mock',
                                        GH_TOKEN='mock', GITHUB_REPOSITORY='owner/mock', FB_NEWSLETTER_PILOT_RESERVE_ENABLED='')),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.claim.create.return_value = 'claim'

    def run_slot(self, day, hour=17, minute=30):
        now = datetime.fromisoformat(day).replace(hour=hour, minute=minute, tzinfo=timezone.utc)
        pilot.run(now, publish=True, http=self.http)

    def test_all_six_native_posts_and_tracking(self):
        with redirect_stdout(io.StringIO()) as preview:
            pilot.run(datetime.now(timezone.utc), http=self.http)
        self.assertEqual(preview.getvalue().count('18:30 Europe/Prague'), 8)
        self.http.post.assert_not_called()
        for row in list(pilot.load_posts().values())[:6]:
            self.run_slot(row['date'])
            data = self.http.post.call_args.kwargs['json']['variables']['input']
            self.assertEqual(data, pilot.plan(row))
            links = [line for line in data['text'].splitlines() if line.startswith('https:')]
            self.assertEqual(len(links), 1)
            parts = urlsplit(links[0])
            self.assertEqual(parts.fragment, 'odber')
            self.assertEqual(parse_qs(parts.query), {
                'utm_source': ['facebook'], 'utm_medium': ['social'],
                'utm_campaign': ['kosmonovinky'], 'utm_content': [row['key']], 'utm_term': ['newsletter'],
            })
            self.assertEqual(data['metadata'], {'facebook': {'type': 'post'}})
            self.assertEqual(len(data['assets']), 1)
            self.assertEqual(data['assets'][0]['image']['metadata']['altText'], row['alt'])
            self.assertEqual(data['channelId'], pilot.CHANNEL)
            self.assertIn(pilot.CREDIT, data['text'])
        self.assertEqual(self.http.post.call_count, 6)

    def test_reserve_requires_separate_flag_and_stops_after_february_20(self):
        for day in pilot.DATES[6:]:
            self.run_slot(day)
        self.claim.create.assert_not_called()
        self.http.post.assert_not_called()
        with patch.dict(os.environ, {'FB_NEWSLETTER_PILOT_RESERVE_ENABLED': 'true'}):
            for day in pilot.DATES[6:]:
                self.run_slot(day,17,29)
                self.run_slot(day,18,0)
            self.run_slot('2027-02-27')
            self.http.post.assert_not_called()
            for day in pilot.DATES[6:]:
                self.run_slot(day)
                self.assertIn(pilot.load_posts()[day]['key'],
                              self.http.post.call_args.kwargs['json']['variables']['input']['text'])
        self.assertEqual(self.http.post.call_count, 2)

    def test_time_limits_and_enable_flag(self):
        for day, hour, minute in [('2027-01-02',17,29), ('2027-02-06',18,0),
                                  ('2027-02-13',17,30), ('2027-01-03',17,30),
                                  ('2026-12-26',17,30)]:
            self.run_slot(day, hour, minute)
        with patch.dict(os.environ, {'FB_NEWSLETTER_PILOT_ENABLED': ''}):
            with self.assertRaises(SystemExit):
                self.run_slot('2027-01-02')
        self.claim.create.assert_not_called()
        self.http.post.assert_not_called()

    def test_timeout_reserves_once_and_repeat_cannot_send(self):
        self.claim.create.side_effect = ['reserved', None]
        self.http.post.side_effect = requests.Timeout('private provider data')
        with self.assertRaisesRegex(RuntimeError, 'Nejasný výsledek'):
            self.run_slot('2027-01-02')
        self.run_slot('2027-01-02')
        self.http.post.assert_called_once()
        self.assertEqual([call.args[0] for call in self.claim.create.call_args_list],
                         ['.github/newsletter-attempts/2027-01-02'] * 2)

    def test_asset_failure_and_uncertain_claim_never_post(self):
        with patch.object(pilot, 'verify_public_asset', side_effect=ValueError):
            with self.assertRaises(ValueError):
                self.run_slot('2027-02-06')
        self.claim.create.assert_not_called()
        self.claim.create.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            self.run_slot('2027-02-06')
        self.http.post.assert_not_called()

    def test_buffer_typed_error_is_reported_without_retry(self):
        self.http.post.return_value.json.return_value = {'data': {'createPost': {
            '__typename': 'InvalidInputError', 'message': 'Failed to download image URL private-data',
        }}}
        with redirect_stdout(io.StringIO()) as logs:
            with self.assertRaises(RuntimeError):
                self.run_slot('2027-02-06')
        self.assertIn('media URL or download', logs.getvalue())
        self.assertNotIn('private-data', logs.getvalue())
        self.http.post.assert_called_once()
