# Release verification

Newest first. Each entry records what was checked before a release and what was not. Tools named
in older entries are gone: the Tk Map Builder window, `Setup.bat`, `Country.bat`,
`MapBuilder.bat` and `EarthNG-MapBuilder.zip` were replaced by EarthNG.exe in 0.8.0.

## 1.5.0 (2026-12-28): published

Release v1.5.0 (id 501161628, latest), tag on 935b197, eight assets equal to the local files by
GitHub's sha256. Merged into `master` with PR 98 as a merge commit (58ab070, the same tree), which
closed PR 92 and PR 93 as merged. Without the one-lane roads of Bealach na Bà (the owner's choice).

- **Map points without materials.** The planet the owner had tested (from 1ffc985, sha256 68e4519e...)
  lacked the 11 `e2rf_pin_*` materials: shop fronts, posters and monuments of map points. The
  checkout it was built in had no `data/fal/pin`, so `pin_art.ready()` was false and
  `fast_style` did not declare them; the baked sheets were in the ZIP all the same. Found in the
  game's log (`no Material called e2rf_pin_front`) before publication. Built again with `data/fal`
  there: only `materials.json` and `packs.json` differ, both equal to those of 9b0e7c7. Now
  `check_release_planet` refuses such a planet for the exe and the Linux packages.
- earthng_planet.zip: 1,326,832,369 bytes, 23,860 entries, every CRC read back, no CRLF in the Lua,
  sha256 29619a237048489637ca53551656359de503ed28d5c2a51ff63779c7c5203500.
- EarthNG.exe: 1,471,967,975 bytes, sha256 f9033ecf6cab35f657c0bdbddd4e3b591914aeba879f27e3c76fed418b7509aa.
- Linux: GitHub's builds of 935b197 (run 52338780836, both machines with their tests and Monaco built
  through the page's API) with the planet added by `prepare_linux.py --repack`: x86_64 1,532,589,886
  bytes, sha256 2df2604c...; aarch64 1,512,223,623 bytes, sha256 f389360a... Neither was started with
  the planet on a real desktop, nor the ARM one on a phone.
- Add-ons: the files of 1.4.2.
- GitHub's Tests pass on 935b197. Rust is unchanged since b8ec8bf, where `cargo test --release` passed.
- Update 1.4.2 -> 1.5.0 with the published 1.4.2 program in a temporary LOCALAPPDATA: replaced in 30 s
  beside the upload, sha256 as in EarthNG.json, started after the swap and once more by itself.
- In the game: the owner drove the planet of 1ffc985. The published one: one run in Monaco (test
  profile, 1600x900), no missing material and no EarthNG error in the log; 7 of 1,423 frames over
  100 ms in the drive, which the test counts as a failure. No speed comparison with 1.4.2 was made.
- Regions: every one of Geofabrik's 554 extracts but Antarctica and the continents resolves to a list
  of houses, and a part of a country to its country's (test_origin.py). Census outside the game, one
  500 m tile each: Noord-Holland 6 of 63 small houses from the kit, Tokyo 389 of 584, Faro 38 of 286.

## 1.4.2 (2026-12-22): published

Release v1.4.2 (id 492977993, latest), tag on e13ed80, seven assets checked by GitHub's size and
sha256 against the local files.

The whole picture library by region (`feature/library-full`), the files of 1.4.1 (never published)
and the fixes of #79. Merged into `master` with #82 (7d3390e) and #85 (e13ed80), then built from
e13ed80. A first build, of 7d3390e, was in the draft when issue #83 came in; its exe, planet and
Linux package were replaced there before publication.

- The planet can only be built where the library's pictures lie (`data/`, not in Git):
  `out/library-full/build_planet.py` in the worktree of `feature/library-full`.
- Planet 1.4.2 (clean archive of ece7565, the tree of e13ed80): 1 275 024 015 bytes, sha256
  75b93f13…, 23 087 entries, CRC clean, no CRLF in Lua. Against the planet of 7d3390e only
  `generator.lua` differs. It is 0.5 GB larger than 1.4.0's: the pictures. Installed in the live game's
  `mods` with the new proving ground (gallery and flora were the same files already).
- EarthNG.exe 1.4.2 (`prepare_release.py --ref HEAD` on e13ed80; the checkout has to stand on the
  release's commit for the native tools): 1 420 095 865 bytes, sha256 b1bb3ec2…; BUILD_INFO 1.4.2 /
  planet 1.4.2 / source e13ed80; the bundled planet is the built one.
  Windows Defender (signatures 1.467.120.0) finds nothing in it; it is still unsigned (#77).
- The Linux package: GitHub's build of e13ed80 (run 51092865364; 2760 Python and 38 Rust tests with the
  packaged interpreter, then Monaco built through the page's API in a clean Ubuntu 20.04) with the
  planet added by `prepare_linux.py --repack`: 1 482 194 978 bytes, sha256 8debd13a…; every other
  member is GitHub's, modes included. Not started on a real Linux desktop.
- Add-ons: the proving ground and the gallery of v1.4.0 and the flora pack of v1.2.0, the same files.
  `addons.json` pins them by sha256 there: do not replace those assets.
- The swap in a temporary `LOCALAPPDATA`: the published 1.4.0 exe as the installed file and as the
  helper, `--apply-update` put 1.4.2 in place in 49 s (an upload and a
  virus scan ran beside it; 31 s with the first build), no `.previous`, no error; a second start
  stayed up 25 s with runtime 1.4.2 (1 350 MB unpacked).
- The program's own service from that runtime (`out/release-1.4.2/swap/service.py`), a user folder with
  1.4.0's planet and the old proving ground: `install_planet` put the bundled planet in place and
  fetched the proving ground, the flora pack and the gallery from GitHub in 37 s, all four by sha256.
  The catalogue answers with 186 countries. The first build's service then built Monaco from Geofabrik with the native tools:
  222 s, 219 of them the 78 satellite sheets, with the release being uploaded over the same line (the
  same stage took 98 s on GitHub's machine). The game with exactly those five ZIPs landed in it and
  drove 73 m, no E2R errors.
- Game runs in a test profile (0.41, 1600x900), the ZIPs of the first build and the Ukraine pack:
  - Podil, 60 s of physics at 18 m/s, 944 m, one run each, 1.4.2 / 1.4.0: frames over 100 ms 12 / 13,
    p99 70.5 / 67.5 ms, mean 20.6 / 20.4 ms, worst 287 / 303 ms; on the ground after 39.9 / 36.8 s,
    process memory 12.1 / 11.5 GB. No E2R errors, no missing textures. (The planet before the ground
    fix, an hour earlier: 20, 89.5, 21.6, 331.)
  - The proving ground: in one run of two the car lay under the land after its short drive. Found and
    fixed before the release: see below.
- **The car under the land.** A near tile's land that came while a patch went into the ground block
  waited for the patch's end (11-26 s after the landing). A car leaving the road into that tile went
  through the grass onto the collision net. The net lay 6 m down on level grass, for the rule's stone
  was counted whole; and since #72 a car more than 3 m under the land was taken for one in a tunnel
  and left there. Now the land round the car joins the patch and the physics at once, the net lies
  2.4-4 m under level grass and never over the block (40 climates and slopes), and a tunnel is told
  by its roof. Seen again with the height logged every frame and the patch slowed eight times: the car
  stays on the grass. In a tunnel under level ground (proving ground, 6 m down) it is left where it
  is. A second landing drove 73 m and stands on the grass.
- **Parked cars: Off** (issue #83, against 1.4.0). The still models in the bays did not look at the
  setting and stayed. With the final planet on Podil, each time until the whole scene stood again:
  setting 0, no car among 25 466 Forest copies and none in the pool; setting 16, 3 930 models among
  26 152 and 16 in the pool. Two cars had stayed on a tile's edge in an earlier check: yard cars were
  drawn by both tiles, now by one. The issue also says the traffic volume does nothing: not
  reproduced (8 cars at 8, none at 0; the flow too).
- Tests: all 173 Python modules (2753 tests) on ebb4328; the one failure, `test_asset_registry`, is a
  worktree with a copied `data/`. After the ground fix the 114 modules that touch the changed Lua,
  then the whole suite on GitHub (fa12359, then ece7565, each green twice). Rust: 47 OK. The suites of the program again
  after the exe was built (`test_native_tool`, `test_prepare_app`, `test_app_service`, `test_addons`).
- Site: earthng-site #19 (history to 1.4.2, sizes, the edits page).
- Not done: a drive on a player's machine with 8 GB of video memory. The server's area builder ran
  v1.2.0 at the release; both `release-pin.json` name v1.4.2 since the change of 22.12 (AREA_PACKS.md).

## 1.4.1 (2026-12-22): prepared, never published, superseded by 1.4.2

From `master` 192aa72 (#78 merged on the owner's word: first into `master`, then the release).
EarthNG.exe and the Linux package of 1.4.0 held the planet of 21.12 and a catalogue with the
proving ground of v1.1.9; 1.4.1 is the files of the update below inside both.

- 6b06e2c: version 1.4.1; `addons.json` names the proving ground 0.3.0 and, new, the gallery
  (`addons.KNOWN`, not ticked by default), both on v1.4.0, and the flora pack on v1.2.0. **The
  polygon and the gallery of v1.4.0 are pinned by sha256 from now on: do not replace them there.**
  README and the guides link the latest release instead of a version.
- Planet 1.4.1 (clean archive of 6b06e2c): 777 449 132 bytes, sha256 b59b53e1…, 22 444 entries, CRC
  clean, no Lua with CRLF. Against the planet published on 22.12 one entry differs, the manifest's
  version, by CRC of every entry.
- EarthNG.exe 1.4.1 (`prepare_release.py --ref HEAD`): 922 399 445 bytes, sha256 8027a3c3…;
  BUILD_INFO 1.4.1 / planet 1.4.1 / source 6b06e2c; the bundled planet and catalogue are the built
  ones. EarthNG.json sha256 67905c7d….
- The swap in a temporary `LOCALAPPDATA`: the published 1.4.0 exe as the installed file and as the
  helper, `--apply-update` put 1.4.1 in place in 31 s, no `.previous`, no error; a second start
  stayed up 25 s with runtime 1.4.1.
- The catalogue against GitHub: polygon and gallery downloaded, checked and installed into a
  temporary user folder by `addons.fetch`. The page with the three rows seen in a browser (the
  gallery unticked, nothing cut off).
- Tests on 6b06e2c: all 172 Python modules (2729 tests), five at a time beside the builds. One
  failed, `test_knock.test_step_time_48_flying`, a time limit (0.83 ms against 0.5 under that
  load); alone it passes three times of three. Tests skipped for want of `data/` in the worktree
  pass in the main checkout (one of `test_routing` is skipped there too). Rust: 47 OK.
- Not done yet: the Linux package (GitHub builds it once the branch is pushed), a landing with
  these ZIPs in a test profile (the owner's game was open), a drive through the exhibition.

## 1.4.0, update of 2026-12-22: planet and proving ground replaced, gallery added

On the owner's word («давай змінимо файли в релізі»: the site's buttons take
`releases/latest/download/<file>`, so the files are replaced in place, under the same names).
Uploaded as `*.new.zip`, checked by GitHub's digest, then the old assets deleted and the new ones
renamed (22:23 UTC, 21.12). No tag was moved. The sources went to `master` after it, with the pull request of
`feature/polygon-expo` (on top of `feature/night-city`, #75).

- `earthng_planet.zip`: 526e6db, 777 449 132 bytes, sha256 5e4b70f6…; the manifest still says
  1.4.0. Against the planet of 21.12: `expo.lua` added, seven Lua modules and the notices changed,
  every other entry the same by CRC.
- `earthng_polygon.zip`: 0.3.0 from 80d7234 (the massif's sources in its CREDITS.txt), 3 367 479
  bytes, sha256 a3d6f7a2….
- `earthng_gallery.zip`: new, 105 372 760 bytes, sha256 626680c9….
- Not replaced: EarthNG.exe, EarthNG.json and the Linux package. They hold the planet of 21.12 and
  a catalogue (`addons.json`) with the proving ground of v1.1.9: with it ticked, EarthNG.exe puts
  the old one back. It does not offer the new planet either (the version is the same). The notes
  say so.

Checked: the branch's Lua in the dev session (every hall, the massif) and the affected suites;
the ZIP's Lua is the commit's, byte for byte; the old planet with the new pack and the new planet
with the old pack build their tiles offline. The owner's game loaded this planet's extension
without errors. Not checked: a landing with these very ZIPs in a test profile (the owner's game
was running). Copies of the replaced files: `out/release-1.4.0/planets/c5`,
`out/release-1.4.0/addons`; the script and the release as it was: `out/polygon/release`.

## 1.4.0 (2026-12-21): published

Published 21.12 16:59 UTC on the owner's word («робимо реліз, викладаємо», after the fixes of
dee5b15 below) as release v1.4.0 (id 491540199, latest), tag on dee5b15. The six assets checked by
GitHub's digest and size as a draft and again after publishing; `latest/download/EarthNG.json`
answers 1.4.0 with the exe's sha256, `latest/download/earthng_planet.zip` 777 430 556 bytes.

Branch `feature/night-city`, planet and EarthNG.exe built from dee5b15. It holds 1.3.8 (84b22b1 is
an ancestor) and the day of 21.12:

- 5671e23 the fleet's revision 2: every published pack is rebuilt one by one, the most
  downloaded first (`cloud/demand.json` from R2's operations), its old files deleted after the
  new are out (`cloud_publish.py --prune`). a4bfbe8: the build server fetches the sources of the
  next two packs while it builds (Geofabrik gives the server ~1.2 MB/s a connection; the download
  was 887-1202 s of a 4362-4915 s build with all cores idle).
- ec300ae the picture library in the generator (the work of six interrupted agents merged by
  Codex): `facade_art` (windows, lit windows, doors, balconies, fittings: `kit_lib_<family>`),
  `wall_art` (walls `hw_l_*`, roofs `roof_l_*`), `fence_art` (`fence_lib`), `plant_art`
  (`plant_lib_<family>`), `sign_art` (`sign_body`, `sign_display`, `sign_mural`), more `pave_*`
  kinds; and the tone: `kw_`, `hw_`, `pave_` kinds got a class in `fast_tone.RULES`, the maps
  were measured again. 208 materials added after 22.11 had escaped the tone: kit walls up to a
  linear .89 and house whites .72-.79 against the wall cap of .50, library paving up to .71
  against .28.
- 96d616a a kit building's fire walls and arch insides take the wall's own kind (a library wall
  is `hw_`, not `kw_`).
- 17fc718, e1483ca the town lawn. ec300ae had given it a cooler base (76, 85, 60) and tinted
  blades: teal lawns at noon in the game (86 124 95 on the screen; black patches in the shade).
  Then, on the user's word (the painted lawn's colour and texture look weak): the town layer is
  the meadow's earth with its short dense blades on it, and the green lawn is the setting
  `lawnPaint` («Зафарбований газон», off), applied through the palette.
- 9782f7e version 1.4.0 (app Cargo.toml, Cargo.lock; build_mod.py since ec300ae). fdca74d the
  picture library in THIRD_PARTY_NOTICES.md.
- ad41071, 76eede6 the maps, on the user's word: a fourth theme `site` («EarthNG»: earthng.com's
  palette, panels `#191F27`, text `#F4F2EB`, accent `#FF8A43`) is the default for the atlas, the
  driving panel and the landing chooser; a settings file from before carries the old default
  `night` whether chosen or not and moves once (`lookRev`). The landing chooser, until now the
  old blue window with a light chart, has the atlas's layout: the chart over the whole screen
  in the maps' theme, a bar at the top, packs and places in a card at the left, the landing in
  a card at the bottom.

- dee5b15 the owner's drive of the first candidate (76eede6, installed by them): a plant in open
  country stops the car dead, street things are a mix of knocked down, ghosts and walls, some
  grass and plants are the old bright green, posts stand on the asphalt where a drive enters a
  yard (Yefremova street). Found by census of the generator's output offline
  (`out/release-1.4.0/fix`): round a Kyiv spot 582 solid copies, 511 of them front-garden shrubs
  of the game's tree library that `knock.specOf` did not know for plants, 41 props of pins, and
  27 bus shelters with no collision at all; in open country nothing solid, the car was stopped
  by the knock itself (a bush as a heavy thing of 2.5 h2 kg, anchored five times its mass at a
  crawl). Now a plant of 1.2-7 m weighs .35 h3 kg and is not anchored, a plant is one by any of
  its folders, a plant under 1.2 m touches nothing, the pins' props are knock kinds, the shelter
  stands: 59 solid copies (27 shelters, 30 mapped trees over 7 m, 2 garages). The posts were a
  porch's canopy posts, handrails and step on a yard drive widened to 5.5 m on 19.12: a stair
  door that opens on a drive is a flat doorway, and a bend's rounded corner counts as asphalt
  for railings (yard triangles rising from the carriageway round Yefremova street 492 at 49
  places -> 6 at 3; railings 25 -> 14). The colours: the game's own blades, tufts, ferns, bushes
  and broadleaves take a share of the leaves' gain by their measured colour (`palette.STOCK`,
  27 materials), Flora's solid green parts (43 plain-colour materials named `bark`: maize at
  sRGB 89 112 0, wheat, meadow grass) are brought under a saturation of .5 and take the gain.
- Tests: `unittest discover` in `earthng` on dee5b15: 2698 tests OK (1 skipped), 891 s (on 76eede6:
  2693 OK). `cargo build --release --locked`
  and `cargo test --release --locked` on 9782f7e: 47 OK (no Rust source changed since).
  `git diff --check 63cb361 HEAD` clean.
- Planet 1.4.0 (`out/release-1.4.0/build_planet.py HEAD … en`, clean archive of dee5b15):
  777 430 556 bytes, sha256 ebfa0b2e…, 22 443 entries, CRC clean, no Lua file with CRLF.
  140 MB over 1.3.8: the library's atlases.
- Colour of every material of the planet (`out/lib140/colour/planet_audit.py`: the map's mean in
  linear light times the factor; run on the build of 17fc718, the art has not changed since):
  240 `hw_` walls at Y .11-.50 (median .35), 49 `kw_` .18-.50, 49 `pave_` kinds .06-.28,
  saturation of walls at most .31. One old material is over its cap: `wall_stucco` .57 (as in
  1.3.8).
- EarthNG.exe 1.4.0 (`prepare_release.py --ref HEAD`): 922 320 862 bytes, sha256 08fcd4e2…;
  BUILD_INFO 1.4.0 / planet 1.4.0 / source dee5b15; the bundled planet equals the built one.
  EarthNG.json sha256 b1a6b468….
- The swap in a temporary `LOCALAPPDATA` (`out/release-1.4.0/swap/swap.py`): the published
  1.3.8 exe as the installed file and as the helper, `--apply-update` put 1.4.0 in place in
  17 s (sha256 equal), started it, left no `EarthNG.exe.previous` and no error; a second start
  stayed up 25 s with runtime 1.4.0 of dee5b15 (run again on the final exe). The game's `mods` was
  not touched.
- In the game (dev session, the Pryluzhna spot pack, Vulkan 1280x720, noon): the yard at
  50.46036, 30.34419, an avenue at Sviatoshyn and a meadow at 50.405, 30.262. Blocks of flats
  have varied windows, an entrance with a porch, a shop's fascia, photographed fences; walls are
  calmer than in 1.3.8. The lawn: three bases measured on the screen (above), then the earth
  with blades; the setting switched on and off (the layer's map changes after ~10 s of a
  standing car). The log has no EarthNG errors.
- The maps in the game (the same session on ad41071's Lua, window captures in
  `out/release-1.4.0/stills/site-*.png`): the profile's saved `night` moved to `site` at the
  start; the chooser near (Bilychi, a marker, «Land here» in the accent) and far (zoom 7, the
  photo under it), the atlas with its Places and Layers tabs (four swatches, the panel's own
  theme in two rows), the driving panel. No Lua error.
- Drive at speed, Podil (`out/release-1.4.0/q140.sh`, `ab.py`): the camera replay of 1.3.8's
  record (18 m/s, 150 s, Normal 1280x720, the Ukraine area pack), game 0.41.0.0; a first start
  goes through the new chooser. 1.3.8's planet three times, 1.4.0's at 17fc718 once, at e1483ca
  three times and the final one three times; every run passes the functional checks, no Lua
  error in the final ones' logs. The last three, back to back (1.3.8 / e1483ca / final): mean
  frame 14.63 / 15.12 / 14.78 ms, p99 39 / 38.5 / 39 ms, frames over 33 ms 155 / 158 / 165, over
  100 ms 13 / 17 / 16, start to driving 53.5 / 64.9 / 56.0 s, peak memory 10.5 / 11.1 / 10.8 GB.
  Over all runs 1.3.8 / 1.4.0: mean 14.6-15.0 / 14.8-16.0 ms, p99 37-39 / 38.5-54 ms, over 33 ms
  148-155 / 158-251, over 100 ms 13-16 / 16-23, start 53-55 / 56-66 s. 1.4.0's runs scatter more:
  its two worst (222 and 251 frames over 33 ms) are the final build's first two, begun minutes
  after the exe was built. Every run of both fails `frame_over_100ms`, as before. The drive met
  87 more materials than 1.3.8's (library walls and roofs, `kit_lib_eeu`, `fence_lib`,
  `plant_lib_eeu`, the signs, 15 more `pave_` kinds).
- The fixes in the game (dev session on dee5b15's Lua over the first candidate's art, the Ukraine
  pack and the flora pack, noon; `out/release-1.4.0/fix/game`): a wood at 50.295, 30.140, a
  meadow by a field at 50.156, 30.248 and the yards at 50.464, 30.353, each with the plants' own
  colours and with the new tone from the same camera. The palette toned 27 stock and 30 solid
  materials in the scene; a yard's lawn blades went from the stock bright green to the tone of
  the land under them, a beech's sunlit leaves and the ferns lost the yellow-green edge, crowns
  near and far read as one wood. Then the final planet: one Podil replay as above (the Ukraine
  pack; the area pack of the earlier runs is gone from `mods`): functional checks pass, no
  EarthNG error in the log, mean frame 14.99 ms, p99 40 ms, 175 frames over 33 ms, 16 over 100 ms.
- CI on dee5b15, pushed 21.12: `Tests` green on the push and on PR #75 (runs 50847239874,
  50847248049); `Linux package` by dispatch (run 50847260247) green with its smoke, 2699 tests OK
  (14 skipped) with the packaged interpreter. Its artifact (digest checked) repacked with the
  same planet (`prepare_linux.py --repack`): `EarthNG-linux-x86_64.tar.gz`, 985 925 152 bytes,
  sha256 fc587fb0…; the planet inside is the built one. The flora pack and
  the proving ground are 1.2.0's files (`out/release-1.4.0/addons`).
- The picture library's share: every one of its 19 classes is used; by name 1 415 of 12 849
  pictures are in the chosen takes (window 331 of 1944, lit window 210 of 648, front 142 of
  1440, door 120 of 720, plant 120 of 720, shop window 87 of 360, sign body 73 of 480 …), the
  street bits take the first 12 or 8 of a subject. The rest are more takes of the same
  subjects.
- The server (21.12): Poland 5608 s, Turkey 5076 s and Ukraine 4926 s rebuilt and replaced at
  revision 2; from New Mexico on the source is fetched ahead («the source is already coming»
  in its log); 183 packs wait. Packs carry no art: a pack of revision 1 shows all of the above
  with the 1.4.0 planet, a rebuilt one adds fast-35's street widths and fresh OSM.
- Not checked of the fixes: a bush, a shrub, a pin's props and the bus shelter under the car (unit
  tests of `knock.lua` and the census only; the owner's drive is the judge); the yards' porches
  in the game (census and a generator test); a stock tree's baked billboard beside its toned
  leaves at the distance where they change; the plants' tone outside Kyiv Oblast and in the
  autumn and winter styles (their own fields; tests only). Left as it was: large trees of a wood
  have no collision; yard furniture built as mesh (benches, playground kit, domes) is solid; 14
  railing triangles and 6 of yard things still rise from a carriageway round Yefremova street;
  the heights of the new knock kinds are estimates.
- Not checked: regions other than Kyiv in the game (the British, Central European, American and
  southern atlases are tests and sheets only); the night style with the new lit windows; the
  cost of a tile offline (lupa) with the library layers; D3D12 stills; the chooser with a
  mouse (clicks on pins and places are tests only), on a second monitor and at an enlarged UI,
  and the Day and Contrast themes in it; a clean install and a map built to its end with this
  exe; the Linux package was not started on a Linux machine here (its CI smoke only).
- Open, as in 1.3.8: the A82 far tile 34_40 pause, the frame limit, the S52 braking, untagged
  building heights outside `real` (BLD.LEVELS is not real's alone).

## 1.3.8 (2026-12-21): published

Published 21.12 08:18 UTC on the owner's word as release v1.3.8 (id 490865163, latest), tag on
84b22b1. Assets checked by GitHub's digest and size, and by the public `latest/download` links:
EarthNG.exe and EarthNG.json, the planet below, the flora pack and the proving ground (the same
files as in 1.3.0 and 1.2.0) and the Linux package: the CI artifact of f4d7392 (run 50754905178,
2668 Python tests OK with 15 skipped, 38 Rust tests OK) repacked with the planet
(`prepare_linux.py --repack`), 846 321 370 bytes, sha256 b080b5ca…. Its smoke (Monaco built
through the page on a bare Ubuntu) failed once with "Network is unreachable" at Geofabrik and
passed on the rerun. The first Linux run (50752322258, dfc8ced) failed on test_demfix's Windows
path test, which now runs on Windows only (f4d7392). `Tests` on dfc8ced: green. Scripts:
`out/release-1.3.8/publish.py` (show | draft | linux ID | public ID | check ID). master takes the
branch through a pull request.

The candidate's record follows.

Branch `feature/night-city`, code at 84b22b1 (planet and EarthNG.exe built from it). It holds the
1.3.4 candidate (c85ccee is an ancestor) and 42 commits after it: Pryluzhna's streets and town
ground (23c8526..daeb910), the night city's atlas, panel and jobs on M (274b2a0, 92d304f, a2f74c3),
shop fronts from the picture library (f57be0f, 802e3c7), then the night of 20-21.12:

- d72a3ef small things on the streets (scatter_art, bits_lib.lua) and the region's stones on
  squares and footpaths (paving_art, paving_lib.lua); shares follow the quality preset.
- 7981cbc car parks, squares and paved yards keep their paving once the terrain block holds the
  tile (hard claims drawn with the road, the block 6 cm under them); car parks asphalt, aprons
  concrete. test_town_ground fails without it (133 hidden triangles).
- 9c79a72 version 1.3.8 (build_mod.py, app Cargo.toml, Cargo.lock); e87840e street atlas v2.
- 84b22b1 a switch into or out of the real style builds the tiles again whole: the road built in
  the style before stayed (Kontraktova was bare earth after night -> real, lawn after real ->
  night). Found in the game check below.

- Tests: `cargo build --release --locked` and `cargo test --release --locked`: 47 OK (on
  9c79a72; `rust/` unchanged since). `unittest discover -s earthng` on 9c79a72: 2667 tests,
  2 failures, 1 skipped. test_scatter_art's atlas table (fixed in e87840e, OK after) and
  test_ahead TurfSetTests (`e2rTurfTrod` among the stone layers; it fails on the
  commit before this night's work too: the test had not been told that stones lie on trodden
  earth since fe31b4a; fixed in 1a9087f, test_ahead OK). `unittest discover -s earthng` on
  766411f: 2668 tests OK (1 skipped). After 84b22b1: test_styles,
  test_dev_modules, test_native, test_scatter_art, test_world, test_world_map: 131 OK.
  `git diff --check e87840e HEAD` clean.
- Planet 1.3.8 (`build_planet.py HEAD … en`, clean archive of 84b22b1): 637 541 957 bytes,
  sha256 5c3ae4e9…, 22 178 entries, CRC clean, no Lua file with CRLF; 57 `pave_` files,
  the street atlases, bits_lib.lua and paving_lib.lua inside.
- EarthNG.exe 1.3.8 (`prepare_release.py --ref 84b22b1`): 782 301 571 bytes, sha256 5882316e…;
  BUILD_INFO 1.3.8 / planet 1.3.8 / source 84b22b1; the bundled planet equals the built one.
  EarthNG.json sha256 cec2736b….
- The swap in a temporary `LOCALAPPDATA`: the 1.3.4 candidate's exe as the installed file and as
  the helper, `--apply-update` put 1.3.8 in place (sha256 equal), started it, left no
  `EarthNG.exe.previous` and no error; a second start stayed up 20 s. The game's `mods` was not
  touched.
- In the game (disposable profile, the Ukraine area pack, Vulkan 1920x1080, Podil): the day
  stills of the square at Kontraktova and the shops of the block by it are paved, with litter
  and benches; the night style lights the fronts' boards. The style switch, four times each way
  on a planet with 84b22b1: the square's road shapes come from the new style's build every time
  and the square is paved in both. The log has no EarthNG errors.
- Cost of the street layers (lupa, offline, d72a3ef): a Podil tile +17 % median (+15 % best),
  a Troieshchyna estate +19 % (+14 %), 84k triangles against 74k. Over the +10-15 % goal.
- After the build, not in the planet or the exe: 36bc6b4 (the asset lab's longer list; scatter_art
  cuts its art from the first pictures of each subject, so the growing library leaves the 1.3.8
  tables as they are) and 1a9087f (test only).
- Drive at speed, Podil (`out/release-1.3.8/q138.sh`, `podil-ab.txt`): camera replay 18 m/s for
  150 s along a 4.16 km route from the area pack (`route-podil.json`), Normal 1280x720, three runs
  each of the 1.3.4 planet (4fee213) and 1.3.8's, alternating. 1.3.4 / 1.3.8: mean frame
  14.4-14.8 / 14.9-15.4 ms, p99 35.5-37.5 / 38-47 ms, frames over 33 ms 129-143 / 155-211,
  over 100 ms 15-16 / 14-19, start to driving 49-50 / 54-60 s. Every run of both fails
  `frame_over_100ms`, as 1.3.4 did. The 33-100 ms frames are shapes, forest and tile work (32 more
  kinds met: the street sheets and bits, the fal parked cars). The start: the first road tile is
  built 1.3 s later (7.5 -> 8.3-9 s, the street layers), the warm-up ends 2.5 s later (17.5 ->
  20 s) and the forest takes 0.9-1.2 s of the landing against 0.1 s (parked cars as forest items:
  717-1225 spots against 547 in 1.3.4, up to 85 cars in one commit). The corner panel costs 1.8 s of Lua over a run and takes 2.2 s of
  the engine's RenderMisc away (the stock minimap it replaces): no loss. Run 2 of 1.3.8 landed 6 s
  late and met 120 kinds cold: the worst of the three.
- Not checked: regions other than Kyiv in the game (the
  UK's York stone, Dutch clinker and the rest are tests only); the car park asphalt's lighter tint
  (.6) in the game; D3D12; a clean install and a map built to its end with this exe; Linux; CI.
- Open from the 1.3.4 candidate and not looked at again: the A82 far tile 34_40 pause (193-215 ms
  on the game thread), the frame limit, the S52 braking. They still block a release by the plan's
  rule. README's links stay on v1.3.0 until a release.

## 1.3.4 candidate on branch release/1.3.4 (2026-12-18): not tagged, not published

Branch `release/1.3.4`, code at c85ccee (planet and EarthNG.exe built from it). Players' base for
every comparison: v1.3.0 (9c7e4dd). Composition: the roadside-kit series (38 commits to 75c5a63)
merged with master's 1.3.0 record (02e9ec8, "base"), then:

- 91a2f6a farBend is real's alone: the far ground's lattice refinement keeps a far mountain's
  shape in real; the other styles keep 1.3.0's midpoint rule (probe: real 346 triangles, centre
  60.04 m; other styles 63 triangles, 19.75 m, as v1.3.0).
- dd6edea C1: a wall's colour is chosen apart from the floor's (a window with walls >= 6 bare
  pixels and < 40 floor pixels keeps its walls) and blended by its confidence (the rock moves
  from the floor's hue at conf 0 to the wall's at 1: [163,146,139] -> [219,131,70]). Inert without
  a groundcolour layer; no layer ships with the planet.
- 9b4d9a7 version 1.3.4 (build_mod.py, app Cargo.toml, Cargo.lock).
- aa10453, a80ef1b, 4c341e5 style isolation: the humid upland's far ring, the near tiles past the
  engine's block (the Glen Coe diamonds), the humid sky's palette, the mountain grassland's hold
  and the spruce down to a bank are real's alone; switching real -> another style resets the
  palette.
- 4fee213 d216fc7 reverted on this branch: the far colour map (far_tex.rs) is shared by every
  style, so its meadow blend waits for a map of real's own. `rust/` differs from v1.3.0 by the
  version alone.
- c85ccee groundcolour.lua classified in earthng/dev/modules.py (the one failure of the full run).

Kept off by default and checked in code: groundKit, roadsideKit, groundBrink, cliff, glade. On
for real only: groundForm, groundPlants (the open ground's rule, since 19a852d). 951b9d2 (S52
seam) changes roads for every style: a defect fix, allowed.

- Tests on 4fee213: `cargo build --release --locked` (2 m 06 s) and `cargo test --release
  --locked`: 47 tests OK. `unittest discover -s earthng`: 2578 tests, 1 failure (test_dev_modules:
  groundcolour unclassified, fixed in c85ccee, test_dev_modules OK after), 1 skipped
  (test_routing BuiltRegionTests: no out/routing file). The native tests ran (exe and dll built),
  test_rules_fingerprint and the byte comparisons of cut, cells (with the sea), index, scenes,
  routing and DEM included. `git diff --check` and `git diff --check v1.3.0 HEAD` clean.
- EARTHNG_NATIVE=0 on Liechtenstein (a fresh root each, no shared caches, the same PBF
  fd7042f1…): the Python build runs every stage and stops at the far view, which only the native
  Map Builder builds (as designed: test_player_builds_refuse_a_missing_or_incomplete_far_view).
  The same job without the far requirement against the native pack: every name and every x/y
  equal; 118 of 432 cells in 7 blocks differ in road and junction heights (z): 1-5 cm mostly,
  2.25 m at most, over 707 460 points. map/index.json differs by the PBF's stamp, photos by the
  imagery downloads. Not new in 1.3.4: the builder (earthng/ outside tests and censuses, rust/) is
  unchanged since v1.3.0. Players get the native path.
- Planet 1.3.4 from a clean LF `git archive c85ccee mod` with `build_mod.build(…, 'en')`:
  547 921 964 bytes, sha256 50b96242…, 22 032 entries, CRC clean, no Lua file with CRLF. Against
  a planet rebuilt from v1.3.0 with the same data: 11 Lua files and the manifest differ, 6 Lua
  modules are new (demfix, groundcolour, groundkit, groundrule, roadside, site); no art differs.
  Its entries equal the planet the game runs used (rc, built from 4fee213) CRC for CRC.
- EarthNG.exe 1.3.4 from `prepare_release.py --ref c85ccee`: 692 558 621 bytes, sha256
  31653211…; the runtime trailer's digest holds, BUILD_INFO 1.3.4 / planet 1.3.4 / source
  c85ccee, the bundled planet equals the built one byte for byte. EarthNG.json sha256 68b0574f….
- The swap in a temporary `LOCALAPPDATA` (the 1.3.0 exe is no longer on disk; `update.rs` is
  unchanged since 1.3.0): the window's code of this tree as the helper, `--apply-update` over a
  stand-in installed file put the 1.3.4 exe in place (sha256 equal), started it, watched it 15 s
  and removed `EarthNG.exe.previous`; a second start stayed up, its runtime's BUILD_INFO says
  1.3.4 / c85ccee. No build was started; the game's `mods` was not touched.
- In the game: one BeamNG at a time, a disposable profile of `test_world.py` and a fresh `--out`
  per run, planets side by side: v130 (rebuilt from v1.3.0 with the same data: its Lua equals the
  published planet's), base (02e9ec8), cand (dd6edea), rc (4fee213, the entries of c85ccee). 26
  runs of 35 planned were made; the queue was stopped by the owner at 19:00 (the PC was needed).
  Three runs overlapped other heavy jobs on the machine and are not counted. Every run passed its
  functional part; every run failed `performance_status`, 1.3.0's included (world.lua fails a
  drive on a single frame over 100 ms).
  - Glen Coe A82 (the GB pack r-w0060-n560 with flora, camera replay at 18 m/s for 150 s, real,
    Normal, 1280x720, quality 50, tod 0). Medians: 1.3.0 (4 runs) p50 7.5 ms, p99 21.5, frames
    over 100 ms 3, 5, 9, 8; rc (3) 8.5, 22.5, 8, 4, 8; cand (3) 8, 22, 10, 12, 6; base (5) 8.5,
    23, 7-10. The pairs run back to back late in the session: rc 8 and 8.5 against 1.3.0's 8 and
    8, p99 22 and 22.5 against 22.5 and 22.5; early in the session 1.3.0 had 7 and 7. Every
    planet got slower as the session went on, so the p50 limit (+5 %) is not settled: +0-6 % in
    pairs, +13 % over the medians. farBend costs nothing here (cand against base).
  - A new pause against 1.3.0: far tile 34_40 (the Aonach Eagach ridge) is built on the game
    thread in one step of 193-215 ms at ~28 s and again at ~59 s (dropped as 'behind' at 2160 m,
    taken again 21 s later), in every base, cand and rc run and in none of 1.3.0's. The game
    thread's 'far after start' is 517-546 ms a run against 134-150; the tile workers are busy
    75-84 s of the drive against 58-61. Its cause is not found: the runs with the open ground's
    rule off (`--no-ground-form --no-ground-plants`) and with `--no-site` were not made. Open; it
    blocks the release by the plan's rule.
  - One base run (a82-4-base) had a frame of 8.2 s at 172 s, after the drive. Not seen in rc;
    not looked into.
  - Glen Coe summit (High, quality 100, 1920x1080, SE/S/SW): the lattice of diamonds on the
    slopes 1-2 km off is gone. The correlation at the lattice's 24 m north shift (acfat.py's
    crops) was +0.25 and +0.26 with base and cand, -0.01 and 0.00 with rc; no shift over 0.1.
  - S52 at Piaski (the Poland pack r-e0195-n500, route-ab2, physics at 25 m/s; cand and 1.3.0):
    no assist in either. `road_audit.py` over the six tiles round the seam finds 3 steps of
    1.2-1.3 m on the S52 (roads 588, 590, 236812) with v1.3.0's generator and cellformat and none
    with c85ccee's. In the game both cars brake hard at x = -30450 (50.10039, 19.83038) on a
    straight: 1.3.0's to a stop, as in the 1.3.0 record, cand's from 21.6 to 5.4 m/s; both go on
    at 24 m/s. The trace (one sample a second) does not tell an impact from the autopilot's
    brake. Not settled; rc was not driven there.
  - Monument Valley (the Arizona pack with the 3DEP DEM patch, High, D3D12, 120 s; base and
    cand): p50 7.5 ms both, p99 22 and 24; one frame of 929 and 960 ms at ~65 s
    (engine:Render) in both. 1.3.0 and rc were not run there.
  - Synevyr (the Ukraine pack with flora, replay at 18 m/s for 200 s; one run each): 1.3.0 p50
    8 ms, p99 26; cand 9 and 28; 20 frames over 100 ms each.
- Other styles were not checked in the game: the owner's call (18.12), texture packs are not
  tested yet. The gates that keep them as in 1.3.0 have unit tests (test_palette, test_meadow,
  test_site, test_groundrule, test_generator).
- Not checked: the nine runs left (S52 and Synevyr on rc, the A/B of the open ground's rule and
  site.lua, Monument Valley on 1.3.0 and rc); a long session; landings on D3D12 and Vulkan; the
  update walked through from a real 1.3.0 window; a clean install and a map built to its end with
  this exe; the demfix and groundcolour layers in the game (tests only); C1's look on the red
  rock places; the new planet over an old pack without network or flora; CI (it runs on the push
  of the branch); Linux.
- Not ready to release: the far tile pause is new against 1.3.0 and open, the frame limit is not
  settled, the S52 braking is not explained. README's links stay on v1.3.0 until a release.

## 1.3.0, release v1.3.0 (2026-12-14): street names keep every letter, imagery asks again, the generator pauses

`v1.3.0` (latest, tag on 9c7e4dd, the merge of PR #69, the version commit; the files are built from
it). New since 1.2.8: PR #65 (issue #50: a Latin letter the sign atlas lacks is set as its base
letter, `BLD.FOLD`; imagery, Wikidata facts and the Linux street tiles use `tls.context()`; imagery
asks again after 500, 502, 504, a dropped connection or a timeout; `build_area_photos.py --pack`
takes a section pack; opening a project during a build keeps the build card), PR #66 (from #28:
pause points in `ROADS.offDecks`, `ROADS.besideRoads` and `VEG.stockFor`), PR #27 (`road_audit.py`:
a rail at the foot of a ramp's embankment) and PR #67 (Linux CI). The generator changed, so the
planet is 1.3.0 as well as the app. Assets: `EarthNG.exe`, `EarthNG.json`,
`EarthNG-linux-x86_64.tar.gz`, `earthng_planet.zip` and, unchanged, `earthng_flora.zip` and
`earthng_polygon.zip`.

