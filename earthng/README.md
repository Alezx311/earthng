# earthng/: the Python side

Map packs, the planet's art, EarthNG.exe's service, the build server and the game tests. Modules
import each other by bare name (`import fast_style`), and scripts run by path from the repository
root: `.venv\Scripts\python.exe earthng/build_country.py ...`.

| Folder | What is in it |
| --- | --- |
| `earthng/*.py` | what ships, builds or publishes: groups below |
| `tests/` | the unit tests: `python -m unittest discover -s earthng -p "test_*.py"` |
| `tools/` | measuring and looking, nothing ships from here: censuses (`*_census.py`), benches (`*_bench.py`, `bench_*.py`, `gen_ab.py`, `road_audit.py`), previews (`*_preview.py`, `model_viewer.py`) |
| `probe/` | Lua run inside a test game (`probe.py`) |
| `dev/` | the hot-reload session of one long game (`dev/dev.py`) |
| `assetlab/` | the picture library on rented GPUs |
| `housekit/` | regional houses, entrances, shops and balconies built in Blender. The planet takes the cooked models from `data/housekit/` and `data/frontkit/` |
| [`gpu_colab/`](gpu_colab/README.md) | optional job queue for Blender and Python, separate from the mod and the map builder |
| `flora/`, `flags/`, `fixtures/`, `commissions/` | data |

| Group in `earthng/` | Modules |
| --- | --- |
| Program and its service | `app_service`, `app_web`, `native_tool`, `addons`, `published`, `hub_client`, `prepare_*` |
| OSM to pack | `country_fetch`, `osm_*`, `fast_sources`, `fast_profile`, `build_country`, `country_format`, `build_map`, `build_routing`, `landcover`, `est_*`, `pack_*`, `sections`, `spot_pack` |
| Rules and looks | `fast_style`, `looks`, `poi_types`, `retail`, `venues`, `palette` |
| Planet and its art | `build_mod`, `fast_art` and the other `fast_*`, `*_art`, `flora_*`, `folimesh`, `kyiv3d_*`, `cdae` |
| Edits | `pack_edits`, `edit_layers`, `edit_lab`, `layer_catalog`, `review_*` |
| Server and site | `cloud*`, `admin`, `area_*`, `release_area*`, `queue_web_requests`, `encyclopedia_week` |
| Proving ground | `proving_*`, `expo_gallery`, `tour_names_art` |
| Other games | `adapter_*`, `semantic_snapshot` |
| In the game | `test_world` (a program, not a unit test: a disposable profile and one game), `probe`, `game_bench`, `bench_native` |

A new unit test goes to `tests/`, a new census, bench or preview to `tools/`
(`tests/test_layout.py` holds both).
