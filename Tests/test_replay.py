"""Offline Chromium smoke tests for the self-contained replay viewer."""
import base64
import json
import struct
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
        self.page = p = self.browser.new_page(timezone_id="Australia/Brisbane")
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

    def test_local_map(self):
        views = {style: dict(src="data:image/svg+xml,"
            "<svg xmlns='http://www.w3.org/2000/svg' width='8' height='8'>"
            f"<rect width='8' height='8' fill='{color}'/></svg>")
            for style, color in (("satellite", "red"), ("tactical", "blue"))}
        catalog = {"fausbergforest": dict(views=views, x=-363, z=-311, width=700, depth=700)}
        html = (ROOT / "index.html").read_text(encoding="utf8")
        p = self.page
        p.goto("about:blank")
        p.set_content(html.replace("/* MAPDATA */ {}", json.dumps(catalog)))
        expect(p.locator("#mapView")).to_be_visible()
        self.playback()
        p.select_option("#mapView", "full")
        self.assertEqual(p.evaluate("[eventPoint({x:-363,z:389}), eventPoint({x:337,z:-311})]"),
                         [[229, 1], [771, 543]])
        self.assertTrue(p.evaluate("round.grid.getContext('2d').getImageData(500,272,1,1).data[0]>190"))
        p.select_option("#mapStyle", "tactical")
        p.wait_for_function("round.grid.getContext('2d').getImageData(500,272,1,1).data[2]>190")
        self.assertTrue(p.evaluate("time===5 && eventPoint({x:-363,z:389})[0]===229"))
        # The chosen style carries over to the next round.
        p.click("#rounds button:last-child")
        p.wait_for_function("round.terrain && round.grid.getContext('2d').getImageData(500,272,1,1).data[2]>190")
        p.click("#rounds button:first-child")
        p.wait_for_function("round.terrain")
        p.evaluate("seek(5)")
        p.select_option("#mapStyle", "satellite")
        p.wait_for_function("round.grid.getContext('2d').getImageData(500,272,1,1).data[0]>190")
        p.select_option("#mapView", "grid")
        expect(p.locator("#mapStyle")).to_be_hidden()
        self.assertTrue(p.evaluate("time===5 && round.scale===round.action.scale"))
        p.select_option("#mapView", "action")
        self.assertTrue(p.evaluate("time===5 && round.visible.length===12"))
        self.assertFalse(self.requests)

    def test_map_style_fallback(self):
        svg = ("data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' width='8' height='8'>"
               "<rect width='8' height='8' fill='red'/></svg>")
        html = (ROOT / "index.html").read_text(encoding="utf8")
        p = self.page
        for tactical in (None, dict(src="data:image/webp;base64,AAAA")):
            views = dict(satellite=dict(src=svg), **({"tactical": tactical} if tactical else {}))
            catalog = {"fausbergforest": dict(views=views, x=-363, z=-311, width=700, depth=700)}
            p.goto("about:blank")
            p.set_content(html.replace("/* MAPDATA */ {}", json.dumps(catalog)))
            expect(p.locator("#mapView")).to_be_visible()
            if tactical:
                p.select_option("#mapStyle", "tactical")
                expect(p.locator("#mapStyle")).to_have_value("satellite")
            else:
                expect(p.locator("#mapStyle")).to_be_hidden()
            self.playback()

    @unittest.skipUnless((ROOT / "HFStatsMaps/manifest.json").exists(), "Maps submodule unavailable")
    def test_submodule(self):
        p = self.page
        served = []
        def serve_path(route):
            from urllib.parse import urlparse
            served.append(route.request.url)
            path = urlparse(route.request.url).path.removeprefix("/replay/")
            route.fulfill(path=ROOT / path)
        p.route("https://example.test/replay/**", serve_path)
        p.goto("https://example.test/replay/index.html")
        p.click("#demo")
        expect(p.locator("#mapView")).to_be_visible()
        self.playback()
        self.assertEqual(p.evaluate("round.terrain.image.naturalWidth"),2048)
        p.select_option("#mapView","full")
        self.assertEqual(p.evaluate("eventPoint({x:-13,z:39})"),[500,272])
        self.assertTrue(p.evaluate("localTerrain('palisadearena').then(t => t.width===400)"))
        self.assertIsNone(p.evaluate("localTerrain('unknown')"))
        self.assertFalse([url for url in served if "tactical" in url])
        satellite = p.evaluate("round.terrain.image.src")
        p.select_option("#mapStyle", "tactical")
        p.wait_for_function("src => round.terrain.image.src !== src", arg=satellite)
        self.assertIn("/maps/FausbergForest/tactical.webp?v=", p.evaluate("round.terrain.image.src"))
        self.assertEqual(p.evaluate("[round.terrain.image.naturalWidth, ...eventPoint({x:-13,z:39})]"),
                         [2048, 500, 272])

    def test_live_round_score(self):
        p = self.page
        for selector in ("#arena", "#demo"):
            p.click(selector)
            expect(p.locator("#liveScore")).to_have_text("0 : 0")
            p.evaluate("seek(round.end)")
            expect(p.locator("#liveScore")).to_have_text("1 : 0")
            p.click("#rounds button:last-child")
            expect(p.locator("#liveScore")).to_have_text("1 : 0")
            p.evaluate("seek(round.end)")
            expect(p.locator("#liveScore")).to_have_text("1 : 1")
            p.evaluate("seek(round.start)")
            expect(p.locator("#liveScore")).to_have_text("1 : 0")
            p.click("#location")

    def test_kill_details_and_clutch_rewind(self):
        def event(kind, time, fields):
            return struct.pack("<Bf", kind, time) + fields

        def string(value):
            return bytes([1, len(value)]) + value.encode()

        def spawn(slot, team, role, time=0):
            return event(7, time, bytes([slot * 2]) + string("unit" + str(slot)) +
                         bytes([0, 0, team * 2, role * 2, 0, 0, 0, 0, 0]))

        events = [
            event(5, 0, bytes([2, 0, 0]) + string("unit1") + bytes([0]) +
                  string("Scout") + string("[A]") + bytes([0, 0, 0, 0])),
            spawn(1, 1, 6), spawn(2, 1, 1), spawn(3, 2, 16), spawn(4, 2, 11),
            event(8, 2, bytes([6, 4])),
            event(9, 2, bytes([2, 6, 4]) + string("Sword_Claymore") + bytes([0])),
            event(8, 3, bytes([4, 4])),
            spawn(1, 2, 10, 4), spawn(2, 1, 1, 4), spawn(3, 2, 16, 4),
        ]
        history = {"version": {"integerValue": "2"}, "attackingFaction": {"stringValue": "British"},
                   "defendingFaction": {"stringValue": "French"},
                   "events": {"bytesValue": base64.b64encode(bytes([len(events)]) + b"".join(events)).decode()}}
        p = self.page
        p.set_input_files("#file", {"name": "round.json", "mimeType": "application/json",
                                    "buffer": json.dumps(history).encode()})
        expect(p.locator("#feed")).to_contain_text("[A] Scout · Infantry Officer")
        expect(p.locator("#feed")).to_contain_text("Sword Claymore")
        expect(p.locator("#feed")).to_contain_text("Guard")
        expect(p.locator("#aliveA")).to_have_text("2 alive")
        p.click("#next")
        expect(p.locator("#aliveD")).to_have_text("1 alive")
        expect(p.locator("#situation")).to_contain_text("1 vs 2")
        p.evaluate("seek(3)")
        expect(p.locator("#situation")).to_contain_text("Duel")
        p.evaluate("seek(4)")
        expect(p.locator("#aliveD")).to_have_text("3 alive")
        p.select_option("#filter", index=1)
        expect(p.locator("#feed .combatant").first).to_contain_text("Infantry Officer")
        p.evaluate("seek(0)")
        expect(p.locator("#aliveD")).to_have_text("2 alive")
        expect(p.locator("#situation")).to_be_hidden()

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
        if suffix:
            p.fill("#matchId", "/" + path + MATCH + suffix.format(rid))
        else:
            _, env, _, server, interval, _ = path.split("/")
            p.select_option("#mod", label="Linebattle" if name == "LBStats" else "XMG")
            p.select_option("#environment", label="Dev" if env == "dev" else "Live (v2)")
            p.select_option("#server", label=server)
            p.fill("#matchDate", "2026-12-24")
            expect(p.locator("#interval")).to_have_value(interval)
            p.fill("#matchId", " " + MATCH + " ")
        p.click("#source .primary")
        expect(p.locator("#player")).to_be_visible()
        self.assertCountEqual(self.requests, [("GET", url) for url in
                              (root, prefix+"History", prefix+"Positions")])

    def open_link(self, query):
        self.page.route("https://viewer.test/**", lambda route: route.fulfill(
            content_type="text/html", body=(ROOT / "index.html").read_bytes()))
        self.page.goto("https://viewer.test/?" + query)

    def test_match_link(self):
        data = example("XMG")
        rid, record = list(data["rounds"].items())[1]
        root = BASE + "HFStatsXMG/dev/Matches/Public/2026_Q4/" + MATCH
        prefix = root + "/Rounds/" + rid + "/Data/"
        self.docs = {root: data["match"], prefix+"History": record["History"],
                     prefix+"Positions": record["Positions"]}
        self.open_link(f"match={MATCH}&mod=XMG&interval=2026_Q4&round={rid}")
        expect(self.page.locator("#player")).to_be_visible()
        expect(self.page.locator("#rounds .active")).to_have_text("Round 2")
        self.assertCountEqual(self.requests, [("GET", url) for url in self.docs])
        self.page.reload()
        expect(self.page.locator("#rounds .active")).to_have_text("Round 2")

    def test_guid_defaults(self):
        self.open_link("guid=" + MATCH)
        expect(self.page.locator("#status")).not_to_have_text("Reading match?")
        interval = self.page.input_value("#interval")
        self.assertEqual(self.requests, [("GET", BASE + f"HFStatsLB/dev/Matches/Public/{interval}/{MATCH}")])

    def test_invalid_link(self):
        self.open_link("match=invalid")
        expect(self.page.locator("#status")).to_contain_text("GUID")
        self.assertFalse(self.requests)

    def test_lb_daily(self):
        self.load("LBStats", "HFStatsLB/dev/Matches/Test/2026_12_24/")
        self.playback()

    def test_xmg_quarterly(self):
        self.load("XMG", "HFStatsXMG/dev/Matches/Public/2026_Q4/")
        self.playback()

    def test_live_linebattle(self):
        self.load("LBStats", "HFStatsLB/v2/Matches/Naval/2026_12/")
        self.playback()

    def test_today_uses_utc_for_xmg(self):
        p = self.page
        p.clock.set_fixed_time("2026-12-31T18:00:00Z")
        p.click("#today")
        expect(p.locator("#interval")).to_have_value("2027_01")
        p.select_option("#server", "Test")
        expect(p.locator("#interval")).to_have_value("2027_01_01")
        p.select_option("#mod", "HFStatsXMG")
        expect(p.locator("#matchDate")).to_have_value("2026-12-31")
        expect(p.locator("#interval")).to_have_value("2026_Q4")

    def test_quarter_boundaries(self):
        p = self.page
        p.select_option("#mod", "HFStatsXMG")
        for date, quarter in [("2028-02-29", 1), ("2028-03-31", 1), ("2028-04-01", 2),
                              ("2028-07-01", 3), ("2028-10-01", 4)]:
            p.fill("#matchDate", date)
            expect(p.locator("#interval")).to_have_value(f"2028_Q{quarter}")
        p.select_option("#mod", "HFStatsLB")
        expect(p.locator("#interval")).to_have_value("2028_10")
        self.assertFalse(self.requests)

    def test_custom_interval(self):
        p = self.page
        p.select_option("#server", "EULeague1")
        p.fill("#interval", "Cup One")
        p.select_option("#server", "EULeague2")
        expect(p.locator("#matchDate")).to_have_value("")
        expect(p.locator("#interval")).to_have_value("Cup One")
        p.fill("#matchId", MATCH)
        p.click("#source .primary")
        expect(p.locator("#status")).to_contain_text("Document missing")
        self.assertEqual(self.requests, [("GET", BASE + "HFStatsLB/dev/Matches/EULeague2/Cup%20One/" + MATCH)])
        p.fill("#matchDate", "2026-05-02")
        expect(p.locator("#interval")).to_have_value("2026_05")

    def test_server_options(self):
        p = self.page
        p.set_viewport_size({"width": 390, "height": 844})
        p.select_option("#server", label="Naval")
        p.select_option("#mod", label="XMG")
        expect(p.locator("#server")).to_have_value("Public")
        expect(p.locator("#server option", has_text="Naval")).to_have_count(0)
        p.select_option("#server", label="EUScrim")
        self.assertTrue(p.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        p.select_option("#mod", label="Linebattle")
        expect(p.locator("#server option", has_text="EUScrim")).to_have_count(0)

    def test_round_path_autofill(self):
        self.load("XMG", "HFStatsXMG/dev/Matches/Public/2026_Q4/", "/Rounds/{}/Data/History")
        expect(self.page.locator("#mod")).to_have_value("HFStatsXMG")
        expect(self.page.locator("#interval")).to_have_value("2026_Q4")
        expect(self.page.locator("#matchId")).to_have_value(MATCH)
        expect(self.page.locator("#rounds .active")).to_have_text("Round 2")
        self.playback()

    def test_missing_positions(self):
        self.load("XMG", "HFStatsXMG/v2/Matches/Public/2026_Q4/", missing=True)
        expect(self.page.locator("#warnings")).to_contain_text("Spawn locations only")
        self.page.click("#next")
        self.assertTrue(self.page.evaluate("time===6 && !round.sampled"))

    def test_single_history_with_clock_rounding(self):
        rid, record = next(iter(example("XMG")["rounds"].items()))
        history = record["History"]
        events = bytearray(base64.b64decode(history["events"]["bytesValue"]))
        # One-byte count and first spawn tag precede its float timestamp.
        struct.pack_into("<f", events, 2, -1e-7)
        history["events"]["bytesValue"] = base64.b64encode(events).decode()
        doc = {"name": f"matches/test/Rounds/{rid}/Data/History", "fields": history}
        p = self.page
        p.set_input_files("#file", {"name": "History.json", "mimeType": "application/json",
                                    "buffer": json.dumps(doc).encode()})
        expect(p.locator("#warnings")).to_contain_text("Spawn locations only")
        self.assertTrue(p.evaluate("round.start === 0 && round.events[0].spawn.t === 0"))
        p.click("#next")
        self.assertEqual(p.evaluate("time"), 6)
        self.assertFalse(self.requests)

    def test_negative_event_time_rejected(self):
        data = example("XMG")
        history = next(iter(data["rounds"].values()))["History"]
        events = bytearray(base64.b64decode(history["events"]["bytesValue"]))
        struct.pack_into("<f", events, 2, -1)
        history["events"]["bytesValue"] = base64.b64encode(events).decode()
        self.page.set_input_files("#file", {"name": "bad.json", "mimeType": "application/json",
                                            "buffer": json.dumps(data).encode()})
        expect(self.page.locator("#warnings")).to_contain_text("events unavailable")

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
        expect(p.locator("#aliveA")).to_have_text("— alive")
        expect(p.locator("#situation")).to_be_hidden()
        p.click("#rounds button:last-child")
        self.playback()

    def test_invalid_fields(self):
        p = self.page
        p.fill("#interval", "foo/bar")
        p.fill("#matchId", MATCH)
        p.click("#source .primary")
        expect(p.locator("#status")).to_contain_text("interval ID")
        p.fill("#interval", "2026_Q4")
        p.fill("#matchId", "invalid")
        p.click("#source .primary")
        expect(p.locator("#status")).to_contain_text("match GUID")
        self.assertFalse(self.requests)

    def test_bad_path(self):
        self.page.fill("#matchId", "HFStatsLB/dev/Matches/Test/../" + MATCH)
        expect(self.page.locator("#status")).to_contain_text("Invalid document path")
        self.assertFalse(self.requests)


if __name__ == "__main__":
    unittest.main()
