# Data and assets

The MIT license covers EarthNG's original code. It does not replace the terms
of the following data and assets:

- OpenStreetMap contributors: ODbL 1.0. Country and section packs contain derived
  OSM data, including their offline maps (settlements, points and road overviews);
  retain their manifests and attribution. https://www.openstreetmap.org/copyright
- Geofabrik provides the regional OSM extracts: https://download.geofabrik.de/
- ISRG Root X1 and ISRG Root X2 are bundled so the builder can verify Let's Encrypt
  chains when the system store cannot: https://letsencrypt.org/certificates/
- EarthNG.exe's map shows OpenStreetMap standard tiles, used under the tile usage
  policy: https://operations.osmfoundation.org/policies/tiles/ . Its town and address
  search asks Nominatim (https://operations.osmfoundation.org/policies/nominatim/), and
  the OSM data of a drawn area may come from public Overpass API servers
  (overpass-api.de, overpass.private.coffee, overpass.kumi.systems).
- Leaflet (`app/ui/vendor/leaflet`) draws EarthNG.exe's map: BSD 2-Clause, see its
  LICENSE file there. https://leafletjs.com/
- Terrarium elevation tiles: https://registry.opendata.aws/terrain-tiles/
  See the source attribution and terms there when redistributing elevation data.
- Estonian elevation (`--local-dem`): Map data: Republic of Estonia Land and Spatial
  Development Board (Maa- ja Ruumiamet), under its open data licence:
  https://geoportaal.maaruum.ee/opendata-licence . State the extraction year
  when redistributing packs built with it.
- Canadian fields, crops and woods (`--canada-crops`): contains information licensed under the Open Government
  Licence – Canada: Agriculture and Agri-Food Canada, Annual Crop Inventory.
  https://open.canada.ca/en/open-government-licence-canada . Packs built with it may be
  redistributed with this credit.
- Estonian state roads (`--road-register`): Transpordiamet, Teeregister
  (https://teeregister.mnt.ee/), open data listed as CC BY 4.0 on
  https://andmed.eesti.ee/ . Packs built with it may be redistributed with this credit.
- Wikidata: CC0 1.0. The descriptions, years, architects, styles, heritage lists and
  heights on the cards of points tagged `wikidata=` are read from Wikidata at pack build
  (`earthng/wikidata_facts.py`). https://www.wikidata.org/wiki/Wikidata:Licensing
  No Wikipedia text (CC BY-SA) is shipped.
- Natural Earth: public-domain map data. https://www.naturalearthdata.com/about/terms-of-use/
- The global photo overview uses NASA's **Blue Marble: Next Generation with Topography**,
  July 2004 (Reto Stöckli, NASA Earth Observatory), reprojected to Web Mercator and reduced
  for offline display. [Source imagery](https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/base-topography/)
- Map Builder's offline area imagery in regional packs consists of RGB
  composites. © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data
  (2021) processed by ESA WorldCover consortium.
  Area imagery is obtained from Terrascope's WMS true-colour 2021 composite, reprojected
  to Web Mercator and encoded as mipmapped DXT5 sheets; no imagery service is used in game.
  [Data and attribution](https://esa-worldcover.org/en/data-access) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- The land's real colour in a pack built with `--real-colour` (`far/<region>.s2.color.dds`,
  `far/<region>.s2.bin`; `earthng/s2_colour.py`) is the same ESA WorldCover 2021 annual
  composite of Sentinel-2 (red, green and blue at 10 m), read from the open bucket
  `esa-worldcover-s2`, resampled to the region's frame, brightened and encoded as BC1 maps.
  © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021)
  processed by ESA WorldCover consortium.
  [Registry of Open Data on AWS](https://registry.opendata.aws/esa-worldcover-vito-composites/) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- The proving ground's mountains (`earthng/proving_massif.*`) are a piece of the Hohe Tauern,
  Austria. Heights: Terrain Tiles on AWS (Mapzen, Tilezen Joerd); Austria terrain data
  © offene Daten Österreichs – Digitales Geländemodell (DGM) Österreich
  ([attribution](https://github.com/tilezen/joerd/blob/master/docs/attribution.md)).
  Land cover, roads and names: © OpenStreetMap contributors, ODbL 1.0. Colour from afar: one
  Sentinel-2 L2A scene of 15 August 2026 from the open bucket `sentinel-cogs`, toned to the
  generator's own ground. Contains modified Copernicus Sentinel data 2026.
- The engine's grass on a hidden terrain block (`mod/lua/ge/extensions/e2r/turf.lua`) follows
  BeamNG.Earth by TecnaGamer (MIT, https://github.com/TecnaGamer/BeamNG.Earth): that a
  TerrainBlock which is not drawn still carries GroundCover, CPU placement with
  `flushGroundCoverGrids`, and the way a stock GroundCover definition is read from the
  game's own level files and bound to another layer (`fieldsFor`, adapted from its
  `groundcover.lua`). Copyright (c) TecnaGamer; the MIT terms apply to those parts.
- The bridge structures drawn from OSM's `bridge:structure` (`ROADS.STRUCT` and
  `ROADS.structures` in `mod/lua/ge/extensions/e2r/generator.lua`) take their ideas from
  BeamNG.Earth's `server/bridgetypes.py` (MIT, same author and licence): a tied arch's crown
  over its deck as a share of its span, a suspension bridge's towers over its main span and
  its side spans' share of it, the ribs and towers standing outside the decks they carry so
  no member stands in a lane. The code and the Kyiv-calibrated shares are this project's own.
- The address plates' letters (`real/glyphs` in the planet's art) are rendered from Noto
  Sans Mono Bold, which BeamNG.drive ships in `ui/common/Noto_Sans_Mono`; the font itself
  is not copied. Copyright 2022 The Noto Project Authors, SIL Open Font License 1.1:
  https://openfontlicense.org/
- Panelka pack by kureca, ambientCG and Poly Haven textures: CC0, as recorded in
  the texture source manifest distributed with the developer assets. Road surfaces
  and line paint: Poly Haven asphalt_01 and aerial_asphalt_01, ambientCG Asphalt025C,
  Asphalt026C and RoadLines025B. Desert, dune, steppe, tundra, alpine and snow ground:
  ambientCG Ground037, Ground063, Ground068, Ground079S, Ground080, Ground097,
  Ground102, Ground110, Snow014 and Snow015. Drawn facades, walls, roofs, fences, setts
  and fields (`earthng/fast_facade.py`): the sets of `MATERIAL_SETS` in
  `earthng/fetch_textures.py`, ambientCG Concrete035, Concrete037, Concrete043A,
  Ground048, Ground072, PaintedPlaster014, PaintedPlaster018, Plaster002,
  RoofingTiles013B, RoofingTiles014A, ThatchedRoof001A, WoodSiding003, WoodSiding005 and
  WoodSiding009; Poly Haven bitumen, box_profile_metal_sheet, brick_wall_10, clay_plaster,
  clay_roof_tiles_02, cobblestone_03, exterior_wall_cladding_02, exterior_wall_cladding_03,
  grey_roof_01, medieval_red_brick, red_brick_03, red_laterite_soil_stones,
  roof_slates_03, rough_block_wall, rusty_corrugated_iron, sandstone_blocks_05,
  t_concrete_wall_002, white_sandstone_blocks_02, whitewashed_brick, worn_corrugated_iron
  and yellow_brick.
  https://kureca.itch.io/panelka-pack, https://ambientcg.com/ and https://polyhaven.com/
- Climate classes (the planet's `earthng/planet/climate`): Köppen-Geiger 1991-2020,
  resampled to one arc minute, from Beck, H. E., T. R. McVicar, N. Vergopolan, A. Berg,
  N. J. Lutsko, A. Dufour, Z. Zeng, X. Jiang, A. I. J. M. van Dijk and D. G. Miralles,
  High-resolution (1 km) Köppen-Geiger maps for 1901-2099 based on constrained CMIP6
  projections, Scientific Data 10, 724 (2023). CC BY 4.0.
  https://doi.org/10.6084/m9.figshare.21789074
- The share of conifers in the woods (the planet's `earthng/planet/woods`): counted to one arc
  minute from the forest types of Buchhorn, M., B. Smets, L. Bertels, B. De Roo, M. Lesiv,
  N.-E. Tsendbazar, M. Herold and S. Fritz, Copernicus Global Land Service: Land Cover 100m:
  collection 3: epoch 2019: Globe (2020). CC BY 4.0. https://doi.org/10.5281/zenodo.3939050
- BeamNG.drive models and materials are referenced from the player's installed
  game. They are not included in EarthNG release archives. BeamNG.drive is
  required and is not supplied by this project.

Python packages retain their own licenses. EarthNG.exe embeds CPython 3.13 (PSF License)
and the packages of `requirements-fast.txt`, each under its own license. The Rust crates
compiled into `earthng-mapbuilder.exe` and `earthng_native.dll` are listed with their
licenses in `bin/THIRD_PARTY_RUST.txt` inside the exe's runtime; the native tools load
GEOS (LGPL 2.1) from shapely and PROJ (MIT) from pyproj at run time.
The planet builder uses `distributable=True` to avoid embedding game textures.


## Flora (21 November 2026)

The species rules of `mod/lua/ge/extensions/e2r/flora.lua` (zones, stands, lists of trees and
shrubs) are written from the general forestry of Ukraine's natural zones. They copy no dataset.

The optional flora pack (`earthng_flora.zip`, built by `earthng/build_flora.py`) holds models
made with FoliMesh (https://folimesh.com), a procedural vegetation generator by individual
entrepreneur Voliansky Filipp Andriyovych, Kyiv. They are exported through the service's API
with the pack maker's own account and are licensed to that account under the
[FoliMesh License Agreement](https://folimesh.com/license). The licence forbids the models in
an open repository, as standalone files and in a form that can be extracted and reused apart
from EarthNG: this repository holds only the recipe (species, seed, age: `earthng/flora/*.json`)
and the converter, never a model or a texture of theirs, and the pack carries the models only
as the game's compiled shapes (`.cdae`) with their textures, imposters and materials, without
the Collada `.dae` files.
FoliMesh states that its generator was inspired by EZ-Tree by Dan Greenheck (MIT) and
rewritten from scratch.

Without the pack every species is drawn with the installed game's own trees, which stay in the
player's install. The wood's ground cover (`turf.lua`) reads stock GroundCover definitions from
the game's own level files (Hirochi Raceway, East Coast USA, Driver Training, West Coast USA)
at run time and binds them to EarthNG's layers; none of those files is copied.

The wood's floor sheet is composed from ambientCG ScatteredLeaves002 and Ground037 (CC0, the
sets `leaves_brown` and `moss_earth` of `earthng/fetch_textures.py`) and the project's own
ground photos; its fine detail is the installed game's forest floor texture, referenced through
the VFS.

## Experimental Kyiv 3D art (fal, 21 November 2026)

Original prototype art in `mod/art/shapes/earthng/kyiv3d/` was generated through fal
with `fal-ai/nano-banana-2` (concept images) and `fal-ai/trellis-2` (textured 3D).
The recipes are in `earthng/kyiv3d_assets.py`; the art folder contains provenance
(endpoint, request IDs, seeds and source hashes) and metric conversion reports.
This is artistic regional reconstruction, not a surveyed replica.

Upstream model pages: [Nano Banana 2](https://fal.ai/models/fal-ai/nano-banana-2),
[Trellis 2](https://fal.ai/models/fal-ai/trellis-2). Both pages label commercial use;
provider terms apply. No BeamNG stock meshes or reference photographs are included
in this generated art. Installed stock resources remain VFS references.

## Building kit art (fal, 21 November 2026)

The building kit's maps (`kw_*`, `kit_cells*`, `kit_trim*` in the planet's art; recipes and
processing in `earthng/kit_art.py`) were generated through fal: wall and roof surfaces with
`fal-ai/patina/material` (seamless colour, normal, roughness and height), the sheets of
windows, doors and facade fittings and the trim strips with `fal-ai/nano-banana-2`. The
prompts are in `kit_art.py`; endpoints, request IDs and seeds are logged in
`data/textures/kit/fal_manifest.jsonl` beside the generated originals. The atlas, the panel
sheets, the glass masks and the tints are computed from those originals at art build.
These are artistic regional types, not photographs or surveys of real buildings.

Upstream model pages: [PATINA](https://fal.ai/models/fal-ai/patina/material),
[Nano Banana 2](https://fal.ai/models/fal-ai/nano-banana-2). Provider terms apply.

## Own surface library (fal, 22-23 November 2026)

The surfaces of outbuildings and of the open land (`sh_o_*` and `ob_cells` in the planet's art,
and the sets under the ground, field and wood sheets; recipes in `earthng/own_art.py`) were
generated through fal: seamless colour, normal, roughness and height with
`fal-ai/patina/material`, and one sheet of garage and shed doors with `fal-ai/nano-banana-2`.
The prompts are in `own_art.py`; endpoints, request IDs and seeds are logged in
`data/textures/own/fal_manifest.jsonl` beside the generated originals. Sheets, tints and the
door atlas are computed from those originals at art build. They are invented surfaces of
regional types, not photographs of real buildings or places.

Upstream model pages: [PATINA](https://fal.ai/models/fal-ai/patina/material),
[Nano Banana 2](https://fal.ai/models/fal-ai/nano-banana-2). Provider terms apply.

## Houses' library (fal, 22 November 2026)

The walls and roofs of one- and two-storey houses by region and their windows and doors
(`sh_h_*`, `sh_hr_*`, `house_cells` and `house_cells2` in the planet's art; recipes in
`earthng/house_art.py`) were generated through fal: seamless colour, normal, roughness and
height with `fal-ai/patina/material`, and thirteen sheets of windows and doors with
`fal-ai/nano-banana-2`. The prompts are in `house_art.py`; endpoints, request IDs and seeds are
logged in `data/textures/house/fal_manifest.jsonl` beside the generated originals. Sheets, their
tone, paints and the atlases are computed from those originals at art build. They are invented
surfaces, windows and doors of regional types, not photographs of real buildings or places.

Upstream model pages: [PATINA](https://fal.ai/models/fal-ai/patina/material),
[Nano Banana 2](https://fal.ai/models/fal-ai/nano-banana-2). Provider terms apply.

The blood stains (`blood_*` in the planet's `art/people`) are drawn by `earthng/blood_art.py`:
the project's own, no third-party art.

The colours the open land is toned to (`earthng/ground_targets.json`, written by
`earthng/tools/ground_colour.py`) are medians of the ESA WorldCover 2021 annual composite of
Sentinel-2 by cover class over a built pack. © ESA WorldCover project 2021 / Contains modified
Copernicus Sentinel data (2021) processed by ESA WorldCover consortium.
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

## Traffic and pedestrian models (fal, 22 November 2026)

The cars of the traffic flow and the pedestrians without physics (`car_*`, `ped_*` shapes and
maps in the planet's `art/flow` and `art/people`; recipes and processing in
`earthng/traffic_art.py`) were generated through fal: a concept picture of each with
`fal-ai/nano-banana-2`, its textured low-poly model with `tripo3d/h3.1/image-to-3d`, and for
the people a skeleton with a walk, an idle and a seated clip with
`fal-ai/meshy/rigging/multi-animation`. The prompts are in `traffic_art.py`; endpoints, request
IDs and seeds are logged in the `fal_manifest.jsonl` files under `data/fal/traffic` beside the
generated originals. The poses, the far shapes and the paint masks are computed from those
originals at the cook. The cars are generic bodies without badges and the people are invented:
none is a likeness of a real product or person.

Upstream model pages: [Nano Banana 2](https://fal.ai/models/fal-ai/nano-banana-2),
[Tripo H3.1](https://fal.ai/models/tripo3d/h3.1/image-to-3d),
[Meshy Rigging](https://fal.ai/models/fal-ai/meshy/rigging/multi-animation). Provider terms apply.

## Picture library (Z-Image Turbo, 20-21 December 2026)

The shop fronts, the windows, doors, balconies and facade fittings of blocks of flats, the
regional walls and roofs, the fences and gates, the garden plants, the awnings, signs' bodies
and shop displays, the town's pictures, the paving and the small things on the ground
(`shop_front_*`, `kit_lib_*`, `hw_l_*`, `roof_l_*`, `fence_lib`, `plant_lib_*`, `sign_*`,
`pave_*` and the street sheets in the planet's art; recipes in `earthng/shop_art.py`,
`facade_art.py`, `wall_art.py`, `fence_art.py`, `plant_art.py`, `sign_art.py`, `paving_art.py`
and `scatter_art.py`) are cut from EarthNG's own picture library: 12 849 pictures generated
with Z-Image Turbo (Apache 2.0) on rented GPUs by `earthng/assetlab`. The prompts and seeds of
every picture are in the library's `manifest.jsonl`, kept out of Git with the pictures; the
chosen takes are listed in the JSON files beside the recipes. No text, brands or people were
asked for, and takes with letters are left out. They are invented objects and surfaces of
regional types, not photographs of real buildings, shops or places.

Upstream model page: [Z-Image Turbo](https://huggingface.co/Tongyi-MAI/Z-Image-Turbo).
