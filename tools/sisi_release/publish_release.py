"""Entry point for the explicit daily social release workflow."""
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests

from gate import HEX40, sha256, validate_event
from release_dispatch import dispatch

sys.path.insert(0, str(Path("scripts").resolve()))
from generate_x_card import generate
from post_bluesky import OpenGraphImage, publish as publish_bluesky
from social_tracking import article_url, post_key, receipt, tracked_url

BRANCH = "kn-social-release"
SITE = "https://kosmonovinky.cz/"
CHANNELS = {"x": "6acb6eaa778b240e2fd5fb5d", "facebook": "6ad13365778b240e2f1e1c2b"}
MUTATION = """mutation Release($input: CreatePostInput!) {
  createPost(input: $input) {
    __typename
    ... on PostActionSuccess { post { id status } }
    ... on MutationError { message }
  }
}"""

# Only log fixed, allowlisted diagnostics: arbitrary provider messages can echo
# credentials, links, personal information, post content or control characters.
# Known message categories preserve useful troubleshooting information without
# exposing the original error text, even when it contains unexpected secrets.
BUFFER_ERROR_CODES = frozenset({
    "UNAUTHORIZED", "FORBIDDEN", "NOT_FOUND", "UNEXPECTED",
    "RATE_LIMIT_EXCEEDED", "GRAPHQL_VALIDATION_FAILED",
    "GRAPHQL_PARSE_FAILED", "BAD_USER_INPUT", "INTERNAL_SERVER_ERROR",
})
BUFFER_ERROR_TYPES = frozenset({
    "LimitReachedError", "InvalidInputError", "UnauthorizedError",
    "ForbiddenError", "NotFoundError", "ConflictError", "MutationError",
})
BUFFER_STATUSES = frozenset({
    "draft", "error", "needs_approval", "scheduled", "sending", "sent",
    "failed", "submitted",
})


def buffer_error_category(message):
    # Inspect at most a bounded prefix. Do not copy any substring to output.
    if not isinstance(message, str):
        return "message unavailable"
    msg = message[:4096].casefold()
    if any(word in msg for word in ("rate limit", "too many requests", "quota")):
        return "request limit; check Buffer plan and limits"
    if any(word in msg for word in ("channel not found", "channel does not exist", "invalid channel")):
        return "channel missing or invalid; check channel configuration"
    if any(word in msg for word in ("reconnect", "disconnected", "not connected", "connection expired")):
        return "channel connection; check connection in Buffer"
    if any(word in msg for word in ("unauthorized", "not authorized", "authentication", "permission", "forbidden", "api key")):
        return "authorization or permission; verify access in Buffer"
    if any(word in msg for word in ("thread", "reply", "twitter")):
        if any(word in msg for word in ("limit", "maximum", "too many", "plan")):
            return "thread or X limit; check Buffer thread support and limits"
        if any(word in msg for word in ("image", "media", "asset", "attachment")):
            return "thread media; check image and attachment requirements"
        return "thread or X input; check thread support and request fields"
    if any(word in msg for word in ("image", "media", "asset", "attachment", "thumbnail", "jpeg")):
        if any(word in msg for word in ("url", "download", "fetch", "access", "unreachable")):
            return "media URL or download; check public image delivery"
        if any(word in msg for word in ("size", "format", "mime", "dimension", "large")):
            return "media size or format; check attachment limits"
        return "media validation; check image and attachment requirements"
    if any(word in msg for word in ("character", "too long", "text is required", "text limit")):
        return "post text; check required text and character limits"
    if any(word in msg for word in ("daily limit", "posting limit", "queue", "scheduled", "scheduling", "share mode")):
        return "posting or scheduling constraint; check channel limits"
    if any(word in msg for word in ("invalid input", "invalid value", "validation", "required field")):
        return "input validation; inspect approved request schema"
    return "unclassified message withheld for privacy"


