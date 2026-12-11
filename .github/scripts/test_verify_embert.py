"""Offline tests. Fixtures contain no voice recordings or external calls."""
import json
import unittest
from unittest.mock import patch

import verify_embert as v

DAY = '20261211'
AUDIO = b'ID3' + b'x' * 120000
DIGEST = v.audio_digest(AUDIO)
TITLE = 'Season 5, Episode 3: Example'
FEED = [{
    'uid': 'embert-s05e03-' + DAY, 'titleText': TITLE, 'mainText': '',
    'updateDate': '2026-12-12T03:15:00Z', 'redirectionUrl': v.SHOW,
    'streamUrl': v.PAGES + 'embert/s05e03.mp3',
}]
ITEM = """<item>
<title>It's Embert! - Season 5, Episode 3 - “Example”</title>
<itunes:season>5</itunes:season><itunes:episode>3</itunes:episode>
<pubDate>Sat, 12 Dec 2026 03:15:00 GMT</pubDate>
<enclosure url="https://anchor.fm/s/8fdc8590/podcast/play/99/https%3A%2F%2Fd3ctxlq1ktw2nl.cloudfront.net%2Fmaster.mp3" />
</item>"""


def rss(items=ITEM):
    return ('<rss xmlns:itunes="urn:itunes"><channel><title>It’s Embert!</title>' +
            items + '</channel></rss>').encode()


def public_data(url, origin=None):
    return {
        v.RSS: (rss(), {}),
        'https://d3ctxlq1ktw2nl.cloudfront.net/master.mp3': (AUDIO, {}),
        v.PAGES + 'embert.json': (json.dumps(FEED).encode(), {'Access-Control-Allow-Origin': '*'}),
        FEED[0]['streamUrl']: (AUDIO, {}),
    }[url]


class Verify(unittest.TestCase):
    def test_valid_both_copies_and_midnight_utc(self):
        self.assertEqual(v.check_metadata(FEED, DAY), ((5, 3), 'embert/s05e03.mp3'))
        with patch.object(v, 'get', public_data):
            v.check_spotify(FEED, (5, 3), DAY, DIGEST)
            v.check_feed(FEED, DIGEST)

    def test_reject_same_title_and_date_but_wrong_spotify_audio(self):
        with patch.object(v, 'get', side_effect=[(rss(), {}), (AUDIO[:-1] + b'y', {})]):
            with self.assertRaisesRegex(ValueError, 'differs from master'):
                v.check_spotify(FEED, (5, 3), DAY, DIGEST)

    def test_reject_bad_feed_copy(self):
        with patch.object(v, 'get', side_effect=[public_data(v.PAGES + 'embert.json'), (AUDIO + b'y', {})]):
            with self.assertRaisesRegex(ValueError, 'differs from master'):
                v.check_feed(FEED, DIGEST)

    def test_reject_unrelated_show_or_wrong_date(self):
        for change in ({'redirectionUrl': 'https://open.spotify.com/show/old'},
                       {'updateDate': '2026-12-11T01:12:00Z'}, {'uid': 'embert-s05e03-20261210'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                v.check_metadata([{**FEED[0], **change}], DAY)
        with self.assertRaises(ValueError):
            v.media_url('https://anchor.fm/s/old/podcast/play/99/not-it.mp3')

    def test_reject_wrong_or_duplicate_episode(self):
        for item in (ITEM + ITEM, ITEM.replace('Example', 'Example Extra'),
                     ITEM.replace('>3<', '>4<'), ITEM.replace('>5<', '>6<'),
                     ITEM.replace('12 Dec', '11 Dec'), ITEM.replace('enclosure', 'other')):
            with self.subTest(item=item), self.assertRaises(ValueError):
                v.rss_item(rss(item), (5, 3), TITLE, DAY)

    def test_do_not_penalize_legacy_numbering(self):
        old = ITEM.replace('>5<', '>3<').replace('Season 5', 'Season 3')
        v.rss_item(rss(ITEM + old + old), (5, 3), TITLE, DAY)

    def test_reject_withdrawn_even_if_committed(self):
        with patch.object(v, 'WITHDRAWN', {DIGEST}), self.assertRaisesRegex(ValueError, 'Withdrawn'):
            v.audio_digest(AUDIO)


if __name__ == '__main__':
    unittest.main()
