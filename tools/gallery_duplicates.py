"""Conservative pixel matching for alternate encodings of the same gallery frame."""

from pathlib import Path
from PIL import Image, ImageChops, ImageOps, ImageStat

SAMPLE_EDGE = 64
MAX_ASPECT_RATIO_DRIFT = .008
MAX_CHANNEL_RMS = 2.3
MAX_PATCH_CHANNEL_MEAN = 8.0


def gallery_signature(path):
    """Return aspect ratio and a low-resolution RGB sample, or None if unavailable."""
    if not path:
        return None
    try:
        with Image.open(Path(path)) as raw:
            im = ImageOps.exif_transpose(raw).convert("RGB")
            aspect = im.width / im.height
            return aspect, im.resize((SAMPLE_EDGE, SAMPLE_EDGE), Image.Resampling.LANCZOS)
    except (OSError, ValueError):
        return None


def same_gallery_frame(left, right):
    if left is None or right is None:
        return False
    ratio_a, a = left
    ratio_b, b = right
    if abs(ratio_a - ratio_b) > MAX_ASPECT_RATIO_DRIFT * max(ratio_a, ratio_b):
        return False
    delta = ImageChops.difference(a, b)
    if max(ImageStat.Stat(delta).rms) > MAX_CHANNEL_RMS:
        return False
    # Guard against quietly dropping a similar shot with a localized new feature.
    for y in range(0, SAMPLE_EDGE, 8):
        for x in range(0, SAMPLE_EDGE, 8):
            if max(ImageStat.Stat(delta.crop((x, y, x + 8, y + 8))).mean) > MAX_PATCH_CHANNEL_MEAN:
                return False
    return True


def duplicate_ids(item):
    values = item.get("duplicate_source_ids")
    return [v for v in values if isinstance(v, str) and v] if isinstance(values, list) else []


def remember_duplicate(item, source_id):
    values = duplicate_ids(item)
    if source_id not in values:
        item["duplicate_source_ids"] = values + [source_id]
