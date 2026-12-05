"""The world tour: a straight road on an island of its own north of the proving ground, a city of
the world every 100 m (5.12, the user: show in 1.2 how far the regions differ now, and keep one
road to test them on later).

    python earthng/proving_ground.py --plan     # the tour is part of the plan: plan.png, tiles.json

The road runs west to east along y = TOUR['y'] of the pack's frame. Stop k holds x in
[x0 + 100 k, x0 + 100 k + 100): its own buildings by the kind of town the city is known for
(FORMS), its name on a town sign at each end and on a place point, and, in the pack's manifest
(catalogue()), the city's latitude, longitude, country and look block. The game builds every point
of a stop as if it stood in that city (mod/lua/ge/extensions/e2r/tour.lua): climate, ground,
trees and grass by the city's place, houses, walls and roofs by its region and country.

The stops follow a journey round the planet: Ukraine, Europe, the North Atlantic, North and South
America, the Pacific, Oceania, South-East and East Asia, Central and South Asia, the Middle East and
Africa. A stop's landmark is named for the day it is built; none stands yet.
"""
import math
import random
import zlib

from proving_ground import TILE, TOUR, tags

# --- the stops -----------------------------------------------------------------------------------
# (id, Ukrainian, English, lat, lon, country (a pack id the planet's rules know), look block,
#  form, ISO country, landmark)
STOPS = (
    # Ukraine, east to west
    ('kharkiv', 'Харків', 'Kharkiv', 49.99, 36.23, 'ukraine', 'postsoviet', 'panel', 'UA', 'Derzhprom'),
    ('dykanka', 'Диканька', 'Dykanka', 49.82, 34.53, 'ukraine', 'postsoviet', 'village', 'UA', ''),
    ('kyiv', 'Київ', 'Kyiv', 50.45, 30.52, 'ukraine', 'postsoviet', 'midrise', 'UA', 'Motherland Monument'),
    ('odesa', 'Одеса', 'Odesa', 46.48, 30.73, 'ukraine', 'postsoviet', 'oldtown', 'UA', 'Potemkin Stairs'),
    ('yaremche', 'Яремче', 'Yaremche', 48.45, 24.55, 'ukraine', 'postsoviet', 'wooden', 'UA', ''),
    ('lviv', 'Львів', 'Lviv', 49.84, 24.03, 'ukraine', 'postsoviet', 'oldtown', 'UA', 'Lviv Opera'),
    ('uzhhorod', 'Ужгород', 'Uzhhorod', 48.62, 22.29, 'ukraine', 'postsoviet', 'suburb', 'UA', 'Uzhhorod Castle'),
    # Central Europe and the Baltic
    ('krakow', 'Краків', 'Kraków', 50.06, 19.94, 'poland', 'central', 'oldtown', 'PL', 'Wawel Castle'),
    ('warsaw', 'Варшава', 'Warsaw', 52.23, 21.01, 'poland', 'central', 'towers', 'PL', 'Palace of Culture and Science'),
    ('vilnius', 'Вільнюс', 'Vilnius', 54.69, 25.28, 'lithuania', 'postsoviet', 'oldtown', 'LT', 'Gediminas Tower'),
    ('riga', 'Рига', 'Riga', 56.95, 24.11, 'latvia', 'postsoviet', 'oldtown', 'LV', 'House of the Blackheads'),
    ('tallinn', 'Таллінн', 'Tallinn', 59.44, 24.75, 'estonia', 'postsoviet', 'oldtown', 'EE', 'Toompea'),
    # the Nordic countries
    ('helsinki', 'Гельсінкі', 'Helsinki', 60.17, 24.94, 'finland', 'nordic', 'midrise', 'FI', 'Helsinki Cathedral'),
    ('rovaniemi', 'Рованіемі', 'Rovaniemi', 66.50, 25.73, 'finland', 'nordic', 'wooden', 'FI', 'Arctic Circle'),
    ('kiruna', 'Кіруна', 'Kiruna', 67.86, 20.23, 'sweden', 'nordic', 'wooden', 'SE', 'Kiruna Church'),
    ('tromso', 'Тромсе', 'Tromsø', 69.65, 18.96, 'norway', 'nordic', 'wooden', 'NO', 'Arctic Cathedral'),
    ('reine', 'Рейне', 'Reine', 67.93, 13.09, 'norway', 'nordic', 'hamlet', 'NO', 'Lofoten'),
    ('bergen', 'Берген', 'Bergen', 60.39, 5.32, 'norway', 'nordic', 'wooden', 'NO', 'Bryggen'),
    ('oslo', 'Осло', 'Oslo', 59.91, 10.75, 'norway', 'nordic', 'midrise', 'NO', 'Oslo Opera House'),
    ('stockholm', 'Стокгольм', 'Stockholm', 59.33, 18.07, 'sweden', 'nordic', 'oldtown', 'SE', 'Gamla stan'),
    ('copenhagen', 'Копенгаген', 'Copenhagen', 55.68, 12.57, 'denmark', 'nordic', 'oldtown', 'DK', 'Nyhavn'),
    # Germany, the Alps, the Danube, the Balkans
    ('hamburg', 'Гамбург', 'Hamburg', 53.55, 9.99, 'germany', 'western', 'midrise', 'DE', 'Elbphilharmonie'),
    ('berlin', 'Берлін', 'Berlin', 52.52, 13.40, 'germany', 'western', 'midrise', 'DE', 'Brandenburg Gate'),
    ('prague', 'Прага', 'Prague', 50.09, 14.42, 'czech-republic', 'central', 'oldtown', 'CZ', 'Charles Bridge'),
    ('vienna', 'Відень', 'Vienna', 48.21, 16.37, 'austria', 'western', 'midrise', 'AT', 'St. Stephen’s Cathedral'),
    ('hallstatt', 'Гальштат', 'Hallstatt', 47.56, 13.65, 'austria', 'western', 'village', 'AT', ''),
    ('budapest', 'Будапешт', 'Budapest', 47.50, 19.04, 'hungary', 'central', 'midrise', 'HU', 'Hungarian Parliament'),
    ('belgrade', 'Белград', 'Belgrade', 44.79, 20.45, 'serbia', 'central', 'panel', 'RS', 'Belgrade Fortress'),
    ('bucharest', 'Бухарест', 'Bucharest', 44.43, 26.10, 'romania', 'postsoviet', 'panel', 'RO', 'Palace of the Parliament'),
    ('brasov', 'Брашов', 'Brașov', 45.66, 25.61, 'romania', 'postsoviet', 'oldtown', 'RO', 'Black Church'),
    ('sofia', 'Софія', 'Sofia', 42.70, 23.32, 'bulgaria', 'postsoviet', 'panel', 'BG', 'Alexander Nevsky Cathedral'),
    ('dubrovnik', 'Дубровник', 'Dubrovnik', 42.65, 18.09, 'croatia', 'central', 'oldtown', 'HR', 'Walls of Dubrovnik'),
    # the Mediterranean
    ('athens', 'Афіни', 'Athens', 37.98, 23.73, 'greece', 'mediterranean', 'midrise', 'GR', 'Acropolis'),
    ('oia', 'Ія', 'Oia', 36.46, 25.38, 'greece', 'mediterranean', 'flat', 'GR', ''),
    ('valletta', 'Валлетта', 'Valletta', 35.90, 14.51, 'malta', 'mediterranean', 'oldtown', 'MT', ''),
    ('naples', 'Неаполь', 'Naples', 40.85, 14.27, 'italy', 'mediterranean', 'midrise', 'IT', 'Vesuvius'),
    ('rome', 'Рим', 'Rome', 41.90, 12.50, 'italy', 'mediterranean', 'oldtown', 'IT', 'Colosseum'),
    ('florence', 'Флоренція', 'Florence', 43.77, 11.26, 'italy', 'mediterranean', 'oldtown', 'IT', 'Florence Cathedral'),
    ('venice', 'Венеція', 'Venice', 45.44, 12.34, 'italy', 'mediterranean', 'oldtown', 'IT', 'St Mark’s Basilica'),
    ('milan', 'Мілан', 'Milan', 45.46, 9.19, 'italy', 'mediterranean', 'towers', 'IT', 'Milan Cathedral'),
    ('zermatt', 'Церматт', 'Zermatt', 46.02, 7.75, 'switzerland', 'western', 'wooden', 'CH', 'Matterhorn'),
    ('zurich', 'Цюрих', 'Zürich', 47.37, 8.54, 'switzerland', 'western', 'midrise', 'CH', ''),
    ('monaco', 'Монако', 'Monaco', 43.74, 7.42, 'monaco', 'western', 'towers', 'MC', 'Monte Carlo Casino'),
    ('nice', 'Ніцца', 'Nice', 43.70, 7.27, 'france', 'western', 'midrise', 'FR', 'Promenade des Anglais'),
    ('barcelona', 'Барселона', 'Barcelona', 41.39, 2.17, 'spain', 'mediterranean', 'midrise', 'ES', 'Sagrada Família'),
    ('madrid', 'Мадрид', 'Madrid', 40.42, -3.70, 'spain', 'mediterranean', 'midrise', 'ES', 'Royal Palace of Madrid'),
    ('seville', 'Севілья', 'Seville', 37.39, -5.98, 'spain', 'mediterranean', 'oldtown', 'ES', 'Giralda'),
    ('lisbon', 'Лісабон', 'Lisbon', 38.72, -9.14, 'portugal', 'mediterranean', 'oldtown', 'PT', 'Belém Tower'),
    ('porto', 'Порту', 'Porto', 41.15, -8.61, 'portugal', 'mediterranean', 'oldtown', 'PT', 'Dom Luís I Bridge'),
    # France, the Low Countries, the British Isles
    ('gordes', 'Горд', 'Gordes', 43.91, 5.20, 'france', 'western', 'village', 'FR', ''),
    ('lyon', 'Ліон', 'Lyon', 45.76, 4.84, 'france', 'western', 'midrise', 'FR', ''),
    ('paris', 'Париж', 'Paris', 48.86, 2.35, 'france', 'western', 'midrise', 'FR', 'Eiffel Tower'),
    ('bruges', 'Брюгге', 'Bruges', 51.21, 3.22, 'belgium', 'western', 'oldtown', 'BE', 'Belfry of Bruges'),
    ('amsterdam', 'Амстердам', 'Amsterdam', 52.37, 4.90, 'netherlands', 'western', 'oldtown', 'NL', 'Rijksmuseum'),
    ('rotterdam', 'Роттердам', 'Rotterdam', 51.92, 4.48, 'netherlands', 'western', 'towers', 'NL', 'Erasmus Bridge'),
    ('london', 'Лондон', 'London', 51.51, -0.13, 'united-kingdom', 'british', 'oldtown', 'GB', 'Big Ben'),
    ('bibury', 'Байбері', 'Bibury', 51.76, -1.83, 'united-kingdom', 'british', 'village', 'GB', 'Arlington Row'),
    ('edinburgh', 'Единбург', 'Edinburgh', 55.95, -3.19, 'scotland', 'british', 'oldtown', 'GB', 'Edinburgh Castle'),
    ('dublin', 'Дублін', 'Dublin', 53.35, -6.26, 'ireland', 'british', 'oldtown', 'IE', 'Ha’penny Bridge'),
    ('galway', 'Голвей', 'Galway', 53.27, -9.05, 'ireland', 'british', 'suburb', 'IE', ''),
    # the North Atlantic
    ('reykjavik', 'Рейк’явік', 'Reykjavík', 64.15, -21.94, 'iceland', 'nordic', 'wooden', 'IS', 'Hallgrímskirkja'),
    ('vik', 'Вік', 'Vík', 63.42, -19.01, 'iceland', 'nordic', 'hamlet', 'IS', 'Reynisfjara'),
    ('nuuk', 'Нуук', 'Nuuk', 64.18, -51.72, 'greenland', 'nordic', 'wooden', 'GL', ''),
    # North America
    ('iqaluit', 'Ікалуїт', 'Iqaluit', 63.75, -68.52, 'canada', 'north-america', 'hamlet', 'CA', ''),
    ('quebec', 'Квебек', 'Quebec City', 46.81, -71.21, 'canada', 'north-america', 'oldtown', 'CA', 'Château Frontenac'),
    ('montreal', 'Монреаль', 'Montreal', 45.50, -73.57, 'canada', 'north-america', 'midrise', 'CA', ''),
    ('toronto', 'Торонто', 'Toronto', 43.65, -79.38, 'canada', 'north-america', 'towers', 'CA', 'CN Tower'),
    ('boston', 'Бостон', 'Boston', 42.36, -71.06, 'us', 'north-america', 'oldtown', 'US', ''),
    ('new-york', 'Нью-Йорк', 'New York', 40.71, -74.01, 'us', 'north-america', 'towers', 'US', 'Empire State Building'),
    ('washington', 'Вашингтон', 'Washington', 38.90, -77.04, 'us', 'north-america', 'midrise', 'US', 'United States Capitol'),
    ('miami', 'Маямі', 'Miami', 25.76, -80.19, 'us', 'north-america', 'towers', 'US', ''),
    ('new-orleans', 'Новий Орлеан', 'New Orleans', 29.95, -90.07, 'us', 'north-america', 'oldtown', 'US', 'French Quarter'),
    ('atlanta', 'Атланта', 'Atlanta', 33.75, -84.39, 'us', 'north-america', 'suburb', 'US', ''),
    ('chicago', 'Чикаго', 'Chicago', 41.88, -87.63, 'us', 'north-america', 'towers', 'US', 'Willis Tower'),
    ('dodge-city', 'Додж-Сіті', 'Dodge City', 37.75, -100.02, 'us', 'north-america', 'village', 'US', ''),
    ('denver', 'Денвер', 'Denver', 39.74, -104.99, 'us', 'north-america', 'suburb', 'US', ''),
    ('aspen', 'Аспен', 'Aspen', 39.19, -106.82, 'us', 'north-america', 'wooden', 'US', ''),
    ('houston', 'Х’юстон', 'Houston', 29.76, -95.37, 'us', 'north-america', 'suburb', 'US', ''),
    ('santa-fe', 'Санта-Фе', 'Santa Fe', 35.69, -105.94, 'us', 'north-america', 'flat', 'US', ''),
    ('phoenix', 'Фінікс', 'Phoenix', 33.45, -112.07, 'us', 'north-america', 'suburb', 'US', ''),
    ('las-vegas', 'Лас-Вегас', 'Las Vegas', 36.17, -115.14, 'us', 'north-america', 'towers', 'US', 'Las Vegas Strip'),
    ('kayenta', 'Каєнта', 'Kayenta', 36.73, -110.25, 'us', 'north-america', 'hamlet', 'US', 'Monument Valley'),
    ('los-angeles', 'Лос-Анджелес', 'Los Angeles', 34.05, -118.24, 'us', 'north-america', 'suburb', 'US', 'Hollywood Sign'),
    ('san-francisco', 'Сан-Франциско', 'San Francisco', 37.77, -122.42, 'us', 'north-america', 'oldtown', 'US', 'Golden Gate Bridge'),
    ('seattle', 'Сієтл', 'Seattle', 47.61, -122.33, 'us', 'north-america', 'towers', 'US', 'Space Needle'),
    ('vancouver', 'Ванкувер', 'Vancouver', 49.28, -123.12, 'canada', 'north-america', 'towers', 'CA', ''),
    ('anchorage', 'Анкоридж', 'Anchorage', 61.22, -149.90, 'us', 'north-america', 'suburb', 'US', ''),
    ('utqiagvik', 'Уткіагвік', 'Utqiaġvik', 71.29, -156.79, 'us', 'north-america', 'hamlet', 'US', ''),
    ('honolulu', 'Гонолулу', 'Honolulu', 21.31, -157.86, 'us', 'north-america', 'towers', 'US', 'Diamond Head'),
    # Latin America
    ('mexico-city', 'Мехіко', 'Mexico City', 19.43, -99.13, 'mexico', 'latin', 'midrise', 'MX', 'Palacio de Bellas Artes'),
    ('oaxaca', 'Оахака', 'Oaxaca', 17.06, -96.73, 'mexico', 'latin', 'flat', 'MX', ''),
    ('cancun', 'Канкун', 'Cancún', 21.16, -86.85, 'mexico', 'latin', 'midrise', 'MX', ''),
    ('antigua', 'Антигуа-Гватемала', 'Antigua Guatemala', 14.56, -90.73, 'central-america', 'latin', 'flat', 'GT', 'Santa Catalina Arch'),
    ('havana', 'Гавана', 'Havana', 23.11, -82.37, 'central-america', 'latin', 'oldtown', 'CU', 'El Capitolio'),
    ('panama', 'Панама', 'Panama City', 8.98, -79.52, 'central-america', 'latin', 'towers', 'PA', ''),
    ('cartagena', 'Картахена', 'Cartagena', 10.39, -75.48, 'south-america', 'latin', 'oldtown', 'CO', ''),
    ('medellin', 'Медельїн', 'Medellín', 6.24, -75.58, 'south-america', 'latin', 'flat', 'CO', ''),
    ('bogota', 'Богота', 'Bogotá', 4.71, -74.07, 'south-america', 'latin', 'midrise', 'CO', ''),
    ('quito', 'Кіто', 'Quito', -0.18, -78.47, 'south-america', 'latin', 'flat', 'EC', ''),
    ('lima', 'Ліма', 'Lima', -12.05, -77.04, 'south-america', 'latin', 'flat', 'PE', ''),
    ('cusco', 'Куско', 'Cusco', -13.53, -71.97, 'south-america', 'latin', 'oldtown', 'PE', 'Machu Picchu'),
    ('la-paz', 'Ла-Пас', 'La Paz', -16.50, -68.15, 'south-america', 'latin', 'flat', 'BO', ''),
    ('uyuni', 'Уюні', 'Uyuni', -20.46, -66.83, 'south-america', 'latin', 'hamlet', 'BO', 'Salar de Uyuni'),
    ('manaus', 'Манаус', 'Manaus', -3.12, -60.02, 'brazil', 'latin', 'flat', 'BR', 'Teatro Amazonas'),
    ('salvador', 'Салвадор', 'Salvador', -12.97, -38.50, 'brazil', 'latin', 'oldtown', 'BR', 'Pelourinho'),
    ('brasilia', 'Бразиліа', 'Brasília', -15.79, -47.88, 'brazil', 'latin', 'panel', 'BR', 'Cathedral of Brasília'),
    ('rio', 'Ріо-де-Жанейро', 'Rio de Janeiro', -22.91, -43.17, 'brazil', 'latin', 'midrise', 'BR', 'Christ the Redeemer'),
    ('sao-paulo', 'Сан-Паулу', 'São Paulo', -23.55, -46.63, 'brazil', 'latin', 'towers', 'BR', ''),
    ('buenos-aires', 'Буенос-Айрес', 'Buenos Aires', -34.60, -58.38, 'argentina', 'latin', 'midrise', 'AR', 'Obelisco'),
    ('mendoza', 'Мендоса', 'Mendoza', -32.89, -68.83, 'argentina', 'latin', 'suburb', 'AR', 'Aconcagua'),
    ('santiago', 'Сантьяго', 'Santiago', -33.45, -70.67, 'chile', 'latin', 'towers', 'CL', ''),
    ('valparaiso', 'Вальпараїсо', 'Valparaíso', -33.05, -71.62, 'chile', 'latin', 'wooden', 'CL', ''),
    ('atacama', 'Сан-Педро-де-Атакама', 'San Pedro de Atacama', -22.91, -68.20, 'chile', 'latin', 'hamlet', 'CL', ''),
    ('ushuaia', 'Ушуая', 'Ushuaia', -54.80, -68.30, 'argentina', 'latin', 'wooden', 'AR', ''),
    ('hanga-roa', 'Анга-Роа', 'Hanga Roa', -27.15, -109.43, 'chile', 'latin', 'hamlet', 'CL', 'Moai'),
    # the Pacific and Oceania
    ('papeete', 'Папеете', 'Papeete', -17.54, -149.57, 'australia-oceania', 'oceania', 'village', 'PF', ''),
    ('suva', 'Сува', 'Suva', -18.14, 178.44, 'australia-oceania', 'oceania', 'flat', 'FJ', ''),
    ('auckland', 'Окленд', 'Auckland', -36.85, 174.76, 'new-zealand', 'oceania', 'suburb', 'NZ', 'Sky Tower'),
    ('queenstown', 'Квінстаун', 'Queenstown', -45.03, 168.66, 'new-zealand', 'oceania', 'wooden', 'NZ', ''),
    ('hobart', 'Гобарт', 'Hobart', -42.88, 147.33, 'australia', 'oceania', 'suburb', 'AU', ''),
    ('melbourne', 'Мельбурн', 'Melbourne', -37.81, 144.96, 'australia', 'oceania', 'towers', 'AU', ''),
    ('sydney', 'Сідней', 'Sydney', -33.87, 151.21, 'australia', 'oceania', 'towers', 'AU', 'Sydney Opera House'),
    ('cairns', 'Кернс', 'Cairns', -16.92, 145.77, 'australia', 'oceania', 'suburb', 'AU', 'Great Barrier Reef'),
    ('alice-springs', 'Аліс-Спрінгс', 'Alice Springs', -23.70, 133.88, 'australia', 'oceania', 'hamlet', 'AU', 'Uluru'),
    ('perth', 'Перт', 'Perth', -31.95, 115.86, 'australia', 'oceania', 'suburb', 'AU', ''),
    ('darwin', 'Дарвін', 'Darwin', -12.46, 130.84, 'australia', 'oceania', 'suburb', 'AU', ''),
    # South-East Asia
    ('ubud', 'Убуд', 'Ubud', -8.51, 115.26, 'indonesia', 'southeast-asia', 'village', 'ID', ''),
    ('jakarta', 'Джакарта', 'Jakarta', -6.21, 106.85, 'indonesia', 'southeast-asia', 'towers', 'ID', ''),
    ('singapore', 'Сінгапур', 'Singapore', 1.29, 103.85, 'malaysia-singapore-brunei', 'southeast-asia', 'towers', 'SG', 'Marina Bay Sands'),
    ('kuala-lumpur', 'Куала-Лумпур', 'Kuala Lumpur', 3.16, 101.71, 'malaysia-singapore-brunei', 'southeast-asia', 'towers', 'MY', 'Petronas Towers'),
    ('george-town', 'Джорджтаун', 'George Town', 5.41, 100.33, 'malaysia-singapore-brunei', 'southeast-asia', 'shophouse', 'MY', ''),
    ('phuket', 'Пхукет', 'Phuket', 7.88, 98.39, 'thailand', 'southeast-asia', 'shophouse', 'TH', ''),
    ('yangon', 'Янгон', 'Yangon', 16.84, 96.17, 'myanmar', 'southeast-asia', 'midrise', 'MM', 'Shwedagon Pagoda'),
    ('bagan', 'Баган', 'Bagan', 21.17, 94.86, 'myanmar', 'southeast-asia', 'hamlet', 'MM', ''),
    ('chiang-mai', 'Чіангмай', 'Chiang Mai', 18.79, 98.99, 'thailand', 'southeast-asia', 'flat', 'TH', ''),
    ('bangkok', 'Бангкок', 'Bangkok', 13.76, 100.50, 'thailand', 'southeast-asia', 'shophouse', 'TH', 'Wat Arun'),
    ('siem-reap', 'Сієм-Ріп', 'Siem Reap', 13.36, 103.86, 'cambodia', 'southeast-asia', 'village', 'KH', 'Angkor Wat'),
    ('ho-chi-minh', 'Хошимін', 'Ho Chi Minh City', 10.82, 106.63, 'vietnam', 'southeast-asia', 'midrise', 'VN', ''),
    ('luang-prabang', 'Луангпхабанг', 'Luang Prabang', 19.89, 102.13, 'laos', 'southeast-asia', 'village', 'LA', ''),
    ('hanoi', 'Ханой', 'Hanoi', 21.03, 105.85, 'vietnam', 'southeast-asia', 'shophouse', 'VN', ''),
    ('manila', 'Маніла', 'Manila', 14.60, 120.98, 'philippines', 'southeast-asia', 'midrise', 'PH', ''),
    # East Asia
    ('hong-kong', 'Гонконг', 'Hong Kong', 22.30, 114.17, 'china', 'east-asia', 'towers', 'HK', 'Victoria Harbour'),
    ('taipei', 'Тайбей', 'Taipei', 25.03, 121.57, 'taiwan', 'east-asia', 'shophouse', 'TW', 'Taipei 101'),
    ('yangshuo', 'Яншо', 'Yangshuo', 24.78, 110.49, 'china', 'east-asia', 'village', 'CN', 'Li River'),
    ('chongqing', 'Чунцін', 'Chongqing', 29.56, 106.55, 'china', 'east-asia', 'towers', 'CN', ''),
    ('shanghai', 'Шанхай', 'Shanghai', 31.23, 121.47, 'china', 'east-asia', 'towers', 'CN', 'Oriental Pearl Tower'),
    ('seoul', 'Сеул', 'Seoul', 37.57, 126.98, 'south-korea', 'east-asia', 'panel', 'KR', 'Gyeongbokgung'),
    ('kyoto', 'Кіото', 'Kyoto', 35.01, 135.77, 'japan', 'east-asia', 'oldtown', 'JP', 'Fushimi Inari'),
    ('osaka', 'Осака', 'Osaka', 34.69, 135.50, 'japan', 'east-asia', 'midrise', 'JP', 'Osaka Castle'),
    ('tokyo', 'Токіо', 'Tokyo', 35.68, 139.69, 'japan', 'east-asia', 'towers', 'JP', 'Tokyo Tower'),
    ('shirakawa-go', 'Сіракава-ґо', 'Shirakawa-go', 36.26, 136.91, 'japan', 'east-asia', 'village', 'JP', ''),
    ('sapporo', 'Саппоро', 'Sapporo', 43.06, 141.35, 'japan', 'east-asia', 'suburb', 'JP', ''),
    ('harbin', 'Харбін', 'Harbin', 45.80, 126.53, 'china', 'east-asia', 'panel', 'CN', ''),
    ('beijing', 'Пекін', 'Beijing', 39.90, 116.40, 'china', 'east-asia', 'courtyard', 'CN', 'Forbidden City'),
    ('ulaanbaatar', 'Улан-Батор', 'Ulaanbaatar', 47.92, 106.92, 'mongolia', 'east-asia', 'panel', 'MN', ''),
    ('dalanzadgad', 'Даланзадгад', 'Dalanzadgad', 43.57, 104.42, 'mongolia', 'east-asia', 'hamlet', 'MN', 'Gobi Desert'),
    ('kashgar', 'Кашгар', 'Kashgar', 39.47, 75.99, 'china', 'east-asia', 'flat', 'CN', 'Id Kah Mosque'),
    # Central and South Asia
    ('almaty', 'Алмати', 'Almaty', 43.24, 76.89, 'kazakhstan', 'postsoviet', 'panel', 'KZ', ''),
    ('bukhara', 'Бухара', 'Bukhara', 39.77, 64.42, 'uzbekistan', 'postsoviet', 'flat', 'UZ', 'Kalyan Minaret'),
    ('samarkand', 'Самарканд', 'Samarkand', 39.65, 66.96, 'uzbekistan', 'postsoviet', 'courtyard', 'UZ', 'Registan'),
    ('lhasa', 'Лхаса', 'Lhasa', 29.65, 91.17, 'china', 'east-asia', 'flat', 'CN', 'Potala Palace'),
    ('thimphu', 'Тхімпху', 'Thimphu', 27.47, 89.64, 'bhutan', 'south-asia', 'village', 'BT', ''),
    ('namche-bazaar', 'Намче-Базар', 'Namche Bazaar', 27.80, 86.71, 'nepal', 'south-asia', 'hamlet', 'NP', 'Mount Everest'),
    ('kathmandu', 'Катманду', 'Kathmandu', 27.71, 85.32, 'nepal', 'south-asia', 'oldtown', 'NP', 'Boudhanath'),
    ('varanasi', 'Варанасі', 'Varanasi', 25.32, 83.01, 'india', 'south-asia', 'flat', 'IN', 'Ghats of the Ganges'),
    ('kolkata', 'Колката', 'Kolkata', 22.57, 88.36, 'india', 'south-asia', 'midrise', 'IN', 'Howrah Bridge'),
    ('delhi', 'Делі', 'Delhi', 28.61, 77.21, 'india', 'south-asia', 'flat', 'IN', 'India Gate'),
    ('jaipur', 'Джайпур', 'Jaipur', 26.91, 75.79, 'india', 'south-asia', 'courtyard', 'IN', 'Hawa Mahal'),
    ('jaisalmer', 'Джайсалмер', 'Jaisalmer', 26.92, 70.91, 'india', 'south-asia', 'flat', 'IN', 'Jaisalmer Fort'),
    ('mumbai', 'Мумбаї', 'Mumbai', 19.08, 72.88, 'india', 'south-asia', 'towers', 'IN', 'Gateway of India'),
    ('panaji', 'Панаджі', 'Panaji', 15.50, 73.83, 'india', 'south-asia', 'village', 'IN', ''),
    ('colombo', 'Коломбо', 'Colombo', 6.93, 79.86, 'sri-lanka', 'south-asia', 'midrise', 'LK', ''),
    ('male', 'Мале', 'Malé', 4.18, 73.51, 'maldives', 'south-asia', 'flat', 'MV', ''),
    # the Middle East
    ('muscat', 'Маскат', 'Muscat', 23.59, 58.41, 'gcc-states', 'middle-east', 'flat', 'OM', ''),
    ('dubai', 'Дубай', 'Dubai', 25.20, 55.27, 'gcc-states', 'middle-east', 'towers', 'AE', 'Burj Khalifa'),
    ('isfahan', 'Ісфахан', 'Isfahan', 32.65, 51.67, 'iran', 'middle-east', 'courtyard', 'IR', 'Naqsh-e Jahan Square'),
    ('istanbul', 'Стамбул', 'Istanbul', 41.01, 28.98, 'turkey', 'mediterranean', 'midrise', 'TR', 'Hagia Sophia'),
    ('goreme', 'Гереме', 'Göreme', 38.64, 34.83, 'turkey', 'mediterranean', 'hamlet', 'TR', 'Fairy chimneys'),
    ('amman', 'Амман', 'Amman', 31.95, 35.93, 'jordan', 'middle-east', 'flat', 'JO', ''),
    ('jerusalem', 'Єрусалим', 'Jerusalem', 31.78, 35.22, 'israel-and-palestine', 'middle-east', 'flat', 'IL', 'Old City walls'),
    ('wadi-musa', 'Ваді-Муса', 'Wadi Musa', 30.32, 35.48, 'jordan', 'middle-east', 'hamlet', 'JO', 'Petra'),
    # Africa
    ('cairo', 'Каїр', 'Cairo', 30.04, 31.24, 'egypt', 'africa', 'midrise', 'EG', 'Pyramids of Giza'),
    ('luxor', 'Луксор', 'Luxor', 25.69, 32.64, 'egypt', 'africa', 'flat', 'EG', 'Karnak'),
    ('marrakesh', 'Марракеш', 'Marrakesh', 31.63, -7.99, 'morocco', 'africa', 'courtyard', 'MA', 'Koutoubia'),
    ('chefchaouen', 'Шефшауен', 'Chefchaouen', 35.17, -5.27, 'morocco', 'africa', 'flat', 'MA', ''),
    ('merzouga', 'Мерзуга', 'Merzouga', 31.10, -4.01, 'morocco', 'africa', 'hamlet', 'MA', 'Erg Chebbi'),
    ('dakar', 'Дакар', 'Dakar', 14.72, -17.47, 'senegal', 'africa', 'flat', 'SN', ''),
    ('timbuktu', 'Тімбукту', 'Timbuktu', 16.77, -3.01, 'mali', 'africa', 'flat', 'ML', 'Djinguereber Mosque'),
    ('accra', 'Аккра', 'Accra', 5.60, -0.19, 'ghana', 'africa', 'flat', 'GH', ''),
    ('lagos', 'Лагос', 'Lagos', 6.52, 3.38, 'nigeria', 'africa', 'towers', 'NG', ''),
    ('addis-ababa', 'Аддис-Абеба', 'Addis Ababa', 9.03, 38.74, 'ethiopia', 'africa', 'midrise', 'ET', ''),
    ('nairobi', 'Найробі', 'Nairobi', -1.29, 36.82, 'kenya', 'africa', 'towers', 'KE', ''),
    ('maasai-mara', 'Масаї-Мара', 'Maasai Mara', -1.50, 35.14, 'kenya', 'africa', 'hamlet', 'KE', ''),
    ('stone-town', 'Стоун-Таун', 'Stone Town', -6.16, 39.19, 'zanzibar', 'africa', 'oldtown', 'TZ', ''),
    ('kigali', 'Кігалі', 'Kigali', -1.94, 30.06, 'rwanda', 'africa', 'suburb', 'RW', ''),
    ('victoria-falls', 'Вікторія-Фоллс', 'Victoria Falls', -17.93, 25.83, 'zimbabwe', 'africa', 'hamlet', 'ZW', 'Victoria Falls'),
    ('antananarivo', 'Антананаріву', 'Antananarivo', -18.88, 47.51, 'madagascar', 'africa', 'flat', 'MG', ''),
    ('sossusvlei', 'Соссусвлей', 'Sossusvlei', -24.73, 15.29, 'namibia', 'africa', 'hamlet', 'NA', ''),
    ('johannesburg', 'Йоганнесбург', 'Johannesburg', -26.20, 28.05, 'south-africa', 'africa', 'towers', 'ZA', ''),
    ('cape-town', 'Кейптаун', 'Cape Town', -33.92, 18.42, 'south-africa', 'africa', 'suburb', 'ZA', 'Table Mountain'),
)