- CI on 9c7e4dd: `Tests` (push, run 49280979208) green, 2426 tests OK (25 skipped). `Linux
  package` started by hand (run 49280994104): build, 2426 tests (8 skipped) and the smoke on a
  bare Ubuntu 20.04 green. The push run of the same workflow (49280979158) failed in the smoke
  alone: its container had no network (`Network is unreachable` at the Geofabrik index); its
  build and tests passed.
- Planet 1.3.0 from a clean LF `git archive 9c7e4dd mod` with `build_mod.build(…, 'en')`:
  547 742 232 bytes, sha256 849dd222…, 22 025 entries, CRC check clean, no Lua file with CRLF.
  Against planet 1.2.8 only `generator.lua`, `supporters.lua` and the manifest differ.
- EarthNG.exe 1.3.0 from `prepare_release.py --ref 9c7e4dd`: 692 315 490 bytes, sha256
  2c1578a1…; the runtime trailer's digest holds, BUILD_INFO 1.3.0 / planet 1.3.0 / source
  9c7e4dd, the bundled planet equals the built one byte for byte.
- The swap of the exe in a temporary `LOCALAPPDATA` (`rust/` differs from 1.2.8 by the version
  alone): a copy of the 1.2.8 exe run as `--apply-update` put the new file in place (sha256
  equal), started it, saw it live through the 15 s watch and removed `EarthNG.exe.previous`. A
  second start of the swapped exe stayed up; its runtime's BUILD_INFO says 1.3.0. No build was
  started, so the real game's `mods` was not touched.
