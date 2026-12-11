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


# Dated original reserve: used only when the primary generator fails.
ORIGINAL_RESERVE = {
    "2026-12-11": (
        "Hot Josh Daily Dose - The Reserved Seat",
        "Hot Josh here, CEO of Bank of Entitlement. Today's promotion: our Priority Seating Account. Deposit your dignity and we'll pretend every chair has your name on it. "
        "Yesterday I went to a concert and discovered a small sign on my preferred seat that said reserved. Naturally, I sat down. I assumed the venue had finally recognized my contribution to society. "
        "A gentleman arrived with a ticket for the seat. I explained that his ticket was merely a receipt, whereas my presence was an event. The usher disagreed and escorted me to row thirty-eight. "
        "I demanded binoculars, a complimentary beverage, and a written apology from the orchestra. They offered me directions to my actual seat. "
        "I spent the first half of the concert drafting a complaint about the obstructed view. It turns out the obstruction was my own complaint letter, which I was holding at eye level. "
        "Visit Bank of Entitlement dot com. Remember, you are always in the front row of your own imagination.",
    ),
}


def reserve_edition(now):
    today = now.astimezone(CENTRAL).date()
    entry = ORIGINAL_RESERVE.get(today.isoformat())
    if entry is None:
        return None
    title, story = entry
    return {
        "uid": f"{today:%Y%m%d}-hotjosh-original",
        "updateDate": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "titleText": title,
        "mainText": story,
        "redirectionUrl": SITE,
    }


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
    current_today = bool(published and published <= now and published.astimezone(CENTRAL).date() == today)
    current_encore = bool(current_today and (
        current["uid"].endswith("-encore") or current["titleText"].startswith("Hot Josh Encore")
    ))
    if current_today and not current_encore:
        print("Today's original edition is already published.")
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
        item = reserve_edition(now)
        if item is not None:
            print(f"::warning::Website generation unavailable ({type(exc).__name__}). Publishing a prepared original edition.")
        elif current_encore:
            print(f"::warning::Website generation still unavailable ({type(exc).__name__}). Keeping today's existing encore for the next retry.")
            return
        else:
            print(f"::warning::Website generation unavailable ({type(exc).__name__}). Publishing an archive edition.")
            item = archive_edition(now)
    temp = FEED.with_suffix(".tmp")
    temp.write_text(json.dumps([item], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, FEED)
    print(item["titleText"])


if __name__ == "__main__":
    main()
