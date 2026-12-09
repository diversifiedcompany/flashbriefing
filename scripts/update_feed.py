"""Publish the daily Hot Josh briefing, with attributed archive editions during outages."""
import json
import os
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

FEED = Path("flashbriefing.json")
SITE = "https://bankofentitlement.com"
CENTRAL = ZoneInfo("America/Chicago")
# Last commit before the repair. Never archive an encore or recursively replay one.
ARCHIVE_TIP = "9d5cc700c973d993b1a86a1a68abc6644c85518d"


def read_item(data):
    items = json.loads(data)
    if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
        raise ValueError("Expected one Hot Josh briefing")
    item = items[0]
    for field in ("uid", "updateDate", "titleText", "mainText"):
        if not isinstance(item.get(field), str) or not item[field].strip():
            raise ValueError(f"Missing {field}")
    published = datetime.fromisoformat(item["updateDate"].replace("Z", "+00:00"))
    if published.tzinfo is None:
        raise ValueError("Missing time zone")
    return item, published


def download(path):
    req = Request(f"{SITE}/{path}", headers={"Cache-Control": "no-cache"})
    with urlopen(req, timeout=45) as response:
        data = response.read(1024 * 1024 + 1)
    if len(data) > 1024 * 1024:
        raise ValueError("Unexpected response size")
    return data


def archive_edition(now):
    history = subprocess.check_output(
        ["git", "log", "--reverse", "--format=%H", ARCHIVE_TIP, "--", str(FEED)], text=True
    )
    stories = {}
    for commit in history.splitlines():
        blob = subprocess.run(["git", "show", f"{commit}:{FEED}"], capture_output=True)
        try:
            item, published = read_item(blob.stdout)
        except (ValueError, UnicodeError):
            continue
        stories.setdefault(item["mainText"].strip(), published.astimezone(CENTRAL).date())
    if not stories:
        raise ValueError("No valid archive editions")
    today = now.astimezone(CENTRAL).date()
    offset = (today - date(2026, 12, 10)).days % len(stories)
    story, original = list(stories.items())[offset]
    return {
        "uid": f"{today:%Y%m%d}-hotjosh-encore",
        "updateDate": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "titleText": f"Hot Josh Encore - From {original:%B %d, %Y}",
        "mainText": f"From the Hot Josh archives, originally aired {original:%B %d, %Y}. {story}",
        "redirectionUrl": SITE,
    }


def main():
    now = datetime.now(timezone.utc)
    today = now.astimezone(CENTRAL).date()
    try:
        current, published = read_item(FEED.read_bytes())
    except ValueError:
        current, published = None, None
    if published and published <= now and published.astimezone(CENTRAL).date() == today:
        print("Today's edition is already published.")
        return
    try:
        result = download("hotjosh_feed.php").lower()
        if b"failed" in result or b"model_not_found" in result:
            raise ValueError("Website generator reported failure")
        item, published = read_item(download("flashbriefing.json"))
        if published > datetime.now(timezone.utc) or published.astimezone(CENTRAL).date() != today:
            raise ValueError("Website returned a stale or future-dated edition")
        if current and item["uid"] == current["uid"]:
            raise ValueError("Website reused the previous edition ID")
    except (OSError, ValueError) as exc:
        print(f"::warning::Website generation unavailable ({type(exc).__name__}). Publishing an archive edition.")
        item = archive_edition(now)
    temp = FEED.with_suffix(".tmp")
    temp.write_text(json.dumps([item], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, FEED)
    print(item["titleText"])


if __name__ == "__main__":
    main()
