"""Read-only comparison of the committed Embert master and the two public copies."""
import hashlib
import json
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zoneinfo import ZoneInfo

CENTRAL = ZoneInfo('America/Chicago')
SITE = 'https://itsembert.com'
PAGES = 'https://diversifiedcompany.github.io/flashbriefing/'
RSS = 'https://anchor.fm/s/8fdc8590/podcast/rss'
SHOW = 'https://open.spotify.com/show/4TfKqhE1alqNKVngp2IapZ'
WITHDRAWN = {
    '024720b406c67563c5ef83352486dd8b2bd8de57f7dbc6eee9a541e6eea89780',
    '5cc12dfc13fa1ead8e67c9a087e48c9c41e490582ef298f73d2db8bc57281221',
}
NUMBER = re.compile(r'\bSeason\s+(\d+)\s*[,.: -]*Episode\s+(\d+)\b', re.I)
LIMIT = 32 * 1024 * 1024


def require(condition, why):
    if not condition:
        raise ValueError(why)


def normalize(text):
    return ''.join(c for c in text.casefold() if c.isalnum())


def local_date(stamp):
    require(stamp.utcoffset() is not None, "Timestamp has no time zone")
    return stamp.astimezone(CENTRAL).strftime('%Y%m%d')


def check_metadata(feed, today):
    require(isinstance(feed, list) and len(feed) == 1, "Expected one Alexa item")
    item = feed[0]
    tag = re.fullmatch(r'embert-s(\d{2})e(\d{2})-(\d{8})', item['uid'])
    require(tag and tag[3] == today, "Embert UID is invalid or stale in Central time")
    require(local_date(datetime.fromisoformat(item['updateDate'].replace('Z', '+00:00'))) == today,
            "Stale Alexa updateDate in Central time")
    key = int(tag[1]), int(tag[2])
    filename = f'embert/s{key[0]:02}e{key[1]:02}.mp3'
    require(item['streamUrl'] == PAGES + filename, "Unexpected Embert stream path")
    require(item['redirectionUrl'] == SHOW, "Unexpected Spotify show")
    heading, _, subject = item['titleText'].partition(':')
    require(normalize(heading) == f'season{key[0]}episode{key[1]}' and normalize(subject),
            "The committed title must identify the same season and episode as the UID")
    return key, filename


def audio_digest(data):
    digest = hashlib.sha256(data).hexdigest()
    require(digest not in WITHDRAWN, "Withdrawn master detected. Do not restore or republish it.")
    require(len(data) > 100000 and (data.startswith(b'ID3') or
            (data[0] == 255 and data[1] & 224 == 224)), "Invalid or missing MP3")
    return digest


def compare(data, digest, name):
    found = audio_digest(data)
    require(found == digest, f"{name} SHA-256 {found} differs from master {digest}. "
            "Check for stale or re-encoded media. Independently verify decoded audio "
            "and recover only a confirmed bad destination. Do not upload a duplicate.")
    print(f'PASS: {name} matched {len(data)} bytes, SHA-256 {digest}')


def get(url, origin=None):
    headers = {'User-Agent': 'EmbertReleaseVerifier/2.0', 'Cache-Control': 'no-cache'}
    if origin:
        headers['Origin'] = origin
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as r:
        body = r.read(LIMIT + 1)
        require(len(body) <= LIMIT, "Response exceeded 32 MiB")
        return body, r.headers


def check_feed(feed, digest):
    raw, headers = get(PAGES + 'embert.json', SITE)
    require(json.loads(raw) == feed, "Public feed differs from committed episode or timestamp")
    require(headers.get('Access-Control-Allow-Origin') in ('*', SITE), "Feed CORS check failed")
    compare(get(feed[0]['streamUrl'])[0], digest, 'Alexa public MP3')


def check_website():
    html, _ = get(SITE + '/')
    require(b'Play the latest and recent verified episodes directly here' in html, "Missing episode player")
    print('PASS: website contains the direct-player section')


def rss_item(xml, key, expected_title, today):
    channel = ET.fromstring(xml).find('channel')
    require(channel is not None and normalize(channel.findtext('title') or '') == 'itsembert',
            "Unexpected Spotify RSS channel")
    seen = set()
    candidate = None
    for item in channel.findall('item'):
        title = item.findtext('title') or ''
        a, b = (item.findtext('{*}' + field) or '' for field in ('season', 'episode'))
        tags = (int(a), int(b)) if a.strip().isdigit() and b.strip().isdigit() else None
        match = NUMBER.search(title)
        label = (int(match[1]), int(match[2])) if match else None
        number = tags or label
        if number and number[0] >= 5:
            require(number not in seen, f'Duplicate Season {number[0]} Episode {number[1]} in RSS')
            seen.add(number)
        if key in (tags, label):
            require(tags == key and label in (None, key), "Wrong or missing RSS season/episode tags")
            require(candidate is None, "Duplicate Spotify episode")
            candidate = item
    require(candidate is not None, "Missing current RSS episode. Check Creator status and propagation.")
    expected = normalize(expected_title)
    require(normalize(candidate.findtext('title') or '') in
            {expected, 'itsembert' + expected, normalize(expected_title.partition(':')[2])},
            "Wrong episode title, even though its numbers match")
    published = parsedate_to_datetime(candidate.findtext('pubDate') or '')
    require(local_date(published) == today, "Stale Spotify publication date in Central time")
    links = candidate.findall('enclosure')
    require(len(links) == 1 and links[0].get('url'), "Missing or ambiguous Spotify audio enclosure")
    return links[0].get('url')


def media_url(url):
    # Resolve the official media path without counting a download through the tracking wrapper.
    p = urlsplit(url)
    if url.startswith('https://anchor.fm/s/8fdc8590/podcast/play/'):
        nested = unquote(p.path.rsplit('/', 1)[-1])
        if nested.startswith('https://d3ctxlq1ktw2nl.cloudfront.net/'):
            return nested
        return url
    require(p.scheme == 'https' and p.netloc in ('d3ctxlq1ktw2nl.cloudfront.net', 'traffic.megaphone.fm'),
            "Unexpected Spotify audio host or Anchor show. Review the enclosure.")
    return url


def check_spotify(feed, key, today, digest):
    raw, _ = get(RSS)
    url = rss_item(raw, key, feed[0]['titleText'], today)
    compare(get(media_url(url))[0], digest, 'Spotify RSS audio')


def main():
    today = datetime.now(CENTRAL).strftime('%Y%m%d')
    feed = json.loads(Path('embert.json').read_text())
    key, filename = check_metadata(feed, today)
    digest = audio_digest(Path(filename).read_bytes())
    print('Committed master:', filename, today, digest)
    pending = {
        'Alexa': lambda: check_feed(feed, digest),
        'Website': check_website,
        'Spotify': lambda: check_spotify(feed, key, today, digest),
    }
    deadline = time.monotonic() + 360
    while pending:
        for name, check in list(pending.items()):
            try:
                check()
            except Exception as exc:
                print(f'{name} pending: {exc}')
            else:
                del pending[name]
        if pending:
            if time.monotonic() >= deadline:
                raise SystemExit('NOT VERIFIED: ' + ', '.join(pending) +
                                 '. Check public distribution and rerun after propagation.')
            time.sleep(15)
    print('Verified both public copies against one committed master.')


if __name__ == '__main__':
    main()
