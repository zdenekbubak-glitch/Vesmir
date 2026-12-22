import copy
import sqlite3
import unittest

from gate import sha256
from release_dispatch import dispatch
from test_gate import DAY, SRC, MORN, MARK, REF, PATH, EVENT


class DispatchTest(unittest.TestCase):
    def setUp(self):
        self.marker = copy.deepcopy(MARK)
        self.live = {"https://kosmonovinky.cz/data/news.json": b"news",
                     next(iter(MARK["pages"])): b"page"}
        self.calls = []
        targets = {}
        for channel, payload in self.marker["channels"].items():
            targets[channel] = payload["article_url"]
            payload["image_url"] = f"https://kosmonovinky.cz/assets/{channel}.jpg"
            payload["image_sha256"] = sha256(channel.encode())
            self.live[payload["image_url"]] = channel.encode()
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE attempts (day TEXT, channel TEXT, PRIMARY KEY (day, channel))")

        def claim(day, channel):
            with db:
                return db.execute("INSERT OR IGNORE INTO attempts VALUES (?, ?)", (day, channel)).rowcount == 1

        def publisher(channel, payload):
            self.calls.append((channel, payload["text"]))
            if channel == "x":
                raise TimeoutError
            return "accepted"

        self.args = dict(
            event=dict(EVENT, sender=dict(EVENT["sender"], id=123)), changed=[(PATH, "A")],
            marker_path=PATH, release_ref=REF, owner_id=123, today=DAY, source_sha=SRC,
            source_news=b"news", read_live=self.live.__getitem__, morning_sha=MORN,
            morning_run=123, morning_lead=MARK["x_lead"], channel_targets=targets,
            tracked_url=lambda url, channel, day: url + "?utm_source=" + channel,
            was_published=lambda day, channel: False, claim=claim, publish=publisher,
        )

    def test_timeout_and_repeat(self):
        self.assertEqual(dispatch(self.marker, **self.args)["x"], "ambiguous")
        self.assertEqual(set(dispatch(self.marker, **self.args).values()), {"claim-conflict"})
        self.assertEqual(len(self.calls), 3)

    def test_missing_approval_and_wrong_owner(self):
        with self.assertRaises(ValueError):
            dispatch(dict(self.marker, approved=False), **self.args)
        with self.assertRaises(ValueError):
            dispatch(self.marker, **dict(self.args, owner_id=234))
        self.assertEqual(self.calls, [])

    def test_drift(self):
        self.live[next(iter(MARK["pages"]))] = b"later edit"
        with self.assertRaises(ValueError):
            dispatch(self.marker, **self.args)
        self.assertEqual(self.calls, [])

    def test_no_x_and_previous_receipt(self):
        self.marker["channels"].pop("x")
        self.marker["x_lead"] = None
        self.args["channel_targets"].pop("x")
        result = dispatch(self.marker, **dict(self.args, morning_lead=None,
                          was_published=lambda day, channel: channel == "facebook"))
        self.assertEqual(result, {"bluesky": "accepted", "facebook": "recorded"})
        self.assertEqual(self.calls[0][1], self.marker["channels"]["bluesky"]["text"])
