-- Which country a pack is a part of, by its id. Written by earthng/tools/origin_lua.py from
-- Geofabrik's index: do not edit by hand.
-- A country's own houses, shop signs, paving and road signs are listed under the country's id; a
-- pack of one of its parts ('kanto', 'noord-holland') does not name it, and drew the houses of the
-- whole block of countries instead: Chinese ones in Tokyo, German ones in Amsterdam.
local M = {}

M.PARTS = {
  ['australia'] = 'act ashmore-cartier christmas-island cocos-islands coral-sea-islands heard-mcdonald new-south-wales'
    .. ' norfolk-island northern-territory queensland south-australia tasmania victoria western-australia',
  ['brazil'] = 'centro-oeste nordeste norte sudeste sul',
  ['canada'] = 'alberta british-columbia interior-admreg island-admreg kitikmeot kivalliq kootenay-admreg manitoba'
    .. ' new-brunswick newfoundland-and-labrador north-admreg northwest-territories nova-scotia nunavut'
    .. ' okanagan-admreg ontario prince-edward-island qikiqtaaluk quebec saskatchewan southcoast-admreg yukon',
  ['china'] = 'anhui beijing chongqing fujian gansu guangdong guangxi guizhou hainan hebei heilongjiang henan hong-kong'
    .. ' hubei hunan inner-mongolia jiangsu jiangxi jilin liaoning macau ningxia qinghai shaanxi shandong'
    .. ' shanghai shanxi sichuan tianjin tibet xinjiang yunnan zhejiang',
  ['czech-republic'] = 'jihocesky jihomoravsky karlovarsky kralovehradecky liberecky moravskoslezky olomoucky pardubicky'
    .. ' plzensky praha stredocesky ustecky vysocina zlinsky',
  ['england'] = 'bedfordshire berkshire bristol buckinghamshire cambridgeshire cheshire cornwall cumbria derbyshire devon'
    .. ' dorset durham east-sussex east-yorkshire-with-hull essex gloucestershire greater-london'
    .. ' greater-manchester hampshire herefordshire hertfordshire isle-of-wight kent lancashire leicestershire'
    .. ' lincolnshire merseyside norfolk north-yorkshire northamptonshire northumberland nottinghamshire'
    .. ' oxfordshire rutland shropshire somerset south-yorkshire staffordshire suffolk surrey tyne-and-wear'
    .. ' warwickshire west-midlands west-sussex west-yorkshire wiltshire worcestershire',
  ['france'] = 'alsace aquitaine auvergne basse-normandie bourgogne bretagne centre champagne-ardenne corse'
    .. ' franche-comte haute-normandie ile-de-france languedoc-roussillon limousin lorraine midi-pyrenees'
    .. ' nord-pas-de-calais pays-de-la-loire picardie poitou-charentes provence-alpes-cote-d-azur rhone-alpes',
  ['germany'] = 'arnsberg-regbez baden-wuerttemberg bayern berlin brandenburg bremen detmold-regbez duesseldorf-regbez'
    .. ' freiburg-regbez hamburg hessen karlsruhe-regbez koeln-regbez mecklenburg-vorpommern mittelfranken'
    .. ' muenster-regbez niederbayern niedersachsen nordrhein-westfalen oberbayern oberfranken oberpfalz'
    .. ' rheinland-pfalz saarland sachsen sachsen-anhalt schleswig-holstein schwaben stuttgart-regbez thueringen'
    .. ' tuebingen-regbez unterfranken',
  ['india'] = 'central-zone eastern-zone north-eastern-zone northern-zone southern-zone western-zone',
  ['indonesia'] = 'java kalimantan maluku nusa-tenggara papua sulawesi sumatra',
  ['italy'] = 'centro isole nord-est nord-ovest sud',
  ['japan'] = 'chubu chugoku hokkaido kansai kanto kyushu shikoku tohoku',
  ['netherlands'] = 'drenthe flevoland friesland gelderland groningen limburg noord-brabant noord-holland overijssel utrecht'
    .. ' zeeland zuid-holland',
  ['norway'] = 'nord-norge ostlandet sorlandet svalbard-janmayen trondelag vestlandet',
  ['poland'] = 'dolnoslaskie kujawsko-pomorskie lodzkie lubelskie lubuskie malopolskie mazowieckie opolskie podkarpackie'
    .. ' podlaskie pomorskie slaskie swietokrzyskie warminsko-mazurskie wielkopolskie zachodniopomorskie',
  ['russia'] = 'central-fed-district far-eastern-fed-district kaliningrad north-caucasus-fed-district'
    .. ' northwestern-fed-district siberian-fed-district south-fed-district ural-fed-district volga-fed-district',
  ['spain'] = 'andalucia aragon asturias cantabria castilla-la-mancha castilla-y-leon cataluna ceuta extremadura'
    .. ' galicia islas-baleares la-rioja madrid melilla murcia navarra pais-vasco valencia',
  ['ukraine'] = 'crimean-fed-district',
  ['united-kingdom'] = 'bermuda falklands',
  ['us'] = 'norcal socal',
}

