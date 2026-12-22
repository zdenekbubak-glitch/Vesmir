"""Freeze the original daily selection before the web commit."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from social_tracking import pick_daily_link_item


def main():
    day = datetime.now(timezone.utc).date().isoformat()
    path = Path(f"data/daily-social-morning/{day}.json")
    if path.exists():
        return
    items = json.loads(Path("data/news.json").read_bytes())
    item = pick_daily_link_item(items, day)
    card_path = Path(os.environ["KN_X_CARD_MANIFEST"])
    card = json.loads(card_path.read_bytes()) if card_path.is_file() else {}
    if card and (card["day"] != day or not item):
        raise ValueError("Invalid daily X selection")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "day": day, "run": int(os.environ["GITHUB_RUN_ID"]),
        "link_id": item["id"] if item else None, "x_id": card.get("id"),
        "x_only": card.get("copy") is not None,
    }) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
