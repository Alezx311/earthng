# Development

How the repository is laid out, how to build and test it, and how releases are staged. Repository rules for agents are in [AGENTS.md](../AGENTS.md).

The repository has three parts: the planet's Lua and art (`mod/`, built by
`earthng/build_mod.py`), the Python pack builder (`earthng/`) with native Rust
copies of its heavy stages (`rust/`), and EarthNG.exe (`rust/crates/app`, the page in
`app/ui`, the service `earthng/app_service.py`). Documents are listed in
[docs/README.md](README.md).

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m unittest discover -s earthng -p "test_*.py"
```

The native tools need [Rust](https://rustup.rs). Without them every stage runs in
Python (slower, same output); `EARTHNG_NATIVE=0` forces that.

```powershell
cd rust
cargo build --release
cargo test --release
```

`rust\target\release\EarthNG.exe` started from the checkout uses `.venv`, the code in
`earthng/` and the page in `app/ui` on disk, so page edits need no rebuild. A
standalone EarthNG.exe with the embedded Python is built by
`.venv\Scripts\python.exe earthng/prepare_app.py --out out/app` from committed source.
How the exe and the native stages work: [EarthNG.exe](MAPBUILDER_APP.md),
[native builder](MAPBUILDER_RS.md).

Rebuilding the planet needs the developer assets in this checkout: the CC0 texture
sources, the prebuilt distributable art (`data/art-distributable/`) and the offline
basemap. They are not in Git, and the separate developer-assets release that carried
them (0.4.0) is no longer published; without them, use the ready planet that
EarthNG.exe installs. With them in place, run `Rebuild.bat`, or:

```powershell
.venv\Scripts\python.exe earthng/build_mod.py --out out/mod --lang en
```

Stage player downloads from committed source (excluding local uncommitted work):

```powershell
.venv\Scripts\python.exe earthng/prepare_release.py --out out/release/player --planet out/mod/earthng_planet.zip
```

Use an empty output directory. The script copies the native mod and any selected
country pack, builds EarthNG.exe from the committed source, writes `EarthNG.json`
(version, size and sha256 of that exe, for the in-app update) and prints SHA-256 sums
for the release description. Upload `EarthNG.json` with `EarthNG.exe` to the version's own release,
tagged `v<version>`: the window reads `EarthNG.json` from the newest published release and then
downloads `EarthNG.exe` from `v<version>`. The exe's runtime follows local Python imports,
includes runtime resources and embeds a ready-pack catalog. Developer assets, tests and research notes are not player downloads.

The basemap can regenerate from Natural Earth over the network. Rebuilding art
requires the texture sources; the helper for seasonal textures alone does not
supply the complete source set. Developer assets contain no BeamNG game files.

A repeatable game test uses a disposable profile, never your normal profile:

```powershell
.venv\Scripts\python.exe earthng/test_world.py --out out/nyc-test --lat 40.758 --lon -73.9855 --mod out/native-packs/earthng_new-york.zip --drive-seconds 45 --gallery
```

Set `BEAMNG_EXE` to the game executable if automatic Steam discovery fails.
`earthng/bench_native.py` measures Lua generation outside the game; its timings
are not FPS. [Native format and architecture](NATIVE_MODS.md).