-- the ISO code of a country
M.CODES = {
  AD = 'andorra', AF = 'afghanistan', AL = 'albania', AM = 'armenia', AO = 'angola', AR = 'argentina',
  AT = 'austria', AU = 'australia', AZ = 'azerbaijan', BA = 'bosnia-herzegovina', BD = 'bangladesh', BE = 'belgium',
  BF = 'burkina-faso', BG = 'bulgaria', BI = 'burundi', BJ = 'benin', BO = 'bolivia', BR = 'brazil', BS = 'bahamas',
  BT = 'bhutan', BW = 'botswana', BY = 'belarus', BZ = 'belize', CA = 'canada', CD = 'congo-democratic-republic',
  CF = 'central-african-republic', CG = 'congo-brazzaville', CH = 'switzerland', CI = 'ivory-coast',
  CK = 'cook-islands', CL = 'chile', CM = 'cameroon', CN = 'china', CO = 'colombia', CR = 'costa-rica', CU = 'cuba',
  CV = 'cape-verde', CY = 'cyprus', CZ = 'czech-republic', DE = 'germany', DJ = 'djibouti', DK = 'denmark',
  DZ = 'algeria', EC = 'ecuador', EE = 'estonia', EG = 'egypt', ER = 'eritrea', ES = 'canary-islands spain',
  ET = 'ethiopia', FI = 'finland', FJ = 'fiji', FM = 'micronesia', FO = 'faroe-islands',
  FR = 'france guadeloupe guyane martinique mayotte reunion', GA = 'gabon',
  GB = 'england scotland united-kingdom wales', GE = 'georgia', GH = 'ghana', GL = 'greenland', GN = 'guinea',
  GQ = 'equatorial-guinea', GR = 'greece', GT = 'guatemala', GW = 'guinea-bissau', GY = 'guyana', HN = 'honduras',
  HR = 'croatia', HT = 'haiti-and-domrep', HU = 'hungary', ID = 'indonesia', IE = 'ireland-and-northern-ireland',
  IN = 'india', IQ = 'iraq', IR = 'iran', IS = 'iceland', IT = 'italy', JM = 'jamaica', JO = 'jordan', JP = 'japan',
  KE = 'kenya', KG = 'kyrgyzstan', KH = 'cambodia', KI = 'kiribati', KP = 'north-korea', KR = 'south-korea',
  KZ = 'kazakhstan', LA = 'laos', LB = 'lebanon', LI = 'liechtenstein', LK = 'sri-lanka', LR = 'liberia',
  LS = 'lesotho', LT = 'lithuania', LU = 'luxembourg', LV = 'latvia', LY = 'libya', MA = 'morocco', MC = 'monaco',
  MD = 'moldova', ME = 'montenegro', MG = 'madagascar', MH = 'marshall-islands pitcairn-islands', MK = 'macedonia',
  ML = 'mali', MM = 'myanmar', MN = 'mongolia', MR = 'mauritania', MT = 'malta', MU = 'mauritius', MV = 'maldives',
  MW = 'malawi', MX = 'mexico', MY = 'malaysia-singapore-brunei', MZ = 'mozambique', NA = 'namibia',
  NC = 'new-caledonia', NE = 'niger', NG = 'nigeria', NI = 'nicaragua', NL = 'netherlands', NO = 'norway',
  NP = 'nepal', NR = 'nauru', NU = 'niue', NZ = 'new-zealand', PA = 'panama', PE = 'peru', PG = 'papua-new-guinea',
  PH = 'philippines', PK = 'pakistan', PL = 'poland', PS = 'israel-and-palestine', PT = 'portugal', PW = 'palau',
  PY = 'paraguay', QA = 'gcc-states', RO = 'romania', RS = 'serbia', RU = 'russia', RW = 'rwanda',
  SB = 'solomon-islands', SC = 'seychelles', SD = 'sudan', SE = 'sweden',
  SH = 'saint-helena-ascension-and-tristan-da-cunha', SI = 'slovenia', SK = 'slovakia', SL = 'sierra-leone',
  SN = 'senegal-and-gambia', SO = 'somalia', SR = 'suriname', SS = 'south-sudan', ST = 'sao-tome-and-principe',
  SV = 'el-salvador', SY = 'syria', SZ = 'swaziland', TD = 'chad', TG = 'togo', TH = 'thailand', TJ = 'tajikistan',
  TL = 'east-timor', TM = 'turkmenistan', TN = 'tunisia', TO = 'tonga', TR = 'turkey', TV = 'tuvalu', TW = 'taiwan',
  TZ = 'tanzania', UA = 'ukraine', UG = 'uganda', US = 'us', UY = 'uruguay', UZ = 'uzbekistan', VE = 'venezuela',
  VN = 'vietnam', VU = 'american-oceania ile-de-clipperton polynesie-francaise tokelau vanuatu wallis-et-futuna',
  WS = 'samoa', YE = 'yemen', ZA = 'south-africa', ZM = 'zambia', ZW = 'zimbabwe',
}

-- a part that lies far from its country, and the block of countries it looks like
M.BLOCKS = {['canary-islands'] = 'mediterranean', ['guadeloupe'] = 'latin', ['martinique'] = 'latin', ['guyane'] = 'latin', ['reunion'] = 'africa', ['mayotte'] = 'africa'}

local countryOf, codeOf
local function index(of)
  local out = {}
  for name, ids in pairs(of) do
    for id in ids:gmatch('%S+') do out[id] = name end
  end
  return out
end

-- The country's id of a pack's id; the id itself where it is a country already or is not known.
function M.of(id)
  if type(id) ~= 'string' then return id end
  countryOf = countryOf or index(M.PARTS)
  return countryOf[id:lower()] or id
end

-- The ISO code of a pack's country, or nil.
function M.iso(id)
  codeOf = codeOf or index(M.CODES)
  return codeOf[tostring(M.of(id) or ''):lower()]
end

-- The look of a pack: its own, in the block of M.BLOCKS where the id is one of those.
function M.look(id, look)
  local block = type(id) == 'string' and M.BLOCKS[id:lower()]
  if not block or type(look) ~= 'table' or look.block == block then return look end
  local out = {}
  for k, v in pairs(look) do out[k] = v end
  out.block = block
  return out
end

return M
