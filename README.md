# HFStats Replay

Open the [replay viewer](https://loganblinco.github.io/HFStats_Replay/) or download the raw [index.html](index.html) and open it locally. The HTML contains the entire viewer and two synthetic matches. Select **LBStats demo** or **XMG demo** to play offline without installing anything.

## Load a match

Choose **Mod type**, **Environment** and **Server type**. Pick the date, paste the **Match ID** (GUID) and select **Load match**. The viewer generates the interval ID and builds the Firestore path locally.

| Mod | Server type | Date to use | Interval for 24 December 2026 |
| --- | --- | --- | --- |
| Linebattle | Test | Server local date | `2026_12_24` |
| Linebattle | All others | Server local date | `2026_12` |
| XMG | All | Match start date in UTC | `2026_Q4` |

**Today** uses your device’s local date for Linebattle and UTC for XMG. If your timezone differs from the Linebattle server’s, check the date near midnight. League servers can use a custom interval name. Type it directly into **Interval ID**. Editing the ID or pasting a path switches to manual mode and preserves that ID until you choose a date or select **Today**.

Linebattle uses `HFStatsLB` and XMG uses `HFStatsXMG`. Dev maps to `dev` and Live maps to `v2`. The available server types follow the selected mod.

You can also paste a match path such as `/HFStatsXMG/dev/Matches/Public/2026_Q4/{match-id}` into **Match ID** to fill the fields. To jump to a round, append `/Rounds/{round-id}`. A trailing `/Data/History` or `/Data/Positions` works too.

After loading a match on the site, copy the address bar URL to share it. Use `?match=<GUID>&mod=XMG&env=dev&server=Public&interval=2026_Q4` and optionally append `&round=<round-GUID>`. A bare `?match=<GUID>` or `?guid=<GUID>` uses Linebattle (`LB`), Dev, Public and the current month. Include the interval for a durable link.

The viewer reads the match's ordered `roundIds`, then requests **History** and **Positions** separately for each selected round. Reads use anonymous GET requests to the xmgranking Firestore project. Access depends on network and Firestore rules. No credentials are needed for the demos.

- Play, scrub or jump between kills. Switch the event filter to see arena results and other events.
- Kills show team colours, regiment tags, classes, bots and weapons when recorded. Hover a kill for identity and position details.
- The HUD counts recorded spawns, deaths and departures at playback time. History v2 omits disconnects, so a player who leaves alive may still count. After combat begins, a lone survivor triggers a clutch or duel indicator.
- The header shows the uploaded match total. The round score advances on faction results. Open preceding rounds if the score is unknown. The final round can also use the match tally. A single History file plays as a standalone round.
- Movement uses recorded X/Z samples. Smooth playback interpolates between samples. Dashed kill markers estimate the victim location using prior samples.
- Older XMG uploads may have only History. The viewer still shows available events and scores and labels spawn-only locations. Missing movement cannot be recovered.
- **Save viewed rounds** exports the match and the rounds opened so far. Open all rounds first for a complete export. **Open JSON** also accepts a single Firestore History document or its fields. This shows one round with spawn locations, without movement tracks or match totals. Use **Open JSON** for offline playback. Exports can contain player names and identifiers. Keep real exports private.

## Compatibility and tests

LBStats 1.10.2 and XMG 2.3.0 share HFStats_Core `f010cc89bc1d226f3daf19e3bc6b8da4b1748cb0`. Both use History v2 and unversioned Positions. [Examples](Examples) contains synthetic Firestore field maps encoded with the C# codecs. The HTML viewer also accepts the separate v3 example with XYZ data.

Run the browser checks from the repository root with Python 3 and Playwright. The suite intercepts network requests and checks the requested document paths, playback, damaged data, missing positions, import and export. It also checks the embedded demos against their JSON files.

```sh
python -m pip install playwright
python -m playwright install chromium
python Tests/test_replay.py -v
```

## Hosting

In GitHub Pages settings, select **Deploy from a branch**, choose **main** and **/ (root)**, then save. The site uses the standalone HTML file directly. Keep private match exports out of the repository.

## Local terrain backgrounds

The MapData packaging script can embed rendered JPEGs and their world bounds in a private copy of this viewer. Open that copy directly to start the synthetic LBStats demo. Expand the match source to switch demos or open an offline replay JSON. The map name comes from each round's History. Matching ignores spaces, punctuation and case. Unknown maps retain the original grid.

Use Satellite or Tactical to change the map style. The choice carries over between rounds. Fit action keeps the usual player framing. Full terrain shows the entire image. Both use the same X/Z projection as movement and events, with north at the top. The demo movements are synthetic. Map images stay out of exported match JSON.

## HFStatsMaps submodule

For an HTTP(S) deployment, initialize the pinned data with `git submodule update --init --recursive`. Include the HFStatsMaps folder beside index.html in the served files. The viewer fetches the manifest, matching metadata and satellite WebP on demand from the same origin. The tactical WebP downloads only when selected. Missing data falls back to the grid. Opening index.html directly skips HTTP fetching. Use MapData's replay.py to build a portable offline copy with embedded WebPs.

The relative submodule remote assumes HFStatsMaps is hosted alongside HFStats_Replay. Publish the pinned map commit first. For a private submodule, ensure the build environment can read it and that the deployment is permitted to serve the resulting images.
