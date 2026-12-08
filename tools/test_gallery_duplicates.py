import tempfile
import unittest
from pathlib import Path
from PIL import Image, ImageDraw

from gallery_duplicates import duplicate_ids, gallery_signature, remember_duplicate, same_gallery_frame


class GalleryDuplicatesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.scene = Image.new("RGB", (320, 192), "#0b1424")
        d = ImageDraw.Draw(self.scene)
        d.ellipse((17, 18, 185, 184), fill="#a2cde1")
        d.ellipse((150, 8, 297, 155), fill="#d2886d")

    def snapshot(self, name, image, quality=86):
        p = self.root / (name + ".jpg")
        image.save(p, quality=quality)
        return gallery_signature(p)

    def test_detects_new_jpeg_and_resize_of_same_frame(self):
        a = self.snapshot("first", self.scene)
        b = self.snapshot("republished", self.scene.resize((640, 384), Image.Resampling.LANCZOS), quality=70)
        self.assertTrue(same_gallery_frame(a, b))

    def test_keeps_other_view_of_same_target(self):
        other = self.scene.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        self.assertFalse(same_gallery_frame(self.snapshot("first", self.scene), self.snapshot("another_view", other)))

    def test_keeps_changed_aspect(self):
        other = self.scene.resize((320, 180))
        self.assertFalse(same_gallery_frame(self.snapshot("first", self.scene), self.snapshot("aspect", other)))

    def test_missing_image_is_not_duplicate(self):
        self.assertFalse(same_gallery_frame(self.snapshot("first", self.scene), gallery_signature(self.root / "missing")))

    def test_repeat_candidate_id_stored_only_once(self):
        current = {"id": "roman-original"}
        remember_duplicate(current, "apod-reprint")
        remember_duplicate(current, "apod-reprint")
        self.assertEqual(duplicate_ids(current), ["apod-reprint"])


if __name__ == "__main__":
    unittest.main()
