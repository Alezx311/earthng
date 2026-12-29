# Canada

`--canada-lidar` joins Natural Resources Canada's open 1 m LiDAR (the HRDEM mosaic, most of the
settled country) onto a pack built from OSM:

- **Ground**: the bare-earth model replaces the SRTM-based Terrarium heights, in z12 and z13 tiles,
  so the region carries a 10 m elevation grid. In Halifax the ground was typically 1 m off the
  scan and is now typically 0.15 m off.
- **Buildings**: a building OSM gives no height or levels gets its measured height, and its roof's
  shape (flat, gabled, hipped) and rise where the scan shows one clearly.
- **Trees**: a tree at every crown the scan has, except deep inside a wood, with its height and crown
  width; closed canopy OSM does not know becomes a wood. The kind of tree is a guess. None stands on
  a road or a bridge.

What OSM says always wins, and nothing goes back to OSM. It works by the metre, so give it a city or
a section, not a province: about 8 MB of downloads a km², kept in `out/world/cache/canada`.

```powershell
.venv\Scripts\python.exe -m pip install scipy rasterio
.venv\Scripts\python.exe earthng/country_fetch.py build --place nova-scotia --box -63.714 44.614 -63.588 44.694 --mods "<BeamNG user folder>" --canada-lidar
```

A road works too: `--route` with a GeoJSON line and `--width-km 1` takes the scan under
every 1 km cell along the road, as `--section` does for its outline:

```powershell
.venv\Scripts\python.exe earthng/country_fetch.py build --route highway.geojson --width-km 1 --mods "<BeamNG user folder>" --canada-lidar
```

The squares are cut straight out of the mosaic's own files, so no map service has to be up.
Downloads go on where they stopped: a broken line is tried again, a sheet that still does not come
stops the build with a message, and the same command picks it up. Where the mosaic has no scan
(water, the far north) the ordinary ground stays and the build says for how many km².

To see whether a finished pack is right, measure it against the scan it was built with:

```powershell
.venv\Scripts\python.exe earthng/tools/lidar_check.py "<the pack's zip>" --cache out/world/cache
```

It compares the ground, and every road's height and grade, looks for trees on the asphalt, and ends
with `OK` or with the limit that was passed (exit code 0 or 1; 2 where there is too little scan to tell).

`earthng/est_dem.py --cache out/world/cache --restore` puts the original elevation tiles back.
Packs built with it carry the credit the licence asks for.

## Missing buildings

`--canada-buildings` adds the buildings OSM does not have from NRCan's national outlines (12.7 million,
most of them measured from LiDAR), and gives a height to those OSM knows only by outline. An outline
that touches a building of OSM's, or a road, is left out, and so is one
more than half in OSM's water. Nothing under 20 m² is added. A house whose outline is nearly a rectangle
becomes one, because only those get a pitched roof. It reads only
the area's own part of the national file, so it also suits places the scan does not reach.

```powershell
.venv\Scripts\python.exe -m pip install duckdb
.venv\Scripts\python.exe earthng/country_fetch.py build --place new-brunswick --box -66.10 45.25 -66.02 45.30 --mods "<BeamNG user folder>" --canada-buildings
```

It goes together with `--canada-lidar`, which then measures the added buildings' roofs as well. The
outlines are as old as their survey: a building pulled down since still stands.
