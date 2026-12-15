import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from assign_article_images import DAILY_NEUTRAL_IMAGE, RETIRED_ARTICLE_IMAGE_IDS, key_for, load_catalog
from check_article_image_assets import inspect


class ArticleImagePreflight(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.site = Path(temp.name)
        self.data = self.site / "data"
        self.data.mkdir()
        self.assets = self.site / "assets/article-images"
        (self.assets / "sources").mkdir(parents=True)
        (self.assets / "thumbs").mkdir()
        self.article = {"id": "article-1"}
        self.image(DAILY_NEUTRAL_IMAGE, preframed=False)
        self.image("approved")
        self.save("news", [self.article])
        self.save("article_image_assignments", {key_for(self.article, "news"): DAILY_NEUTRAL_IMAGE})
        self.save("article_image_editorial", {"news": {self.article["id"]: "approved"}})
        self.save("article_image_catalog", self.catalog)
        network = patch("urllib.request.urlopen", side_effect=AssertionError("network not allowed"))
        network.start()
        self.addCleanup(network.stop)

    def save(self, name, data):
        (self.data / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")

    def image(self, identity, preframed=True):
        if not hasattr(self, "catalog"):
            self.catalog = []
        thumb = f"assets/article-images/thumbs/{identity}.webp"
        self.catalog.append({"id": identity, "preframed": preframed, "thumbnail": thumb})
        im = Image.new("RGB", (40, 30))
        im.save(self.assets / f"{identity}.jpg")
        im.save(self.assets / "sources" / f"{identity}.jpg")
        im.save(self.site / thumb)

    def test_retired_images_are_unavailable_in_every_catalog_layer(self):
        for identity in RETIRED_ARTICLE_IMAGE_IDS:
            self.image(identity)
        rejected = [entry for entry in self.catalog if entry["id"] in RETIRED_ARTICLE_IMAGE_IDS]
        self.save("article_image_catalog", self.catalog)
        self.save("article_image_editorial", {"catalog": rejected})
        self.save("article_image_shared_updates", {
            "catalog": rejected,
            "shared": {entry["id"]: {"caption": "Historical image"} for entry in rejected},
        })
        ids = {entry["id"] for entry in load_catalog(self.site)}
        self.assertTrue(RETIRED_ARTICLE_IMAGE_IDS.isdisjoint(ids))
        self.assertIn("approved", ids)

    def test_existing_render_and_clean_rebuild(self):
        self.assertEqual(inspect(self.site, ["approved"]), (2, []))
        self.assertFalse(list(self.assets.glob("sources/*.render.json")))

    def test_missing_source_even_if_renders_exist(self):
        (self.assets / "sources/approved.jpg").unlink()
        count, issues = inspect(self.site)
        self.assertEqual(count, 2)
        self.assertEqual(len(issues), 1)
        self.assertIn("assets/article-images/sources/approved.jpg", issues[0])

    def test_bad_thumbnail_and_disguised_source(self):
        (self.assets / "thumbs/approved.webp").write_bytes(b"bad")
        Image.new("RGB", (40, 30)).save(self.assets / "sources/approved.jpg", format="PNG")
        self.assertEqual(len(inspect(self.site)[1]), 2)

    def test_existing_pipeline_requires_cached_asset_as_well(self):
        (self.assets / f"{DAILY_NEUTRAL_IMAGE}.jpg").unlink()
        self.assertIn(DAILY_NEUTRAL_IMAGE, inspect(self.site)[1][0])

    def test_pending_override_already_parked_on_neutral(self):
        self.article["daily_image_fallback"] = {"intended_image": "approved"}
        self.save("news", [self.article])
        (self.assets / "sources/approved.jpg").unlink()
        self.assertEqual(inspect(self.site), (1, []))

    def test_unknown_override_never_falls_back_silently(self):
        self.save("article_image_editorial", {"news": {self.article["id"]: "no-such-id"}})
        self.assertIn("no-such-id", inspect(self.site)[1][0])


if __name__ == "__main__":
    unittest.main()
