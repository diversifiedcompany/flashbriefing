"""Offline regression tests for the Hot Josh release gate."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
import update_feed as publisher


NOW = datetime(2026, 12, 16, 11, 7, tzinfo=timezone.utc)
DATE = "2026-12-16"
OLD = {"uid": "20261215-hotjosh-encore", "updateDate": "2026-12-15T11:00:00Z",
       "titleText": "Hot Josh Encore", "mainText": "From the Hot Josh archives: old story.",
       "redirectionUrl": publisher.SITE}
RESERVE = {"titleText": "Hot Josh Daily Dose - Test original",
           "mainText": "Hot Josh here. An original test-only story."}


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.feed = root / "flashbriefing.json"
        self.archive = root / "hotjosh"
        self.reserve = root / "reserve.json"
        self.feed.write_text(json.dumps([OLD]))
        self.reserve.write_text(json.dumps({DATE: RESERVE}))
        self.patches = [
            patch.object(publisher, "FEED", self.feed),
            patch.object(publisher, "ARCHIVE", self.archive),
            patch.object(publisher, "RESERVE", self.reserve),
            patch.object(publisher, "now_utc", return_value=NOW),
            patch.object(publisher, "download", side_effect=HTTPError(publisher.SITE, 503, "test", {}, None)),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def test_original_reserve_replaces_encore(self):
        publisher.main()
        item = json.loads(self.feed.read_text())[0]
        archived = json.loads((self.archive / f"{DATE}.json").read_text())
        self.assertEqual(item["uid"], "20261216-hotjosh-original")
        self.assertEqual(item["mainText"], RESERVE["mainText"])
        self.assertEqual(archived["intendedDate"], DATE)
        self.assertEqual(archived["feed"], [item])
        self.assertEqual(item["updateDate"], "2026-12-16T11:07:00Z")
        self.assertTrue(publisher.original(item))
        first = self.feed.read_bytes()
        publisher.main()
        self.assertEqual(self.feed.read_bytes(), first)

    def test_no_reserve_does_not_relabel_archive(self):
        self.reserve.write_text("{}")
        prior = self.feed.read_bytes()
        with self.assertRaisesRegex(RuntimeError, "refusing to substitute an archive"):
            publisher.main()
        self.assertEqual(self.feed.read_bytes(), prior)
        self.assertFalse(self.archive.exists())

    def test_duplicate_original_rejected(self):
        self.archive.mkdir()
        old = dict(OLD, uid="20261214-hotjosh-original",
                   titleText="Hot Josh Daily Dose - Previous", mainText=RESERVE["mainText"])
        (self.archive / "2026-12-14.json").write_text(json.dumps({"feed": [old]}))
        prior = self.feed.read_bytes()
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            publisher.main()
        self.assertEqual(self.feed.read_bytes(), prior)


    def test_utc_midnight_does_not_advance_central_release_date(self):
        # A late GitHub schedule may cross UTC midnight before local midnight.
        self.reserve.write_text(json.dumps({
            "2026-12-15": {"titleText": "Hot Josh Daily Dose - Previous day",
                           "mainText": "Original previous day story."},
            DATE: RESERVE,
        }))
        with patch.object(publisher, "now_utc",
                          return_value=datetime(2026, 12, 16, 5, 59, tzinfo=timezone.utc)):
            publisher.main()
        previous = json.loads(self.feed.read_text())[0]
        self.assertEqual(previous["uid"], "20261215-hotjosh-original")
        self.assertFalse((self.archive / f"{DATE}.json").exists())
        with patch.object(publisher, "now_utc",
                          return_value=datetime(2026, 12, 16, 6, 0, tzinfo=timezone.utc)):
            publisher.main()
        current = json.loads(self.feed.read_text())[0]
        self.assertEqual(current["uid"], "20261216-hotjosh-original")
        self.assertEqual(current["updateDate"], "2026-12-16T06:00:00Z")
        self.assertEqual(json.loads((self.archive / f"{DATE}.json").read_text())["intendedDate"], DATE)


if __name__ == "__main__":
    unittest.main()