- Linux: the artifact of run 49280994104 (its digest checked) repacked with the same planet
  (`prepare_linux.py --repack`): 756 472 554 bytes, sha256 e938544a…; the repack added the planet
  and nothing else, BUILD_INFO 1.3.0 / planet 1.3.0.
- In the game (a disposable profile of `test_world.py`, the release planet ZIP, the published
  Kraków section of the Poland pack from dl.earthng.com, `earthng_poland_r-e0195-n500.zip`):
  - Street names. The name blades of six crossings in Kraków, each shot from two sides: "Swietej
    Teresy" and "Lobzowska", "Jerzego Zulawskiego" and "Aleja Juliusza Slowackiego", "Garbarska",
    "Henryka Sienkiewicza" and "Koscielna", "Dolnych Mlynow" and "Piotra Michalowskiego",
    "Lubelska" and "Slaska". Every letter stands in its place, none is a gap; the address plates
    on the walls beside them read the same way. Stills in `out/release-1.3.0/shots`.
  - A drive of ten minutes, the autopilot at 25 m/s on the A4 and the S52 north-west of Kraków,
    recorded: past the 1.2 km mapped guard rail of the A4, 78 tiles loaded and 80 unloaded on the
    way, 58 scenes on time and 8 behind, 856 worker jobs with none failed and none fallen to the
    game thread, no Lua error in the log.
  - The car covered 6.8 km of the 15 planned. At 5.4 km (the S52 at Piaski, 50.10039, 19.83038)
    the carriageway ahead stands about a metre higher across its whole width; the car hit the step
    at 85 km/h, stood 12 s until the test's assist and went on damaged. Not new in 1.3.0: the same
    stretch driven with planet 1.2.8 ends on the same step. `road_audit.py` over that box finds no
    `step` with either generator, so the offline build does not show it. Left as it is in this
    release.
  - Frames of the drive: median 18 ms, mean 36; 2926 of 16 914 over 100 ms, 2909 of them in the
    engine's `FramePresent` while the window was being recorded. Short runs of the same stretch
    had 1 of 6811 (1.3.0) and 570 of 2479, 207 of 4608 (1.2.8), so it follows the session, not
    the planet. Not looked into.