# A town's name as its own signs write it, in the country's language and script (5.12, the user:
# every sign said its name in Ukrainian). A tuple where the sign carries two (Finland's Swedish,
# Israel's Arabic, Morocco's Tifinagh, Kashgar's and Lhasa's Chinese); a stop not named here signs
# its English name. A sign whose first name is not in Latin letters has a Latin line under it, as
# the countries' own signs do: the English name, or LATIN's where the country writes its own.
LOCAL = {
    'kharkiv': 'Харків', 'dykanka': 'Диканька', 'kyiv': 'Київ', 'odesa': 'Одеса', 'yaremche': 'Яремче',
    'lviv': 'Львів', 'uzhhorod': 'Ужгород',
    'warsaw': 'Warszawa', 'riga': 'Rīga', 'helsinki': ('Helsinki', 'Helsingfors'), 'copenhagen': 'København',
    'prague': 'Praha', 'vienna': 'Wien', 'belgrade': 'Београд', 'bucharest': 'București', 'sofia': 'София',
    'athens': 'Αθήνα', 'oia': 'Οία', 'naples': 'Napoli', 'rome': 'Roma', 'florence': 'Firenze', 'venice': 'Venezia',
    'milan': 'Milano', 'seville': 'Sevilla', 'lisbon': 'Lisboa', 'bruges': 'Brugge',
    'dublin': ('Baile Átha Cliath', 'Dublin'), 'galway': ('Gaillimh', 'Galway'),
    'iqaluit': 'ᐃᖃᓗᐃᑦ', 'quebec': 'Québec', 'montreal': 'Montréal',
    'mexico-city': 'Ciudad de México', 'havana': 'La Habana', 'panama': 'Ciudad de Panamá',
    'phuket': 'ภูเก็ต', 'yangon': 'ရန်ကုန်', 'bagan': 'ပုဂံ', 'chiang-mai': 'เชียงใหม่', 'bangkok': 'กรุงเทพมหานคร',
    'siem-reap': 'សៀមរាប', 'ho-chi-minh': 'TP. Hồ Chí Minh', 'luang-prabang': 'ຫຼວງພະບາງ', 'hanoi': 'Hà Nội',
    'manila': 'Maynila',
    'hong-kong': '香港', 'taipei': '臺北', 'yangshuo': '阳朔', 'chongqing': '重庆', 'shanghai': '上海', 'seoul': '서울',
    'kyoto': '京都', 'osaka': '大阪', 'tokyo': '東京', 'shirakawa-go': '白川郷', 'sapporo': '札幌', 'harbin': '哈尔滨',
    'beijing': '北京', 'ulaanbaatar': 'Улаанбаатар', 'dalanzadgad': 'Даланзадгад', 'kashgar': ('قەشقەر', '喀什'),
    'almaty': 'Алматы', 'bukhara': 'Buxoro', 'samarkand': 'Samarqand', 'lhasa': ('ལྷ་ས', '拉萨'),
    'thimphu': 'ཐིམ་ཕུ', 'namche-bazaar': 'नाम्चे बजार', 'kathmandu': 'काठमाडौं', 'varanasi': 'वाराणसी',
    'kolkata': 'কলকাতা', 'delhi': 'दिल्ली', 'jaipur': 'जयपुर', 'jaisalmer': 'जैसलमेर', 'mumbai': 'मुंबई',
    'panaji': 'पणजी', 'colombo': ('කොළඹ', 'கொழும்பு'), 'male': 'މާލެ',
    'muscat': 'مسقط', 'dubai': 'دبي', 'isfahan': 'اصفهان', 'istanbul': 'İstanbul', 'amman': 'عمّان',
    'jerusalem': ('ירושלים', 'القدس'), 'wadi-musa': 'وادي موسى',
    'cairo': 'القاهرة', 'luxor': 'الأقصر', 'marrakesh': ('مراكش', 'ⵎⵕⵕⴰⴽⵛ'), 'chefchaouen': 'شفشاون',
    'merzouga': 'مرزوكة', 'timbuktu': 'Tombouctou', 'addis-ababa': 'አዲስ አበባ', 'stone-town': 'Mji Mkongwe',
}
# the Latin line where the country writes the name itself, not as English does
LATIN = {'belgrade': 'Beograd'}


