import json
import os
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import requests

from gate import sha256
from publish_release import Contents, publisher
from release_dispatch import dispatch
from social_tracking import post_key
import test_release_dispatch


class FakeGitHub:
    def __init__(self):
        self.files = set()
        self.lose_response = False

    def put(self, url, *, json, **kwargs):
        assert "sha" not in json
        if url in self.files:
            return SimpleNamespace(status_code=422)
        self.files.add(url)
        if self.lose_response:
            raise requests.Timeout
        return SimpleNamespace(status_code=201, json=lambda: {"commit": {"sha": "a" * 40}})


class IntegrationTests(unittest.TestCase):
    def test_two_instances_and_abandoned_claim(self):
        server = FakeGitHub()
        one = Contents(server, "owner/repo", "fake")
        two = Contents(server, "owner/repo", "fake")
        self.assertTrue(one.claim("2026-12-22", "facebook"))
        self.assertFalse(two.claim("2026-12-22", "facebook"))
        server.lose_response = True
        with self.assertRaises(requests.Timeout):
            one.claim("2026-12-22", "x")
        self.assertFalse(two.claim("2026-12-22", "x"))

    def test_buffer_whole_copy_and_receipt(self):
        posted = []

        def fake_post(url, **kwargs):
            posted.append(kwargs["json"]["variables"]["input"])
            return SimpleNamespace(status_code=200,
                                   json=lambda: {"data": {"createPost": {"post": {"id": "fake", "status": "sent"}}}})

        publish = publisher(SimpleNamespace(post=fake_post), None, "2026-12-22",
                            {"facebook": {"title": "Článek", "facebook_cs": ["Staré."]}}, None)
        payload = {"text": "Celá věta.", "article_url": "https://kosmonovinky.cz/clanky/test.html",
                   "tracked_url": "https://kosmonovinky.cz/clanky/test.html?utm_source=facebook"}
        with patch.dict(os.environ, {"BUFFER_API_KEY": "fake"}), patch("publish_release.receipt") as receipt:
            self.assertEqual(publish("facebook", payload), "sent")
        self.assertEqual(posted[0]["text"], payload["text"] + "\n\n" + payload["tracked_url"])
        receipt.assert_called_once()

    def test_frozen_release_conflicts_and_existing_receipts(self):
        git_env = dict(os.environ)
        git_env.pop("GIT_CONFIG_COUNT", None)

        def read(revision, file):
            return subprocess.check_output(["git", "show", f"{revision}:{file}"], env=git_env)

        approved = read("09ca2cb", "data/news.json")
        later = read("da2e31cc", "data/news.json")
        self.assertNotEqual(approved, later)
        keys = {row["key"] for row in json.loads(read("d70f237", "data/social_posts.json"))}
        self.assertTrue(all(post_key(channel, "daily", "2026-12-22") in keys
                            for channel in ("x", "facebook", "bluesky")))
        fixture = test_release_dispatch.DispatchTest()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.marker["source_news_sha256"] = sha256(approved)
        url = "https://kosmonovinky.cz/data/news.json"
        fixture.live[url] = later
        args = dict(fixture.args, source_news=approved,
                    was_published=lambda day, channel: post_key(channel, "daily", day) in keys)
        with self.assertRaisesRegex(ValueError, "current daily data drift"):
            dispatch(fixture.marker, **args)
        fixture.live[url] = approved
        self.assertEqual(set(dispatch(fixture.marker, **args).values()), {"skipped"})
        self.assertEqual(fixture.calls, [])

    def test_bluesky_gets_exact_approved_copy_and_verified_image(self):
        payload = {"text": "Celá věta.", "article_url": "https://kosmonovinky.cz/clanky/test.html",
                   "image_url": "https://kosmonovinky.cz/assets/test.jpg", "image_sha256": sha256(b"image")}
        bsky = publisher(None, None, "2026-12-22", {"bluesky": {"title": "Článek"}}, lambda url: b"image")
        with patch.dict(os.environ, {"BLUESKY_HANDLE": "fake", "BLUESKY_APP_PASSWORD": "fake"}):
            with patch("publish_release.publish_bluesky") as send:
                self.assertEqual(bsky("bluesky", payload), "checked")
                self.assertEqual(send.call_args.kwargs, {"approved_text": "Celá věta.", "approved_image": b"image"})
    def test_x_renders_fresh_card_and_checks_buffer_attachment(self):
        created = {}
        posted = []

        def create(path, content):
            created["path"], created["bytes"] = path, content
            return "a" * 40

        def get(url, **kwargs):
            self.assertTrue(url.endswith(created["path"]))
            return SimpleNamespace(status_code=200, content=created["bytes"])

        def post(url, **kwargs):
            posted.append(kwargs["json"]["variables"]["input"])
            return SimpleNamespace(status_code=200,
                                   json=lambda: {"data": {"createPost": {"post": {"id": "fake", "status": "sent"}}}})

        contents = SimpleNamespace(create=create, repository="owner/repo")
        x = publisher(SimpleNamespace(get=get, post=post), contents, "2026-12-22",
                      {"x": {"title": "Článek", "summary": "Starý text."}}, None)
        payload = {"text": "Celá věta.", "article_url": "https://kosmonovinky.cz/clanky/test.html",
                   "tracked_url": "https://kosmonovinky.cz/clanky/test.html?utm_source=x"}
        with patch.dict(os.environ, {"BUFFER_API_KEY": "fake"}), patch("publish_release.receipt"):
            self.assertEqual(x("x", payload), "sent")
        self.assertTrue(created["bytes"].startswith(b"\xff\xd8"))
        thread = posted[0]["metadata"]["twitter"]["thread"]
        self.assertEqual([item["text"] for item in thread], ["Celá věta.", payload["tracked_url"]])