- Published as a draft first (release id 481656709); each asset's GitHub digest and size compared
  with the local file before the release was made public and latest, and the public links'
  sizes after. `releases/latest/download/EarthNG.json` answers with 1.3.0.
- Not checked: imagery's retries and certificates in a real build, imagery for a section pack
  and the build card (tests only); what the new pause points do to frame times (no comparison
  with 1.2.8 was measured); the in-app update walked through from a real 1.2.8 window; a build of
  a map to its end with this exe; Linux beyond what CI ran.

## 1.2.8, release v1.2.8 (2026-12-13): builds on your PC start again, map editing fixed up

`v1.2.8` (latest, tag on 88bfe3d, the merge of PR #63 from `feature/street-view-packs`; the
files are built from b8c561a, its head). Two things in one release. The build fix (c06ca95, PR
#62): since 1.2.5 the answer to `project_save` came back under the wrong request, so "Create the
map" and "Download and create the map" never started a build. And the round of checks of map
editing before 1.3 (5b27300, b0a1d5a, d57b578): every operation of the in-game editor was run in
the game on the edit lab pack with before and after stills, and the defects found were fixed,
each with a test. The generator changed (drawn water falls in reaches, an own model loads its
materials and collides, a ground stamp near a road stands as stamped), so the planet is 1.2.8 as
well as the app. An exe-only draft of 1.2.8 from 8bc8027 with the 1.2.7 planet, staged earlier
the same day, was never published; this release replaced it. Assets: `EarthNG.exe`,
`EarthNG.json`, `EarthNG-linux-x86_64.tar.gz`, `earthng_planet.zip` and, unchanged,
`earthng_flora.zip` and `earthng_polygon.zip`.

- Python on the branch before the version commit: 2421 tests OK (1 skipped). CI on b8c561a:
  `Tests` (push and PR) and `Linux package` (run 49163061366, started by hand on the branch:
  build, 2421 tests, the smoke on a bare Ubuntu 20.04) green. `Tests` on 5b27300 had failed once
  in `test_flow.test_a_lit_crossing_lets_its_two_roads_take_turns` (1 car through on the other
  road's green); the same code passed twice on b8c561a and passes here. Not looked into.
- In the game, on the edit lab pack through the dev loop: Pick, the 30 kinds of Draw, Ground,
  shapes, copy and paste of a look, sets, zones, a rule, layers off and on, backup and restore,
  export, a moved junction, the dragged end of an own road, an own model and own textures from
  the example mod, a hill raised 9 m over a drawn tunnel (39.0 to 40.9 m on the plateau where
  39.9 was asked). Stills in `out/edit-check/shots`.
- Planet 1.2.8 from a clean LF `git archive b8c561a mod`: 547 740 939 bytes, sha256 f46e722d…,
  22 025 entries, CRC check clean, no Lua file with CRLF.
- EarthNG.exe 1.2.8 from `prepare_release.py --ref b8c561a`: 692 312 263 bytes, sha256
  a0d3aefe…, BUILD_INFO 1.2.8 / planet 1.2.8.
- The swap of the exe in a temporary `LOCALAPPDATA`: a copy of the earlier exe (the updater is
  the same code as in 1.2.7: `rust/` differs by the version alone) run as `--apply-update` put
  the new file in place (sha256 equal), started it, saw it live through the 15 s watch and
  removed `EarthNG.exe.previous`. A second start of the swapped exe stayed up too. Its service,
  from the unpacked runtime, answered `status`, saved a project and started a build of Monaco
  that went through Planet, Sources, Cut tiles, Map detail, Elevation and Region index before it
  was stopped.
- That service run installed the new planet into the real game's `mods` (the Planet stage does,
  whatever `EARTHNG_HOME` says). The 1.2.7 planet that was there was put back from the release
  folder, sha256 equal. Run such a check with a stand-in game folder.
- Linux: the CI artifact of b8c561a repacked with the same planet (`prepare_linux.py --repack`):
  756 461 917 bytes, sha256 7251c446…
- Published as a draft first; each asset's GitHub digest and size compared with the local file
  before the release was made public and latest. `releases/latest/download/EarthNG.json` answers
  with 1.2.8.
- Not checked: the exe's edit window by hand (the 2D editor's fixes are covered by tests and
  page scenarios only), the in-app update walked through from a real 1.2.7 window, a route of
  the navigator over a drawn road, a build of a map to its end with this exe.

## 1.2.7, release v1.2.7 (2026-12-12): far buildings and trees no longer stay beside the real ones

A hotfix release of its own, `v1.2.7` (latest, tag on f5fb5ab, the merge of PR #59 from
`hotfix/1.2.7`, which was cut from `master` e030a4c). A player on 1.2.0.1 reported that after some
minutes of driving many houses and trees had a coarse copy standing off its place, houses over the
road, and that reloading tiles did not help. 313cffb (3.12, already in 1.2.0.1) had fixed only the
reload of a near tile. Three more paths left a far tile's buildings (`E2RB_`), tree cards (`E2RC_`)
or crowns (`farItems`) with no owner: the reload's `dropFar`, `applyTune`'s rebuild of the far
ring, and `retireForest` of a near tile whose scene had planted nothing yet (ac9bd4f). A registry
and `LIMIT.sweepDeco` bury any such group no tile names, every 5 s and at once on a reload. The
planet and the app are 1.2.7 (603b8bb). Assets: `EarthNG.exe`, `EarthNG.json`,
`EarthNG-linux-x86_64.tar.gz`, `earthng_planet.zip` and, unchanged, `earthng_flora.zip` and
`earthng_polygon.zip`. `addons.json` stays on the v1.2.0 flora and v1.1.9 proving ground assets.

- Python on 603b8bb: 2322 tests OK (24 skipped), among them the new `test_far_leftovers` (4 of
  its 5 tests fail on the old `world.lua`). CI on 603b8bb: `Tests` (push and PR) and `Linux
  package` (run 48989174746, started by hand on the branch: build, tests and the smoke) green.
- Planet 1.2.7 built with the release tree's `build_mod.build(…, 'en')` from a clean LF
  `git archive 603b8bb mod`: 547 724 430 bytes, sha256 bd539073…, 22 025 entries, CRC check
  clean, no Lua file with CRLF. Against planet 1.2.5 only `world.lua` and the manifest differ.
- EarthNG.exe 1.2.7 from `prepare_release.py --ref 603b8bb`: 692 271 096 bytes, sha256
  1df95a0e…; the runtime trailer's digest holds, BUILD_INFO 1.2.7 / planet 1.2.7 / source
  603b8bb, the bundled planet equals the built one byte for byte. Its service, started from the
  unpacked runtime, answers `status`, lists 122 countries under `published` and Andorra's
  regions under `published_regions`.
- Linux: the CI artifact of 603b8bb repacked with the same planet: 756 409 153 bytes, sha256
  76a7ca91…, BUILD_INFO 1.2.7 / planet 1.2.7.
- Published as a draft first; each asset's GitHub digest and size compared with the local file
  before the release was made public and latest.
- Not checked: the fix was not driven in the game (the 5-minute trigger the player met was not
  reproduced; the sweep logs `buried N far building/card groups no tile held` and counts
  `result.decoOrphans` when it finds any), the exe was not run in a real window, and the in-app
  update from 1.2.6 was not walked through.

## 1.2.5, release v1.2.5 (2026-12-11): editing the world, ready maps from earthng.com

A release of its own, `v1.2.5` (latest, tag on fa93590, the merge of PR #53). Everything on
`feature/street-view-packs` went to `master`: 70 commits since v1.2.0, among them the in-game
edits (Alt+E, the World Editor window, layers) and EarthNG.exe's ready-map downloads (09e08f6).
Two fixes came on the way: `test_cloud.Declared` now expects the hub's bucket without a domain
(f71b10e), and the queue writes the running job's memory peak file whole (520e81c; the job, or
`recover()` after a crash, could read it half written, which failed `test_cloud_queue.Memory` on
the Linux CI). Assets: `EarthNG.exe`, `EarthNG.json`, `EarthNG-linux-x86_64.tar.gz`,
`earthng_planet.zip` and, unchanged, `earthng_flora.zip` and `earthng_polygon.zip`.
`addons.json` stays on the v1.2.0 flora and v1.1.9 proving ground assets.

- Python on 3b31cf3: 2287 tests, one timing failure (`test_knock.test_step_time_48_flying`,
  0.517 s for 0.5, OK when run alone) and the `test_cloud` one above; `test_published` (17)
  and `test_cloud` (21) OK after the fixes, `test_cloud_queue.Memory` OK 30 times in a row.
  Rust `cargo test --release` OK. CI on 520e81c: `Tests` (push and PR) and `Linux package`
  (build, 2287 Python tests OK with 7 skipped, and the smoke) green.
- Planet 1.2.5 built with `build_mod.build(…, 'en')` from a clean LF `git archive 3b31cf3 mod`
  (`mod/` is the same at 520e81c): 547 723 591 bytes, sha256 7415caff…, 22 025 entries, CRC
  check clean, no Lua file with CRLF.
- EarthNG.exe 1.2.5 from `prepare_release.py --ref 520e81c`: 692 253 666 bytes, sha256
  b4c05df2…; the runtime trailer's digest holds, BUILD_INFO 1.2.5 / planet 1.2.5 / source
  520e81c, the bundled planet equals the built one byte for byte. Its service, started from the
  unpacked runtime, answers `status`, lists 78 countries under `published` and Andorra's regions
  under `published_regions`.
- Linux: the CI artifact of 520e81c (run 48801040900) repacked with the same planet:
  756 404 452 bytes, sha256 797a4c07…, BUILD_INFO 1.2.5 / planet 1.2.5, Python 3.13.18.
- Published as a draft first; each asset's GitHub digest and size compared with the local file
  before the release was made public and latest.