def is_latin(text):
    """Whether every letter of the text is a Latin one (accents and all)."""
    import unicodedata
    return all(not ch.isalpha() or unicodedata.name(ch, '').startswith('LATIN') for ch in text)


# the countries a stop names on its place point (the location line reads it: 'Kyiv, Ukraine')
NATIONS = {
    'UA': ('Україна', 'Ukraine'), 'PL': ('Польща', 'Poland'), 'LT': ('Литва', 'Lithuania'), 'LV': ('Латвія', 'Latvia'),
    'EE': ('Естонія', 'Estonia'), 'FI': ('Фінляндія', 'Finland'), 'SE': ('Швеція', 'Sweden'), 'NO': ('Норвегія', 'Norway'),
    'DK': ('Данія', 'Denmark'), 'DE': ('Німеччина', 'Germany'), 'CZ': ('Чехія', 'Czechia'), 'AT': ('Австрія', 'Austria'),
    'HU': ('Угорщина', 'Hungary'), 'RS': ('Сербія', 'Serbia'), 'RO': ('Румунія', 'Romania'), 'BG': ('Болгарія', 'Bulgaria'),
    'HR': ('Хорватія', 'Croatia'), 'GR': ('Греція', 'Greece'), 'MT': ('Мальта', 'Malta'), 'IT': ('Італія', 'Italy'),
    'CH': ('Швейцарія', 'Switzerland'), 'MC': ('Монако', 'Monaco'), 'FR': ('Франція', 'France'), 'ES': ('Іспанія', 'Spain'),
    'PT': ('Португалія', 'Portugal'), 'BE': ('Бельгія', 'Belgium'), 'NL': ('Нідерланди', 'Netherlands'),
    'GB': ('Велика Британія', 'United Kingdom'), 'IE': ('Ірландія', 'Ireland'), 'IS': ('Ісландія', 'Iceland'),
    'GL': ('Гренландія', 'Greenland'), 'CA': ('Канада', 'Canada'), 'US': ('США', 'USA'), 'MX': ('Мексика', 'Mexico'),
    'GT': ('Гватемала', 'Guatemala'), 'CU': ('Куба', 'Cuba'), 'PA': ('Панама', 'Panama'), 'CO': ('Колумбія', 'Colombia'),
    'EC': ('Еквадор', 'Ecuador'), 'PE': ('Перу', 'Peru'), 'BO': ('Болівія', 'Bolivia'), 'BR': ('Бразилія', 'Brazil'),
    'AR': ('Аргентина', 'Argentina'), 'CL': ('Чилі', 'Chile'), 'PF': ('Французька Полінезія', 'French Polynesia'),
    'FJ': ('Фіджі', 'Fiji'), 'NZ': ('Нова Зеландія', 'New Zealand'), 'AU': ('Австралія', 'Australia'),
    'ID': ('Індонезія', 'Indonesia'), 'SG': ('Сінгапур', 'Singapore'), 'MY': ('Малайзія', 'Malaysia'),
    'TH': ('Таїланд', 'Thailand'), 'MM': ('М’янма', 'Myanmar'), 'KH': ('Камбоджа', 'Cambodia'), 'VN': ('В’єтнам', 'Vietnam'),
    'LA': ('Лаос', 'Laos'), 'PH': ('Філіппіни', 'Philippines'), 'HK': ('Гонконг', 'Hong Kong'), 'TW': ('Тайвань', 'Taiwan'),
    'CN': ('Китай', 'China'), 'KR': ('Південна Корея', 'South Korea'), 'JP': ('Японія', 'Japan'), 'MN': ('Монголія', 'Mongolia'),
    'KZ': ('Казахстан', 'Kazakhstan'), 'UZ': ('Узбекистан', 'Uzbekistan'), 'BT': ('Бутан', 'Bhutan'), 'NP': ('Непал', 'Nepal'),
    'IN': ('Індія', 'India'), 'LK': ('Шрі-Ланка', 'Sri Lanka'), 'MV': ('Мальдіви', 'Maldives'), 'OM': ('Оман', 'Oman'),
    'AE': ('ОАЕ', 'UAE'), 'IR': ('Іран', 'Iran'), 'TR': ('Туреччина', 'Türkiye'), 'JO': ('Йорданія', 'Jordan'),
    'IL': ('Ізраїль', 'Israel'), 'EG': ('Єгипет', 'Egypt'), 'MA': ('Марокко', 'Morocco'), 'SN': ('Сенегал', 'Senegal'),
    'ML': ('Малі', 'Mali'), 'GH': ('Гана', 'Ghana'), 'NG': ('Нігерія', 'Nigeria'), 'ET': ('Ефіопія', 'Ethiopia'),
    'KE': ('Кенія', 'Kenya'), 'TZ': ('Танзанія', 'Tanzania'), 'RW': ('Руанда', 'Rwanda'), 'ZW': ('Зімбабве', 'Zimbabwe'),
    'MG': ('Мадагаскар', 'Madagascar'), 'NA': ('Намібія', 'Namibia'), 'ZA': ('ПАР', 'South Africa'),
}

