import tempfile
import unittest
from pathlib import Path
from datetime import datetime
from archive_embert import build, gaps, CENTRAL, PAGES, SHOW, record

def feed(n, stamp):
    return [{"uid": f"embert-s05e{n:02}-{stamp}", "titleText": f"Season 5, Episode {n}: Test",
             "streamUrl": PAGES + f"embert/s05e{n:02}.mp3", "redirectionUrl": SHOW}]

class Archive(unittest.TestCase):
    def test_archive_and_gaps(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"embert").mkdir()
            for n in (1, 3, 4):
                (root/f"embert/s05e{n:02}.mp3").write_bytes(b"ID3" + bytes([n])*120000)
            result = build([feed(4,"20261213"),feed(3,"20261211"),feed(2,"20261210"),feed(1,"20261209"),feed(3,"20261211")],root)
            self.assertEqual([e["editionDate"] for e in result], ["2026-12-12","2026-12-11","2026-12-09"])
            self.assertEqual(gaps(result,datetime(2026,12,13,5,59,tzinfo=CENTRAL)),["2026-12-10"])
            self.assertEqual(gaps(result,datetime(2026,12,13,6,0,tzinfo=CENTRAL)),["2026-12-10","2026-12-13"])
    def test_reject_wrong_date(self):
        with self.assertRaises(ValueError):
            record(feed(3,"20261210")[0])
    def test_duplicate_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"embert").mkdir()
            for n in (1, 2):
                (root/f"embert/s05e{n:02}.mp3").write_bytes(b"ID3"+b"x"*120000)
            with self.assertRaisesRegex(ValueError,"Duplicate audio"):
                build([feed(1,"20261209"),feed(2,"20261210")],root)
if __name__=="__main__":
    unittest.main()
