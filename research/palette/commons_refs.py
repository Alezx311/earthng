"""Collect real-world reference photos from Wikimedia Commons per climate region.

Summer, eye-level landscape photos (fields, meadows, forests, roadsides, hills)
around a set of anchor points, one contact sheet per region and simple colour
statistics of the ground part of each photo. Used to tune vegetation and ground
colours per region.

Outputs (git-ignored) under data/refs/:
  photos/<region>/*.jpg   800 px thumbnails
  sheets/<region>.jpg     contact sheet, 4 columns
  refs.json               per photo metadata + colour stats, per region summary
  cache/                  API responses (geosearch, imageinfo) for reruns

Run:  .venv/Scripts/python.exe research/palette/commons_refs.py [--regions id,id] [--per-region 16]
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import io
import json
import math
import re
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "refs"
API = "https://commons.wikimedia.org/w/api.php"
UA = "EarthNG-reference-collector/1.0 (research script)"

ANY = tuple(range(1, 13))
MAY_SEP = (5, 6, 7, 8, 9)
JUN_SEP = (6, 7, 8, 9)

# id, anchor lat, lon, season months, note
REGIONS = [
	("ua-polissia", 50.87, 30.73, MAY_SEP, "pine forest north of Kyiv"),
	("ua-forest-steppe", 50.11, 30.88, MAY_SEP, "fields and copses south of Kyiv"),
	("ua-steppe", 46.75, 33.5, MAY_SEP, "Kherson steppe"),
	("ua-carpathians", 48.45, 24.55, MAY_SEP, "Yaremche"),
	("ru-moscow", 55.75, 36.8, MAY_SEP, "mixed forest west of Moscow"),
	("se-sweden", 59.3, 16.5, MAY_SEP, "Sodermanland farmland and forest"),
	("ch-mittelland", 47.05, 7.6, MAY_SEP, "Swiss plateau"),
	("ch-alps", 46.6, 8.0, JUN_SEP, "Bernese Oberland meadows"),
	("nl-polder", 52.45, 5.4, MAY_SEP, "Flevoland"),
	("es-meseta", 40.3, -3.9, JUN_SEP, "dry plateau near Madrid"),
	("pt-alentejo", 38.6, -8.0, JUN_SEP, "cork oak plains"),
	("ca-alberta", 51.0, -113.6, JUN_SEP, "prairie east of Calgary"),
	("ca-ontario", 44.2, -79.6, JUN_SEP, "southern Ontario farmland/forest"),
	("us-midwest", 40.2, -86.3, JUN_SEP, "Indiana corn belt"),
	("us-ny-hudson", 41.9, -74.0, JUN_SEP, "Hudson Valley"),
	("us-pennsylvania", 40.3, -77.2, JUN_SEP, "central PA"),
	("us-florida", 28.4, -81.4, ANY, "central Florida"),
	("us-louisiana", 30.4, -91.2, ANY, "Baton Rouge area"),
	("us-ca-valley", 36.8, -119.8, JUN_SEP, "Central Valley (Fresno)"),
	("us-ca-bayhills", 37.75, -122.05, JUN_SEP, "East Bay hills, dry golden grass"),
	("us-ca-mojave", 34.9, -117.0, ANY, "Mojave desert"),
	("us-nv-reno", 39.5, -119.65, JUN_SEP, "sagebrush near Reno"),
	("us-az-sonoran", 33.6, -111.9, ANY, "Sonoran desert near Phoenix"),
	("us-az-flagstaff", 35.2, -111.65, JUN_SEP, "ponderosa pine"),
	("us-hi-oahu", 21.45, -158.0, ANY, "central Oahu"),
	("br-sudeste", -22.9, -47.1, JUN_SEP, "Campinas area, dry season"),
]

# Whole-word exclusions (plural s/es allowed). 'beach' and 'bridge' can be relaxed.
EXCLUDE = [
	"church", "cathedral", "interior", "museum", "monument", "statue", "memorial", "portrait", "people",
	"station", "train", "locomotive", "aircraft", "airport", "car", "bus", "building", "house", "street",
	"square", "castle", "palace", "bridge", "map", "logo", "svg", "panorama of city", "skyline", "night",
	"snow", "winter", "sunset", "insect", "bird", "flower close", "macro", "sign", "plaque", "grave",
	"cemetery", "mural", "festival", "concert", "sport", "stadium", "beach",
	# added after the first test sheets: subjects that are not what a driver sees of the countryside
	"zoo", "aquarium", "parking", "parking lot", "school", "library", "exterior", "entrance", "restaurant",
	"cafe", "store", "shop", "mall", "market", "hotel", "office", "hospital", "garden", "dock", "marina",
	"harbor", "harbour", "pier", "boat", "ship", "laptop", "computer", "phone", "food", "astronaut",
	"view of earth", "from space", "species", "close-up", "closeup", "dog", "cat", "parade", "wedding",
	"protest", "exhibition", "sculpture", "fountain", "graffiti", "tunnel", "construction", "factory",
	"tower", "dam", "spillway", "fire", "wildfire", "smoke", "flood", "railway", "railroad", "tram", "metro",
	"subway", "airplane", "plane", "helicopter", "mosque", "temple", "chapel", "synagogue", "shrine",
	"abbey", "monastery", "tomb", "ruin", "fort", "lighthouse", "billboard", "game", "fair", "rodeo",
	"event", "crowd", "selfie", "mushroom", "fungi", "fungus", "butterfly", "moth", "bee", "spider",
	"lizard", "snake", "frog", "caterpillar", "beetle", "dragonfly", "wasp", "nest", "egg",
	"golf", "bicycle", "bike", "thinkpad", "keyboard", "playground", "court", "swimming", "campus",
	"university", "college", "downtown", "city hall", "goose", "geese", "duck", "deer", "rabbit", "squirrel",
	"turtle", "tortoise", "cottontail", "sunrise", "dusk", "dawn", "pano", "spherical", "equirectangular",
	"tank", "military", "army", "weapon", "vehicle", "truck", "suv", "cuv", "motorcycle", "ghost town", "mine",
	"mining", "power plant", "solar farm", "habitat", "finger", "hand", "male", "female", "orchestra", "band",
	"musician", "snail", "slug", "grasshopper", "larva", "orkester", "rally", "rallycross", "racing", "race",
	"motorsport", "volkswagen", "gränd", "gata", "torg", "torget", "sbb", "crossrail", "amtrak", "bnsf", "csx",
	"union pacific", "norfolk southern", "freight", "bauernhaus", "speicher", "clock", "lamp", "wegweiser",
	"signpost", "cyclist", "cycling", "grenzstein", "boundary stone", "cromlech", "menhir", "megalith",
	"dolmen", "aqueduct", "aqueduto", "convento", "convent", "barragem", "varanda", "rainbow", "magpie",
	"ladybug", "ladybird", "energy centre", "energy center", "car club", "show", "neighborhood", "neighbourhood",
	"country club", "inscription", "mansion", "subdivision", "apartment", "baseball", "football", "soccer",
	"spring training", "label", "specimen", "antweb", "vulture", "flyover", "overpass", "interchange",
	"furnace", "meet", "aaca", "sedan", "coupe", "rear left", "rear right", "front left", "front right", "skate",
	"skatepark", "historical marker", "plantation", "cabin", "cross", "historic site", "gazebo", "redoubt",
	"overhead view", "angled view", "rear view", "side view", "front view", "table", "dinner", "cutlery", "plate",
	"mask", "face shield", "covid", "pandemic", "courthouse", "pepper", "casino", "toyota", "honda", "nissan",
	"chevrolet", "mazda", "hyundai", "subaru", "mercedes", "tesla", "prius", "lincoln continental", "pavilion",
	"coyote",
]
# Patterns: ISS photo ids, iNaturalist uploads ("Genus species 12345678.jpg"), "(Genus species)" in titles.
EXCLUDE_PATTERNS = [
	re.compile(r"\bISS\d", re.I),
	re.compile(r"inaturalist", re.I),
	re.compile(r"^[A-Z][a-z]+ [a-z]+(?: [a-z]+)? \(?\d{5,}"),
	re.compile(r"\([A-Z][a-z]+ [a-z]{3,}\)"),
	re.compile(r"\w(gasse|strasse|straße|weg|laan|straat|vägen|gatan)\s*\d", re.I),  # street addresses
]
RELAXABLE = {"beach", "bridge"}
# Prefix exclusions for titles in the local languages of the regions (titles there are rarely English).
EXCLUDE_PREFIX = [
	# uk / ru
	"церк", "храм", "собор", "каплиц", "часовн", "монастир", "монастыр", "пам'ятн", "памʼятн", "памятн",
	"вокзал", "станці", "станци", "вулиц", "улиц", "будин", "здани", "кладовищ", "кладбищ", "музе",
	"палац", "дворец", "замок", "міст ", "мост ", "площ", "ніч", "ночь", "зим", "сніг", "снег", "інтер'єр",
	"интерьер", "погост", "собак", "кіт ", "кот ", "могил", "лелек", "аист", "захід сонця", "закат",
	"схід сонця", "рассвет", "світанок", "табличк", "вказівник", "знак ", "плотин", "гребл", "маєт", "садиб",
	"усадьб", "руїн", "руин", "гэс", "гес ", "жаб", "лебед", "вілл", "вилл", "смажен", "жарен", "страв", "їж",
	"ресторан", "кафе", "готел", "гостиниц", "олен", "стенд",
	# de / nl / sv
	"kirche", "kapelle", "kerk", "kyrka", "schloss", "bahnhof", "denkmal", "friedhof", "begraafplaats",
	"kyrkogård", "gebäude", "strasse", "straße", "slott", "herrgård", "gård ", "molen",
	# es / pt
	"iglesia", "igreja", "ermita", "capela", "capilla", "castillo", "castelo", "palacio", "palácio",
	"estación", "estação", "cementerio", "cemitério", "monumento", "calle ", "plaza", "praça", "rua ",
]
PREFER = [
	"landscape", "field", "meadow", "forest", "wood", "road", "countryside", "rural", "hill", "valley",
	"steppe", "prairie", "grassland", "pasture", "farm", "polder", "desert", "scrub", "chaparral",
	"savanna", "river bank", "lake shore", "trees", "view", "nature reserve", "national park",
]
PREFER_LOCAL = [  # local-language equivalents, matched as prefixes
	"пейзаж", "поле", "луг", "ліс", "лес", "дорог", "степ", "пагорб", "холм", "долин", "краєвид",
	"вид ", "landschaft", "wiese", "wald", "feld", "weide", "landschap", "weiland", "bos ", "landskap",
	"skog", "åker", "äng", "paisaje", "campo", "dehesa", "montado", "paisagem", "sobreiro", "cerrado",
]
# Not eye-level: rank lower, do not exclude.
DERANK = ["aerial", "drone", "from the air", "from above", "satellite", "luftbild", "luchtfoto"]


def _word_re(words, suffix=r"(?:s|es)?\b"):
	return re.compile(r"\b(" + "|".join(re.escape(w) for w in words) + ")" + suffix, re.I)


EX_RE = {w: _word_re([w]) for w in EXCLUDE}
EXP_RE = re.compile(r"\b(" + "|".join(re.escape(w) for w in EXCLUDE_PREFIX) + ")", re.I)
# English keywords: whole word plus common endings; local-language ones: prefix (inflections).
PREF_RE = {w: re.compile(r"\b(" + re.escape(w) + r")(?:s|es|ed|y|land|lands)?\b", re.I) for w in PREFER}
PREF_RE.update({w: re.compile(r"\b(" + re.escape(w) + ")", re.I) for w in PREFER_LOCAL})
DERANK_RE = _word_re(DERANK, suffix="")

MONTHS = {m: i + 1 for i, m in enumerate(
	["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def strip_tags(s: str) -> str:
	s = re.sub(r"<[^>]+>", " ", s or "")
	return re.sub(r"\s+", " ", html.unescape(s)).strip()


def log(*a):
	print(*a, flush=True)


# --- Commons client -------------------------------------------------------------------------------

class Commons:
	def __init__(self, cache_dir: Path):
		self.s = requests.Session()
		self.s.headers["User-Agent"] = UA
		self.last = 0.0
		self.cache_dir = cache_dir
		(cache_dir / "geo").mkdir(parents=True, exist_ok=True)
		self.info_path = cache_dir / "info.jsonl"
		self.info_cache: dict[str, dict] = {}
		if self.info_path.exists():
			for line in self.info_path.read_text(encoding="utf-8").splitlines():
				if line.strip():
					rec = json.loads(line)
					self.info_cache[rec["title"]] = rec
		self.requests = 0

	def _wait(self, gap):
		d = time.monotonic() - self.last
		if d < gap:
			time.sleep(gap - d)
		self.last = time.monotonic()

	def request(self, method, url, gap=0.5, **kw):
		delay = 3.0
		for attempt in range(8):
			self._wait(gap)
			self.requests += 1
			r = None
			try:
				r = self.s.request(method, url, timeout=90, **kw)
			except requests.RequestException as e:
				log(f"  ! {type(e).__name__} {e}; retry in {delay:.0f}s")
			if r is not None:
				if r.status_code == 200:
					return r
				if r.status_code not in (429, 500, 502, 503, 504):
					r.raise_for_status()
				ra = r.headers.get("Retry-After", "")
				wait = max(delay, float(ra)) if ra.isdigit() else delay
				log(f"  ! HTTP {r.status_code}; retry in {wait:.0f}s")
			else:
				wait = delay
			time.sleep(wait)
			delay = min(delay * 2, 180)
		raise RuntimeError(f"giving up on {url}")

	def api(self, params: dict) -> dict:
		p = {**params, "format": "json", "formatversion": "2", "maxlag": "5"}
		for attempt in range(6):
			data = self.request("POST", API, gap=1.0, data=p).json()
			err = data.get("error")
			if not err:
				return data
			if err.get("code") == "maxlag":
				time.sleep(5 * (attempt + 1))
				continue
			raise RuntimeError(f"API error {err}")
		raise RuntimeError("maxlag persisted")

	def geosearch(self, lat, lon, radius=10000) -> list[dict]:
		key = self.cache_dir / "geo" / f"{lat:.4f}_{lon:.4f}_{radius}.json"
		if key.exists():
			return json.loads(key.read_text(encoding="utf-8"))
		data = self.api({
			"action": "query", "list": "geosearch", "gscoord": f"{lat:.5f}|{lon:.5f}",
			"gsradius": str(radius), "gslimit": "500", "gsnamespace": "6",
		})
		res = data.get("query", {}).get("geosearch", [])
		key.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
		return res

	def info(self, titles: list[str]) -> dict[str, dict]:
		todo = [t for t in dict.fromkeys(titles) if t not in self.info_cache]
		for i in range(0, len(todo), 50):
			batch = todo[i:i + 50]
			params = {
				"action": "query", "titles": "|".join(batch), "prop": "imageinfo|categories",
				"iiprop": "url|extmetadata|size|mime", "iiurlwidth": "800", "iiextmetadatalanguage": "en",
				"iiextmetadatafilter": "DateTimeOriginal|DateTime|ImageDescription|ObjectName|Artist|"
					"LicenseShortName|GPSLatitude|GPSLongitude",
				"cllimit": "max", "clshow": "!hidden",
			}
			recs: dict[str, dict] = {}
			cont: dict = {}
			while True:
				data = self.api({**params, **cont})
				q = data.get("query", {})
				alias = {n["to"]: n["from"] for n in q.get("normalized", [])}
				for p in q.get("pages", []):
					t = alias.get(p["title"], p["title"])
					rec = recs.setdefault(t, {"title": t, "categories": []})
					if p.get("missing") or p.get("invalid"):
						rec["missing"] = True
					ii = (p.get("imageinfo") or [None])[0]
					if ii:
						ext = {k: v.get("value") for k, v in (ii.get("extmetadata") or {}).items()}
						rec.update(
							mime=ii.get("mime"), width=ii.get("width"), height=ii.get("height"),
							url=ii.get("url"), thumburl=ii.get("thumburl"), thumbwidth=ii.get("thumbwidth"),
							thumbheight=ii.get("thumbheight"), descriptionurl=ii.get("descriptionurl"), ext=ext,
						)
					for c in p.get("categories", []) or []:
						if c["title"] not in rec["categories"]:
							rec["categories"].append(c["title"])
				if "continue" not in data:
					break
				cont = data["continue"]
			with self.info_path.open("a", encoding="utf-8") as f:
				for t in batch:
					rec = recs.get(t) or {"title": t, "missing": True, "categories": []}
					self.info_cache[t] = rec
					f.write(json.dumps(rec, ensure_ascii=False) + "\n")
			log(f"    imageinfo {min(i + 50, len(todo))}/{len(todo)}")
		return {t: self.info_cache[t] for t in titles if t in self.info_cache}

	def thumb(self, rec: dict):
		"""(800 px RGB image, original bytes or None if re-encoded); cached on disk."""
		tdir = self.cache_dir / "thumbs"
		tdir.mkdir(exist_ok=True)
		path = tdir / (hashlib.md5(rec["title"].encode("utf-8")).hexdigest() + ".jpg")
		if path.exists():
			data = path.read_bytes()
		else:
			try:
				data = self.request("GET", rec["thumburl"], gap=0.8).content
			except Exception as e:  # one bad thumb must not stop the region
				log(f"  ! thumb failed {rec['title']}: {e}")
				return None
			path.write_bytes(data)
		try:
			img = Image.open(io.BytesIO(data))
			img.load()
		except Exception as e:
			log(f"  ! thumb unreadable {rec['title']}: {e}")
			return None
		if img.format != "JPEG" or img.mode != "RGB" or img.width > 800:
			img = img.convert("RGB")
			if img.width > 800:
				img = img.resize((800, round(img.height * 800 / img.width)), Image.LANCZOS)
			return img, None
		return img, data


# --- filters --------------------------------------------------------------------------------------

def parse_taken(ext: dict):
	"""(iso date string, month, source key) or None. DateTime is used only if DateTimeOriginal has no year."""
	for key in ("DateTimeOriginal", "DateTime"):
		raw = ext.get(key)
		if not raw:
			continue
		m = re.search(r'datetime="(\d{4})-(\d{2})(?:-(\d{2}))?', raw)
		if m:
			y, mo, d = int(m[1]), int(m[2]), int(m[3] or 0)
			if 1 <= mo <= 12:
				return _iso(y, mo, d), mo, key
		s = strip_tags(raw)
		m = re.search(r"\b(1[89]\d\d|20\d\d)[-:/.](\d{1,2})(?:[-:/.](\d{1,2}))?", s)
		if m and 1 <= int(m[2]) <= 12:
			return _iso(int(m[1]), int(m[2]), int(m[3] or 0)), int(m[2]), key
		m = re.search(r"\b(\d{1,2})\.(\d{1,2})\.(1[89]\d\d|20\d\d)\b", s)  # DD.MM.YYYY
		if m and 1 <= int(m[2]) <= 12:
			return _iso(int(m[3]), int(m[2]), int(m[1])), int(m[2]), key
		m = re.search(r"\b(\d{1,2})/(\d{1,2})/(1[89]\d\d|20\d\d)\b", s)  # only unambiguous
		if m and int(m[1]) > 12 and 1 <= int(m[2]) <= 12:
			return _iso(int(m[3]), int(m[2]), int(m[1])), int(m[2]), key
		if m and int(m[2]) > 12 and 1 <= int(m[1]) <= 12:
			return _iso(int(m[3]), int(m[1]), int(m[2])), int(m[1]), key
		m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(?:(\d{1,2}),?\s+)?"
			r"(1[89]\d\d|20\d\d)\b", s, re.I)
		if m:
			mo = MONTHS[m[1].lower()]
			return _iso(int(m[3]), mo, int(m[2] or 0)), mo, key
		m = re.search(r"\b(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+"
			r"(1[89]\d\d|20\d\d)\b", s, re.I)
		if m:
			mo = MONTHS[m[2].lower()]
			return _iso(int(m[3]), mo, int(m[1])), mo, key
		if re.search(r"\b(1[89]\d\d|20\d\d)\b", s):
			return None  # a year without a month: do not fall back to the upload date
	return None


def _iso(y, mo, d):
	return f"{y:04d}-{mo:02d}-{d:02d}" if 1 <= d <= 31 else f"{y:04d}-{mo:02d}"


def clean_title(title: str) -> str:
	title = title.removeprefix("File:")
	return re.sub(r"\.(jpe?g)$", "", title, flags=re.I).replace("_", " ")


def segments_of(rec: dict) -> tuple[str, list[str], str]:
	ext = rec.get("ext") or {}
	cats = [c.removeprefix("Category:") for c in rec.get("categories", [])]
	desc = strip_tags(ext.get("ImageDescription") or "") + " " + strip_tags(ext.get("ObjectName") or "")
	return clean_title(rec["title"]), cats, desc


def text_of(rec: dict) -> tuple[str, str]:
	title, cats, desc = segments_of(rec)
	return title, f"{title} | {' | '.join(cats)} | {desc}"


def excluded_by(text: str, allow: set[str]) -> str | None:
	for w, rx in EX_RE.items():
		if w not in allow and rx.search(text):
			return w
	m = EXP_RE.search(text)
	if m:
		return m[1].lower()
	for rx in EXCLUDE_PATTERNS:
		if rx.search(text):
			return rx.pattern
	return None


def title_prefilter(title: str) -> bool:
	if not re.search(r"\.jpe?g$", title, re.I):
		return False
	return excluded_by(clean_title(title), RELAXABLE) is None


def check(rec: dict, months, allow: set[str]):
	"""Return (ok, reason, taken)."""
	if rec.get("missing") or "mime" not in rec:
		return False, "missing", None
	if rec["mime"] != "image/jpeg":
		return False, "not_jpeg", None
	w, h = rec.get("width") or 0, rec.get("height") or 0
	if w < 1200:
		return False, "small", None
	if w <= h:
		return False, "portrait", None
	if not rec.get("thumburl"):
		return False, "no_thumb", None
	taken = parse_taken(rec.get("ext") or {})
	if not taken:
		return False, "no_date", None
	if taken[1] not in months:
		return False, "season", taken
	_, text = text_of(rec)
	kw = excluded_by(text, allow)
	if kw:
		return False, f"kw:{kw}", taken
	return True, "ok", taken


def _in_name(s: str, m: re.Match) -> bool:
	"""A capitalised keyword right after another capitalised word is part of a place name ('Castro Valley')."""
	if " " in m.group(1) or not m.group(0)[:1].isupper():
		return False
	prev = re.search(r"(\w[\w'’.-]*)\W*$", s[:m.start()])
	return bool(prev and prev.group(1)[:1].isupper())


def _hits(s: str, rx: re.Pattern) -> bool:
	return any(not _in_name(s, m) for m in rx.finditer(s))


def score_of(rec: dict) -> tuple[float, list[str]]:
	"""Title hit 2, category or description hit 1, per keyword; place-name parts do not count."""
	title, cats, desc = segments_of(rec)
	hits = []
	score = 0.0
	for w, rx in PREF_RE.items():
		if _hits(title, rx):
			score += 2.0
		elif any(_hits(c, rx) for c in cats) or _hits(desc, rx):
			score += 1.0
		else:
			continue
		hits.append(w.strip())
	if DERANK_RE.search(text_of(rec)[1]):
		score -= 10.0
		hits.append("-aerial")
	return score, hits


def haversine(a, b):
	la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
	h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
	return 2 * 6371000 * math.asin(math.sqrt(h))


def offset(lat, lon, km, bearing_deg):
	b = math.radians(bearing_deg)
	dlat = km / 111.32 * math.cos(b)
	dlon = km / (111.32 * math.cos(math.radians(lat))) * math.sin(b)
	return lat + dlat, lon + dlon


def author_of(rec: dict) -> str:
	a = strip_tags((rec.get("ext") or {}).get("Artist") or "")
	return a[:120] or "unknown"


# --- colour stats ---------------------------------------------------------------------------------

def colour_stats(img: Image.Image) -> dict:
	a = np.asarray(img.convert("RGB"), dtype=np.uint8)
	h0 = int(round(a.shape[0] * 0.35))
	px = a[h0:].reshape(-1, 3)
	f = px.astype(np.float32) / 255.0
	r, g, b = f[:, 0], f[:, 1], f[:, 2]
	mx = f.max(axis=1)
	mn = f.min(axis=1)
	d = mx - mn
	hue = np.zeros_like(mx)
	nz = d > 1e-6
	rm = nz & (mx == r)
	gm = nz & (mx == g) & ~rm
	bm = nz & ~rm & ~gm
	hue[rm] = np.mod((g - b)[rm] / d[rm], 6.0)
	hue[gm] = (b - r)[gm] / d[gm] + 2.0
	hue[bm] = (r - g)[bm] / d[bm] + 4.0
	hue *= 60.0
	sat = np.where(mx > 0, d / np.maximum(mx, 1e-6), 0.0)
	keep = (mx >= 0.08) & (mx <= 0.95)
	green = keep & (hue >= 60) & (hue <= 170) & (sat >= 0.18)
	dry = keep & (hue >= 25) & (hue < 60) & (sat >= 0.15)
	# for the sanity gate only: vegetation or soil of any tint, and black
	natural = keep & (hue >= 15) & (hue <= 180) & (sat >= 0.08)
	n = int(keep.sum())
	# top quarter for the gate: open sky (blue, or bright and grey) or foliage
	top = a[: max(1, a.shape[0] // 4)].reshape(-1, 3).astype(np.float32) / 255.0
	tmx, tmn = top.max(axis=1), top.min(axis=1)
	tsat = np.where(tmx > 0, (tmx - tmn) / np.maximum(tmx, 1e-6), 0.0)
	tb, tg, tr = top[:, 2], top[:, 1], top[:, 0]
	sky = ((tb >= tr) & (tb >= tg) & (tmx >= 0.45)) | ((tsat < 0.18) & (tmx >= 0.7))
	foliage = (tg >= tb) & (tg >= 0.92 * tr) & (tsat >= 0.12) & (tmx >= 0.08)
	outdoor = float((sky | foliage).mean())
	top_foliage = float(foliage.mean())
	bottom = a[int(a.shape[0] * 0.6):].astype(np.float32).max(axis=2) / 255.0
	top_v, bottom_v = float(tmx.mean()), float(bottom.mean())

	def med(mask):
		if not mask.any():
			return None
		return [int(round(v)) for v in np.median(px[mask], axis=0)]

	return {
		"kept_px": n,
		"green_share": round(float(green.sum()) / n, 4) if n else None,
		"dry_share": round(float(dry.sum()) / n, 4) if n else None,
		"green_rgb": med(green),
		"dry_rgb": med(dry),
		"all_rgb": med(keep),
		"natural_share": round(float(natural.sum()) / len(px), 4),
		"dark_share": round(float((mx < 0.08).sum()) / len(px), 4),
		"top_outdoor": round(outdoor, 4),
		"top_foliage": round(top_foliage, 4),
		"top_v": round(top_v, 4),
		"bottom_v": round(bottom_v, 4),
	}


# Sanity gate on the thumbnail (lower 65 %): reject what is plainly not open land
# (interiors, night shots, sky-only, pavement, screens). Thresholds are loose on purpose.
GATE_NATURAL = 0.25
GATE_DARK = 0.40
GATE_TOP = 0.55


def gate(stats: dict) -> str | None:
	if stats["dark_share"] > GATE_DARK:
		return f"dark {stats['dark_share']:.2f}"
	if stats["natural_share"] < GATE_NATURAL:
		return f"natural {stats['natural_share']:.2f}"
	if stats["top_outdoor"] < GATE_TOP:
		return f"top not sky/foliage {stats['top_outdoor']:.2f}"
	return None


def gate_strict(stats: dict) -> str | None:
	"""For candidates without any landscape keyword: also want a horizon, i.e. a sky brighter than the
	ground or a canopy overhead (drops plates, close-ups on water, building fronts on bright paving)."""
	why = gate(stats)
	if why:
		return why
	if stats["top_v"] < stats["bottom_v"] and stats["top_foliage"] < 0.5:
		return f"no horizon (top V {stats['top_v']:.2f} < ground {stats['bottom_v']:.2f})"
	if stats["natural_share"] < 0.4:
		return f"natural {stats['natural_share']:.2f} (no keyword)"
	return None


def tiny(img: Image.Image) -> np.ndarray:
	"""24x16 colour thumbnail, to drop the same photo uploaded under two titles (or a burst of one view)."""
	return np.asarray(img.convert("RGB").resize((24, 16), Image.BILINEAR), dtype=np.float32)


def same_photo(a: np.ndarray, b: np.ndarray) -> bool:
	return float(np.abs(a - b).mean()) < 8.0


def median_of(values):
	v = [x for x in values if x is not None]
	return round(float(np.median(v)), 4) if v else None


def median_rgb(values):
	v = [x for x in values if x is not None]
	return [int(round(c)) for c in np.median(np.array(v), axis=0)] if v else None


# --- region pipeline ------------------------------------------------------------------------------

class Region:
	def __init__(self, c: Commons, reg):
		self.c = c
		self.id, self.lat, self.lon, self.months, self.note = reg
		self.anchor = (self.lat, self.lon)
		self.cands: dict[str, dict] = {}
		self.points: list = []
		self.stage = ""
		self.passed: list = []
		self.reasons: dict = {}
		self.gate_rejected: list = []

	def add_point(self, plat, plon, radius=10000):
		res = self.c.geosearch(plat, plon, radius)
		self.points.append([round(plat, 4), round(plon, 4), radius, len(res)])
		for g in res:
			t = g["title"]
			d = haversine(self.anchor, (g["lat"], g["lon"]))
			if t not in self.cands or d < self.cands[t]["dist"]:
				self.cands[t] = {"lat": g["lat"], "lon": g["lon"], "dist": d}

	def evaluate(self, allow: set[str]):
		titles = [t for t in self.cands if title_prefilter(t)]
		infos = self.c.info(titles)
		passed, reasons = [], {"title_prefilter": len(self.cands) - len(titles)}
		for t in titles:
			rec = infos.get(t) or {"title": t, "missing": True}
			ok, why, taken = check(rec, self.months, allow)
			key = "keyword" if why.startswith("kw:") else why
			reasons[key] = reasons.get(key, 0) + 1
			if key == "keyword":
				kd = reasons.setdefault("keyword_detail", {})
				kd[why[3:]] = kd.get(why[3:], 0) + 1
			if ok:
				sc, hits = score_of(rec)
				passed.append({"rec": rec, "taken": taken, "score": sc, "hits": hits, "author": author_of(rec),
					"geo": self.cands[t]})
		self.passed, self.reasons = passed, reasons
		log(f"  {self.stage}: {len(self.cands)} geo, {len(passed)} pass filters")

	def select(self, per_region: int) -> list[dict]:
		"""Rank by keyword score, spread authors (greedy penalty, max 4 each), then distance; each pick
		must pass the thumbnail gate, otherwise the next one is tried."""
		pool = sorted(self.passed, key=lambda x: (-x["score"], x["geo"]["dist"]))
		chosen, per_author, rejected = [], {}, []
		while pool and len(chosen) < per_region:
			open_pool = [x for x in pool if per_author.get(x["author"], 0) < 4] or pool
			best = max(open_pool, key=lambda x: (x["score"] - 1.5 * per_author.get(x["author"], 0),
				-x["geo"]["dist"]))
			pool.remove(best)
			got = self.c.thumb(best["rec"])
			if got is None:
				rejected.append([best["rec"]["title"], "download failed"])
				continue
			img, data = got
			stats = colour_stats(img)
			why = gate(stats) if best["score"] > 0 else gate_strict(stats)
			ah = tiny(img)
			if not why and any(same_photo(ah, ch["tiny"]) for ch in chosen):
				why = "duplicate of a chosen photo"
			if why:
				rejected.append([best["rec"]["title"], why])
				continue
			per_author[best["author"]] = per_author.get(best["author"], 0) + 1
			chosen.append({**best, "img": img, "data": data, "stats": stats, "tiny": ah})
		self.gate_rejected = rejected
		log(f"  selected {len(chosen)}, gate rejected {len(rejected)}")
		return chosen

	def run(self, per_region: int) -> list[dict]:
		log(f"[{self.id}] anchor {self.lat},{self.lon}")
		self.stage = "anchor 10 km"
		self.add_point(self.lat, self.lon)
		self.evaluate(set())
		# Too few results = fewer than two candidates with a landscape keyword per wanted photo.
		keyworded = sum(1 for x in self.passed if x["score"] > 0)
		chosen = self.select(per_region) if keyworded >= 2 * per_region else []
		if len(chosen) < per_region:
			self.stage = "anchor + ring 20 km"
			for brg in range(0, 360, 60):
				self.add_point(*offset(self.lat, self.lon, 20, brg))
			self.evaluate(set())
			chosen = self.select(per_region)
		# fewer than 8 photos, or fewer than 12 with a landscape keyword (the rest is fill): widen first
		if len(chosen) < 8 or sum(1 for x in chosen if x["score"] > 0) < 12:
			if self.stage == "anchor 10 km":
				for brg in range(0, 360, 60):
					self.add_point(*offset(self.lat, self.lon, 20, brg))
			self.stage = "anchor + rings 20/40 km"
			for brg in range(0, 360, 45):
				self.add_point(*offset(self.lat, self.lon, 40, brg + 22.5))
			self.evaluate(set())
			chosen = self.select(per_region)
		if len(chosen) < 8:
			self.stage += ", beach/bridge allowed"
			self.evaluate(RELAXABLE)
			chosen = self.select(per_region)
		return chosen


def safe_name(title: str) -> str:
	t = re.sub(r"[^A-Za-z0-9._-]+", "_", clean_title(title)).strip("_")[:70]
	return t or "photo"


def write_region(reg: Region, chosen: list[dict], photos_dir: Path) -> list[dict]:
	rdir = photos_dir / reg.id
	if rdir.exists():
		shutil.rmtree(rdir)
	rdir.mkdir(parents=True)
	out = []
	for i, ch in enumerate(chosen, 1):
		rec, img = ch["rec"], ch["img"]
		fn = f"{i:02d}_{safe_name(rec['title'])}.jpg"
		if ch["data"] is not None:
			(rdir / fn).write_bytes(ch["data"])
		else:
			img.save(rdir / fn, quality=90)
		ext = rec.get("ext") or {}
		stats = {k: ch["stats"][k] for k in ("kept_px", "green_share", "dry_share", "green_rgb", "dry_rgb", "all_rgb")}
		out.append({
			"region": reg.id,
			"title": rec["title"],
			"page_url": rec.get("descriptionurl"),
			"thumb_url": rec.get("thumburl"),
			"file": f"photos/{reg.id}/{fn}",
			"author": ch["author"],
			"license": strip_tags(ext.get("LicenseShortName") or "") or None,
			"date_taken": ch["taken"][0],
			"date_source": ch["taken"][2],
			"lat": ch["geo"]["lat"],
			"lon": ch["geo"]["lon"],
			"dist_km": round(ch["geo"]["dist"] / 1000, 2),
			"width": rec.get("width"),
			"height": rec.get("height"),
			"score": ch["score"],
			"keywords": ch["hits"],
			**stats,
		})
	return out


def font(size):
	for name in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"):
		try:
			return ImageFont.truetype(name, size)
		except OSError:
			pass
	return ImageFont.load_default()


def contact_sheet(rid: str, photos: list[dict], summary: dict, path: Path):
	cols, cw, pad, cap_h, head_h = 4, 400, 8, 22, 46
	thumbs = []
	for p in photos:
		im = Image.open(OUT / p["file"]).convert("RGB")
		im = im.resize((cw, round(im.height * cw / im.width)), Image.LANCZOS)
		thumbs.append((im, p))
	rows = [thumbs[i:i + cols] for i in range(0, len(thumbs), cols)] or [[]]
	row_h = [max((t[0].height for t in r), default=100) + cap_h for r in rows]
	W = cols * cw + (cols + 1) * pad
	H = head_h + sum(row_h) + (len(rows) + 1) * pad
	sheet = Image.new("RGB", (W, H), (24, 24, 24))
	dr = ImageDraw.Draw(sheet)
	fh, fc = font(22), font(13)
	g, d = summary.get("green_share"), summary.get("dry_share")
	sub = f"  {summary['photos']} photos, green {g if g is None else round(g * 100)}%, dry " \
		f"{d if d is None else round(d * 100)}%, green rgb {summary.get('green_rgb')}, dry rgb {summary.get('dry_rgb')}"
	dr.text((pad, 10), rid, fill=(255, 255, 255), font=fh)
	dr.text((pad + dr.textlength(rid, font=fh) + 6, 16), sub, fill=(170, 170, 170), font=fc)
	y = head_h + pad
	for r, rh in zip(rows, row_h):
		x = pad
		for im, p in r:
			sheet.paste(im, (x, y))
			t = p["title"].removeprefix("File:")
			cap = f"{p['date_taken']}  {t[-25:]}"
			dr.text((x + 2, y + im.height + 3), cap, fill=(220, 220, 220), font=fc)
			x += cw + pad
		y += rh + pad
	path.parent.mkdir(parents=True, exist_ok=True)
	sheet.save(path, quality=85)


def main():
	ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	ap.add_argument("--regions", help="comma-separated region ids (default: all)")
	ap.add_argument("--per-region", type=int, default=16)
	args = ap.parse_args()
	sel = set(args.regions.split(",")) if args.regions else None
	regions = [r for r in REGIONS if sel is None or r[0] in sel]
	if sel and len(regions) != len(sel):
		sys.exit(f"unknown regions: {sel - {r[0] for r in regions}}")

	OUT.mkdir(parents=True, exist_ok=True)
	c = Commons(OUT / "cache")
	refs_path = OUT / "refs.json"
	refs = json.loads(refs_path.read_text(encoding="utf-8")) if refs_path.exists() else {}
	region_out = refs.get("regions", {})
	photos_out = [p for p in refs.get("photos", []) if p["region"] not in {r[0] for r in regions}]

	for reg in regions:
		r = Region(c, reg)
		chosen = r.run(args.per_region)
		photos = write_region(r, chosen, OUT / "photos")
		summary = {
			"photos": len(photos),
			"green_share": median_of(p["green_share"] for p in photos),
			"dry_share": median_of(p["dry_share"] for p in photos),
			"green_rgb": median_rgb(p["green_rgb"] for p in photos),
			"dry_rgb": median_rgb(p["dry_rgb"] for p in photos),
			"all_rgb": median_rgb(p["all_rgb"] for p in photos),
		}
		region_out[r.id] = {
			"anchor": list(r.anchor), "months": list(r.months), "note": r.note, "stage": r.stage,
			"geosearch_points": r.points, "candidates": len(r.cands), "passed_filters": len(r.passed),
			"reject_reasons": r.reasons, "gate_rejected": r.gate_rejected, "summary": summary,
			"sheet": f"sheets/{r.id}.jpg",
		}
		photos_out.extend(photos)
		contact_sheet(r.id, photos, summary, OUT / "sheets" / f"{r.id}.jpg")
		log(f"  -> {len(photos)} photos; green {summary['green_share']} dry {summary['dry_share']} "
			f"green {summary['green_rgb']} dry {summary['dry_rgb']}  ({c.requests} requests so far)")
		order = [r[0] for r in REGIONS]
		refs = {
			"generated": dt.datetime.now().isoformat(timespec="seconds"),
			"source": "Wikimedia Commons API (list=geosearch, prop=imageinfo|categories)",
			"colour_method": "800 px thumb; top 35% rows dropped; HSV V in [0.08,0.95]; green = H 60-170 S>=0.18; "
				"dry = H 25-60 S>=0.15; medians in sRGB 0-255. Gate: lower 65% must have >=25% vegetation/soil "
				"pixels (H 15-180, S>=0.08) and <=40% black (V<0.08)",
			"regions": {k: region_out[k] for k in sorted(region_out, key=lambda k: order.index(k) if k in order else 99)},
			"photos": sorted(photos_out, key=lambda p: (order.index(p["region"]) if p["region"] in order else 99,
				p["file"])),
		}
		refs_path.write_text(json.dumps(refs, ensure_ascii=False, indent=1), encoding="utf-8")
	log(f"done: {c.requests} requests")


if __name__ == "__main__":
	main()