# what each kind of town is, on the tile's card
FORMS = {
    'towers': ('Хмарочоси', 'Skyscrapers'),
    'midrise': ('Квартали 5–9 поверхів', 'Mid-rise blocks'),
    'oldtown': ('Старе місто', 'Old town'),
    'panel': ('Багатоповерхівки у дворах', 'Apartment slabs in yards'),
    'suburb': ('Передмістя', 'Suburb'),
    'village': ('Село', 'Village'),
    'wooden': ('Дерев’яні будинки', 'Wooden houses'),
    'flat': ('Пласкі дахи', 'Flat roofs'),
    'shophouse': ('Шопхауси', 'Shophouses'),
    'courtyard': ('Дворики', 'Courtyard houses'),
    'hamlet': ('Хутір і природа', 'Hamlet and nature'),
}
URBAN = {'towers', 'midrise', 'oldtown', 'panel', 'flat', 'shophouse', 'courtyard'}
AVENUE = ('Світова траса', 'World Tour Avenue')
DEPTH = TOUR['depth'] - 10              # m from the road: a stop's town stays this close to it

# the share of brick among a block's walls of three floors and more (the rest plaster): without
# building:material a post-Soviet block of 14 m and more is guessed panel, Odesa's old town too
BRICK = {'british': .8, 'north-america': .7, 'oceania': .5, 'western': .45, 'postsoviet': .45, 'nordic': .4,
         'east-asia': .4, 'central': .35, 'south-asia': .15, 'mediterranean': .1, 'latin': .1, 'southeast-asia': .1,
         'africa': .1, 'middle-east': .05}
