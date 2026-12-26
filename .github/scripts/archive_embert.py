"""Create a direct-audio archive from committed release records, never from filenames alone."""
import json
import re
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from verify_embert import PAGES, SHOW, RSS, audio_digest, require, normalize, get, NUMBER
import xml.etree.ElementTree as ET

START = date(2026, 12, 9)
CENTRAL = ZoneInfo("America/Chicago")
TAG = re.compile(r"embert-s(\d{2})e(\d{2,3})-(\d{8})")
def record(item):
    match = TAG.fullmatch(item["uid"])
    require(match is not None, "Invalid release UID")
    season, episode = map(int, match.groups()[:2])
    edition = datetime.strptime(match[3], "%Y%m%d").date()
    # Historical E04 UID used its actual recovery date rather than its edition date.
    if (season, episode, edition) == (5, 4, date(2026, 12, 13)):
        edition = date(2026, 12, 12)
    if season == 5:
        require(edition == START + timedelta(days=episode - 1), "Episode/date mismatch")
    name = f"embert/s{season:02}e{episode:02}.mp3"
    require(item["streamUrl"] == PAGES + name and item["redirectionUrl"] == SHOW, "Unexpected release destination")
    heading, _, title = item["titleText"].partition(":")
    require(normalize(heading) == f"season{season}episode{episode}" and title.strip(), "Invalid episode title")
    return name, {"uid": f"embert-s{season:02}e{episode:02}-{edition:%Y%m%d}",
                  "editionDate": edition.isoformat(), "titleText": item["titleText"], "streamUrl": item["streamUrl"]}

def build(feeds, root=Path(".")):
    records, hashes = {}, set()
    for feed in feeds:  # most recent metadata first, use the current master only
        require(isinstance(feed, list) and len(feed) == 1, "Invalid historical feed")
        name, entry = record(feed[0])
        if name in records or not (root / name).is_file():
            continue
        digest = audio_digest((root / name).read_bytes())
        require(digest not in hashes, "Duplicate audio under different episode numbers")
        hashes.add(digest)
        records[name] = entry
    rows = sorted(records.values(), key=lambda e: e["editionDate"], reverse=True)
    require(len({e["editionDate"] for e in rows}) == len(rows), "Duplicate edition dates")
    return rows

def history():
    commits = subprocess.check_output(["git", "log", "--format=%H", "--", "embert.json"], text=True).splitlines()
    for sha in commits:
        yield json.loads(subprocess.check_output(["git", "show", f"{sha}:embert.json"], text=True))

def gaps(rows, now):
    if now.hour < 6:
        end = now.date() - timedelta(days=1)
    else:
        end = now.date()
    dates = {r["editionDate"] for r in rows}
    return [(START + timedelta(days=i)).isoformat() for i in range(max(0, (end - START).days + 1))
            if (START + timedelta(days=i)).isoformat() not in dates]

if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("output", type=Path)
    p.add_argument("--audit", action="store_true")
    p.add_argument("--public", action="store_true")
    args = p.parse_args()
    rows = build(history())
    args.output.write_text(json.dumps(rows, indent=2) + "\n")
    missing = gaps(rows, datetime.now(CENTRAL))
    print(f"Archive: {len(rows)} distinct masters; missing edition dates: {', '.join(missing) or 'none'}")
    errors = []
    if args.audit and missing:
        errors.append("Missing daily masters")
    if args.public:
        try:
            raw, headers = get(PAGES + "embert-archive.json", "https://itsembert.com")
            require(json.loads(raw) == rows, "Public archive differs from release history")
            require(headers.get("Access-Control-Allow-Origin") in ("*", "https://itsembert.com"), "Archive CORS failed")
            print("PASS: public archive manifest")
        except Exception as exc:
            errors.append(f"Public archive: {exc}")
        try:
            raw, _ = get(RSS)
            channel = ET.fromstring(raw).find("channel")
            require(channel is not None and normalize(channel.findtext("title") or "") == "itsembert", "Unexpected RSS channel")
            known = {}
            for item in channel.findall("item"):
                a, b = (item.findtext("{*}" + k) or "" for k in ("season", "episode"))
                if a.isdigit() and b.isdigit():
                    key = (int(a), int(b))
                    if key[0] >= 5:
                        require(key not in known, f"Duplicate Spotify episode {key}")
                        known[key] = item
            absent = []
            for row in rows:
                m = TAG.fullmatch(row["uid"])
                key = (int(m[1]), int(m[2]))
                if key not in known:
                    absent.append(row["uid"])
            if absent:
                errors.append("Missing Spotify RSS episodes: " + ", ".join(absent))
            else:
                print("PASS: Spotify RSS contains every archived episode number")
        except Exception as exc:
            errors.append(f"Spotify inventory: {exc}")
    if errors:
        raise SystemExit("; ".join(errors))
