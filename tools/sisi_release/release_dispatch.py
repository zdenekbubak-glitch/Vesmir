"""Validate an explicit release and dispatch only through injected adapters."""
from gate import OWNER, check_url, sha256, validate, validate_event, validate_payload


def dispatch(marker, *, event, changed, marker_path, release_ref, owner_id,
             today, source_sha, source_news, read_live, morning_sha, morning_run,
             morning_lead, channel_targets, tracked_url, was_published, claim, publish,
             prepare=lambda channel, payload: None):
    """claim(day, channel) must atomically persist before returning True."""
    validate_event(event, changed, marker_path, expected_ref=release_ref)
    if not owner_id or event["sender"].get("id") != owner_id:
        raise ValueError(f"Unverified GitHub account ID for {OWNER}")
    expected_channels = {"facebook", "bluesky"} | ({"x"} if morning_lead else set())
    if set(channel_targets) != expected_channels or set(marker.get("channels", {})) != expected_channels:
        raise ValueError("Wrong morning eligibility")
    if set(marker.get("pages", {})) != set(channel_targets.values()):
        raise ValueError("Wrong morning article targets")
    if not all(check_url(target) for target in channel_targets.values()):
        raise ValueError("Invalid live article URL")

    hashes = {}
    for channel, target in channel_targets.items():
        payload = marker["channels"][channel]
        if payload["article_url"] != target or payload["tracked_url"] != tracked_url(target, channel, today):
            raise ValueError("Wrong tracked article URL")
        # Normalize and enforce the origin before the network adapter reads it.
        hashes[channel] = validate_payload(channel, payload, marker["pages"])
        if sha256(read_live(payload["image_url"])) != payload["image_sha256"]:
            raise ValueError("Live image differs from the approved version")

    channels = validate(
        marker, today=today, source_sha=source_sha, source_news=source_news,
        current_news=read_live("https://kosmonovinky.cz/data/news.json"),
        original_sha=morning_sha, original_run=morning_run, original_lead=morning_lead,
        rendered_payload_hashes=hashes,
        live_page_hashes={url: sha256(read_live(url)) for url in set(channel_targets.values())},
        attempted=False, published=False,
    )
    results = {}
    pending = []
    for channel in channels:
        prepare(channel, marker["channels"][channel])
        if was_published(today, channel):
            results[channel] = "recorded"
            continue
        pending.append(channel)
    for channel in pending:
        payload = marker["channels"][channel]
        print(f"Social release {channel}: acquiring durable claim", flush=True)
        try:
            if not claim(today, channel):
                print(f"Social release {channel}: claim conflict; no send", flush=True)
                results[channel] = "claim-conflict"
                continue
        except Exception:
            print(f"Social release {channel}: claim unconfirmed; no send", flush=True)
            results[channel] = "claim-unconfirmed"
            continue
        print(f"Social release {channel}: durable claim acquired", flush=True)
        try:
            if (read_live("https://kosmonovinky.cz/data/news.json") != source_news
                    or sha256(read_live(payload["article_url"])) != marker["pages"][payload["article_url"]]
                    or sha256(read_live(payload["image_url"])) != payload["image_sha256"]):
                print(f"Social release {channel}: live drift; no send", flush=True)
                results[channel] = "live-drift"
                continue
            results[channel] = publish(channel, payload)
        except TimeoutError:
            print(f"Social release {channel}: publication ambiguous; manual verification", flush=True)
            results[channel] = "ambiguous"
        except Exception:
            print(f"Social release {channel}: publisher failed; manual verification", flush=True)
            results[channel] = "failed"
    return results