BRICK_COUNTRY = {'netherlands': .9, 'belgium': .85, 'denmark': .7, 'germany': .55}
# a town known for one colour (a house's mapped building:colour; houses.lua keeps it on plaster)
COLOUR = {'oia': 'white', 'chefchaouen': 'blue', 'jaipur': 'pink', 'jerusalem': 'cream', 'santa-fe': 'beige',
          'oaxaca': 'yellow', 'antigua': 'yellow', 'havana': 'blue', 'muscat': 'white', 'valletta': 'cream',
          'jaisalmer': 'beige', 'male': 'white', 'luxor': 'beige', 'timbuktu': 'beige', 'bukhara': 'beige'}
# a town of one stone or earth: Zanzibar's coral stone, the adobe of the Sahel and the Andes
HOUSE_MATERIAL = {'stone-town': 'stone', 'timbuktu': 'adobe', 'merzouga': 'adobe', 'santa-fe': 'adobe', 'bukhara': 'adobe',
                  'kashgar': 'adobe', 'uyuni': 'adobe', 'atacama': 'adobe', 'gordes': 'stone', 'kyoto': 'wood',
                  'shirakawa-go': 'wood', 'hallstatt': 'wood', 'bibury': 'stone', 'dubrovnik': 'stone',
                  'lhasa': 'stone', 'thimphu': 'stone', 'namche-bazaar': 'stone', 'goreme': 'stone', 'wadi-musa': 'stone'}