def buffer_post_result(response, channel):
    def fail(reason):
        print(f"Social release {channel}: Buffer {reason}; no retry", flush=True)
        raise RuntimeError("Unconfirmed Buffer result") from None

    try:
        body = response.json()
    except (ValueError, TypeError):
        fail("response unreadable")
    if not isinstance(body, dict):
        fail("response malformed")
    errors = body.get("errors")
    if errors is not None and not isinstance(errors, list):
        fail("GraphQL errors malformed")
    if errors:
        # Keep the original fail-closed behavior even if data is also returned.
        # Log at most three entries; both code and category are fixed strings.
        for error in errors[:3]:
            if not isinstance(error, dict):
                print(f"Social release {channel}: Buffer GraphQL error: malformed entry", flush=True)
                continue
            extensions = error.get("extensions")
            code = extensions.get("code") if isinstance(extensions, dict) else None
            code = code if isinstance(code, str) and code in BUFFER_ERROR_CODES else "OTHER"
            category = buffer_error_category(error.get("message"))
            print(f"Social release {channel}: Buffer GraphQL error [{code}]: {category}", flush=True)
        fail("returned errors or no post ID (top-level GraphQL errors)")
    data = body.get("data")
    result = data.get("createPost") if isinstance(data, dict) else None
    if not isinstance(result, dict):
        fail("response lacks createPost result")
    kind = result.get("__typename")
    if kind != "PostActionSuccess":
        if "message" in result or (isinstance(kind, str) and kind in BUFFER_ERROR_TYPES):
            safe_kind = kind if isinstance(kind, str) and kind in BUFFER_ERROR_TYPES else "OtherMutationError"
            category = buffer_error_category(result.get("message"))
            fail(f"typed error [{safe_kind}]: {category}")
        fail("unknown or missing createPost response type")
    if "message" in result:
        fail("contradictory success and error response")
    post = result.get("post")
    if not isinstance(post, dict):
        fail("success response lacks post")
    post_id = post.get("id")
    if not isinstance(post_id, str) or not post_id.strip():
        fail("success response lacks valid post ID")
    status = post.get("status")
    if status is not None and (not isinstance(status, str) or status.lower() not in BUFFER_STATUSES):
        fail("success response has unknown post status")
    return post


def git(*args):
    return subprocess.check_output(["git", *args])


class Contents:
    def __init__(self, http, repository, token):
        self.http = http
        self.repository = repository
        self.headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}

    def create(self, path, data):
        # No SHA, so GitHub refuses to replace an existing object. Never retry
        # uncertain writes or allow a non-201 response to grant a claim.
        response = self.http.put(
            f"https://api.github.com/repos/{self.repository}/contents/{path}",
            headers=self.headers, timeout=20, allow_redirects=False,
            json={"message": "Reserve daily social operation", "branch": BRANCH,
                  "content": base64.b64encode(data).decode("ascii")},
        )
        if response.status_code in (409, 422):
            return None
        if response.status_code != 201:
            raise RuntimeError(f"GitHub create-only write returned HTTP {response.status_code}")
        return response.json()["commit"]["sha"]

    def claim(self, day, channel):
        return bool(self.create(f".github/social-attempts/{day}/{channel}", b"attempted\n"))


