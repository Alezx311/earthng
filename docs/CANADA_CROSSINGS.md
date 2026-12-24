# Canada: level crossings

`--canada-crossings` gives Canada's level crossings the gates and lights they have, from Transport Canada's
Grade Crossings Inventory (24,852 crossings, 2023). OSM has nearly all the crossings, but says at few of them
what stands there.

```powershell
.venv\Scripts\python.exe earthng/country_fetch.py build --place saskatchewan --box -108.10 51.50 -107.90 51.60 --mods "<BeamNG user folder>" --canada-crossings
```

- A crossing gets `crossing:barrier` and `crossing:light` from the listed one it lies by, up to 50 m away.
  What OSM says itself stays.
- A listed crossing whose node nobody tagged is tagged `railway=level_crossing`.
- The tracks of one crossing, and the two carriageways of one street, share one listed place. The next street does not.
- A divided highway is often listed once: its other carriageway, one way against it, with the same name or number and
  up to 110 m away, gets the same unless it has a listed place of its own.
- 4 MB are downloaded once and kept in `out/world/cache/canada`.
- Packs built with it carry the credit the licence asks for.

The gates and lights themselves are drawn in every country from the same two tags (`generator.lua` SIGNS.railGear).
The lamps are dark and the gates stand open: no train comes.