class Stop:
    def __init__(self, k, row):
        (self.id, self.name, self.name_en, self.lat, self.lon, self.country, self.block, self.form, self.iso,
         self.landmark) = row
        self.k = k
        local = LOCAL.get(self.id, self.name_en)
        self.local = (local,) if isinstance(local, str) else tuple(local)
        # the sign's lines: its own names, then the Latin one where the first is not in Latin letters
        self.sign = self.local + (() if is_latin(self.local[0]) else (LATIN.get(self.id, self.name_en),))
        self.x0 = TOUR['x0'] + k * TOUR['step']
        self.x1 = self.x0 + TOUR['step']
        self.rng = random.Random(zlib.crc32(self.id.encode()))

    @property
    def nation(self):
        return NATIONS[self.iso]

    def masonry(self):
        """Brick or plaster for a wall of three floors and more, by the stop's block and country."""
        share = BRICK_COUNTRY.get(self.country, BRICK.get(self.block, .3))
        return 'brick' if self.rng.random() < share else 'plaster'

    def house(self, kind='house', levels=1, roof='gabled', **more):
        """A house of the stop's own stone, earth or colour where the town is known for one; else
        nothing tagged, so houses.lua picks a style of the stop's region."""
        return building(kind, levels, roof, HOUSE_MATERIAL.get(self.id), building__colour=COLOUR.get(self.id), **more)

    @property
    def crossing(self):
        """A side street at the stop's west end: an urban stop's, not on a tile's edge (a junction
        on the seam of two tiles is drawn by halves)."""
        return self.form in URBAN and self.x0 % TILE != 0


def stops():
    return [Stop(k, row) for k, row in enumerate(STOPS)]


# --- drawing helpers -----------------------------------------------------------------------------
Y = TOUR['y']


def at(s, v):
    """y of a point v metres from the road on side s (+1 north, -1 south)."""
    return Y + s * v


def block(plan, x0, x1, s, v0, v1, tag):
    """A building or an area between x0 and x1, v0 to v1 metres from the road on side s."""
    return plan.rect(x0, min(at(s, v0), at(s, v1)), x1, max(at(s, v0), at(s, v1)), tag)


def building(kind, levels, roof='flat', material=None, **more):
    return tags(f'building={kind}', building__levels=int(levels), roof__shape=roof, building__material=material, **more)


def tree(plan, x, y, kind=None):
    plan.node(x, y, tags('natural=tree', leaf_type=kind))


def ground(plan, st, s, v0, v1, tag):
    block(plan, st.x0 + 1, st.x1 - 1, s, v0, v1, tag)


