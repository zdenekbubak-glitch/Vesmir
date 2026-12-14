"""Read-only, offline validation of the image inputs required by the daily build."""
import argparse
import re
import shutil
import sys
import tempfile
from pathlib import Path, PurePosixPath

from PIL import Image

from assign_article_images import (
    DAILY_NEUTRAL_IMAGE, SHARED_IMAGE_UPDATES, key_for, load_catalog, read_json,
)


def valid_image(path, expected_format):
    try:
        if path.is_symlink() or not path.is_file():
            return False
        with Image.open(path) as image:
            if image.format != expected_format:
                return False
            image.verify()
        with Image.open(path) as image:
            image.load()
        return True
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return False


def active_ids(site):
    data = site / "data"
    cache = read_json(data / "article_image_assignments.json", {})
    overrides = (
        read_json(data / "article_image_editorial.json", {}).get("news", {})
        | read_json(data / SHARED_IMAGE_UPDATES, {}).get("news", {})
    )
    result = set()
    for collection in ("news", "explainery"):
        for item in read_json(data / f"{collection}.json", []):
            cached = cache.get(key_for(item, collection))
            # prepare() demands the active cached asset even when an override wins.
            if cached:
                result.add(cached)
            if collection == "news":
                preferred = overrides.get(str(item.get("id") or ""))
                intended = (item.get("daily_image_fallback") or {}).get("intended_image")
                if preferred and not (cached == DAILY_NEUTRAL_IMAGE and intended == preferred):
                    result.add(preferred)
    return result


def inspect(site, rebuild=()):
    catalog = {entry["id"]: entry for entry in load_catalog(site)}
    identities = active_ids(site) | set(rebuild)
    problems = []
    for identity in sorted(identities):
        entry = catalog.get(identity)
        if not entry or not re.fullmatch(r"[A-Za-z0-9._-]+", identity):
            problems.append(f"{identity}: chybí platná položka v katalogu")
            continue
        folder = site / "assets/article-images"
        target = folder / f"{identity}.jpg"
        source = folder / "sources" / f"{identity}.jpg"
        thumb = PurePosixPath(entry.get("thumbnail") or "")
        if not valid_image(target, "JPEG"):
            problems.append(f"{identity}: chybí nebo je nečitelný JPG {target.relative_to(site)}")
        expected_thumb = folder / "thumbs" / f"{identity}.webp"
        if not valid_image(expected_thumb, "WEBP"):
            problems.append(f"{identity}: chybí nebo je nečitelný WebP {expected_thumb.relative_to(site)}")
        if (thumb.is_absolute() or ".." in thumb.parts or not thumb.parts
                or (site / thumb != expected_thumb and not valid_image(site / thumb, "WEBP"))):
            problems.append(f"{identity}: neplatný odkaz na náhled v katalogu")
        if entry.get("preframed") or (identity in rebuild and not entry.get("diagram")):
            if not valid_image(source, "JPEG"):
                problems.append(f"{identity}: chybí nebo je nečitelný zdrojový JPG {source.relative_to(site)}")
        if identity in rebuild and not any(p.startswith(f"{identity}: ") for p in problems):
            # Render into an empty directory; never fall back to a network download.
            from article_image_assets import make_asset
            with tempfile.TemporaryDirectory(prefix="kn-image-rebuild-") as temp:
                staging = Path(temp)
                (staging / "sources").mkdir()
                if valid_image(source, "JPEG"):
                    shutil.copyfile(source, staging / "sources" / source.name)
                make_asset(entry, staging)
                if (not valid_image(staging / target.name, "JPEG")
                        or not valid_image(staging / "thumbs" / expected_thumb.name, "WEBP")):
                    problems.append(f"{identity}: čisté offline sestavení nevytvořilo oba obrázky")
    return len(identities), problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site-dir", type=Path, default=Path("."))
    parser.add_argument("--rebuild", metavar="ID", action="append", default=[],
                        help="Ověřit reprodukovatelnost konkrétního obrázku v prázdné složce.")
    args = parser.parse_args()
    count, problems = inspect(args.site_dir.resolve(), args.rebuild)
    for problem in problems:
        print(problem, file=sys.stderr)
    print(f"Kontrola obrázků: {count} přiřazených nebo vybraných, {len(problems)} závad.")
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
