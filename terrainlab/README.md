# EarthNG TerrainLab

Експериментальний модуль: як із грубої карти висот (25–30 м у паку) зробити поверхню, яка зблизька
виглядає й поводиться як земля стокових карт BeamNG, у будь-якій точці планети й без мережі під час гри.
Основний код EarthNG лабораторія не змінює: вона читає гру, паки й генератор, а пише лише сюди,
у `data/terrainlab/` та `out/terrainlab/` (обидві поза Git).

План і стан: `EarthNG/Knowledge/docs/TERRAIN_LAB.md` у vault.

## Що де

```
terrainlab/
  lab/core.py        зразки, октавні смуги (FFT), відмивка, ухил, зменшення до «DEM пака»
  lab/synth.py       синтез деталей: H = H_base + H_detail, чиста функція світових координат
  tools/
    beamng_extractor.py   стокові рівні гри -> висоти, шари, дороги, вода (data/terrainlab/beamng)
    dataset_downloader.py відкритий LiDAR 1 м (USGS 3DEP) для еталонних ділянок (data/terrainlab/lidar)
    earthng_ground.py     земля EarthNG, як її будує генератор (lupa), растром 1 м (data/terrainlab/earthng)
    terrain_analyzer.py   амплітуди смуг 2..256 м за матеріалом, ухилом і відстанню до дороги
    road_profiles.py      поперечні профілі землі біля доріг стокових рівнів
    learn_profiles.py     що втрачає DEM 30 м: текстура і борозни за ухилом -> knowledge/profiles.json
    compare.py            основа | синтез | правда: відмивка і спектри
    look.py               відмивка зразка
    make_blocks.py        блоки рельєфу (.ter) зі стоковими шарами землі для гри; матеріали рівня для сесії
    ingame.py             blocks: поставити блоки в запущеній сесії; ground: зняти блок землі довкола машини
    export_lua.py         knowledge/profiles.json -> mod/lua/ge/extensions/e2r/terrain_lib.lua (--check у тесті)
    earthng_block.py      квадрати блока землі з генератора (lupa) без дрібного рельєфу і з ним
  probes/p_blocks.lua     проба гри: блоки поруч, фізика, однакові кадри кожного
  probes/p_ground.lua     проба гри: блок землі як земля фізики, промені, кадри довкола машини
  knowledge/              бібліотека знань: лише похідні числа (амплітуди, профілі), без даних гри
```

## Порядок роботи

```
.venv/Scripts/python.exe terrainlab/tools/beamng_extractor.py          # раз: 17 рівнів із рельєфом
.venv/Scripts/python.exe terrainlab/tools/terrain_analyzer.py --table  # knowledge/beamng_bands.json
.venv/Scripts/python.exe terrainlab/tools/road_profiles.py             # knowledge/beamng_road_profiles.json
.venv/Scripts/python.exe terrainlab/tools/dataset_downloader.py        # LiDAR-ділянки (мережа)
.venv/Scripts/python.exe terrainlab/tools/learn_profiles.py            # knowledge/profiles.json
.venv/Scripts/python.exe terrainlab/tools/compare.py vermont_farm      # out/terrainlab/compare/*.png
.venv/Scripts/python.exe terrainlab/tools/earthng_ground.py field --pack earthng_kyiv-oblast.zip --lat 50.87 --lon 30.73
```

У грі (одна сесія розробки, `earthng/dev/dev.py start`):

```
.venv/Scripts/python.exe terrainlab/tools/make_blocks.py vermont_farm --at 640 640   # до старту гри: матеріали рівня
.venv/Scripts/python.exe terrainlab/tools/ingame.py blocks vermont_farm               # кадри в out/terrainlab/ingame/
```

Матеріали рівня читаються на завантаженні рівня, тому перший `make_blocks.py` має відпрацювати до старту
сесії; нові `.ter` гра читає на льоту.

## Дані й ліцензії

| Набір | Джерело | Ліцензія | Де лежить |
| --- | --- | --- | --- |
| Стокові рівні BeamNG | встановлена гра, архіви `content/levels/*.zip` | власність BeamNG GmbH; лише локальний аналіз | `data/terrainlab/beamng/` (поза Git) |
| LiDAR 1 м | USGS 3DEP, сервіс The National Map | суспільне надбання (США) | `data/terrainlab/lidar/` (поза Git) |
| Земля EarthNG | наш генератор над паком | як у пака (OSM ODbL, висоти Terrarium) | `data/terrainlab/earthng/` (поза Git) |
| Бібліотека знань | похідні числа з наборів вище | наша | `terrainlab/knowledge/` (у Git) |

У `knowledge/` потрапляють лише статистики: амплітуди смуг у сантиметрах, медіанні профілі, площі класів.
Висот, шарів чи текстур стокових рівнів там немає. Блоки для гри посилаються на стокові текстури землі
шляхами VFS (`/levels/east_coast_usa/art/terrains/...`), як і решта EarthNG; у репозиторій і в ZIP вони не копіюються.

Групи ґрунту в `tools/export_lua.py` `GROUPS`: `grass`, `forest`, `rock`, `dirt`, `sand`, `mud` і шість природних
трав'яних регіонів (15.12) — `alp`, `upland`, `prairie`, `scrub`, `savanna`, `medit`. Ділянки кожної групи — у
`tools/dataset_downloader.py` `SITES`; модель із кроком грубшим за 1 м (менше 0.5 см на 2 м) позначається `coarse`
і в бібліотеку не йде. Яке місце світу бере яку групу, вирішує `terrain.lua` `M.regionOf` (клімат і висота над
межею лісу), див. AGENTS.md, «Мікрорельєф полонин за регіонами».

## У генераторі (1.12)

Перше, що перенесено з лабораторії в мод (усе за опціями, типово вимкнено):

- `mod/lua/ge/extensions/e2r/terrain.lua` — дрібний рельєф як функція світових координат (близнюк `lab/synth.py`,
  тримає разом `earthng/tests/test_terrain.py`); амплітуди — згенерований `terrain_lib.lua`.
- `test_world.py --terrain-detail` — текстура на квадратах блока землі, скельні шари на крутих схилах.
- `test_world.py --ground-physics` — блок землі стає поверхнею фізики, проксі ґратки — сітка під ним.

Сесія розробки з ними:

```
.venv/Scripts/python.exe terrainlab/tools/make_blocks.py vermont_farm --only-materials
.venv/Scripts/python.exe earthng/dev/dev.py start --place 50.87,30.73 --arg=--ground-physics --arg=--terrain-detail --arg=--near-m --arg=250
.venv/Scripts/python.exe terrainlab/tools/ingame.py ground field
```
