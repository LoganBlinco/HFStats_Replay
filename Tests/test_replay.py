"""Offline Chromium smoke tests for the self-contained replay viewer."""
import json
from pathlib import Path
import shutil
import unittest

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://firestore.googleapis.com/v1/projects/xmgranking/databases/(default)/documents/"
MATCH = "10000000-0000-0000-0000-000000000000"


def example(name):
    return json.loads((ROOT / "Examples" / (name + ".json")).read_text())


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=shutil.which("chromium"))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        self.page = p = self.browser.new_page()
        self.errors = []
        self.requests = []
        self.docs = {}
        p.set_default_timeout(4000)
        p.on("pageerror", lambda error: self.errors.append(str(error)))
        p.route("**/*", self.read)
        p.set_content((ROOT / "index.html").read_text())

    def tearDown(self):
        self.page.close()
        self.assertEqual(self.errors, [])

    def read(self, route):
        req = route.request
        self.requests.append((req.method, req.url))
        fields = self.docs.get(req.url)
        route.fulfill(status=200 if fields else 404, json={"fields": fields},
                      headers={"Access-Control-Allow-Origin": "*"})

    def playback(self):
        p = self.page
        expect(p.locator("#player")).to_be_visible()
        self.assertEqual(p.inner_text("#warnings"), "")
        self.assertTrue(p.evaluate("round.visible.length===12 && round.sampled"))
        p.click("#next")
        self.assertTrue(p.evaluate("time===6 && round.visible.length===11"))
        self.assertTrue(p.evaluate("round.events.find(e=>e.type===9).b.losses===1"))
        p.click("#back")
        self.assertTrue(p.evaluate("time===5 && round.visible.length===12"))

    def test_demos_and_export(self):
        p = self.page
        for name, selector in [("LBStats", "#demo"), ("XMG", "#arena")]:
            self.assertEqual(p.evaluate("name => demos[name]", name), example(name))
            p.click(selector)
            self.playback()
            p.click("#rounds button:last-child")
            self.assertTrue(p.evaluate("time===0 && round.visible.length===12"))
            if name == "XMG":
                p.select_option("#filter", index=1)
                expect(p.locator("#feed")).to_contain_text("Arena result  #2 · Defenders won")
            with p.expect_download() as download:
                p.click("#save")
            self.assertEqual(json.loads(download.value.path().read_text()), example(name))
            p.click("#location")
        self.assertFalse(self.requests)

    def load(self, name, path, suffix="", missing=False):
        data = example(name)
        rid = list(data["rounds"])[int(bool(suffix))]
        root = BASE + path + MATCH
        prefix = root + "/Rounds/" + rid + "/Data/"
        self.docs = {root: data["match"], prefix+"History": data["rounds"][rid]["History"]}
        if not missing:
            self.docs[prefix+"Positions"] = data["rounds"][rid]["Positions"]
        p = self.page
        p.fill("#path", "/" + path + MATCH + suffix.format(rid))
        p.click("#source .primary")
        expect(p.locator("#player")).to_be_visible()
        self.assertCountEqual(self.requests, [("GET", url) for url in
                              (root, prefix+"History", prefix+"Positions")])

    def test_lb_daily(self):
        self.load("LBStats", "HFStatsLB/dev/Matches/Test/2026_12_24/")
        self.playback()

    def test_xmg_quarterly(self):
        self.load("XMG", "HFStatsXMG/dev/Matches/Public/2026_Q4/", "/Rounds/{}/Data/History")
        expect(self.page.locator("#rounds .active")).to_have_text("Round 2")
        self.playback()

    def test_missing_positions(self):
        self.load("XMG", "HFStatsXMG/v2/Matches/Public/2026_Q4/", missing=True)
        expect(self.page.locator("#warnings")).to_contain_text("Spawn locations only")
        self.page.click("#next")
        self.assertTrue(self.page.evaluate("time===6 && !round.sampled"))

    def test_import_v3(self):
        p = self.page
        p.set_viewport_size({"width": 390, "height": 844})
        p.set_input_files("#file", ROOT / "Examples/Legacy-v3.json")
        self.playback()
        self.assertTrue(p.evaluate("round.events.find(e=>e.type===9).killerPosition.y===4"))
        self.assertTrue(p.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        self.assertFalse(self.requests)

    def test_corrupt_events_keep_positions(self):
        data = example("LBStats")
        first = next(iter(data["rounds"].values()))
        first["History"]["events"]["bytesValue"] = "/w=="
        p = self.page
        p.set_input_files("#file", {"name": "broken.json", "mimeType": "application/json",
                                    "buffer": json.dumps(data).encode()})
        expect(p.locator("#warnings")).to_contain_text("events unavailable")
        self.assertTrue(p.evaluate("round.sampled && !round.hasEvents"))
        p.click("#rounds button:last-child")
        self.playback()

    def test_bad_path(self):
        self.page.fill("#path", "HFStatsLB/dev/Matches/Test/../" + MATCH)
        self.page.click("#source .primary")
        expect(self.page.locator("#status")).to_contain_text("Invalid document path")
        self.assertFalse(self.requests)


if __name__ == "__main__":
    unittest.main()