- Not checked: the exe was not run in a real window, no ready map was downloaded through its UI,
  the edits were not driven in the game for this build, and the in-app update from 1.2.0 was
  not walked through. `cloud/release-pin.json` (the build server's pin) stays at v1.2.0: moving
  it needs the reference rerun in `docs/AREA_PACKS.md`.

## 1.2.0 updated (2026-12-07): planet 1.2.0.1 with the current wall of supporters in v1.2.0

The same release, `v1.2.0`, with EarthNG.exe, `EarthNG.json` and the Linux package rebuilt. What
changed is the list on the wall of supporters (8125170: ten names, three of the earlier eight
gone, five new). The names are the planet's (`supporters.lua`), not the proving ground pack's:
`earthng_polygon.zip` rebuilt from the same sources differs from the published one only by the
build time in `map/index.json`, so that asset and `addons.json` stay as they were. The app keeps
version 1.2.0, and the planet is 1.2.0.1 (6f4b611), as with 1.1.9.1 on 6.12: an exe of 1.2.0 sees
another sha256 in `EarthNG.json` and answers `rebuilt` (`app_update_decision`, asked with the
old exe's sha256 and the new manifest), and the service then finds an installed 1.2.0 planet
different from 1.2.0.1 and replaces it. The tag stays on 8169d62.

- Python: `test_supporters` (the board is 2 columns by 5 rows at full letter size), `test_proving_ground`,
  `test_prepare_app`, `test_app_service`, `test_build_mod`, `test_addons`, `test_linux` OK locally.
  CI on 6f4b611: `Tests` and `Linux package` (build and the Ubuntu 20.04 smoke) green.
- Planet 1.2.0.1 built with `build_mod.build(…, 'en')` from a clean LF `git archive 6f4b611 mod`:
  547 638 952 bytes, sha256 7642bdb5…, 22 014 entries, CRC check clean; its `supporters.lua` has
  the ten names.
- EarthNG.exe 1.2.0: 692 038 887 bytes, sha256 2e8a02f2…; the runtime trailer's digest holds,
  BUILD_INFO 1.2.0 / planet 1.2.0.1 / source 6f4b611, the bundled planet equals the built one
  byte for byte.
- Linux: the CI artifact of 6f4b611 (run 47794543690) repacked with the same planet: 756 212 732
  bytes, sha256 6704c746…, BUILD_INFO 1.2.0 / planet 1.2.0.1, Python 3.13.18.
- Published with `out/release-1.2.0/replace_1207.py`: each file uploaded beside the old one as
  `<name>.new`, its GitHub digest and size checked, then the old asset deleted and the new one
  renamed; the notes' SHA-256 lines and their 'built from' line rewritten. The public links
  serve the local sizes and `releases/latest/download/EarthNG.json` serves the new manifest.
- Not checked: the wall was not looked at in the game, the rebuilt exe was not run, and the
  in-app update from the 6.12 build was not walked through.

## 1.2.0, release v1.2.0 (2026-12-06): houses from parts, services, map point art, the flora pack without Collada

A release of its own, `v1.2.0` (latest, tag on 8169d62): `EarthNG.exe`, `EarthNG.json`,
`EarthNG-linux-x86_64.tar.gz`, `earthng_flora.zip` and `earthng_polygon.zip`. `feature/homes` was
fast-forwarded into `master` (houses from parts, fuel/charge/repair actions, fal art of map
points) with one fix on top: an underground platform no longer raises a slab on the street
(9ab1d11; Kyiv's Akademmistechko lay 14 m by 68 across Yefremova by Palladina). `addons.json`
points the flora row at the v1.2.0 pack without `.dae`; the proving ground row keeps the v1.1.9
asset (the same bytes are also in v1.2.0 for a download by hand).

- Python: 1967 tests OK (1 skipped) on 9ab1d11 with the native tools rebuilt; Rust: 44 OK.
  CI on 8169d62: `Tests` and `Linux package` (build and the Ubuntu 20.04 smoke) green.
- The fix, without the game: `clear_census.py` round 50.4650, 30.3553 named `e2rf_yard` up to
  1.16 m over Yefremova's asphalt; the area is OSM way 264309417's platform (`layer=-2`,
  `location=underground`, `subway=yes`). A top view of the tile's collidable meshes shows the
  slab across both carriageways before and nothing there after. `native_tool.RULES` is
  4dfc8421848c97c9 (fast_style.buried mirrored in rules.rs).
- Planet 1.2.0 built with `build_mod.build(…, 'en')` from a clean LF `git archive 8169d62 mod`:
  547 638 917 bytes, sha256 1434a385…, 22 014 entries, CRC check clean.
- In the game (test profile, BeamNG 0.40, the release planet and the owner's Ukraine pack of
  1.12): landed at 50.46478, 30.35440, drove 68.8 m, three views of the junction: no slab, the
  carriageways open. The run's performance gate failed on `frame_over_100ms` (7 of 535 drive
  frames, worst 268 ms at touch-down), as the baselines of 6.12 did; the pack's paved ground over
  the station stays until that pack is rebuilt.
- EarthNG.exe 1.2.0 (`prepare_app.py --planet …`): 692 038 814 bytes, sha256 32d10b75…; the
  runtime trailer's digest holds, BUILD_INFO 1.2.0 / planet 1.2.0 / source 8169d62, the bundled
  planet equals the built one byte for byte, `addons.json` names the v1.2.0 flora. The runtime
  was not unpacked and its service not asked this time (test_app and test_prepare_app passed on
  the same sources).
- Linux: the CI artifact of 8169d62 repacked with the same planet (`prepare_linux.py --repack`):
  sha256 6f3d9e5f…, BUILD_INFO 1.2.0 / planet 1.2.0, Python 3.13.18.
- `earthng_flora.zip`: 197 836 686 bytes, sha256 2d1d016a…, 815 entries (106 `.cdae`, 617 `.dds`,
  91 `.json`, NOTICE.txt), no `.dae`; the pack in the owner's game since 6.12.
- Published with `out/release-1.2.0/publish.py`: a draft first, each asset's GitHub digest and
  size checked against the local file, then published; the public links serve the local sizes
  and `releases/latest/download/EarthNG.json` serves the 1.2.0 manifest.
- The flora packs with Collada were deleted from releases v1.1.9 (70273ae0…) and v1.1.0
  (338c4518…) on the owner's word, each checked by asset id and digest first
  (`out/release-1.2.0/drop_old_flora.py`); their notes now point at the v1.2.0 pack. An EarthNG.exe
  older than 1.2 gets a warning in place of the flora pack; the planet and the map still install.
- Not checked: EarthNG.exe was not run on a clean Windows profile, and the in-app update from
  1.1.9 to 1.2.0 was not walked through. The owner has not driven the 1.2.0 planet.

## 1.1.9 updated (2026-12-06): planet 1.1.9.1 and the world tour's proving ground in v1.1.9

The same release, `v1.1.9`, with EarthNG.exe, `EarthNG.json` and the Linux package rebuilt and
`earthng_polygon.zip` added. What changed is the world tour on the proving ground
(97d4746: 200 cities, a new one every 100 m, town signs in the local language) and the palette
stutter fix (7b56ae0: the ground's layers change only while the car is calm, materials two a
frame). The app keeps version 1.1.9, and the planet is 1.1.9.1 (264f908). An exe of 1.1.9 sees
another sha256 in `EarthNG.json` and answers `rebuilt`. After that update, the service finds an
installed 1.1.9 planet different from 1.1.9.1 and replaces it. `addons.json` points the polygon
row at this release, and its size differs from the v1.1.0 pack, so an installed one is replaced.
Both decisions were checked with `app_service` (`app_update_decision`: `rebuilt` for the 5.12
exe, `current` for this one, `newer` for 1.1.8).

- Planet 1.1.9.1 built with `build_mod.build(…, 'en')` from a clean `git archive 264f908 mod`:
  505 135 184 bytes, sha256 1074cda5…, CRC check clean. Against the 1.1.9 planet it adds only
  `tour.lua`, `tour_names_lib.lua` and the two `tour_names` DDS files. It equals the test planet
  of the tour runs (`out/polygon/planet-names`, the run-e build) except for line ends and the
  manifest's version. The same file is installed in the owner's game (backups in
  `out/polygon/live-backup-1206`).
- `earthng_polygon.zip`: `proving_ground.py` at 97d4746, 1 022 271 bytes, sha256 232e6409…, 43
  members. It equals the pack of the tour runs except for the index's source stamp.
- EarthNG.exe 1.1.9 (`prepare_app.py --planet …`, from 264f908): 649 452 906 bytes, sha256
  665b8ed0…; BUILD_INFO 1.1.9 / planet 1.1.9.1. The runtime was unpacked from the trailer into a
  scratch folder with spaces: payload digest OK, bundled planet byte-equal, `addons.json` names
  the v1.1.9 polygon. The service answered `status`, `set_game_folder`, `ready_packs` and
  `projects`.
- `EarthNG-linux-x86_64.tar.gz`: built by the `Linux package` workflow at d4c4c06 (the runtime
  of 264f908; only a test differs). On Linux, Python discover gave 1922 OK (6 skipped), `cargo test`
  37 OK, and the smoke job on a bare Ubuntu 20.04 passed. `Tests` (Windows) passed too. Repacked
  locally with the planet above (byte-equal): 713 716 121 bytes, sha256 943e3c0b…, BUILD_INFO
  1.1.9 / planet 1.1.9.1 / source d4c4c06, Python 3.13.18, `addons.json` with the v1.1.9 polygon.
- Python discover locally: 1922 tests at 264f908, two failures. `test_knock` step time
  (1.3 ms against 0.5) failed while the planet and the pack were being built beside it, and
  passes alone. `test_prepare_app` asked for a three-number planet version; d4c4c06 allows a
  fourth number. Both pass now. Tests that only check the tour: `test_proving_tour` (17),
  `test_road_signs`, `test_palette`.
- Swapped with `out/release-1.1.9-update/publish_update.py`. Each asset was uploaded as
  `new-<name>`, its digest compared, then the old one deleted and the new one renamed.
  `EarthNG.json` went right after the exe, and the Linux package last. The release JSON from before
  is in `backup/release-before.json`. The public links answer with the new sizes, and
  `releases/latest/download/EarthNG.json` serves the new manifest. The notes have an
  "Updated 6 December" section, the polygon download and the new SHA-256 lines.
- Not run: the window's swap of the exe, an install of the planet by the exe from the release, a
  clean Windows profile and BeamNG 0.39. The owner has not driven 1.1.9.1 itself: it equals the
  run-e build, which was driven in the test profile.

## 1.1.9, release v1.1.9 (2026-12-05): EarthNG.exe, the Linux package and the flora pack from 88094ae

A release of its own, `v1.1.9` (latest, tag on 88094ae): `EarthNG.exe`, `EarthNG.json`,
`EarthNG-linux-x86_64.tar.gz` and `earthng_flora.zip`. It covers everything since 1.1.8: land
and leaves coloured by place, denser woods inside, footpaths by surface, industrial areas paved
only round their buildings, the far tree cards in a crown's shade, and pack building in one pass
with exact road heights (Ukraine ~3 h 10 min -> ~37.5 min without downloads). `addons.json`
points the flora row at v1.1.9; the proving ground stays the v1.1.0 asset.

- Planet 1.1.9 built with `build_mod.build(…, 'en')` from a clean `git archive 88094ae mod`:
  504 540 198 bytes, sha256 dc9c0bc9…, CRC check clean. It equals the test planet of the far-view
  stills (`out/planet-far`, `out/far-look-5`) except for line ends and the manifest's version. It
  is not a release asset, because the exe and the Linux package carry it.
- EarthNG.exe 1.1.9 (`prepare_app.py --planet …`): 648 761 818 bytes, sha256 30ed0208…; BUILD_INFO
  1.1.9 / planet 1.1.9 / source 88094ae. The runtime was unpacked from the exe's trailer into a
  scratch folder with spaces: payload digest OK, bundled planet byte-equal, its `addons.json`
  names the v1.1.9 flora, and the service answered `status`, `set_game_folder`, `ready_packs` and
  `projects`. Nothing was installed.
- `earthng_flora.zip`: `build_flora.py --zip-only` at 88094ae, 273 911 885 bytes, sha256
  70273ae0…, byte-equal to the pack installed in the owner's game on 5.12 (species tints,
  `flora_tint.py`). Its size differs from the v1.1.0 pack, so the service replaces an installed
  one. The proving ground in `mods` here is another local build (same size, other sha256), so
  the catalog keeps the v1.1.0 row.
- `EarthNG-linux-x86_64.tar.gz`: built by the `Linux package` workflow at 88094ae. The first
  attempt failed on `test_tls` alone (network unreachable on the runner); the rerun passed:
  `cargo test` OK, Python discover 1902 OK (6 skipped), smoke on a bare Ubuntu 20.04 OK. Repacked
  locally with the planet above (byte-equal): 713 058 691 bytes, sha256 9f93c990…, BUILD_INFO
  1.1.9 / planet 1.1.9 / source 88094ae, Python 3.13.18.
- `Tests` (Windows) passed at 88094ae. Locally, Python discover gave 1902 tests at c9dfb10 with
  two `test_mapbuilder` errors (the place build is one `pack` job now); both tests were updated and
  pass.
- Published with `out/release-1.1.9/publish_1_1_9.py`: a draft first, with each asset's GitHub
  digest compared to the local file, then published as latest. The public links answer with the
  files' sizes, and `releases/latest/download/EarthNG.json` serves the 1.1.9 manifest.
- Not run: a pack built with the exe from start to end, the window's swap of the exe, a clean
  Windows profile, BeamNG 0.39, and a drive on the release planet (the far-view stills were taken
  from the same Lua on the test planet).

## 1.1.8, release v1.1.8 (2026-12-04): EarthNG.exe and the Linux package from 8e3c6bb

A release of its own, `v1.1.8` (latest, tag on 8e3c6bb): `EarthNG.exe`, `EarthNG.json` and
`EarthNG-linux-x86_64.tar.gz`. It covers everything since 1.1: detail near the car at speed,
faster worker tiles, the uneven ground on by default, one-deck bridges, ground carriageways at
one height with a paved median and a barrier, tracks under road bridges in a cutting, and the
1.12 plan stages. The proving ground and the flora pack stay in `v1.1.0`, where `addons.json`
points; both are unchanged.

- Planet 1.1.8 built with `build_mod.build(…, 'en')` from a clean `git archive 8e3c6bb mod`:
  504 526 314 bytes, sha256 1e577640…, CRC check clean, `prepare_release.check_planet` passed. It
  equals the test planet installed in the owner's game on 4.12 (`planet-trench`, from 7718498)
  except for line ends and the manifest's version. The owner drove the planet before it
  (`planet-twins`, without the rail cutting), not this one. It is not a release asset, because the exe and the Linux
  package carry it.
- EarthNG.exe 1.1.8 (`prepare_app.py --planet …`): 647 858 093 bytes, sha256 dc06a0e6…; BUILD_INFO
  1.1.8 / planet 1.1.8 / source 8e3c6bb. `EarthNG.json` (191 bytes) names that size and sha256. The
  runtime was unpacked from the exe's trailer into a scratch folder with spaces: payload digest
  OK, bundled planet byte-equal, and the embedded Python 3.13.2 service answered `status`,
  `set_game_folder`, `ready_packs` and `projects`. Nothing was installed.
- `EarthNG-linux-x86_64.tar.gz`: built by the `Linux package` workflow at 8e3c6bb. On Linux,
  `cargo test` gave 36 OK and Python discover 1882 OK (6 skipped). The smoke job on a bare Ubuntu
  20.04 also passed. It was repacked locally with the planet above (byte-equal): 712 271 235
  bytes, sha256 cdccd062…, BUILD_INFO 1.1.8 / planet 1.1.8 / source 8e3c6bb, Python 3.13.18.
- `Tests` (Windows) failed at 8e3c6bb: 31 detail tests read `quality.lua` in the runner's cp1252,
  which cannot hold its Ukrainian level names (since 313cffb). The fix touches only the test:
  44f98d7 reads the file as UTF-8. The game reads it as bytes, so the release code is the same.
  Locally, Python discover gave 1882 OK (1 skipped) at 7718498.
- Published with `out/release-1.1.8/publish_1_1_8.py`: a draft first, with each asset's GitHub
  digest compared to the local file, then published as latest. The public links answer with the
  files' sizes. `releases/latest/download/EarthNG.json` serves the 1.1.8 manifest, and
  `app_service` (unchanged since 2efa6be) answers `newer` for the 26.11 1.1.0 exe and `current`
  for this one.
- Not run: the window's swap of the exe, a clean Windows profile, BeamNG 0.39, and any drive
  with this planet's content (the rail cutting was checked offline and in unit tests only).

## 1.1.0, EarthNG.exe replaced again (2026-11-26): updates from the newest release, from 2efa6be

No 1.x exe had ever been offered an update: they read `EarthNG.json` from the rolling `EarthNG`
release (0.9.0, no manifest) and refused a manifest over 500 MB. The exe built from 2efa6be reads
it from `releases/latest/download` and takes the exe from `v<version>`
([MAPBUILDER_APP.md](MAPBUILDER_APP.md)). It replaced `EarthNG.exe` in `v1.1.0`, and its
`EarthNG.json` went up beside it; the tag stays on 0b9c9a8 and the version stays 1.1.0.

- EarthNG.exe 1.1.0 (`prepare_app.py --ref 2efa6be --planet …`, the planet of 0b9c9a8,
  byte-equal): 647 462 498 bytes, sha256 f8093346…; BUILD_INFO 1.1.0 / planet 1.1.0 / source
  2efa6be. `EarthNG.json` 191 bytes, sha256 a3cae83a…, naming that size and sha256.
- The runtime unpacked into a scratch folder: the bundled planet equals the release one, both
  add-ons listed, `earthng_polygon.zip` installed from the release (sha256 as in the catalog).
  Before the manifest was published `app_update` answered `no-manifest`.
- Published with `publish_1_1_0_update.py replace --exe --manifest --body`: the exe first (temp
  name, digest check, rename), then `EarthNG.json` only once the release carried that exe. The
  release as it was is in `release-before-20261126-011640.json`. `releases/latest/download/EarthNG.json`
  serves the new manifest; the exe link answers with 647 462 498 bytes.
- Through the live release, the runtime's own service: `current` with this exe installed;
  `rebuilt` with the ff73391 exe installed (same version, other sha256), and `download_app` then
  fetched 647 462 498 bytes from `v1.1.0` in 65 s with a matching sha256.
- Before the commit: Python discover 1669 OK (1 skipped); the Python side alone downloaded the
  ff73391 exe from `v1.1.0` against its manifest (647 MB accepted).
- Not run: the window's swap of the exe (`update.rs`, unchanged since 1.0.0), a clean Windows
  profile, BeamNG 0.39. Builds before 2efa6be stay unreachable: the README and the release
  description tell their players to download this exe once.

## 1.1.0, EarthNG.exe and the Linux package replaced (2026-11-25): the proving ground and flora with the planet

The first 1.1.0 exe and Linux package installed only the planet. The exe built from ff73391 and
the Linux package built from 3207870 (the same code, with these documents and the CI smoke's
add-on check) also download the ticked proving ground and flora pack from this release
(`earthng/addons.json`, size and sha256 checked, [MAPBUILDER_APP.md](MAPBUILDER_APP.md)). They
replaced `EarthNG.exe` and `EarthNG-linux-x86_64.tar.gz` in `v1.1.0` under the same names; the
tag stays on 0b9c9a8 and the version stays 1.1.0.

- `EarthNG-linux-x86_64.tar.gz`: the `Linux package` workflow at 3207870 (on Linux: Python
  discover 1668 OK, 6 skipped), repacked locally with the same 1.1 planet (byte-equal): 711 831 737
  bytes, sha256 74a19abc…, BUILD_INFO 1.1.0 / planet 1.1.0 / source 3207870. The smoke job on a
  bare Ubuntu 20.04 chose the proving ground only, built Monaco through the page's HTTP API in
  101 s, and found `earthng_polygon.zip` downloaded from the release in the Add-ons stage
  (699 962 bytes) and no flora pack. The run before it, at ff73391, failed only because the smoke
  took the flora pack the build had just installed for the built map; its Linux tests had failed
  once on the knock timing bound (0.506 ms against 0.5 ms on the runner) and passed on the rerun.
  Replaced in the release the same way as the exe; the public link answers with 711 831 737 bytes.

- EarthNG.exe 1.1.0 (`prepare_app.py --planet …`, the planet built from 0b9c9a8 above, byte-equal
  to the one the first exe carried): 647 462 166 bytes, sha256 4581a626…; BUILD_INFO version 1.1.0,
  planet 1.1.0, source ff73391; runtime 614.0 MB.
- The runtime unpacked into a scratch folder with its own `EARTHNG_HOME` and a stand-in BeamNG
  user folder: the service reported both packs as missing, then installed `earthng_polygon.zip`
  from the release URL in `addons.json` (699 962 bytes, sha256 equal to the catalog). The flora
  pack (274 MB) was not downloaded by this exe; its release URL answers with the catalog's size.
- Before the commit: Python discover 1668 OK (1 skipped), 12 of them in `test_addons.py`; the
  page's add-on rows, install now and the done card's warnings checked in the browser against the
  mock service; the owner checked the feature in the window. `Tests` (Windows) is green at ff73391.
- Published: uploaded as `EarthNG.new.exe`, its GitHub digest compared, the old asset deleted and
  the new one renamed (`out/release-1.1/publish_1_1_0_update.py`; the release as it was is saved in
  `release-before-20261125-235321.json`). The public download link answers with 647 462 166 bytes.
  The description says the exe was updated and gives the new sum.
- Not run: this exe in a clean Windows profile, a pack build by it, the flora pack installed by
  it, BeamNG 0.39.
- The in-app updater still offers nothing: the rolling `EarthNG` release has no `EarthNG.json`,
  and `parse_app_manifest` caps the exe at 500 000 000 bytes, below 1.1's size.

## 1.1.0, release v1.1.0 (2026-11-25): EarthNG.exe and the proving ground from 0b9c9a8

A release of its own, `v1.1.0`, like `v1.0.0`: `EarthNG.exe` and `earthng_polygon.zip`. The same
day the flora pack and the Linux package were added to it (below); the tag stays on 0b9c9a8.

- Planet 1.1.0 built with `build_mod.py --lang en` from a clean checkout of 0b9c9a8: 504 330 689
  bytes, CRC check clean, `prepare_release.check_planet` passed. It is not a release asset: the exe
  carries it.
- EarthNG.exe 1.1.0 (`prepare_app.py --planet …`): 647 454 584 bytes, sha256 06dc3406…; BUILD_INFO
  version 1.1.0, planet 1.1.0, source 0b9c9a8. The bundled planet is byte-equal to the one above;
  `bin/` has `earthng-mapbuilder.exe` and `earthng_native.dll`. Its 68 Lua files equal the
  planet's except the language line of `world.lua` (and CRLF line ends from `git archive`).
- The runtime unpacked into a scratch folder with its own `EARTHNG_HOME`: the embedded Python
  3.13.2 imports the pipeline, the service answers `status`, `ready_packs` and `projects`, and the
  native Map Builder starts. Nothing was installed.
- `earthng_polygon.zip` 0.2.0 (`proving_ground.py`): 699 962 bytes, sha256 2e21f977…; equal to the
  pack installed for game checks on 25.11 except the source stamp in `map/index.json`.
- `earthng_flora.zip`, published on the owner's decision after the FoliMesh licence's section 4
  was laid out ([FLORA.md](FLORA.md); FoliMesh was not asked): the pack built on 21.11, 273 937 290
  bytes, sha256 338c4518…, byte-equal to the copy in the live mods. 106 models of 90 species and
  forms, 97 shapes cooked and 9 raw, `NOTICE.txt` inside. Not looked at again in game for this
  release.
- `EarthNG-linux-x86_64.tar.gz` ([LINUX.md](LINUX.md)), built by the `Linux package` workflow from
  ac24a39 in `manylinux_2_28` (Docker cannot run on the release PC: no virtualization) and
  repacked locally with the planet above (byte-equal): 678.9 MB, sha256 aa75b43d…, Python
  3.13.18, BUILD_INFO 1.1.0 / planet 1.1.0. On Linux: `cargo test` 36 OK (the Windows-only `app`
  crate left out), Python discover 1656 OK (6 skipped) with the packaged interpreter. The smoke job
  unpacked it on a bare Ubuntu 20.04 (no Python, no libexpat), found the native client's user
  folder, served a map tile, built Monaco through the page's HTTP API in 159 s and installed
  `earthng_monaco.zip` (a stand-in planet file of the right version; the real planet was not
  installed there).
- What the Linux runs found and fixed on the way: four tests needed the paid art libraries (the
  `Tests` workflow had been red since they landed); the crossings reference's numpy dots went
  through an FMA BLAS kernel on the runner's CPU; pyosmium's wheel needs the system's libexpat
  (now carried in `earthng.libs`); a flow test's bound was flaky across Lua states. One run failed
  on a network test (`test_tls`: network unreachable on the runner) and passed on the next commit.
  `Tests` (Windows) is green at ac24a39.
- Not run for Linux: a real desktop distribution, SteamOS, Proton, BeamNG's native Linux client,
  the planet installed by the Linux package and driven.
- Unit tests at 0b9c9a8: Python discover 1642 OK (1 skipped), Rust release 42 OK.
- Not run: EarthNG.exe in a clean Windows profile, a pack build by this exe, a drive of this
  planet in game (a planet of the same commit is in the live mods but was not driven after the
  last commit), BeamNG 0.39.
- The in-app updater still reads the rolling release `EarthNG` (0.9.0 assets, no `EarthNG.json`),
  so 1.0 does not offer this update by itself.

## 1.0.0 candidate for the full installation cycle (2026-11-19)

The candidate includes large-area and route-corridor builds, project route persistence,
the in-app updater, world-map photos and guide cards, terrain/water/building fixes,
and the compact compass with nearby landmarks and the selected destination.
Internal working documents and benchmark history have moved to the Obsidian knowledge base.

The app and planet are both version 1.0.0. Keep EarthNG.exe and earthng_planet.zip in
the same folder for this candidate. The app installs that local planet, checking its version,
so a fresh installation uses this candidate before GitHub's rolling release is updated.
The user's full installation and map-building cycle is the next acceptance check.
Python discover ran 1118 tests successfully (one skipped). Rust release tests passed (42 tests). The planet ZIP passed its
CRC check and its 39 Lua modules match the source, with English selected for packaging.

Development checks include the Miami corridor build with routing and far view,
browser route import/save/reload/build checks, and the compass in BeamNG 0.40.5 at
Times Square (40.755766, -73.986298), real/50, Normal 1280x720. On 436 stationary
frames after indexing, compass step averaged 0.0311 ms and drawing 0.2007 ms.
This measures the HUD cost at that place.

## 0.9.0, rebuilt before publishing (2026-11-12): planet and EarthNG.exe from 9c54127

The 0.9.0 below was not published. It was rebuilt with the collector fix merged into
`exp/rust-in-mod` (9c54127): while driving there is no half-second sweep any more
(docs/PERFORMANCE.md, "Ривки в їзді"). The build of 9fc4c38 is kept in
`out/release/player-0.9.0-9fc4c38`.

- Planet built from a clean `git archive HEAD mod` (out/release/build_planet_0_9_0.py), language
  `en`: 280 115 008 bytes, sha256 9c5403b3…; testzip clean. Against the planet of 9fc4c38, only
  `gc.lua` and `world.lua` changed.
- EarthNG.exe 0.9.0 (50 170 407 bytes, sha256 398c3734…): BUILD_INFO version 0.9.0, planet 0.9.0,
  source 9c54127. Its Lua equals the planet's except the language line of `world.lua`.
- Unit tests at 9c54127: full discover 929 OK (20 skipped).
- Game (BeamNG 0.40.5, isolated profiles, release planet, no other game running), the same two
  checks as below:
  - Vytachiv route (out/rel090b-vyt): functional status passed, no EarthNG errors, 826 m. Frames:
    mean 11.86 ms, p99 25, 2 over 100 ms (was 12.0, 27.5, 4).
    - No full collection of the engine after the touch-down (`luaProfile.gc`); the collector takes
      0.21 ms a frame.
    - Both frames over 100 ms (225 and 186 ms) are scene objects created in 209 and 167 ms. The
      mutator's steps freed 70-108 MB in those frames, with the engine's LuaGC at 2-3 ms.
    - No walker was hit this time.
  - Kyiv centre with 400 flow cars, 8 real ones and 200 pedestrians (out/rel090b-kyiv): functional
    status passed, no EarthNG errors.
    - Landed in 32.7 s.
    - Frames: mean 23.8 ms, p99 52, 6 over 100 ms in 216 m, worst 199 ms (was 25.3, 54.5, 7 in
      179 m, worst 749: sweeps of 624 and 749 ms).
    - The touch-down frame was 826 ms (was 1017).
    - 1 hit with a body, 4 stains. `knock.step` worst 0.26 ms.
- In the same session, before merging: five drives of the fix and two of 0.9.0 on the Vytachiv
  route (out/gcfix-01..05, out/gcbase-05..06).
- Not run: BeamNG 0.39, a pack build by the exe, the in-game options UI, a drive longer than 70 s.
- Published 12.11 to the rolling release `EarthNG` (out/release/publish_0_9_0.py): both assets
  replaced in place, digests equal to the local files; the release body from make_body_0_9_0.py.
  For a minute after the swap the public planet link still redirected to the 0.8.7 file, then
  served the new one.

## 0.9.0 (2026-11-12): planet 0.9.0 and EarthNG.exe 0.9.0 from 9fc4c38

A polish of 0.8.7 (with its planet of 12.11, the blood fix): no `knock.step` stall when a car is
teleported among props, the walker and blood shapes warmed at the landing (40be732), version 0.9.0
(9fc4c38).

- Planet built from a clean `git archive HEAD mod` (out/release/build_planet_0_9_0.py), language
  `en`, map sidecars carried by `build_mod`: 280 112 444 bytes, sha256 c68045d7…; testzip clean.
  Against the 0.8.7 planet of 12.11 only `knock.lua`, `world.lua` and the manifest (0.9.0) changed.
- EarthNG.exe 0.9.0 (50 167 847 bytes, sha256 e485506c…): BUILD_INFO version 0.9.0, planet 0.9.0,
  source 9fc4c38. Its Lua equals the planet's but for the language line of `world.lua` (`uk` in the
  runtime, `en` in the release planet).
