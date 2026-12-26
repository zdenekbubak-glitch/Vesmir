import json
import os
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests

from gate import sha256
from build_release_marker import build
from publish_release import Contents, publisher, render_card, validate_x_copy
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
    def test_marker_builder_binds_live_bytes_and_whole_copy(self):
        source, morning = "a" * 40, "b" * 40
        day = "2026-12-22"
        news = json.dumps([{"id": "test", "title": "Článek"}]).encode()
        manifest = json.dumps({"day": day, "link_id": "test", "x_id": None, "run": 11}).encode()
        target = "https://kosmonovinky.cz/clanky/clanek-0.html"
        image = "https://kosmonovinky.cz/assets/test.jpg"
        live = {"https://kosmonovinky.cz/data/news.json": news, image: b"image",
                target: f'<meta property="og:image" content="{image}">'.encode()}
        text = {"facebook": "Celá věta.", "bluesky": "Druhá věta."}
        with patch("build_release_marker.git", side_effect=[b"", b"", manifest, news]):
            marker = build(day, morning, source, text, live.__getitem__)
        self.assertEqual(marker["source_news_sha256"], sha256(news))
        self.assertEqual(marker["pages"], {target: sha256(live[target])})
        self.assertEqual(marker["channels"]["facebook"]["text"], text["facebook"])

    def test_x_format_and_length(self):
        validate_x_copy("a" * 279 + ".")
        for text in ("a" * 280 + ".", "Věta.\n\nDruhá věta."):
            with self.assertRaises(ValueError):
                validate_x_copy(text)

    def test_preflight_is_complete_before_first_claim(self):
        fixture = test_release_dispatch.DispatchTest()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        claims = []

        def prepare(channel, payload):
            if channel == "x":
                raise ValueError("X card cannot be rendered")

        with self.assertRaisesRegex(ValueError, "X card"):
            dispatch(fixture.marker, **dict(fixture.args, prepare=prepare,
                     claim=lambda *args: claims.append(args)))
        self.assertEqual(claims, [])

    def test_drift_after_first_claim_and_independent_failure_results(self):
        fixture = test_release_dispatch.DispatchTest()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        original = fixture.args["claim"]
        url = next(iter(fixture.marker["pages"]))

        def claim(day, channel):
            if channel == "x":
                fixture.live[url] = b"later update"
            return original(day, channel)

        results = dispatch(fixture.marker, **dict(fixture.args, claim=claim,
                           publish=lambda c, p: "failed" if c == "facebook" else "sent"))
        self.assertEqual(results, {"bluesky": "sent", "facebook": "failed", "x": "live-drift"})

    def test_buffer_failed_status_preserves_receipt(self):
        def fake_post(*args, **kwargs):
            return SimpleNamespace(status_code=200,
                                   json=lambda: {"data": {"createPost": {"__typename": "PostActionSuccess", "post": {"id": "fake", "status": "error"}}}})
        send = publisher(SimpleNamespace(post=fake_post), None, "2026-12-22",
                         {"facebook": {"title": "Článek"}}, None)
        payload = {"text": "Celá věta.", "article_url": "https://kosmonovinky.cz/clanky/test.html",
                   "tracked_url": "https://kosmonovinky.cz/clanky/test.html?utm_source=facebook"}
        with patch.dict(os.environ, {"BUFFER_API_KEY": "fake"}), patch("publish_release.receipt") as receipt:
            self.assertEqual(send("facebook", payload), "failed")
            self.assertEqual(receipt.call_args.args[5], "error")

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
                                   json=lambda: {"data": {"createPost": {"__typename": "PostActionSuccess", "post": {"id": "fake", "status": "sent"}}}})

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
        self.assertEqual(set(dispatch(fixture.marker, **args).values()), {"recorded"})
        self.assertEqual(fixture.calls, [])

    def test_bluesky_gets_exact_approved_copy_and_verified_image(self):
        payload = {"text": "Celá věta.", "article_url": "https://kosmonovinky.cz/clanky/test.html",
                   "image_url": "https://kosmonovinky.cz/assets/test.jpg", "image_sha256": sha256(b"image")}
        bsky = publisher(None, None, "2026-12-22", {"bluesky": {"title": "Článek"}}, lambda url: b"image")
        with patch.dict(os.environ, {"BLUESKY_HANDLE": "fake", "BLUESKY_APP_PASSWORD": "fake"}):
            with patch("publish_release.publish_bluesky") as send:
                self.assertEqual(bsky("bluesky", payload), "checked")
                self.assertEqual(send.call_args.kwargs["approved_text"], "Celá věta.")
                self.assertEqual(send.call_args.kwargs["approved_image"], b"image")
                self.assertTrue(callable(send.call_args.kwargs["before_create"]))
    def test_dispatch_only_sends_verified_pages_card_once(self):
        fixture = test_release_dispatch.DispatchTest()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        day = fixture.args["today"]
        payload = fixture.marker["channels"]["x"]
        item = {"title": "Článek"}
        card = render_card(item, payload["text"])
        expected_url = f"https://kosmonovinky.cz/assets/cards/reviewed/{day}-{sha256(card)}.jpg"
        http = SimpleNamespace()

        def get(url, **kwargs):
            self.assertEqual(url, expected_url)
            return SimpleNamespace(status_code=200, content=card, headers={"Content-Type": "image/jpeg"})

        http.get = Mock(side_effect=get)
        http.post = Mock(return_value=SimpleNamespace(status_code=200, json=lambda: {
            "data": {"createPost": {"__typename": "PostActionSuccess",
                                    "post": {"id": "fake", "status": "sent"}}},
        }))
        args = dict(fixture.args, publish=publisher(http, None, day, {"x": item}, None, cards={"x": card}),
                    was_published=lambda day, channel: channel != "x")
        with patch.dict(os.environ, {"BUFFER_API_KEY": "fake"}), patch("publish_release.receipt"):
            self.assertEqual(dispatch(fixture.marker, **args)["x"], "sent")
            self.assertEqual(dispatch(fixture.marker, **args)["x"], "claim-conflict")
        http.get.assert_called_once()
        http.post.assert_called_once()
        data = http.post.call_args.kwargs["json"]["variables"]["input"]
        self.assertEqual(data["text"], payload["text"])
        self.assertEqual(data["metadata"]["twitter"]["thread"][0]["assets"],
                         [{"image": {"url": expected_url}}])

    def test_x_renders_fresh_card_and_checks_buffer_attachment(self):
        posted = []
        item = {"title": "Článek", "summary": "Starý text."}
        approved_card = render_card(item, "Celá věta.")
        self.assertTrue(approved_card.startswith(b"\xff\xd8"))
        self.assertNotEqual(approved_card, render_card(item, "Starý text."))
        expected_url = f"https://kosmonovinky.cz/assets/cards/reviewed/2026-12-22-{sha256(approved_card)}.jpg"

        def get(url, **kwargs):
            self.assertEqual(url, expected_url)
            return SimpleNamespace(status_code=200, content=approved_card, headers={"Content-Type": "image/jpeg"})

        def post(url, **kwargs):
            posted.append(kwargs["json"]["variables"]["input"])
            return SimpleNamespace(status_code=200,
                                   json=lambda: {"data": {"createPost": {"__typename": "PostActionSuccess", "post": {"id": "fake", "status": "sent"}}}})

        x = publisher(SimpleNamespace(get=get, post=post), None, "2026-12-22", {"x": item}, None)
        payload = {"text": "Celá věta.", "article_url": "https://kosmonovinky.cz/clanky/test.html",
                   "tracked_url": "https://kosmonovinky.cz/clanky/test.html?utm_source=x"}
        with patch.dict(os.environ, {"BUFFER_API_KEY": "fake"}), patch("publish_release.receipt"):
            self.assertEqual(x("x", payload), "sent")
        self.assertEqual(posted[0]["assets"], [{"image": {"url": expected_url}}])
        thread = posted[0]["metadata"]["twitter"]["thread"]
        self.assertEqual([item["text"] for item in thread], ["Celá věta.", payload["tracked_url"]])
