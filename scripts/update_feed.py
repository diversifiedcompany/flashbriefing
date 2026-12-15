"""Publish original daily Hot Josh text briefings; never relabel a rerun."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from zoneinfo import ZoneInfo

FEED = Path("flashbriefing.json")
ARCHIVE = Path("hotjosh")
RESERVE = Path("scripts/hotjosh_original_reserve.json")
SITE = "https://bankofentitlement.com"
CENTRAL = ZoneInfo("America/Chicago")


def now_utc():
    return datetime.now(timezone.utc)


def timestamp():
    return now_utc().strftime("%Y-%m-%dT%H:%M:%SZ")


def read_item(data):
    items = json.loads(data)
    if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
        raise ValueError("Expected one briefing")
    item = items[0]
    for field in ("uid", "updateDate", "titleText", "mainText"):
        if not isinstance(item.get(field), str) or not item[field].strip():
            raise ValueError(f"Missing {field}")
    published = datetime.fromisoformat(item["updateDate"].replace("Z", "+00:00"))
    if published.tzinfo is None:
        raise ValueError("Missing time zone")
    return item, published


def original(item):
    return not (
        "encore" in item["uid"].lower()
        or "encore" in item["titleText"].lower()
        or item["mainText"].lower().startswith("from the hot josh archives")
    )


def normalized(text):
    return " ".join(text.lower().split())


def download(path):
    req = Request(f"{SITE}/{path}", headers={"Cache-Control": "no-cache"})
    with urlopen(req, timeout=45) as response:
        data = response.read(1024 * 1024 + 1)
    if len(data) > 1024 * 1024:
        raise ValueError("Unexpected response size")
    return data


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def archive_existing(today, item):
    path = ARCHIVE / f"{today}.json"
    if not path.exists():
        save(path, {"intendedDate": today, "preparedForPublicationAt": timestamp(),
                    "publicationNote": "Existing original recovered from live repository feed.",
                    "feed": [item]})


def main():
    today = now_utc().astimezone(CENTRAL).date().isoformat()
    path = ARCHIVE / f"{today}.json"
    try:
        current, published = read_item(FEED.read_bytes())
    except (OSError, ValueError):
        current, published = None, None
    if current and original(current) and published <= now_utc() and published.astimezone(CENTRAL).date().isoformat() == today:
        archive_existing(today, current)
        print("Today's original is already in the repository.")
        return
    if path.exists():
        archive = json.loads(path.read_text(encoding="utf-8"))
        item, _ = read_item(json.dumps(archive["feed"]))
        if archive["intendedDate"] != today or not original(item):
            raise ValueError("Invalid dated original archive")
    else:
        archive = None
        prior = []
        for file in ARCHIVE.glob("*.json"):
            entry = json.loads(file.read_text(encoding="utf-8"))
            prior.extend(entry["feed"])
        if current:
            prior.append(current)
        try:
            result = download("hotjosh_feed.php").lower()
            if b"failed" in result or b"model_not_found" in result:
                raise ValueError("Website generator reported failure")
            item, published = read_item(download("flashbriefing.json"))
            if published > now_utc() or published.astimezone(CENTRAL).date().isoformat() != today:
                raise ValueError("Website returned a stale or future-dated edition")
            if not original(item):
                raise ValueError("Website returned an encore")
            if any(item["uid"] == previous["uid"] or
                   normalized(item["mainText"]) == normalized(previous["mainText"])
                   for previous in prior):
                raise ValueError("Website returned a duplicate original")
        except (OSError, ValueError) as exc:
            detail = f"HTTP {exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__
            print(f"::warning::Website generator unavailable ({detail})")
            entries = json.loads(RESERVE.read_text(encoding="utf-8")) if RESERVE.exists() else {}
            entry = entries.get(today)
            if not entry:
                raise RuntimeError("No original reserve for today; refusing to substitute an archive") from exc
            item = {"uid": today.replace("-", "") + "-hotjosh-original",
                    "updateDate": timestamp(), "titleText": entry["titleText"],
                    "mainText": entry["mainText"], "redirectionUrl": SITE}
        if not original(item) or any(
            item["uid"] == previous["uid"]
            or normalized(item["mainText"]) == normalized(previous["mainText"])
            for previous in prior
        ):
            raise ValueError("Duplicate or archived story; refusing publication")
    # Record actual attempt time, not the intended release date.
    item["updateDate"] = timestamp()
    archive = archive or {"intendedDate": today, "preparedForPublicationAt": timestamp(),
                          "publicationNote": "Original text edition; public delivery verified separately."}
    archive["liveFeedPublicationAttemptAt"] = item["updateDate"]
    archive["feed"] = [item]
    save(path, archive)
    save(FEED, [item])
    print(item["titleText"])


if __name__ == "__main__":
    main()