- Unit tests at 9fc4c38: full discover 922 OK (1 skipped).
- Game (BeamNG 0.40.5, isolated profiles, release planet, no other game running):
  - Kyiv oblast pack, Vytachiv route (50.1128, 30.8790), 25 m/s for 70 s, 150 pedestrians,
    quality 50, High 1600×900 (out/rel090-vyt): functional status passed, no EarthNG errors; 823 m;
    frames mean 12.0 ms, p99 27.5, 4 over 100 ms (0.8.7: 13.6, 31, 5); walkers `drawMax` 1.8 ms.
    No walker was hit this time. The four frames over 100 ms are collector sweeps at 23, 41, 63 and
    86 s (400–500 ms, the heap 80–150 MB lower after each).
  - Ukraine pack, Kyiv centre 50.4501, 30.5234, 400 flow cars and 8 real, 200 pedestrians, 60 s,
    quality 50, Normal 1280×720 (out/rel090-kyiv): functional status passed, no EarthNG errors;
    landed in 33.1 s; frames mean 25.3 ms, p99 54.5, 7 over 100 ms in 179 m (0.8.7: 24.8, 54, 8 in
    317 m). 3 hits, all with a body, 15 stains. `knock.step` worst 0.33 ms (0.8.7: 565), walkers
    `drawMax` 0.46 ms (0.8.7: 110). Flow: 35 hand-offs, 22 preempted, flow step worst 5.0 ms. The
    straight physics drive met a building again.
  - Working tree before packaging: the same Kyiv drive four times (out/polish-01…04) for the stall
    and the warm-up, the knock row (`test_world --knock`, out/polish-knock2: ai 24 of 24, fling 16,
    swarm 54 of 90, worst step 0.62 ms), the swap stills (`earthng/probe/knock_swap.lua`,
    out/swap-01).
- Known: the Lua collector sweeps 80–150 MB in one 0.4–0.75 s frame every 20–50 s of driving; not
  new (0.8.7 had as many frames over 100 ms on the same routes).
- Not run: BeamNG 0.39 (its files are no longer on disk), a pack build by the exe, the in-game
  options UI.

## 0.8.7, planet replaced (2026-11-12): blood stains, from d60917c

The first 0.8.7 planet drew every blood stain as a black square, and the car's stains hung in a
row in front of the bonnet. Only `earthng_planet.zip` was replaced; EarthNG.exe 0.8.7 stays (the exe
builds packs, not the planet, and its version still matches).

- Planet built from a clean `git archive HEAD mod` (out/release/build_planet_0_8_7b.py), language
  `en`: 280 110 807 bytes, sha256 b821309d…; testzip clean. Against the first 0.8.7 planet: the
  blood art (`blood.color.png`, `blood_o.data.png`, `blood_spray.dae` added, `blood_splat.png`
  gone, `blood_splat.dae` and `people.materials.json` changed), `pedhit.lua` and `world.lua`
  (blood, plus the test car's parking brake of 210a9c3); nothing else.
- Unit tests at the working tree of d60917c: full discover 921 OK (1 skipped).
- Game (BeamNG 0.40.5, isolated profiles):
  - Working-tree planet, Kyiv centre 50.4473, 30.5225, `earthng/probe/blood_hit.lua`
    (out/blood-06): three hits in front of a car facing a building and a pool beside it gave
    9 ground stains (each 2.4 cm over the surface below), 3 on the wall, 3 on the bonnet; the car
    rolled back 3 m and its stains with it; its reset took them away. Stills in
    `out/blood-06/user/current/e2r_probe`.
  - Release planet, Vytachiv route as for 0.8.7 (out/rel087b-vyt): functional status passed, no
    EarthNG errors, 828 m. No walker was hit this time. Frame times are not comparable: the
    player's own game was running beside the test (mean 23.0 ms, p99 59, 12 over 100 ms).
- Release body: the planet's sha256 and size, and an "Updated 12.11" line under Pedestrians.
- Not run: a real hit while driving with the new stains, BeamNG 0.39.

## 0.8.7 (2026-11-12): planet 0.8.7 and EarthNG.exe 0.8.7 from 3328fc1

Since 0.8.2, in one release: the Overpass test query (15a8ec5) and the app's logo (3464d05);
pedestrians and a body in their place before a hit (6a8c2ff); the faster landing (dc0ab1a); engine
water and open-land covers (e366b52); tiles ahead at speed, knockable street props, the options
registry (dbbfe0a); six land levels and four grass rings (ecf3bf4); blood stains, bodies outside
the car, the tile under the car kept at speed, far tiles back after a fast drive (d7e55b6).

- Planet built from a clean `git archive HEAD mod` (out/release/build_planet_0_8_7.py), language
  `en`; it carries the 2004 map sidecars itself (none copied). 279 979 601 bytes, sha256
  d9f1d464…; testzip clean. Against 0.8.2: 70 entries added (`knock.lua`, `options.lua`,
  `pedhit.lua`, `walkers.lua`, `winguard.lua`, the `e2r_ped` vehicle, people art and blood, land
  art, the EarthNG UI app), 10 changed (Lua, `materials.json`, `packs.json`, the manifest 0.8.7).
- EarthNG.exe 0.8.7 (50 161 113 bytes, sha256 9f585dc1…): BUILD_INFO version 0.8.7, planet 0.8.7,
  source 3328fc1. Its Lua equals the planet's but for the language line of `world.lua` (`uk` in
  the runtime, `en` in the release planet).
