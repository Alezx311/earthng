# Canada: fields, crops and woods

`--canada-crops` adds the farmland and the woods OSM does not have, with what grows on them, from Agriculture and
Agri-Food Canada's Annual Crop Inventory: every 30 m of the ten provinces and Yukon, mapped again every
year. Without it, ground nobody mapped is drawn as wooded hills, and that is most of the Prairies.

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-nature.txt
.venv\Scripts\python.exe earthng/country_fetch.py build --place saskatchewan --box -108.10 51.50 -107.90 51.60 --mods "<BeamNG user folder>" --canada-crops
```

- Fields, pasture, grassland, orchards, vineyards and woods stand only where OSM has no area of its own.
- A field OSM knows without a crop gets the one that covers at least half of it.
- A crop is drawn with the field looks there are (`generator.lua` FIELD): canola, peas and
  lentils as cut, not in bloom.
- The inventory tells coniferous, broadleaf and mixed woods apart. Every wood without a `leaf_type`, OSM's own
  too, is planted by the share of conifers it measured there, in squares of 100 m (`woods.bin` beside the
  region's manifest), before the world's grid (`docs/FLORA.md`). It does not know the species.
- Outlines come from 30 m pixels, with their corners cut. A patch under 1 ha belongs to what surrounds it.
- Beside a road or a railway a field ends where people draw its edge in OSM: 12 m from the middle of a
  country lane, 22 m on a main road, 30 m on a motorway (`BESIDE`). The strip between is grass, as a ditch is.
- About 1 MB is downloaded for each 30 x 30 km and kept in `out/world/cache/canada/crops`.
- Packs built with it carry the credit the licence asks for.