# --- the kinds of town ---------------------------------------------------------------------------
# Every form draws both sides of the road between st.x0 + 9 and st.x1 - 9 (room for side streets),
# its fronts at least 11 m from the road's middle, nothing farther than DEPTH.
def towers(plan, st):
    r = st.rng
    for s in (1, -1):
        ground(plan, st, s, 8, DEPTH, tags('landuse=commercial'))
        if r.random() < .55:
            w = r.uniform(30, 40)
            levels = r.randint(28, 70)
            block(plan, st.x0 + 50 - w / 2, st.x0 + 50 + w / 2, s, 26, 26 + w, building('office', levels, height=round(levels * 3.8, 1)))
            block(plan, st.x0 + 12, st.x0 + 88, s, 74, 120, building('commercial', r.randint(4, 8)))
        else:
            for xa in (st.x0 + 11, st.x0 + 53):
                w = r.uniform(26, 34)
                levels = r.randint(18, 55)
                kind = r.choice(('office', 'apartments', 'hotel'))
                glass = kind == 'apartments' and st.block not in ('postsoviet', 'central') and r.random() < .6
                block(plan, xa, xa + w, s, 22, 22 + r.uniform(24, 34),
                      building(kind, levels, material='glass' if glass else None, height=round(levels * 3.6, 1)))
            block(plan, st.x0 + 14, st.x0 + 86, s, 84, 124, building('retail', r.randint(2, 5)))
        for x in range(int(st.x0) + 14, int(st.x1) - 9, 15):
            tree(plan, x, at(s, 12.5))


def midwall(st):
    """A mid-rise block's wall: a post-Soviet town's is panel or brick (a khrushchovka, a stalinka)."""
    if st.block == 'postsoviet':
        return st.rng.choice(('panel', 'panel', 'brick', 'brick', 'plaster'))
    return st.masonry()


def midrise(plan, st):
    r = st.rng
    roof = 'hipped' if st.block in ('western', 'central', 'postsoviet', 'nordic', 'british') else 'flat'
    for s in (1, -1):
        ground(plan, st, s, 8, DEPTH, tags('landuse=residential'))
        x = st.x0 + 9
        while x < st.x1 - 25:
            w = min(r.uniform(16, 28), st.x1 - 9 - x)
            block(plan, x, x + w, s, 13, 13 + r.uniform(14, 18), building('apartments', r.randint(5, 9), roof, midwall(st)))
            if r.random() < .5:
                plan.node(x + w / 2, at(s, 14.5), tags(r.choice(('shop=convenience', 'amenity=cafe', 'shop=bakery', 'amenity=pharmacy', 'shop=clothes'))))
            x += w
        block(plan, st.x0 + 14, st.x0 + 86, s, 62, 62 + r.uniform(14, 20), building('apartments', r.randint(5, 8), roof, midwall(st)))
        for k in range(3):
            tree(plan, st.x0 + 25 + k * 25, at(s, 45 + 4 * (k % 2)))


def oldtown(plan, st):
    r = st.rng
    low = st.country in ('japan', 'zanzibar') or st.block in ('latin',)
    hi = (2, 2) if st.country == 'japan' else (2, 3) if low else (3, 5)
    roofs = ('gabled', 'gabled', 'hipped') if st.block in ('western', 'central', 'nordic', 'british', 'postsoviet', 'north-america', 'east-asia', 'south-asia') else ('hipped', 'flat', 'flat')
    for s in (1, -1):
        ground(plan, st, s, 8, DEPTH, tags('landuse=residential'))
        for v, depth in ((12, r.uniform(12, 15)), (52, r.uniform(11, 14))):
            x = st.x0 + 9
            while x < st.x1 - 15:
                w = min(r.uniform(6.5, 11), st.x1 - 9 - x)
                levels = r.randint(*hi)
                roof = r.choice(roofs)
                block(plan, x, x + w, s, v, v + depth,
                      st.house('house', levels, roof) if levels <= 2 else building('apartments', levels, roof, st.masonry()))
                if v == 12 and r.random() < .35:
                    plan.node(x + w / 2, at(s, v + 1.5), tags(r.choice(('shop=bakery', 'amenity=cafe', 'shop=gift', 'amenity=restaurant', 'shop=books'))))
                x += w
        tree(plan, st.x0 + 50, at(s, 40))


def panel(plan, st):
    r = st.rng
    levels = (16, 25) if st.block == 'east-asia' else (9, 16)
    for s in (1, -1):
        ground(plan, st, s, 8, DEPTH, tags('landuse=residential'))
        length = r.uniform(58, 76)
        xa = st.x0 + 50 - length / 2
        block(plan, xa, xa + length, s, 32, 45, building('apartments', r.randint(*levels), 'flat', 'panel'))
        plan.way([(st.x0 + 12, Y), (st.x0 + 12, at(s, 24)), (st.x1 - 12, at(s, 24))], tags('highway=service service=driveway'))
        block(plan, st.x0 + 30, st.x0 + 48, s, 58, 72, tags('leisure=playground'))
        if r.random() < .5:
            block(plan, st.x0 + 60, st.x0 + 84, s, 95, 140, building('apartments', r.randint(*levels), 'flat', 'panel'))
        for k in range(6):
            tree(plan, st.x0 + 14 + k * 14, at(s, 52 + 6 * (k % 2)))
        tree(plan, st.x0 + 20, at(s, 80))
        tree(plan, st.x0 + 55, at(s, 84))


def suburb(plan, st):
    r = st.rng
    fence = st.block not in ('north-america', 'oceania')
    for s in (1, -1):
        ground(plan, st, s, 8, DEPTH, tags('landuse=residential'))
        for n in range(3):
            xa = st.x0 + 10 + n * 27
            w, d = r.uniform(10, 14), r.uniform(9, 12)
            levels = r.choice((1, 1, 2))
            block(plan, xa + 5, xa + 5 + w, s, 22, 22 + d,
                  st.house(r.choice(('house', 'detached')), levels, r.choice(('gabled', 'hipped', 'hipped'))))
            plan.way([(xa + 21, Y), (xa + 21, at(s, 30))], tags('highway=service service=driveway'))
            block(plan, xa + 18, xa + 24, s, 32, 38, building('garage', 1, 'flat'))
            if fence:
                plan.way([(xa + 1, at(s, 17)), (xa + 26, at(s, 17))], tags('barrier=fence', fence_type=r.choice(('wood', 'metal', 'hedge'))))
            if st.lat < 36 and st.lat > -36 and r.random() < .5:
                block(plan, xa + 6, xa + 14, s, 42, 48, tags('leisure=swimming_pool'))
            tree(plan, xa + 4, at(s, 50 + 4 * n % 3))
            tree(plan, xa + 20, at(s, 56))
        if r.random() < .3:
            block(plan, st.x0 + 12, st.x0 + 88, s, 80, 92, building('house', 1, 'hipped'))


def village(plan, st):
    r = st.rng
    for s in (1, -1):
        for n in range(2):
            xa = st.x0 + 10 + n * 41
            lo, hi = at(s, 14), at(s, 70)
            plan.way([(xa, lo), (xa + 38, lo), (xa + 38, hi), (xa, hi), (xa, lo)],
                     tags('barrier=fence', fence_type=r.choice(('wood', 'wood', 'chain_link'))))
            block(plan, xa + 8, xa + 8 + r.uniform(7, 10), s, 20, 20 + r.uniform(7, 9),
                  st.house('house', 1, r.choice(('gabled', 'hipped', 'gabled'))))
            block(plan, xa + 26, xa + 31, s, 34, 39, building('shed', 1, 'gabled'))
            block(plan, xa + 2, xa + 36, s, 46, 68, tags('landuse=orchard' if n else 'landuse=farmland'))
            for k in range(3):
                tree(plan, xa + 6 + k * 12, at(s, 42))
        ground(plan, st, s, 74, DEPTH, tags('landuse=meadow'))


def wooden(plan, st):
    r = st.rng
    for s in (1, -1):
        ground(plan, st, s, 8, 70, tags('landuse=residential'))
        for n in range(4):
            xa = st.x0 + 10 + n * 20.5
            block(plan, xa, xa + r.uniform(8, 10), s, 15 + r.uniform(0, 6), 26 + r.uniform(0, 6),
                  building('house', r.choice((1, 2, 2)), 'gabled', 'wood'))
            if r.random() < .5:
                tree(plan, xa + 14, at(s, 40), 'needleleaved')
        block(plan, st.x0 + 20, st.x0 + 34, s, 48, 58, building('house', 2, 'gabled', 'wood'))