def read_public(http, url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc != "kosmonovinky.cz":
        raise ValueError("Unexpected live origin")
    response = http.get(url, headers={"Cache-Control": "no-cache"}, timeout=20, allow_redirects=False)
    if response.status_code != 200:
        raise RuntimeError("Live content is unavailable")
    return response.content


def validate_x_copy(text):
    if "\n" in text or "\r" in text or sum(1 if ord(char) <= 0x10FF else 2 for char in text) > 280:
        raise ValueError("Approved X copy must be one paragraph of at most 280 weighted characters")


def render_card(item, text):
    validate_x_copy(text)
    with tempfile.TemporaryDirectory() as tmp:
        card = Path(tmp) / "card.jpg"
        if generate(dict(item, summary=text), card, require_full_copy=True) is None:
            raise ValueError("Approved X text does not fit the existing card layout")
        return card.read_bytes()


RAW_RETRY_DELAYS = (1, 2, 4, 8)
RAW_TRANSIENT_HTTP = frozenset({404, 408, 429, 500, 502, 503, 504})


def read_raw_x_card(http, url, expected, *, sleep=None):
    sleep = time.sleep if sleep is None else sleep
    # The newly created immutable GitHub commit may not be visible on raw yet.
    # Retry only this read-only GET. Never retry a card write, claim or Buffer mutation.
    for attempt in range(len(RAW_RETRY_DELAYS) + 1):
        try:
            media = http.get(url, timeout=10, allow_redirects=False)
        except requests.exceptions.SSLError:
            print("Social release x: raw card TLS failure", flush=True)
            raise RuntimeError("Raw card TLS failure") from None
        except (requests.Timeout, requests.ConnectionError):
            print(f"Social release x: raw card transport unavailable (attempt {attempt+1})", flush=True)
        except requests.RequestException:
            print("Social release x: raw card request failed", flush=True)
            raise RuntimeError("Raw card request failed") from None
        else:
            if media.status_code == 200:
                if media.content != expected:
                    print("Social release x: raw card byte mismatch", flush=True)
                    raise RuntimeError("The exact rendered X card differs")
                print(f"Social release x: exact raw card available (attempt {attempt+1})", flush=True)
                return
            print(f"Social release x: raw card HTTP {media.status_code} (attempt {attempt+1})", flush=True)
            if media.status_code not in RAW_TRANSIENT_HTTP:
                raise RuntimeError("Raw card request rejected")
        if attempt == len(RAW_RETRY_DELAYS):
            raise RuntimeError("The exact rendered X card remains unavailable")
        sleep(RAW_RETRY_DELAYS[attempt])


def publisher(http, contents, day, items_by_channel, read_live, cards=None,
              before_send=lambda payload: None):
    def send(channel, payload):
        item = items_by_channel[channel]
        target = payload["article_url"]
        if channel == "bluesky":
            image = read_live(payload["image_url"])
            if sha256(image) != payload["image_sha256"]:
                raise ValueError("Bluesky image changed before send")
            publish_bluesky(item, day, os.environ["BLUESKY_HANDLE"], os.environ["BLUESKY_APP_PASSWORD"],
                            target, approved_text=payload["text"], approved_image=image,
                            before_create=lambda: before_send(payload))
            return "checked"
        link = payload["tracked_url"]
        text = payload["text"]
        data = {"channelId": CHANNELS[channel], "mode": "shareNow", "schedulingType": "automatic"}
        if channel == "x":
            card_bytes = cards[channel] if cards is not None else render_card(item, text)
            path = f".github/social-cards/{day}.jpg"
            print("Social release x: create immutable X card", flush=True)
            try:
                version = contents.create(path, card_bytes)
            except Exception:
                print("Social release x: immutable card create unconfirmed; no retry", flush=True)
                raise
            if not version:
                print("Social release x: immutable card create conflict; no retry", flush=True)
                raise RuntimeError("Unable to create the daily X card")
            print("Social release x: immutable X card created", flush=True)
            url = f"https://raw.githubusercontent.com/{contents.repository}/{version}/{path}"
            read_raw_x_card(http, url, card_bytes)
            assets = [{"image": {"url": url}}]
            data.update(text=text, assets=assets, metadata={"twitter": {"thread": [
                {"text": text, "assets": assets}, {"text": link},
            ]}})
        else:
            data.update(text=text + "\n\n" + link, assets=[],
                        metadata={"facebook": {"type": "post", "linkAttachment": {"url": link}}})
        try:
            before_send(payload)
        except Exception:
            print(f"Social release {channel}: final live check failed; no mutation", flush=True)
            raise
        print(f"Social release {channel}: starting single Buffer mutation", flush=True)
        try:
            response = http.post("https://api.buffer.com", timeout=30, allow_redirects=False,
                                 headers={"Authorization": "Bearer " + os.environ["BUFFER_API_KEY"]},
                                 json={"query": MUTATION, "variables": {"input": data}})
        except requests.RequestException:
            print(f"Social release {channel}: Buffer transport unconfirmed; no retry", flush=True)
            raise TimeoutError("Unconfirmed Buffer result") from None
        print(f"Social release {channel}: Buffer HTTP {response.status_code}", flush=True)
        if response.status_code != 200:
            raise RuntimeError("Unconfirmed Buffer result")
        post = buffer_post_result(response, channel)
        print(f"Social release {channel}: Buffer returned post ID", flush=True)
        try:
            receipt(channel, "daily", post_key(channel, "daily", day), item["title"],
                    post["id"], post.get("status"), target=target)
        except Exception:
            print(f"Social release {channel}: receipt record failed; no retry", flush=True)
            raise
        status = (post.get("status") or "submitted").lower()
        return "failed" if status in {"error", "failed"} else status
    return send


def main():
    day = datetime.now(timezone.utc).date().isoformat()
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
    marker_path = f".github/social-releases/{day}.json"
    revision = event["after"]
    if not HEX40.fullmatch(revision) or git("rev-parse", "HEAD").decode().strip() != revision:
        raise ValueError("Wrong trigger revision")
    change = git("diff-tree", "--no-commit-id", "--name-status", "-r", revision).decode().splitlines()
    changed = [(p, status) for status, p in (line.split("\t") for line in change)]
    validate_event(event, changed, marker_path, expected_ref=f"refs/heads/{BRANCH}")
    if git("rev-list", "--parents", "-n", "1", revision).decode().split() != [revision, event["before"]]:
        raise ValueError("Marker push must contain a single commit")
    # The release branch can be prepared early, but only the cutover on main
    # activates its publisher. Require the exact reviewed code from main.
    for path in (".github/workflows/daily-social-release.yml", "tools/sisi_release/gate.py",
                 "tools/sisi_release/release_dispatch.py", "tools/sisi_release/publish_release.py",
                 "scripts/post_bluesky.py", "scripts/generate_x_card.py", "scripts/social_tracking.py"):
        if git("show", f"origin/main:{path}") != git("show", f"HEAD:{path}"):
            raise ValueError("Release code does not match the deployed cutover")
    marker = json.loads(Path(marker_path).read_bytes())
    source, morning = marker["source_sha"], marker["original_sha"]
    for sha in (source, morning):
        if not HEX40.fullmatch(sha):
            raise ValueError("Invalid source revision")
    git("merge-base", "--is-ancestor", morning, source)
    git("merge-base", "--is-ancestor", source, "origin/main")
    manifest_path = f"data/daily-social-morning/{day}.json"
    manifest = json.loads(git("show", f"{morning}:{manifest_path}"))
    if manifest["day"] != day or not manifest["link_id"]:
        raise ValueError("No eligible morning article")
    if git("log", "-1", "--format=%H", source, "--", manifest_path).decode().strip() != morning:
        raise ValueError("Wrong original morning manifest commit")
    source_news = git("show", f"{source}:data/news.json")
    items = json.loads(source_news)
    by_id = {item["id"]: item for item in items}
    selected = {c: by_id[manifest["link_id"]] for c in ("facebook", "bluesky")}
    if manifest["x_id"]:
        selected["x"] = by_id[manifest["x_id"]]
    for item in selected.values():
        if (item.get("inserted_at", "")[:10] != day or item.get("lang") != "cs"
                or item.get("needs_translation")):
            raise ValueError("Morning identity is no longer eligible")
    targets = {c: article_url(item, items) for c, item in selected.items()}
    repo = os.environ["GITHUB_REPOSITORY"]
    contents = Contents(requests, repo, os.environ["GH_TOKEN"])
    receipts = {row["key"] for row in json.loads(git("show", "origin/main:data/social_posts.json"))}
    if all(post_key(channel, "daily", day) in receipts for channel in selected):
        print("Daily release already recorded.")
        return
    live = lambda url: read_public(requests, url)
    cards = {}

    def prepare(channel, payload):
        if channel == "x":
            cards[channel] = render_card(selected[channel], payload["text"])

    def before_send(payload):
        target = payload["article_url"]
        if (live(SITE + "data/news.json") != source_news
                or sha256(live(target)) != marker["pages"][target]
                or sha256(live(payload["image_url"])) != payload["image_sha256"]):
            raise ValueError("Live content changed before the publishing API call")
    for channel, payload in marker["channels"].items():
        target = targets[channel]
        parser = OpenGraphImage()
        parser.feed(live(target).decode("utf-8"))
        if not parser.image or urljoin(target, parser.image) != payload["image_url"]:
            raise ValueError("Approved image is not the selected article's live image")
    result = dispatch(
        marker, event=event, changed=changed, marker_path=marker_path, release_ref=f"refs/heads/{BRANCH}",
        owner_id=event["repository"]["owner"]["id"], today=day, source_sha=source,
        source_news=source_news, read_live=live, morning_sha=morning, morning_run=manifest["run"],
        morning_lead=manifest["x_id"], channel_targets=targets,
        tracked_url=lambda url, channel, date: tracked_url(url, channel, "daily", post_key(channel, "daily", date)),
        was_published=lambda date, channel: post_key(channel, "daily", date) in receipts,
        claim=contents.claim, publish=publisher(requests, contents, day, selected, live, cards, before_send),
        prepare=prepare,
    )
    print(json.dumps(result))
    if {"ambiguous", "failed", "claim-conflict", "claim-unconfirmed", "live-drift"} & set(result.values()):
        raise RuntimeError("One or more channels require manual verification")


if __name__ == "__main__":
    main()
