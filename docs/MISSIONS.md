# Jobs at the wheel

On an EarthNG level the atlas (**M**) has a **Missions** tab: driving jobs between real places
of the packs you have installed. A cinema, a hotel, a post office or a hospital in an offer is
the one on the map, with its own name. There is no money in free mode, so a job pays points,
kept per profile.

## Taking a job

The tab lists up to six offers round the car, at most two of each role. The chips above them
show one role only. Each offer has a title, what to do in a sentence, a hint, the distance and
time of its route, and its stops with the metres of each leg. The route of the offer you look
at is drawn on the atlas (its first leg solid, the later ones dashed, the stops numbered) and
the map fits it. Looking does not touch your GPS.

**Accept the job** puts the first leg on the GPS. If the route is not found, the GPS stays as it
was and the card says so. A route found from far back (150 m or more) is found again first.
While a job runs, the GPS belongs to it: a destination of your own waits until the job ends.

Offers are made again when you drive more than about 1.2 km from where they were made, and
after each job (**Next order**). **End the shift** clears them until you start again.

## Stops

Each stop is a zone round the end of its leg on the road (25–35 m by role). Stand in it under
0.25 m/s for 2 seconds of game time. The panel's banner says what to do there (pick up, deliver,
look at the sight) and fills as you wait.

These do not count:

- a paused game, the free camera or a replay;
- a reset, a teleport or another car: after one of these, drive 60 m before a zone counts (the
  banner says **Drive in yourself**).

The last stop ends the job with one summary: distance, time, points, the tip and the profile's
total, with **Next order** and **End the shift**. A strip over the panel shows the result for a
few seconds. **Cancel the job** in the tab ends it with no points and frees the GPS.

## Roles

| Role | From | To | Notes |
| --- | --- | --- | --- |
| Taxi | cinema, theatre, stadium, station, hotel, mall, restaurant, hospital, museum | hotel, station, mall, culture, cinema, theatre, restaurant, hospital, museum, motel | a smooth ride earns a tip |
| Courier | post office, parcel locker, mall, DIY store, shop | two drops: locker, post office, school, clinic, hotel, library, shop, cafe | the two drops in **either order**: the GPS then leads to the one left |
| Sightseeing | hotel, motel | two sights (museum, monument, gallery, viewpoint, castle, park…) and back | |
| Food delivery | restaurant, fast food, cafe | hotel, school, clinic, station, library, mall, hospital | a time limit; late is half the points |
| Ambulance | station, mall, park, sight, school, hotel | hospital or clinic | a time limit from the call |
| Patrol | station, school, mall | two checkpoints in their order | |

Points: a base, plus per kilometre driven, plus per stop past the second. The tip (taxi,
courier, sightseeing, food) needs a ride with no hard moment: no braking or swerving harder than
6.5 m/s² held for 0.3 s.

## For modders

`missions.lua` owns the GPS while a job runs (owner `mission` in `navigator.lua`). The world
(`world.lua`) gives it the car, the packs' point index, the coordinate transforms and what does
not count (free camera, replay), steps it while driving and stops it at the level's end and the
extension's unload. Offers come from the pack's `map/pois.tsv` and `poi_tags.tsv` through
`poiindex.lua` (`missionoffers.lua` picks them; the same seed gives the same offers). A route is
found whole with `navigator.preview` and cut into legs with `navigator.slice`. The totals are in
`settings/earthng-missions.json` in the game's user folder.

The `earthng` extension's `setDestination` and `clearDestination` (see [API.md](API.md)) return
`false` while a job holds the GPS.

Tests: `earthng/tests/test_missions.py`.