def flat(plan, st):
    r = st.rng
    hi = 3 if st.block in ('latin', 'middle-east', 'south-asia') else 2
    for s in (1, -1):
        ground(plan, st, s, 8, DEPTH, tags('landuse=residential'))
        for v in (12, 32, 54):
            x = st.x0 + 9
            depth = r.uniform(12, 17)
            while x < st.x1 - 15:
                w = min(r.uniform(8, 14), st.x1 - 9 - x)
                levels = r.randint(1, hi + (v == 12))
                block(plan, x, x + w, s, v, v + depth,
                      st.house('house', levels, 'flat') if levels <= 2 else building('apartments', levels, 'flat', st.masonry(),
                                                                                    building__colour=COLOUR.get(st.id)))
                x += w + (r.uniform(0, 2.5) if v > 12 else 0)
            if v == 12:
                for k in range(2):
                    plan.node(st.x0 + 25 + 45 * k, at(s, 13.5), tags(r.choice(('shop=convenience', 'shop=general', 'amenity=cafe', 'shop=bakery'))))
        tree(plan, st.x0 + 50, at(s, 76))


def shophouse(plan, st):
    r = st.rng
    for s in (1, -1):
        ground(plan, st, s, 8, DEPTH, tags('landuse=retail'))
        for v in (12, 48):
            x = st.x0 + 9
            depth = r.uniform(16, 22)
            while x < st.x1 - 12:
                w = min(r.uniform(4.5, 7), st.x1 - 9 - x)
                block(plan, x, x + w, s, v, v + depth, building('retail' if v == 12 else 'apartments', r.randint(3, 5),
                                                               r.choice(('flat', 'flat', 'gabled')), st.masonry()))
                if v == 12 and r.random() < .5:
                    plan.node(x + w / 2, at(s, v + 1.5), tags(r.choice(('shop=convenience', 'amenity=restaurant', 'shop=mobile_phone', 'amenity=cafe', 'shop=clothes'))))
                x += w
        tree(plan, st.x0 + 30, at(s, 42))
        tree(plan, st.x0 + 70, at(s, 42))


def courtyard(plan, st):
    """Houses of one or two floors round a yard each, wall to wall: a hutong, a riad, a haveli."""
    r = st.rng
    roof = 'gabled' if st.block == 'east-asia' else 'flat'
    levels = (1, 1) if st.block == 'east-asia' else (1, 2)
    for s in (1, -1):
        ground(plan, st, s, 8, DEPTH, tags('landuse=residential'))
        for v in (12, 52):
            for n in range(3):
                xa = st.x0 + 10 + n * 27
                lo, hi = sorted((at(s, v), at(s, v + 34)))
                outer = [(xa, lo), (xa + 25, lo), (xa + 25, hi), (xa, hi)]
                inner = [(xa + 6, lo + 6), (xa + 19, lo + 6), (xa + 19, hi - 6), (xa + 6, hi - 6)]
                plan.hole(outer, inner, st.house('house', r.randint(*levels), roof))
                tree(plan, xa + 12.5, (lo + hi) / 2)


def hamlet(plan, st):
    """A house or two and the land as the place has it: nothing tagged round them, so the climate
    plants it (a desert's sand, the tundra, a rain forest)."""
    r = st.rng
    sides = [s for s in (1, -1) if r.random() < .7] or [1]      # a stop with no house is no stop
    for s in sides:
        xa = st.x0 + r.uniform(15, 70)
        block(plan, xa, xa + r.uniform(7, 10), s, 20, 20 + r.uniform(6, 9), st.house('house', 1, r.choice(('gabled', 'flat'))))
        plan.way([(xa + 4, Y), (xa + 4, at(s, 20))], tags('highway=track tracktype=grade3'))


DRAW = {'towers': towers, 'midrise': midrise, 'oldtown': oldtown, 'panel': panel, 'suburb': suburb, 'village': village,
        'wooden': wooden, 'flat': flat, 'shophouse': shophouse, 'courtyard': courtyard, 'hamlet': hamlet}


# --- the island and the road ---------------------------------------------------------------------
def rounded(rect, r, step=10.):
    """A rectangle with round corners as points, counter-clockwise from its south-west corner."""
    import proving_ground
    a, b, c, e = rect[0] + r, rect[1] + r, rect[2] - r, rect[3] - r
    plan = proving_ground.Plan()
    ring = []
    for cx, cy, a0, a1 in ((a, b, 180, 270), (c, b, 270, 360), (c, e, 0, 90), (a, e, 90, 180)):
        ring += plan.arc(cx, cy, r, a0, a1, step)[:-1]
    return ring


def coast(plan):
    from proving_ground import tour_outline
    rect, r = tour_outline(), TOUR['corner']
    plan.area(rounded(rect, r), tags('natural=coastline'))

    def inset(d):
        return rounded((rect[0] + d, rect[1] + d, rect[2] - d, rect[3] - d), r - d)
    plan.hole(inset(3), inset(110), tags('natural=beach surface=sand', name='Пляж Світової траси', name__en='World Tour beach'))


def road(plan, st):
    """The stop's piece of the avenue, a town sign at each end, the side street at its west end."""
    city = tags('traffic_sign=city_limit', name=st.local[0], name__uk=st.name, name__en=st.name_en)
    east = plan.node(st.x0 + 8, Y, dict(city, direction='forward'))
    west = plan.node(st.x1 - 8, Y, dict(city, direction='backward'))
    urban = st.form in URBAN or st.form in ('suburb', 'wooden')
    plan.way([(st.x0, Y), east, west, (st.x1, Y)],
             tags('highway=primary lanes=2', sidewalk='both' if urban else 'no', name=AVENUE[0], name__en=AVENUE[1],
                  surface='asphalt'))
    if st.crossing:
        for s in (1, -1):
            plan.way([(st.x0, Y), (st.x0, at(s, DEPTH - 10))], tags('highway=residential', sidewalk='both'))
    nation, nation_en = st.nation
    plan.node(st.x0 + 50, at(1, 9.5), tags('place=hamlet', name=f'{st.name}, {nation}', name__en=f'{st.name_en}, {nation_en}'))


def register(plan, i, j, stops_here):
    from proving_ground import code
    x0, y0 = i * TILE, j * TILE
    first, last = stops_here[0], stops_here[-1]
    plan.tiles[code(i, j)] = {
        'i': i, 'j': j, 'block': 'tour', 'zone': 'tour',
        'title': f'{first.name} → {last.name}', 'titleEn': f'{first.name_en} → {last.name_en}',
        'tags': ' · '.join(st.name_en for st in stops_here),
        'at': (x0 + 4, Y - 1.6), 'yaw': 90,
        'views': [{'id': 'street', 'eye': (x0 + 6, Y - 5, 2.4), 'target': (x0 + 200, Y, 1.), 'fov': 55},
                  {'id': 'over', 'eye': (x0 + 250, Y - 260, 160), 'target': (x0 + 250, Y + 20, 0), 'fov': 60},
                  {'id': 'top', 'eye': (x0 + 250, Y - 1, 520), 'target': (x0 + 250, Y, 0), 'fov': 55}]}


def build(plan):
    coast(plan)
    every = stops()
    for st in every:
        road(plan, st)
        DRAW[st.form](plan, st)
    per = int(TILE // TOUR['step'])
    for n in range(0, len(every), per):
        here = every[n:n + per]
        register(plan, int(math.floor(here[0].x0 / TILE)), int(math.floor(Y / TILE)), here)
    plan.zones.append({'id': 'tour', 'title': 'Світова траса', 'titleEn': 'World tour', 'start': (TOUR['x0'] + 4, Y - 1.6)})


def catalogue():
    """What the game reads (tour.lua): the road's frame and every stop's place and rules."""
    import looks
    out = []
    for st in stops():
        look = dict(looks.BLOCK_BY_ID[st.block]['look'], block=st.block)
        out.append({'id': st.id, 'name': st.name, 'nameEn': st.name_en, 'sign': list(st.sign), 'lat': st.lat, 'lon': st.lon,
                    'country': st.country, 'iso': st.iso, 'block': st.block, 'look': look, 'form': st.form,
                    'landmark': st.landmark or None})
    return {'x0': TOUR['x0'], 'y': Y, 'step': TOUR['step'], 'half': TOUR['depth'] + TOUR['shore'], 'stops': out}