- Unit tests at d7e55b6: full discover 919 OK (1 skipped).
- Game (BeamNG 0.40.5, isolated profiles, release planet):
  - Kyiv oblast pack, Vytachiv route (50.1128, 30.8790), 25 m/s for 70 s, 150 pedestrians,
    quality 50, High 1600×900: functional status passed, no EarthNG errors in the log; 825 m;
    frames mean 13.6 ms, p99 31, 5 over 100 ms; 1 hit with a body, 2 stains.
  - Ukraine pack of 4.11, Kyiv centre 50.4501, 30.5234, 400 flow cars and 8 real, 200 pedestrians,
    60 s, quality 50, Normal 1280×720: functional status passed, no EarthNG errors; landed in
    35.9 s; frames mean 24.8 ms, p99 54, 8 over 100 ms in 317 m (0.8.2 without pedestrians: 34 ms,
    p99 79.5, 13 over 100 ms in 390 m). The straight physics drive ended upside down against a
    building, as it meets a wall in every Kyiv check. Flow: 26 hand-offs, 4 with another body,
    14 preempted; flow step 1.8 / worst 6.4 ms. Knocked 42 props, `knock.step` worst 565 ms.
  - Before packaging, same route on the working tree (out/all-08..11): 1-4 hits a run, all with a
    body, no ghost hit; the overview right after the drive shows the near ground, the far ring
    and the horizon.
- Known: `knock.step` stalls a frame once in a while (docs/KNOCKDOWN.md); the test's car rolled
  away after the drive, so its gallery views after a drive were not where the car stood (fixed in
  the test after this release).
- Not run: BeamNG 0.39, a pack build by the exe, the in-game options UI.

## 0.8.2 (2026-11-09): planet 0.8.2 and EarthNG.exe 0.8.2 from d729e02

Since 0.8.1: real cars of the traffic hand-off keep the flow car's body and paint (1c86c1f);
MaGE principles merged from `feature/mage-detail` (hidden party walls, sills, raised curbs, paving
to mapped footways, bridge railings); paving to a mapped footway runs round junctions and on the
left of one-way streets (f30d54c).

- Planet built from a clean `git archive HEAD mod` (out/release/build_planet_0_8_2.py), language
  `en`; map sidecars (2004 entries) copied from planet 0.8.1. 268 391 871 bytes, sha256
  881823bc…; testzip clean. Against 0.8.1 only the manifest (0.8.2), `generator.lua`, `flow.lua`,
  `handoff.lua` and `world.lua` differ; `native.lua` and its cache limits are unchanged.
- EarthNG.exe 0.8.2 (49 895 805 bytes, sha256 dbada880…): BUILD_INFO version 0.8.2, planet
  0.8.2, source d729e02; its Lua equals the planet's. Its service, started from the unpacked
  runtime with an empty data home, reads the installed planet 0.8.1 and expects 0.8.2, so the first
  map replaces it.
- Unit tests at f30d54c: full discover 833 OK (1 skipped), `cargo test --release` OK.
- Game (BeamNG 0.40.5, isolated profiles, the Ukraine pack of 4.11, Normal 1280×720):
  - Sidewalks, quality 80, 1600×900, views w1–w5 and j1 round 50.4473, 30.5199 (CITY_DETAIL.md):
    w3 (a one-way residential street, footways mapped both sides, yard drives) is paved from the
    kerb to the footways on both sides and on across the drives; before, grass gaps at every
    junction and grass on the left. A first version left grass bands across the paving (ring
    verges across mouths on sloping ground); fixed and shot again.
  - The release planet, Kyiv centre 50.4501, 30.5234, 400 flow cars and 8 real, 60 s: functional
    status passed, no EarthNG errors in the log; 29 hand-offs, 8 with another body (no free car of
    its own), 20 preempted; flow step mean 1.6 / worst 9.3 ms, drawing 0.33 / 4.0 ms. Frames mean
    34 ms, p99 79.5, 13 over 100 ms in 390 m. The same command with the traffic-only planet
    (1c86c1f): 27.1 ms, p99 54.5, 3 over 100 ms, but the car stopped after 180 m.
  - Without traffic, same command, traffic-only planet → 0.8.2: mean 20.9 → 22.6 ms, p99 52.5 →
    54, over 100 ms 6 → 7 (startup), while the 0.8.2 car drove 323 m instead of 179 m. The
    physics test drives into a wall; where it meets one differs between the two planets.
- Not run: BeamNG 0.39, a pack build by the exe, mouse and keyboard in the World Editor.

## 0.8.1 (2026-11-09): planet 0.8.1 and EarthNG.exe 0.8.1 from b7b65f6

- Planet built from a clean `git archive HEAD mod` (out/release/build_planet_0_8_1.py), language
  `en`; map sidecars `earthng/planet/maps/*` (2004 entries) copied from planet 0.8.0. 268 379 165
  bytes, sha256 aef4b986…; testzip clean. Against 0.8.0 only these entries differ: new
  `e2r/manual.lua`, `e2r/manual_editor.lua`, `editor/earthngSave.lua`; changed `generator.lua`,
  `native.lua`, `world.lua`, the manifest (0.8.1) and THIRD_PARTY_NOTICES.md (c7d045b). Cache
  limits 32, 160, 80000, 240000, 500 unchanged.
- EarthNG.exe 0.8.1 (47.6 MB, sha256 decb44ee…): BUILD_INFO version 0.8.1, planet 0.8.1, source
  b7b65f6; its runtime carries the new mod Lua. Its service, started from the unpacked runtime with
  an empty data home, reports planet 0.8.1 as expected.
- Game (BeamNG 0.40.5, isolated profile, the release planet ZIP and the Ukraine pack, Bilychi
  50.460360, 30.344190, quality 50): landed; `earthng/probe/editor_save.lua` passed (place, Ctrl+S's
  function, move and turn, second object, editor delete, save, undo, save). No EarthNG errors in
  the log. The restart check (`editor_verify.lua`) ran on the same code before packaging.
- Unit tests: full discover 819 green before the two in-game fixes; the touched files after them
  200/200.
- Not run: mouse and keyboard in the editor, a drive over a saved object, a pack build by the exe.

## 0.8.0 (2026-11-08): planet 0.8.0 and EarthNG.exe 0.8.0 from 6326cf2

- Planet built by `build_mod.py` from a clean `git archive` of `mod/` (uncommitted experiments
  left out); the offline map sidecars `earthng/planet/maps/{albania,estonia,ukraine}` copied from
  the released 0.7.0 planet (sha256 9d34ccf7…, `build_map.VERSION` unchanged), since
  `out/map-data` was cleaned. 268 365 265 bytes, sha256 790f58d4…; testzip clean; cache limits
  32, 160, 80000, 240000, 500 as in 0.7.0.
- EarthNG.exe 49 870 214 bytes, sha256 e11b956c…, runtime 0.8.0 / planet 0.8.0.
- Clean profile (the exe's runtime, empty data home, temporary game folder with the planet):
  status sees planet 0.8.0 as expected; estimate for a Tirana box takes Albania's 52 MB PBF at
  once (`source: pbf`, `ask_pbf: false`); the build downloaded, cut and installed
  `earthng_albania.zip` (6.5 MB) in 30 s.
- Not run: the game itself with this planet, and a live Overpass answer (all three servers gave
  502/504 or timed out on 8.11).

## Planet 0.7.0 and Map Builder — 2026-11-02

The `EarthNG` player release gets a new `earthng_planet.zip` (manifest 0.7.0, 267 MB) and
`EarthNG-MapBuilder.zip`, both from cf13482; release title and notes updated.
`earthng_albania.zip` stays the published 0.4.0 file. The previous two assets and the
old notes are kept in `out/release/player-0.7.0-backup`.

Since 0.6.4: navigation and routing past the landing region, the GC stutter guard, shop
fronts, retail signs and logos, roadside services, facade and street details, traffic
lights and mapped signs, regional textures, landmark rules, sea-level harbours, bridges
split over water, routing graphs in every pack. Packs need a rebuild for everything that
comes from pack data (index version fast-19); the packs on the old links are not rebuilt.

- Full unit suite before packaging: 638 tests OK (`.venv`), on master at aa3d7cd; cf13482
  adds only notes.
- Map Builder ZIP unpacked into `out/release/test 0.7.0` (a folder with a space), the tests
  copied in, since the ZIP ships none: `test_country` 28, `test_country_setup` 25,
  `test_mapbuilder` 40, `test_tiles` 6, all OK.
- In game, the release ZIP in a disposable profile with the Kyiv spot pack, quality 60,
  1920x1080 (`out/release/smoke-0.7.0`): landed, drove 25 m into a wall with real damage,
  functional status passed, no Lua errors. Performance status failed on 2 frames over
  100 ms: mean 18 ms, p99 54.5 ms, 42 frames over 33 ms of 1,643.
- Landmark stills ran on planets with a raised geometry cache and draw distance; those
  planets are not released. Not run on BeamNG 0.39 for this release. Streaming at 200-250
  km/h through the dense cities is not proven.
- Tokyo Tower's body is a plain `building:part` 150 m high and keeps office windows; only
  its upper sections are metal.

## Planet 0.6.4 and Map Builder — 2026-10-26, afternoon

The `EarthNG` player release gets a new `earthng_planet.zip` (manifest 0.6.4) and
`EarthNG-MapBuilder.zip`, both from 26b7be9; release title and notes updated.
`earthng_albania.zip` stays the published 0.4.0 file. The previous two assets and the
old notes are kept in `out/release/player-0.6.4-backup`. Country packs are not rebuilt:
the changes are Lua only.

Since 0.6.3: the road ahead streams first (a tile's road before its scene, tiles by
arrival time along the heading, urgent budgets), OSM lamps off the carriageway, decks
not raised over a level slip road, parapets open at slip road mouths; merged PRs #18
(Map Builder memory for whole countries at 10 m) and #19 (far-tile roads, staggered
decks, rails under decks, road audit).

- Full unit suite before packaging: 423 tests OK (`.venv`).
- Offline: `bench_native.py` across Kyiv at 83 m/s, road lead min 0 -> 7.3 s;
  `road_audit.py` over Kyiv 50.40-50.48 N, 30.45-30.65 E: lamps on a carriageway
  3,705 -> 6, deck walls on asphalt 23 -> 3, steps 25 -> 7; Lviv centre lamps 43 -> 1.
- Map Builder ZIP unpacked into `out/release/test 0.6.4` (a folder with a space):
  `test_country` 23, `test_country_setup` 25, `test_mapbuilder` 37, `test_tiles` 6, all
  OK; the window's modules import from that folder with `python -I`.
- In game: the user drove this planet code (the same Lua, built with `--lang en`) in
  Kyiv at high speed and confirmed the road ahead, the lamps and the bridge joints. The
  release ZIP itself was not run in a disposable profile.

## Map Builder — 2026-10-26, morning

Only `EarthNG-MapBuilder.zip` on the `EarthNG` release is replaced, built from e8e2285.
`earthng_planet.zip` stays the 0.6.3 file: nothing the planet carries (mod/, fast_art,
fast_packs, materials in fast_style) changed since c7ac7be, so Refresh planet code writes
the same Lua and materials. The previous Map Builder ZIP is kept in
`out/release/mapbuilder-20261026-backup`.

The overnight changes (docs/MAPBUILDER_REVIEW.md, removed with the Tk window; in Git at e70232b): Ukraine from scratch builds in
1 h 25 min instead of about 4 h, the export resumes after Stop, and a build checks the
disk, holds a lock and keeps a current PBF when HEAD fails.

- Full unit suite: 395 tests OK (`.venv`).
- Map Builder ZIP unpacked into `out/release/test mapbuilder 20261026` (a folder with
  spaces): `test_country` 22, `test_country_setup` 25, `test_mapbuilder` 37, `test_tiles` 6,
  all OK; the window's modules import there with `python -I`.
- Ukraine built from scratch with this code into a disposable profile; that pack was not
  driven in BeamNG.

## Planet 0.6.3 and Map Builder — 2026-10-26

The `EarthNG` player release gets a new `earthng_planet.zip` (manifest 0.6.3) and
`EarthNG-MapBuilder.zip`, both from c7ac7be. `earthng_albania.zip` stays the published
0.4.0 file. The previous two assets are kept in `out/release/player-0.6.3-backup`.
Country packs on Drive are not replaced; the live mods folder is not touched.

Since 0.6.1: the 0.6.2 lawns, yards of blocks of flats (cars on driveways,
playgrounds, porches, front gardens), and an inferred lamp no longer stands within
12 m of a lamp OSM maps. Map Builder: the fixes of the 25.10 review, packs
with point lamps and trees, lone stops and entrances, separate sidewalks and pedestrian
squares, recut of tile caches made by older rules, parallel region index and worker
counts sized to cores and free memory.

- Full unit suite before packaging: 387 tests OK (`.venv`).
- Map Builder ZIP unpacked into `out/release/test 0.6.3` (a folder with a space):
  `test_country` 21, `test_country_setup` 24, `test_mapbuilder` 32, `test_tiles` 5, all
  OK; the window's modules import from that folder with `python -I`.
- Ukraine built through Map Builder's own path into a disposable profile
  (`out/mapbuilder-ukraine-20261025`): 3.32 GB, timings in that review.
  That pack was not driven in BeamNG, and this planet was not driven in a disposable
  profile before publication.

## Planet 0.6.2 — 2026-10-25

The `EarthNG` player line stays on the 0.6.1 download. This planet is a separate
GitHub release, tag `0.6.2` (manifest 0.6.2, built from aca4265). `earthng_albania.zip` is still the
0.4.0 file on the `EarthNG` release. Country packs are not rebuilt and are not
replaced in the live mods folder.

