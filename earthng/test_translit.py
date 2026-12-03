"""translit.lua: Cyrillic names in Latin letters for the English UI."""
from pathlib import Path
import unittest

import lupa.luajit21 as lj

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'mod' / 'lua' / 'ge' / 'extensions' / 'e2r' / 'translit.lua'


def load():
    lua = lj.LuaRuntime()
    return lua.execute(SRC.read_text(encoding='utf8'))


class TranslitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.T = load()

    def latin(self, s, rule=None):
        return self.T.latin(s, rule) if rule else self.T.latin(s)

    def test_ukrainian_kmu_2010(self):
        # the resolution's own examples
        cases = {
            'Алушта': 'Alushta', 'Згорани': 'Zghorany', 'Розгон': 'Rozghon', 'Ґалаґан': 'Galagan',
            'Єнакієве': 'Yenakiieve', 'Гаєвич': 'Haievych', 'Їжакевич': 'Yizhakevych', 'Кадиївка': 'Kadyivka',
            'Йосипівка': 'Yosypivka', 'Стрий': 'Stryi', 'Юрій': 'Yurii', 'Корюківка': 'Koriukivka',
            'Яготин': 'Yahotyn', 'Костянтин': 'Kostiantyn', 'Знам\'янка': 'Znamianka', 'Щербухи': 'Shcherbukhy',
            'Вінниця': 'Vinnytsia', 'Київ': 'Kyiv', 'Білички': 'Bilychky', 'Харків': 'Kharkiv',
        }
        for uk, en in cases.items():
            self.assertEqual(self.latin(uk), en, uk)

    def test_words_capitals_and_the_rest(self):
        self.assertEqual(self.latin('вулиця Чорнобильська'), 'vulytsia Chornobylska')
        self.assertEqual(self.latin('ЩОРСА 12-А'), 'SHCHORSA 12-A')
        self.assertEqual(self.latin('Обʼєкт'), 'Obiekt')
        self.assertEqual(self.latin('McDonald\'s'), 'McDonald\'s')
        self.assertEqual(self.latin('АТБ-Маркет'), 'ATB-Market')
        self.assertEqual(self.latin('Ярмарок · 2'), 'Yarmarok · 2')

    def test_russian_by_its_letters(self):
        self.assertEqual(self.latin('Тверская улица'), 'Tverskaia ulytsa')  # no Russian-only letter: the Ukrainian rule
        self.assertEqual(self.latin('Тверская улица', 'ru'), 'Tverskaya ulitsa')
        self.assertEqual(self.latin('Мытищи'), 'Mytishchi')
        self.assertEqual(self.latin('Ельня, Подъём'), 'Yelnya, Podyom')

    def test_serbian_gaj_latin(self):
        # issue #48 (Niš): the Ukrainian rule wrote 'Trh kraља Aleksandra ujedynиteља'
        self.assertEqual(self.latin('Трг краља Александра Ујединитеља'), 'Trg kralja Aleksandra Ujedinitelja')
        self.assertEqual(self.latin('Ђорђа Станојевића'), 'Đorđa Stanojevića')
        self.assertEqual(self.latin('Џорџа Вашингтона'), 'Džordža Vašingtona')
        self.assertEqual(self.latin('ЉУБЉАНСКА'), 'LJUBLJANSKA')
        self.assertEqual(self.latin('Њујорк'), 'Njujork')
        # no Serbian-only letter: the country's rule (world.lua by signstyle.country)
        self.assertEqual(self.latin('Палилула', 'sr'), 'Palilula')
        self.assertEqual(self.latin('Ниш', 'sr'), 'Niš')
        try:
            self.T.rule = 'sr'
            self.assertEqual(self.latin('Палилула'), 'Palilula')
            self.assertEqual(self.latin('Булевар Немањића'), 'Bulevar Nemanjića')
            self.assertEqual(self.latin('Тверская улица'), 'Tverskaya ulitsa')     # not Serbian: я, й
        finally:
            self.T.rule = None

    def test_macedonian_and_bulgarian(self):
        self.assertEqual(self.latin('Ѓорче Петров'), 'Gjorche Petrov')
        self.assertEqual(self.latin('Ќерамидница', 'mk'), 'Kjeramidnica')
        self.assertEqual(self.latin('Скопје', 'mk'), 'Skopje')
        self.assertEqual(self.latin('София', 'bg'), 'Sofia')
        self.assertEqual(self.latin('Щип', 'bg'), 'Shtip')
        self.assertEqual(self.latin('Търново', 'bg'), 'Tarnovo')
        self.assertEqual(self.latin('България', 'bg'), 'Balgaria')            # the system's, not the exonym
        try:
            self.T.rule = 'mk'
            self.assertEqual(self.latin('Кюстендил'), 'Kyustendil')                # a neighbour's: Bulgarian
        finally:
            self.T.rule = None

    def test_no_cyrillic_is_left(self):
        for name in ('Қарағанды', 'Өлгий', 'Улаанбаатар', 'Ўзбекистон', 'Һ'):
            out = self.latin(name)
            self.assertFalse(any('Ѐ' <= ch <= 'ԯ' for ch in out), (name, out))
        self.assertEqual(self.latin('Қарағанды', 'ru'), 'Qaraghandy')

    def test_the_rule_of_a_country(self):
        self.assertEqual(self.T.ruleFor('serbia'), 'sr')
        self.assertEqual(self.T.ruleFor('user-area-7', 'RS'), 'sr')
        self.assertEqual(self.T.ruleFor('bulgaria'), 'bg')
        self.assertEqual(self.T.ruleFor('central-fed-district'), 'ru')
        self.assertIsNone(self.T.ruleFor('ukraine', 'UA'))
        styles = lj.LuaRuntime().execute((SRC.parent / 'signstyle.lua').read_text(encoding='utf8'))
        self.assertEqual(styles.country('area-nis', 43.321, 21.896), 'RS')    # Niš
        self.assertEqual(styles.country('area', 43.99, 22.88), 'BG')          # Vidin
        self.assertEqual(styles.country('area', 43.15, 22.58), 'RS')          # Pirot
        self.assertEqual(styles.country('area', 41.996, 21.43), 'MK')         # Skopje
        self.assertEqual(styles.country('area', 43.2, 27.9), 'BG')            # Varna, not Russia

    def test_show_prefers_the_english_name(self):
        self.assertEqual(self.T.show('Київ', 'Kyiv', 'en'), 'Kyiv')
        self.assertEqual(self.T.show('Боярка', '', 'en'), 'Boiarka')
        self.assertEqual(self.T.show('Боярка', None, 'uk'), 'Боярка')


if __name__ == '__main__':
    unittest.main()
