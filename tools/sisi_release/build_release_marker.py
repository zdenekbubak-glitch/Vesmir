"""Build a release marker from a reviewed commit and explicitly supplied copy."""
import argparse
import json
from pathlib import Path
from urllib.parse import urljoin

import requests

from gate import HEX40, sha256, validate_payload
from publish_release import OpenGraphImage, article_url, git, post_key, read_public, tracked_url, validate_x_copy, SITE


def build(day, morning, source, copy, read):
    if not HEX40.fullmatch(morning) or not HEX40.fullmatch(source):
        raise ValueError("Both commits must be full SHA values")
    git("merge-base", "--is-ancestor", morning, source)
    git("merge-base", "--is-ancestor", source, "origin/main")
    path = f"data/daily-social-morning/{day}.json"
    manifest = json.loads(git("show", f"{morning}:{path}"))
    if manifest["day"] != day or not manifest["link_id"]:
        raise ValueError("No matching morning selection")
    news = git("show", f"{source}:data/news.json")
    if read(SITE + "data/news.json") != news:
        raise ValueError("Live news differs from the reviewed revision")
    items = json.loads(news)
    items_by_id = {item["id"]: item for item in items}
    ids = {c: manifest["link_id"] for c in ("facebook", "bluesky")}
    if manifest["x_id"]:
        ids["x"] = manifest["x_id"]
    if set(copy) != set(ids):
        raise ValueError("Copy must contain exactly the eligible channels")
    pages, payloads = {}, {}
    for channel, identity in ids.items():
        target = article_url(items_by_id[identity], items)
        document = read(target)
        parser = OpenGraphImage()
        parser.feed(document.decode("utf-8"))
        if not parser.image:
            raise ValueError("Missing live image")
        image = urljoin(target, parser.image)
        digest = sha256(document)
        if pages.setdefault(target, digest) != digest:
            raise ValueError("Article changed while building the marker")
        payloads[channel] = dict(text=copy[channel], article_url=target,
                                 tracked_url=tracked_url(target, channel, "daily", post_key(channel, "daily", day)),
                                 image_url=image, image_sha256=sha256(read(image)))
        validate_payload(channel, payloads[channel], pages)
        if channel == "x":
            validate_x_copy(copy[channel])
    if read(SITE + "data/news.json") != news:
        raise ValueError("Live news changed while building the marker")
    return dict(schema="kn-social-release/v1", day=day, approved=True, source_sha=source,
                source_news_sha256=sha256(news), original_sha=morning, original_run=manifest["run"],
                x_lead=manifest["x_id"], channels=payloads, pages=pages)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("day", "morning", "source", "copy", "out"):
        parser.add_argument("--" + option, required=True)
    args = parser.parse_args()
    marker = build(args.day, args.morning, args.source,
                   json.loads(Path(args.copy).read_bytes()), lambda url: read_public(requests, url))
    with Path(args.out).open("x", encoding="utf-8") as file:
        json.dump(marker, file, ensure_ascii=False, indent=2)
        file.write("\n")