Lawns, parks, meadows and residential yards are stock soil (`t_macro_clumpy`)
with a 2 m vegetation detail, and a short-grass carpet of the three East Coast
`short` tufts. The flat lawn photo is no longer the city sheet. Forest, fields,
orchards and vineyards keep the thin scatter. Dry and cold climates do not get
the green carpet. Balanced keeps about 9000 live tufts, OASIS about 14000.

- Unit suite before the tag: `test_detail` 15, `test_styles` 20, `test_nature` 18,
  `test_biome` 4, `test_generator` 96, with `C:\js\Earth2Road\.venv` and
  `PYTHONPATH=out/test-tools`. The full `discover` was not re-run after the
  manifest string changed.
- **Obolon**, 50.5105, 30.4970, Balanced (quality 50), graphics Normal, 1280×720,
  disposable profile `out/grass-soil-obolon-20261025`, BeamNG 0.40. Drive: 575
  frames, mean 19.5 ms, p99 55.5 ms, 36 frames over 33 ms, 2 over 100 ms. The
  worst drive frame was 585 ms at landing. `liveGrass` 8968 of the 9000 budget.
  Close views show clumpy soil between the tufts; from above the yard is still
  a green plane once the carpet ends. The run's only harness failure was
  `frame_over_100ms`.

## Planet 0.6.1 — 2026-10-24

The `EarthNG` player release gets a new `earthng_planet.zip` (manifest 0.6.1, built
from 1fb5d15) and `EarthNG-MapBuilder.zip` from the same tree. `earthng_albania.zip`
stays the published 0.4.0 file. Country packs are not rebuilt and are not replaced
in the live mods folder.

Since the 23 October 0.6.0 planet: side-by-side bridge carriageways share one deck,
with parapets only on the outer edges, and the ramp eases onto the approach. A long
bridge line drops a sharp kink and keeps a real bend. Deck clearance is 6 m from the
road below to the deck surface, so about 4.5 m remains under the girder, including
when an old pack is drawn. A repeated abutment no longer leaves a second step.
County sections are the map jump buttons; grid regions no longer repeat the country
name. Map Builder trusts unexpired system certificates plus the bundled ISRG roots,
and runs the region index and country export outside the window process.

- Unit suite: **351 tests passed** (the printed `RuntimeError: broken region list`
  and two `ResourceWarning`s are the existing builder checks).
- **Not done:** this planet was not driven in BeamNG before publication. The long
  bridge near Kyiv at 50.45730, 30.38654 was not looked at in the game again.
  BeamNG 0.39 was not run. The Ukraine file on Google Drive is still the 16 October
  pack.

## Planet 0.6.0 — 2026-10-23

The `EarthNG` player release gets a new `earthng_planet.zip` (manifest 0.6.0, 173.1 MB, built
from ab8c854) and `EarthNG-MapBuilder.zip` (378 KB, same commit). `earthng_albania.zip` is
byte-for-byte the 0.4.0 file. Everything on master since 0.5.0 ships: climate and biomes,
photo asphalt and the game's parked cars, the offline map, road quality and bridges (#5, #2),
the Map Builder start (#4).

- Planet vs 0.5.0: 20,552 → 22,816 entries, none removed. Added: offline maps of Ukraine and
  Albania (1,761 files, 31 MB), climate grid (464 files, 2.9 MB), 35 road and ground textures.
  Every texture `materials.json` and `packs.json` name is inside the ZIP; no stock game files.
  The notices now say the offline maps are derived OSM data (ODbL).
- **Refresh planet code** from the new Map Builder changes nothing in the new planet and keeps
  its language (it used to switch an English planet to Ukrainian). On a 0.5.0 planet it would
  name 35 textures that planet lacks: the notes say to replace the planet first.
- Unit suite: **267 tests passed**. Extracted Map Builder (folder with spaces): first start
  installs `.venv` and shows the window in ~30 s, a second start in 1.6–4.4 s; 57 builder,
  country, map and tile tests passed; the three CLIs answer `--help`.
- **Bridges, Kyiv** (`out/overnight/build_kyiv_bridges.py`, `grade_audit.py`): the user found the
  bridge by Beresteiska too low and a "bridge lying in the road" on Povitroflotskyi (now
  Povitrianykh Syl). Three causes:
  1. The Ukraine download (built 16.10) predates the clearance solve: in game the car hits the
     Vasylenka bridge over Beresteiskyi avenue at 13 m/s. A pack built now clears it by 5.47 m
     and the car drives under at 13.5 m/s. Needs a pack rebuild.
  2. The solve raised decks over 50–80 m: Borshchahivska 14 %, the Povitrianykh Syl overpass
     11.4 %. Grade limits by class (`fast_profile.GRADE_MAX`, index fast-13): 5.1 % and 6.0 %;
     roads over 8 % near a crossing 17 → 5, all 61 crossings ≥ 5.45 m. Bratislava: 235
     crossings ≥ 5.39 m (was 5.31), roads over 12 % near a crossing 15 → 2.
  3. A rail yard's wall from OSM stood across the Povitrianykh Syl overpass, and the
     parapets of the two side-by-side decks stood on each other's carriageway; both stopped
     the car at the same spot. Fixed in the planet, so it holds for old packs too: the
     overpass route (552 m) now drives through at 11–12 m/s on the new and on the old pack.
- Release ZIPs in disposable profiles, BeamNG 0.40.2: Albania (Tirana) 423 m, 17.6 ms mean;
  Kyiv centre route 1.78 km, 18.6 ms mean, p99 47 ms. Every run had 2–3 frames over 100 ms at
  the drive start or while landing, as before, so the performance gate reports failure.
- Ukraine pack rebuilt with these fixes (`build_packs.py --only ukraine`, index fast-13): 3.03 GB,
  101 regions, 871,422 cells, 128 min, no index block short of clearance. With the 0.6.0 planet
  both Kyiv routes drive through without assists: under the Vasylenka bridge at Beresteiska (min
  13.2 m/s) and over the Povitrianykh Syl overpass (min 10.8 m/s). File:
  `out/release/ukraine-0.6.0/earthng_ukraine.zip`, SHA-256 `91eac3b5e402c1adc925707cb562cf72d69d34fe7b6374fd8013e073fc2a2691`.
- **Not done:** BeamNG 0.39 not run (its files are gone). The rebuilt Ukraine pack still has to
  be uploaded to Google Drive in place of the 16.10 file; until then players get the old,
  partly too low bridges.

## Planet 0.5.0 — 2026-10-21

The `EarthNG` player release gets a new `earthng_planet.zip` (planet manifest 0.5.0,
built from b88dc1a) and `EarthNG-MapBuilder.zip`. The update covers road decals,
the buildings pass, vegetation density and species, and the BeamNG 0.40 Freeroam tile.
Map Builder also gets the optional online OSM street detail (#3).
Country packs are not rebuilt: `earthng_albania.zip` is byte-for-byte the 0.4.0 file.

- Planet vs 0.4.0: the same 20,552 entries, 9 changed (five Lua modules, `materials.json`,
  fast-art `packs.json`, the manifest and the level's `info.json`); art and basemap unchanged.
  The spawn point is now "Country picker" with `preview.jpg`.
- Apart from the manifest version, the planet matches the planet in the development
  profile where the changes were checked in BeamNG 0.40.
- Unit suite, with #3 merged: **209 tests passed**.
- Extracted Map Builder (folder with spaces): 50 files, as in 0.4.0. **55 builder, country,
  map and tile tests passed**. The `country_fetch`, `build_country` and `osm_tiles_country`
  CLIs answer `--help`, and `country_ui` imports.
- Development A/B runs at Obolon, Kyiv, BeamNG 0.40, after the groundcover fix: 4 drives,
  mean 16.3–17.9 ms, p99 51–53.5 ms, worst 73–122 ms. All functional checks passed. Three
  of the four drives had one frame over 100 ms, so the performance gate failed in those runs.
  These were development builds, not the release ZIP.
- **Not done:** no separate smoke test of the release ZIPs in a disposable profile, because
  the game was in use. BeamNG 0.39 was not re-run because its game files are gone; road
  decals fall back to the previous look when stock maps are missing (`e2rFallback`).

## Player package update — 2026-10-19

The `EarthNG` release now separates the native planet (86.5 MB), the Albania demo
(225.8 MB, 8 regions) and `EarthNG-MapBuilder.zip` (about 300 KB). Developer assets,
full source and the small Liechtenstein test pack are in `developer-assets-0.4.0`.
The player archive includes only the builder's local module dependencies, runtime
resources, startup files, instructions and licenses. Its ready-pack catalog links
to Albania. `prepare_release.py` reads committed source, leaving local work out.

- Extracted Map Builder: 50 builder, country and UI tests passed; both CLI entry
  points load. Package lint: no failures or warnings. Initial verification caught
  a missing material JSON; the final archive includes it and passes these checks.
- The native planet is byte-for-byte the previously published release ZIP.
- Albania ZIP integrity passed. BeamNG 0.39.4, disposable profile, Tirana at
  41.3275 / 19.8187: loaded, rendered and drove 147.9 m; functional checks passed.
- Performance gate **failed**: 2 of 918 driving frames exceeded 100 ms;
  mean 18.68 ms, p99 50.5 ms, worst 167.12 ms. This is a smoke test at one place,
  not verification of every region or a stable-performance guarantee.
- Local evidence: `out/release-albania-game/report.json` and its screenshots.

## Original candidate verification — 2026-10-18

Target: `master` (the repository does not currently have a `main` branch).
Candidate manifest version: 0.4.0. The following records the checks before publication.

### Country builder

- Python 3.13.2, Windows. `Setup.bat` succeeded in a fresh source directory containing
  spaces; `Country.bat` started the Tk window with that checkout's interpreter.
- Tk smoke: loaded the real Geofabrik index, searched/selected Liechtenstein, checked
  the western asset block and parsed a custom bounding box.
- Clean Liechtenstein build, with no PBF/OSM/DEM cache: **34.74 s**, **3,755,929 bytes**.
  Downloaded the PBF, cut 6 source tiles, fetched 30 DEM tiles, exported 144 cells,
  and installed `earthng_liechtenstein.zip` into a disposable profile.
- Full Tk **Build my own** flow under `pythonw.exe` in the clean directory: **passed**,
  **57.07 s**, same 3,755,929-byte pack. The captured UI log includes tile-cutting
  progress and the final installed path; 554 Geofabrik regions were available.
- Download truncation now preserves the partial file and never overwrites a complete
  destination. Tile-worker output reaches the UI; Stop terminates the tile-cutting
  process tree on Windows. Later stages stop after the current stage, before installation.
- Default country-build parallelism is capped at four workers to limit memory pressure.
- Freshly built Liechtenstein ZIP also loaded in BeamNG: **functional pass**,
  **58.08 m** travelled in the 12-second drive. Performance gate still failed
  (one drive frame >100 ms); the same background-load caveat applies.
- Final unit suite: **159 tests passed** with local basemap resources. A source-only
  copy: **159 run, 2 skipped**, both tests requiring the optional generated basemap.

### Dense-city benchmark

Times Square / Manhattan, **40.758, -73.9855**. Existing native New York pack,
BeamNG.drive **0.39.4.0.20972**, Direct3D12, fresh disposable profiles,
Configured for 1280×720, Normal graphics, no traffic, 45-second scripted physics drives.
Engine logs show the actual window changing between 1264×681, 1180×720 and
392×719 during both runs; screenshots are internally rendered at 1280×720.
AMD Ryzen 7 3800X (8C/16T), RTX 2070 SUPER, approximately 32 GiB RAM.

**Environment limitation:** Vampire Survivors and pre-existing OSM-cutting workers
were running concurrently. They were not stopped. These are loaded-machine observations,
not an isolated hardware benchmark or a fixed-resolution FPS baseline. Do not infer
that Potato is slower from these runs. Both background load and window resizing must
be controlled for a release performance baseline.

| Metric | Default EarthNG quality | Potato (0) |
|---|---:|---:|
| Mean frame time | 20.63 ms | 25.05 ms |
| Approx. FPS (1000 / mean frame time) | 48.5 | 39.9 |
| p99 frame time | 62.0 ms | 86.5 ms |
| Worst drive frame | 186.87 ms | 231.59 ms |
| Drive frames >100 ms | 3 / 2420 | 15 / 2001 |
| Travelled | 842.3 m | 718.9 m |
| Peak process private memory | 4257 MiB | 4116 MiB |
| Functional result | passed | passed |
| Performance gate | **failed** | **failed** |

Default-quality request-to-land time: **28.29 s**. Cold asset warmup had a worst
frame of **4.806 s**, outside the driving measurement. Loading and driving must
be reported separately. Game screenshots were inspected: populated streets,
buildings, terrain and vegetation render; no claim of photorealistic city fidelity.

The LuaJIT-only benchmark (25 near/far tiles, 1800 simulated frames, 4 ms update
budget) measured mean **5.77 ms**, p99 **21.81 ms**, max **58.99 ms**, landing ready
at simulated frame **931**. It excludes rendering, physics and BeamNG object creation,
and is not an FPS estimate. Reports: [default](https://github.com/Alezx311/earthng/blob/d45f2d13264ef5460a0631abd125eff0ec8b986b/docs/benchmarks/2026-10-18-nyc-default.json),
[Potato](https://github.com/Alezx311/earthng/blob/d45f2d13264ef5460a0631abd125eff0ec8b986b/docs/benchmarks/2026-10-18-nyc-potato.json),
[LuaJIT](https://github.com/Alezx311/earthng/blob/d45f2d13264ef5460a0631abd125eff0ec8b986b/docs/benchmarks/2026-10-18-nyc-luajit.json).

### Removed / retained

Removed the companion servers, launcher, all-in-one Python packager, startup scripts,
Python mesh generator, v2/Earth2Road bridge, spike scripts and obsolete handoff docs.
Shared OSM/DEM indexing, road profiles, art generation and native benchmark tools remain.
`world.lua` still contains dormant protocol branches used by isolated widget regressions;
release builds always use native mode and no longer expose `--legacy`.

The old implementations remain recoverable in Git history. Local PBFs, packs,
caches and existing user data were not deleted. Original code is MIT; third-party
attribution is kept separately. CI installs explicit tested dependencies on Python 3.13.

### Release disposition

Prepared for review as a **draft**, not a claim that every release gate passes.
Before a stable release: repeat performance runs with background workloads closed
and decide whether the remaining >100 ms frames are acceptable for an experimental
first release or should block it. Country coverage and performance for untested
large extracts remain unverified.

Reproduce/stage locally (after staging intended source changes in Git):

```powershell
.venv\Scripts\python.exe -m unittest discover -s earthng -p "test_*.py"
.venv\Scripts\python.exe earthng/build_mod.py --out out/mod --lang en
.venv\Scripts\python.exe earthng/prepare_release.py --out out/release/0.4.0-rc.1 --planet out/mod/earthng_planet.zip --country out/country-setup/earthng_liechtenstein.zip
```

The staging command writes native mod ZIPs, source ZIP, developer-assets ZIP,
licenses and SHA256SUMS.txt. It does not publish, tag, merge or change a game profile.
