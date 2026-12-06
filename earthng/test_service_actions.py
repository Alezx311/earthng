"""What a driver does at a mapped place (services.lua): the generator marks a tile's records with
the action their place offers, the card comes up when the car stands within reach and goes when it
drives off, a pump fills tanks and a charger batteries, and a repair leaves the tanks as they were."""
from pathlib import Path
import unittest

from lupa.luajit21 import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
LUA = ROOT / 'mod/lua/ge/extensions/e2r'

GAME = r'''
shown, closed, said, hooks, energy, teleports, partsOpened = {}, 0, {}, {}, {}, 0, 0
ui_missionInfo = {}
function ui_missionInfo.openActivityAcceptDialogue(list) ui_missionInfo.buttonsTable = list; shown[#shown + 1] = list end
function ui_missionInfo.closeDialogue() ui_missionInfo.buttonsTable = nil; closed = closed + 1 end
guihooks = {trigger = function(name, data) said[#said + 1] = data.msg end}
Engine = {Audio = {playOnce = function() end}}
tanks = {}
core_vehicleBridge = {}
function core_vehicleBridge.requestValue(veh, cb, what)
  local copy = {}
  for i, t in ipairs(tanks) do copy[i] = {name = t.name, energyType = t.energyType, storageType = t.storageType,
    maxEnergy = t.maxEnergy, currentEnergy = t.currentEnergy} end
  cb({copy})
end
function core_vehicleBridge.executeAction(veh, action, name, value)
  for _, t in ipairs(tanks) do if t.name == name then t.currentEnergy = value end end
end
vec3 = function(p) return p end
quatFromDir = function() return {} end
car = {getPosition = function() return {x = 0, y = 0, z = 0} end, getDirectionVector = function() return {} end,
  getDirectionVectorUp = function() return {} end, resetBrokenFlexMesh = function() end}
getPlayerVehicle = function() return car end
-- (a reset empties nothing and fills nothing in the game; this one fills, to show the restore)
spawn = {safeTeleport = function() teleports = teleports + 1; for _, t in ipairs(tanks) do t.currentEnergy = t.maxEnergy end end}
core_vehicles = {openPartsSelectorUI = function() partsOpened = partsOpened + 1 end}
'''


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.lua = lua = LuaRuntime(unpack_returned_tuples=True)
        lua.execute(GAME)
        lua.globals().source = (LUA / 'services.lua').read_text(encoding='utf8')
        self.s = lua.execute("return assert(loadstring(source, 'services'))()")
        self.t = self.s.new()
        self.events = []
        self.env = lua.table(
            L=lambda uk, en: en, name=lambda rec: rec.label, now=0, play=True,
            told=lambda event, rec, kind, action=None: self.events.append((event, kind, action)))
        self.tiles = lua.eval('''{a = {brandPOIs = {
          {id = 1, kind = 'fuel', x = 100, y = 0, brand = 'okko', service = 'fuel', label = 'OKKO'},
          {id = 2, kind = 'pin', cat = 'service_map', x = 300, y = 0, service = 'repair', label = 'Garage 5'},
          {id = 3, kind = 'pin', cat = 'service_map', x = 500, y = 0, service = 'charge'},
          {id = 4, kind = 'pin', cat = 'food', x = 110, y = 0, label = 'Cafe'}}}, b = {}}''')

    def step(self, x, speed, now):
        self.env.now = now
        return self.s.step(self.t, x, 0, speed, self.tiles, self.env)

    def test_the_card_comes_up_when_the_car_stands_and_goes_as_it_leaves(self):
        g = self.lua.globals()
        self.assertIsNone(self.step(0, 20, 0))
        self.assertEqual(self.step(90, 10, 1), 'fuel')              # within reach, still rolling: no card
        self.assertEqual(len(g.shown), 0)
        self.step(95, 0, 2)
        self.assertEqual(len(g.shown), 0)                           # (the game's own prompts close first)
        self.step(95, 0, 2.5)
        self.assertEqual(len(g.shown), 1)
        card = g.shown[1]
        self.assertEqual(card[1].heading, 'OKKO')
        self.assertEqual(card[1].buttonLabel, 'Fill the tank')
        self.step(95, 0, 3)
        self.assertEqual(len(g.shown), 1)                           # once, not every step
        g.ui_missionInfo.buttonsTable = None                        # the game closed it as the car moved off
        self.step(96, 3, 4)
        self.step(200, 15, 6)
        self.assertEqual(self.events, [('entered', 'fuel', None), ('left', 'fuel', None)])
        self.assertEqual(g.closed, 0)

    def test_a_closed_card_stays_away_until_the_car_moves(self):
        g = self.lua.globals()
        self.step(95, 0, 0)
        self.step(95, 0, 1)
        self.assertEqual(len(g.shown), 1)
        g.ui_missionInfo.closeDialogue()                            # the card's own Close
        self.step(95, 0, 2)
        self.step(95, 0, 3)
        self.assertEqual(len(g.shown), 1)
        self.step(96, 2, 4)                                         # rolls on a little and stops again
        self.step(97, 0, 5)
        self.step(97, 0, 6)
        self.assertEqual(len(g.shown), 2)
        # a menu over the game takes the card away and gives it back
        self.env.play = False
        g.ui_missionInfo.closeDialogue()
        self.step(97, 0, 7)
        self.env.play = True
        self.step(97, 0, 8)
        self.assertEqual(len(g.shown), 3)

    def test_a_jolt_between_two_steps_does_not_read_as_the_drivers_close(self):
        g = self.lua.globals()
        self.step(95, 0, 0)
        self.step(95, 0, 1)
        self.assertEqual(len(g.shown), 1)
        g.ui_missionInfo.closeDialogue()                            # the game: the car passed 3 km/h
        self.env.peak = 2.0
        self.step(95, 0, 1.25)                                      # ... and stands again by the step
        self.env.peak = 0
        self.step(95, 0, 2)
        self.assertEqual(len(g.shown), 2)

    def test_another_prompt_is_left_alone(self):
        g = self.lua.globals()
        theirs = self.lua.table()
        g.ui_missionInfo.buttonsTable = theirs
        self.step(95, 0, 0)
        self.step(95, 0, 1)
        self.assertEqual(len(g.shown), 0)
        self.step(200, 15, 2)
        self.assertTrue(self.lua.eval('function(a, b) return a == b end')(g.ui_missionInfo.buttonsTable, theirs))
        self.assertEqual(g.closed, 0)

    def test_the_option_and_a_menu_keep_the_card_away(self):
        g = self.lua.globals()
        self.env.play = False
        self.step(95, 0, 0)
        self.step(95, 0, 1)
        self.assertEqual(len(g.shown), 0)
        self.env.play = True
        self.step(95, 0, 2)
        self.assertEqual(len(g.shown), 1)
        self.env.off = True
        self.assertIsNone(self.step(95, 0, 3))
        self.assertEqual(g.closed, 1)
        self.assertIsNone(g.ui_missionInfo.buttonsTable)

    def test_a_pump_fills_tanks_and_a_charger_batteries(self):
        g = self.lua.globals()
        g.tanks = self.lua.eval('''{
          {name = 'mainTank', energyType = 'gasoline', maxEnergy = 100, currentEnergy = 10},
          {name = 'battery', energyType = 'electricEnergy', maxEnergy = 50, currentEnergy = 5},
          {name = 'n2o', energyType = 'n2o', maxEnergy = 9, currentEnergy = 1}}''')
        self.step(95, 0, 0)
        self.step(95, 0, 1)
        g.shown[1][1].buttonFun()
        self.assertEqual([t.currentEnergy for t in g.tanks.values()], [100, 5, 1])
        self.assertEqual(list(g.said.values()), ['The tank is full'])
        self.assertIn(('used', 'fuel', 'fuel'), self.events)
        self.step(495, 0, 5)
        self.step(495, 0, 6)
        self.assertEqual(g.shown[2][1].buttonLabel, 'Charge')
        g.shown[2][1].buttonFun()
        self.assertEqual([t.currentEnergy for t in g.tanks.values()], [100, 50, 1])

    def test_a_pump_tells_an_electric_car_to_find_a_charger(self):
        g = self.lua.globals()
        g.tanks = self.lua.eval("{{name = 'battery', energyType = 'electricEnergy', maxEnergy = 50, currentEnergy = 5}}")
        self.step(95, 0, 0)
        self.step(95, 0, 1)
        g.shown[1][1].buttonFun()
        self.assertEqual(g.tanks[1].currentEnergy, 5)
        self.assertIn('charging station', list(g.said.values())[0])

    def test_a_repair_keeps_what_is_in_the_tanks(self):
        g = self.lua.globals()
        g.tanks = self.lua.eval("{{name = 'mainTank', energyType = 'gasoline', maxEnergy = 100, currentEnergy = 37}}")
        self.step(295, 0, 0)
        self.step(295, 0, 1)
        card = g.shown[1]
        self.assertEqual([e.buttonLabel for e in card.values()], ['Repair the car', 'Parts, tuning, paint'])
        self.assertEqual(card[1].heading, 'Garage 5')
        card[1].buttonFun()
        self.assertEqual(g.teleports, 1)
        self.assertEqual(g.tanks[1].currentEnergy, 37)
        card[2].buttonFun()
        self.assertEqual(g.partsOpened, 1)
        self.assertIn(('used', 'repair', 'parts'), self.events)

    def test_the_english_card_has_no_cyrillic(self):
        for kind in ('fuel', 'charge', 'repair'):
            rec = self.lua.eval("{x = 0, y = 0}")
            for entry in self.s.entries(rec, kind, self.env).values():
                text = entry.heading + entry.buttonLabel + ''.join(entry.preheadings.values())
                self.assertFalse(any('Ѐ' <= c <= 'ӿ' for c in text), text)

    def test_the_generator_marks_what_a_place_offers(self):
        import test_generator
        h = test_generator.GeneratorTests()
        h.lua = LuaRuntime(unpack_returned_tuples=True)
        h.generator = h.lua.execute((LUA / 'generator.lua').read_text(encoding='utf8'))
        of = h.lua.eval('function(g, t) return g.serviceOf(t) end')
        g = h.generator
        if g.serviceOf is None:
            self.skipTest('generator does not export serviceOf')
        self.assertEqual(of(g, h.lua.table(amenity='fuel')), 'fuel')
        self.assertEqual(of(g, h.lua.table(amenity='charging_station')), 'charge')
        self.assertEqual(of(g, h.lua.table(shop='car_repair')), 'repair')
        self.assertEqual(of(g, h.lua.table(shop='tyres')), 'repair')
        self.assertIsNone(of(g, h.lua.table(shop='bakery')))

    # --- the yard of a car repair (generator.lua BLD.serviceYard) -----------------------------
    def yard(self, **extra):
        lua = LuaRuntime(unpack_returned_tuples=True)
        g = lua.execute((LUA / 'generator.lua').read_text(encoding='utf8'))

        def table(value):
            if isinstance(value, dict):
                return lua.table_from({k: table(v) for k, v in value.items()})
            if isinstance(value, list):
                return lua.table_from([table(v) for v in value])
            return value
        street = {'id': 'street', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'},
                  'points': [[0, 90, 0], [400, 90, 0]]}
        shop = {'id': 'shop', 'tags': {'building': 'yes'}, 'rings': [[[40, 60, 0], [70, 60, 0], [70, 80, 0], [40, 80, 0]]]}

        def pin(ident, x, y, **tags):
            return {'id': ident, 'kind': 'pin', 'pos': [x, y, 0], 'tags': {'e2r_cat': 'service_map', **tags}}
        points = [pin('inside', 55, 70, shop='car_repair', name='Garage 5'), pin('bare', 200, 60, shop='tyres'),
                  pin('bank', 300, 70, amenity='bank'), pin('pump', 350, 70, amenity='fuel')]
        report = lua.table()
        options = {'terrainStep': 100, 'maxTrees': 0, 'relief': False, 'serviceReport': report, **extra}
        scene = g.build(table([{'roads': [street], 'buildings': [shop], 'points': points}]), 0, 0, table(options))[1]
        props = [i for i in scene['items'].values() if i.kind == 'static' and i.streetKind == 'pin'
                 and ('garage_and_dealership' in i.shape or 'italy_bld_garage' in i.shape)]
        return scene, props, report

    def test_a_car_repair_has_its_yard(self):
        scene, props, report = self.yard()
        self.assertEqual(report.yards, 2)
        self.assertEqual(report.garages, 1)
        by_wall = [i for i in props if 40 < i.pos[1] < 70 and 'italy_bld' not in i.shape]
        # the building's things stand by the wall that looks at the street (y = 80), off the road
        self.assertGreaterEqual(len(by_wall), 2)
        for item in by_wall:
            self.assertTrue(80.3 < item.pos[2] < 82.5, tuple(item.pos.values()))
            self.assertEqual(item.collision, 'Collision Mesh')
        garages = [i for i in props if 'italy_bld_garage' in i.shape]
        self.assertEqual(len(garages), 1)
        # the bare point has the game's own garage, clear of the carriageway (y 86..94)
        self.assertTrue(180 < garages[0].pos[1] < 220 and garages[0].pos[2] < 80, tuple(garages[0].pos.values()))
        # what a place offers is on its record
        services = {r.id: r.service for r in scene.brandPOIs.values()}
        self.assertEqual(services, {'inside': 'repair', 'bare': 'repair', 'bank': None, 'pump': 'fuel'})

    def test_the_yard_can_be_switched_off(self):
        _, props, report = self.yard(serviceYards=False)
        self.assertEqual(props, [])
        self.assertIsNone(report.yards)


if __name__ == '__main__':
    unittest.main()
