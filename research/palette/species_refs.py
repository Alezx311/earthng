"""Summer crown (foliage) colour of tree species, relative to each other, from Wikimedia Commons photos.

For each species: files of the species' Commons category tree, found with CirrusSearch through
generator=search (one request returns imageinfo for 50 files; the API allows an anonymous client without
contact details about 10 requests a minute, so listing categories one by one is too slow):
  A  incategory:"<habitus / solitary / in summer / in June-August / trees of ...>"   strong
  B  deepcat:"<species>" tree                                                          plain
  C  deepcat:"<species>", incategory:"<species>", incategory:"<its direct subcategories>"  while too few
  S  "<species>" tree (full-text search)                   last fallback
all with filemime:image/jpeg filew:>999, B/C with negative words (bark, leaves, autumn, winter ...), and for
the northern species B/C also with "(June OR July OR August)" (the rendered date on the file page).
Then filtered by date taken (June-August, December-February when the GPS position is south of the
equator; any month for the [any] species) and keywords in title, description and categories, ranked by
preferred words, spread over authors (max 3 each). Colour per photo from the foliage pixels of a 640 px
thumbnail: (a) raw median sRGB, (b) median after a grey-world balance of the whole thumbnail.

Outputs (git-ignored) under data/refs/species/:
  photos/<species>/*.jpg   640 px thumbnails
  sheets/<species>.jpg     contact sheet, 4 columns of 300 px, raw/normalised swatch under each photo
  species.json             per photo metadata + colours, per species summary
  cache/                   search pages, imageinfo and thumbnails for reruns

Run:  .venv/Scripts/python.exe research/palette/species_refs.py [--species pine,birch] [--per-species 20]
"""
from __future__ import annotations

import argparse
import colorsys
import datetime as dt
import hashlib
import html
import io
import json
import re
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "refs" / "species"
API = "https://commons.wikimedia.org/w/api.php"
UA = "EarthNG-reference-collector/1.0 (research script)"
THUMB_W = 640
API_GAP = 8.0  # anonymous Action API: ~10 requests/minute without contact details in the User-Agent (429s count)
THUMB_GAP = 1.0

NORTH_SUMMER = (6, 7, 8)
SOUTH_SUMMER = (12, 1, 2)

# key, Commons categories (Latin names), any month
SPECIES = [
	("pine", ["Pinus sylvestris"], False),
	("spruce", ["Picea abies"], False),
	("fir", ["Abies alba"], False),
	("larch", ["Larix decidua"], False),
	("birch", ["Betula pendula"], False),
	("aspen", ["Populus tremula"], False),
	("poplar", ["Populus nigra", "Populus alba"], False),
	("willow", ["Salix alba"], False),
	("oak", ["Quercus robur"], False),
	("hornbeam", ["Carpinus betulus"], False),
	("beech", ["Fagus sylvatica"], False),
	("ash", ["Fraxinus excelsior"], False),
	("maple", ["Acer platanoides"], False),
	("linden", ["Tilia cordata"], False),
	("elm", ["Ulmus minor", "Ulmus glabra"], False),
	("chestnut", ["Aesculus hippocastanum"], False),
	("walnut", ["Juglans regia"], False),
	("alder", ["Alnus glutinosa"], False),
	("acacia", ["Robinia pseudoacacia"], False),
	("plane", ["Platanus × hispanica"], False),
	("hazel", ["Corylus avellana"], False),
	("rowan", ["Sorbus aucuparia"], False),
	("olive", ["Olea europaea"], False),
	("cypress", ["Cupressus sempervirens"], False),
	("stone_pine", ["Pinus pinea"], False),
	("juniper", ["Juniperus communis", "Juniperus osteosperma"], False),
	("thuja", ["Thuja occidentalis"], False),
	("ponderosa", ["Pinus ponderosa"], False),
	("valley_oak", ["Quercus lobata", "Quercus agrifolia"], False),
	("eucalyptus", ["Eucalyptus globulus"], True),
	("coconut_palm", ["Cocos nucifera"], True),
	("date_palm", ["Phoenix dactylifera"], True),
	("fan_palm", ["Washingtonia filifera", "Washingtonia robusta"], True),
	("banana", ["Musa (genus)"], True),  # Category:Musa is empty on Commons; the genus lives here
	("mango", ["Mangifera indica"], True),
	("live_oak", ["Quercus virginiana"], True),
	("bald_cypress", ["Taxodium distichum"], False),
	("mesquite", ["Prosopis glandulosa", "Prosopis velutina"], True),
	("sagebrush", ["Artemisia tridentata"], True),
	("creosote", ["Larrea tridentata"], True),
]

MONTH_NAMES = ["january", "february", "march", "april", "may", "june", "july", "august", "september",
	"october", "november", "december"]
MONTHS = {m[:3]: i + 1 for i, m in enumerate(MONTH_NAMES)}

# Strong categories, guessed by name (incategory with a missing name just matches nothing).
# Ordered by how often they exist on Commons; the query is cut to one search (300 characters). 'Quality images
# of ...' is left out: mostly cones, needles and bark close-ups, it crowded the first result pages.
STRONG = ["Solitary {}", "{} in summer", "{} in July", "{} in June", "{} in August", "{} (habitus)",
	"{} - habitus", "Habitus of {}", "Trees of {}", "{} trees"]
STRONG_ANY = ["Solitary {}", "{} (habitus)", "{} (cultivated)", "{} - habitus", "Habitus of {}", "Trees of {}",
	"{} trees"]
FILT = "filemime:image/jpeg filew:>999"
NEG = "-bark -leaf -leaves -autumn -winter -snow -herbarium -flower -flowers -blossom -fruit -fruits -cone " \
	"-cones -seed -seeds -bud -buds -illustration -drawing -bonsai -trunk -macro"
MAX_Q = 300  # CirrusSearch query length limit
# Summer words for the northern species in the deepcat searches: most file pages render the date taken with an
# English month name, so this raises the share of June-August photos per result page from ~30 % to ~90 % (the
# date itself is still checked on the metadata). Not used on the strong categories: there it dropped most of
# the summer photos (dates not spelled out on their pages).
SUMMER = "(June OR July OR August)"
REDIRECT = re.compile(r"\{\{\s*(?:category redirect|cat redirect|catredirect|seecat|category redir)\s*\|"
	r"\s*(?:1=)?(?::?Category:)?([^|}]+)", re.I)
TIER_BONUS = {"A": 3.0, "B": 0.0, "C": -0.5, "S": -1.0}
# Subcategories that are not whole crowns in summer leaf (for the subcategory fallback).
BAD_CAT = re.compile(
	r"\b(bark|buds?|flowers?|flowering|in flower|inflorescences?|blossoms?|fruits?|fruiting|leaves|leaf|foliage|"
	r"cones?|seeds?|seedlings?|saplings?|pollen|wood|timber|trunks?|roots?|herbarium|illustrations?|drawings?|"
	r"art|historical|microscopic|maps?|diseases|disorders|pests|galls?|dead|snow|winter|autumn|spring|"
	r"incidental|cultivars?|bonsai|stumps?|stamps?|needles|branches|twigs|by month|by country|by season|"
	r"by location|low quality|uses|animals|people|nuts|coconuts|bananas|olives|dates)\b", re.I)

# --- keyword filters on the file (title, description, categories) ---------------------------------
EXCLUDE = [
	"leaf", "leaves", "bark", "trunk", "flower", "flowering", "blossom", "fruit", "fruiting", "cone", "seed",
	"seedling", "sapling", "bud", "autumn", "fall", "herbarium", "illustration", "drawing", "scan", "scanned",
	"macro", "close-up", "closeup", "close up", "detail", "winter", "snow", "snowy", "bonsai", "timber",
	"sawmill", "lumber", "wooden", "catkin", "inflorescence", "pollen", "twig", "branch", "needle", "gall",
	"insect", "caterpillar", "fungus", "fungi", "mushroom", "stump", "root", "acorn", "nut", "conker",
	"painting", "stamp", "map", "microscopy", "dead", "felled", "nursery", "pest", "disease", "frost",
	"hoarfrost", "rime", "kernel", "husk", "petiole", "shoot",
]
EXCLUDE_EXACT = ["coconuts", "bananas", "mangoes", "mangos", "olives", "walnuts", "chestnuts", "dates (fruit)",
	"art", "in art"]
EXCLUDE_LOCAL = [  # prefixes in common local languages of the uploads
	"blätter", "blatt ", "rinde", "borke", "zapfen", "blüte", "früchte", "herbst", "schnee", "knospe", "raureif",
	"rauhreif", "feuilles", "écorce", "automne", "hiver", "neige", "bladeren", "schors", "herfst", "sneeuw",
	"liście", "szyszk", "jesień", "jesien", "zimą", "листя", "листок", "листья", "кора ", "шишк", "осінь",
	"осень", "взимку", "зимой", "сніг", "снег", "hojas", "corteza", "otoño", "invierno", "nieve",
]
WOOD_TEXT = re.compile(r"\bwood (grain|texture|sample|section|cross[- ]section|structure|veneer|plank|board)s?\b",
	re.I)
WOOD_CAT = re.compile(r"(\bwood$|\(wood\))", re.I)
SPECIMEN = re.compile(r"\bspecimens?\b(?!\s+trees?)", re.I)
EX_RE = re.compile(r"\b(" + "|".join(re.escape(w) for w in EXCLUDE) + r")(?:s|es)?\b", re.I)
EXX_RE = re.compile(r"(?<!\w)(" + "|".join(re.escape(w) for w in EXCLUDE_EXACT) + r")(?!\w)", re.I)
EXL_RE = re.compile(r"(?<!\w)(" + "|".join(re.escape(w) for w in EXCLUDE_LOCAL) + ")", re.I)
# word: (weight in the title, weight in description/categories); forest/park/landscape weigh less, they
# favour views where the tree is small.
PREFER = {"tree": (2, 1), "habitus": (2, 1), "habit": (2, 1), "crown": (2, 1), "whole": (2, 1),
	"solitary": (2, 1), "forest": (1, 0.5), "park": (1, 0.5), "landscape": (1, 0.5)}
PREF_RE = {w: re.compile(r"\b" + w + r"(?:s|es)?\b", re.I) for w in PREFER}


def log(*a):
	print(*a, flush=True)


def strip_tags(s: str) -> str:
	s = re.sub(r"<[^>]+>", " ", s or "")
	return re.sub(r"\s+", " ", html.unescape(s)).strip()


def clean_title(title: str) -> str:
	title = title.removeprefix("File:")
	return re.sub(r"\.(jpe?g)$", "", title, flags=re.I).replace("_", " ")


def safe_name(title: str) -> str:
	t = re.sub(r"[^A-Za-z0-9._-]+", "_", clean_title(title)).strip("_")[:70]
	return t or "photo"


# --- Commons client -------------------------------------------------------------------------------

class Commons:
	def __init__(self, cache: Path):
		self.s = requests.Session()
		self.s.headers["User-Agent"] = UA
		self.last = {"api": 0.0, "thumb": 0.0}
		self.gap = {"api": API_GAP, "thumb": THUMB_GAP}  # widened after a 429, narrowed after a run of 200s
		self.streak = {"api": 0, "thumb": 0}
		self.requests = {"api": 0, "thumb": 0}
		self.cache = cache
		for sub in ("search", "thumbs"):
			(cache / sub).mkdir(parents=True, exist_ok=True)
		self.info_path = cache / "info.jsonl"
		self.info: dict[str, dict] = {}
		if self.info_path.exists():
			for line in self.info_path.read_text(encoding="utf-8").splitlines():
				if line.strip():
					rec = json.loads(line)
					self.info[rec["title"]] = rec

	def request(self, kind, method, url, **kw):
		base = API_GAP if kind == "api" else THUMB_GAP
		delay = 10.0
		for _ in range(40):
			d = time.monotonic() - self.last[kind]
			if d < self.gap[kind]:
				time.sleep(self.gap[kind] - d)
			self.last[kind] = time.monotonic()
			self.requests[kind] += 1
			r = None
			try:
				r = self.s.request(method, url, timeout=90, **kw)
			except requests.RequestException as e:
				log(f"  ! {type(e).__name__}; retry in {delay:.0f}s")
			if r is not None:
				if r.status_code == 200:
					self.streak[kind] += 1
					if self.streak[kind] >= 5:
						self.gap[kind] = max(base, self.gap[kind] * 0.85)
						self.streak[kind] = 0
					return r
				if r.status_code not in (429, 500, 502, 503, 504):
					r.raise_for_status()
				if r.status_code == 429:
					self.gap[kind] = min(3 * base, self.gap[kind] * 1.4)
					self.streak[kind] = 0
				ra = r.headers.get("Retry-After", "")
				# the window resets at Retry-After; waiting longer only loses the slot to other clients
				wait = float(ra) + 1.0 if ra.isdigit() else delay
				log(f"  ! HTTP {r.status_code}; retry in {wait:.0f}s (gap now {self.gap[kind]:.0f}s)")
			else:
				wait = delay
			time.sleep(wait)
			self.last[kind] = time.monotonic() - self.gap[kind]  # retry right after the wait, no extra gap
			delay = min(delay * 2, 60)
		raise RuntimeError(f"giving up on {url}")

	def api(self, params: dict) -> dict:
		p = {**params, "format": "json", "formatversion": "2", "maxlag": "5"}
		for attempt in range(6):
			data = self.request("api", "POST", API, data=p).json()
			err = data.get("error")
			if not err:
				return data
			if err.get("code") == "maxlag":
				time.sleep(5 * (attempt + 1))
				continue
			raise RuntimeError(f"API error {err}")
		raise RuntimeError("maxlag persisted")

	def _cache_path(self, key: str) -> Path:
		return self.cache / "search" / (hashlib.md5(key.encode("utf-8")).hexdigest() + ".json")

	def subcats(self, cat: str) -> list[str]:
		path = self._cache_path(f"subcats|{cat}")
		if path.exists():
			return json.loads(path.read_text(encoding="utf-8"))["subcats"]
		d = self.api({"action": "query", "list": "categorymembers", "cmtitle": cat, "cmtype": "subcat",
			"cmlimit": "500"})
		subs = [m["title"] for m in d.get("query", {}).get("categorymembers", [])]
		path.write_text(json.dumps({"cat": cat, "subcats": subs}, ensure_ascii=False), encoding="utf-8")
		return subs

	def search_page(self, query: str, offset: int) -> tuple[list[str], int | None]:
		"""One page (50) of generator=search with imageinfo + categories; (titles in rank order, next offset)."""
		key = f"gsearch|{query}|{offset}"
		path = self._cache_path(key)
		if path.exists():
			d = json.loads(path.read_text(encoding="utf-8"))
			if all(t in self.info for t in d["titles"]):
				return d["titles"], d["next"]
		params = {
			"action": "query", "generator": "search", "gsrsearch": query, "gsrnamespace": "6", "gsrlimit": "50",
			"gsroffset": str(offset), "prop": "imageinfo|categories", "iiprop": "url|extmetadata|size|mime",
			"iiurlwidth": str(THUMB_W), "iiextmetadatalanguage": "en",
			"iiextmetadatafilter": "DateTimeOriginal|DateTime|ImageDescription|ObjectName|Artist|"
				"LicenseShortName|GPSLatitude|GPSLongitude",
			"cllimit": "max", "clshow": "!hidden",
		}
		recs: dict[str, dict] = {}
		rank: dict[str, int] = {}
		cont: dict = {}
		nxt = None
		while True:
			data = self.api({**params, **cont})
			for p in data.get("query", {}).get("pages", []):
				t = p["title"]
				rec = recs.setdefault(t, {"title": t, "categories": []})
				if "index" in p:
					rank[t] = p["index"]
				if p.get("missing") or p.get("invalid"):
					rec["missing"] = True
				ii = (p.get("imageinfo") or [None])[0]
				if ii:
					ext = {k: v.get("value") for k, v in (ii.get("extmetadata") or {}).items()}
					rec.update(mime=ii.get("mime"), width=ii.get("width"), height=ii.get("height"),
						thumburl=ii.get("thumburl"), descriptionurl=ii.get("descriptionurl"), ext=ext)
				for c in p.get("categories", []) or []:
					if c["title"] not in rec["categories"]:
						rec["categories"].append(c["title"])
			c = data.get("continue")
			if not c:
				break
			if any(k.endswith("continue") and k != "continue" for k in c):  # props not complete yet
				cont = c
				continue
			nxt = int(c["gsroffset"]) if "gsroffset" in c else None
			break
		titles = sorted(recs, key=lambda t: rank.get(t, 9999))
		with self.info_path.open("a", encoding="utf-8") as f:
			for t in titles:
				self.info[t] = recs[t]
				f.write(json.dumps(recs[t], ensure_ascii=False) + "\n")
		path.write_text(json.dumps({"key": key, "titles": titles, "next": nxt}, ensure_ascii=False),
			encoding="utf-8")
		return titles, nxt

	def redirect_target(self, cat: str) -> str | None:
		path = self._cache_path(f"redirect|{cat}")
		if path.exists():
			return json.loads(path.read_text(encoding="utf-8"))["target"]
		d = self.api({"action": "query", "titles": cat, "prop": "revisions", "rvprop": "content", "rvslots": "main"})
		pages = d.get("query", {}).get("pages", [])
		target = None
		if pages and pages[0].get("revisions"):
			m = REDIRECT.search(pages[0]["revisions"][0]["slots"]["main"].get("content", ""))
			target = m[1].strip() if m else None
		path.write_text(json.dumps({"cat": cat, "target": target}, ensure_ascii=False), encoding="utf-8")
		return target

	def thumb(self, rec: dict) -> tuple[Image.Image, bytes] | None:
		"""640 px wide RGB thumbnail and its JPEG bytes; the API serves a standard size (960), resized here."""
		path = self.cache / "thumbs" / (hashlib.md5(rec["title"].encode("utf-8")).hexdigest() + ".jpg")
		if path.exists():
			data = path.read_bytes()
			img = Image.open(io.BytesIO(data))
			img.load()
			return img.convert("RGB"), data
		try:
			raw = self.request("thumb", "GET", rec["thumburl"]).content
			img = Image.open(io.BytesIO(raw))
			img.load()
		except Exception as e:  # one bad thumb must not stop the species
			log(f"  ! thumb failed {rec['title']}: {e}")
			return None
		img = img.convert("RGB")
		if img.width != THUMB_W:
			img = img.resize((THUMB_W, max(1, round(img.height * THUMB_W / img.width))), Image.LANCZOS)
		buf = io.BytesIO()
		img.save(buf, "JPEG", quality=92)
		data = buf.getvalue()
		path.write_bytes(data)
		return img, data


# --- filters --------------------------------------------------------------------------------------

def parse_taken(ext: dict):
	"""(iso date, month, source key) or None. DateTime is used only if DateTimeOriginal is absent."""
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
			return None  # a year without a month
	return None


def _iso(y, mo, d):
	return f"{y:04d}-{mo:02d}-{d:02d}" if 1 <= d <= 31 else f"{y:04d}-{mo:02d}"


def month_from_cats(cats: list[str]):
	"""Month from the file's own categories ('X in July', 'July 2015 in Y'), only if unambiguous."""
	found = set()
	for c in cats:
		for m in re.finditer(r"\b(" + "|".join(MONTH_NAMES) + r")\b", c, re.I):
			found.add(MONTH_NAMES.index(m[1].lower()) + 1)
	return found.pop() if len(found) == 1 else None


def gps_lat(ext: dict):
	try:
		return float(strip_tags(ext.get("GPSLatitude") or ""))
	except ValueError:
		return None


def text_parts(rec: dict) -> tuple[str, str, list[str]]:
	ext = rec.get("ext") or {}
	desc = strip_tags(ext.get("ImageDescription") or "") + " " + strip_tags(ext.get("ObjectName") or "")
	cats = [c.removeprefix("Category:") for c in rec.get("categories", [])]
	return clean_title(rec["title"]), desc, cats


def excluded_by(rec: dict) -> str | None:
	title, desc, cats = text_parts(rec)
	for part in [title, desc] + cats:
		m = (EX_RE.search(part) or EXX_RE.search(part) or EXL_RE.search(part) or WOOD_TEXT.search(part)
			or SPECIMEN.search(part))
		if m:
			return m[0].lower()
	for c in cats:
		if WOOD_CAT.search(c):
			return "wood (category)"
	return None


def check(rec: dict, any_month: bool):
	"""(ok, reason, taken)."""
	if rec.get("missing") or "mime" not in rec:
		return False, "missing", None
	if rec["mime"] != "image/jpeg":
		return False, "not_jpeg", None
	if (rec.get("width") or 0) < 1000:
		return False, "small", None
	if not rec.get("thumburl"):
		return False, "no_thumb", None
	ext = rec.get("ext") or {}
	taken = parse_taken(ext)
	if not taken:
		mo = month_from_cats(text_parts(rec)[2])
		if mo:
			taken = (f"month {mo:02d}", mo, "category")
	if not any_month:
		if not taken:
			return False, "no_date", None
		lat = gps_lat(ext)
		months = SOUTH_SUMMER if lat is not None and lat < 0 else NORTH_SUMMER
		if taken[1] not in months:
			return False, "season", taken
	kw = excluded_by(rec)
	if kw:
		return False, f"kw:{kw}", taken
	return True, "ok", taken


def score_of(rec: dict, tier: str) -> tuple[float, list[str]]:
	title, desc, cats = text_parts(rec)
	score, hits = TIER_BONUS[tier], []
	for w, rx in PREF_RE.items():
		if rx.search(title):
			score += PREFER[w][0]
		elif rx.search(desc) or any(rx.search(c) for c in cats):
			score += PREFER[w][1]
		else:
			continue
		hits.append(w)
	return score, hits


def author_of(rec: dict) -> str:
	return strip_tags((rec.get("ext") or {}).get("Artist") or "")[:80] or "unknown"


# --- candidates -----------------------------------------------------------------------------------

class Gather:
	"""Search results of a species, each title with its best tier, and which of them pass the filters."""

	def __init__(self, c: Commons, latin: list[str], any_month: bool):
		self.c = c
		self.latin = latin
		self.any_month = any_month
		self.roots = list(latin)
		self.files: dict[str, str] = {}  # title -> tier
		self.queries: list[list] = []  # [query, tier, pages, results]
		self.passed: dict[str, dict] = {}
		self.reasons: dict = {}

	def _admit(self, t: str, tier: str):
		old = self.files.get(t)
		if old is None or TIER_BONUS[tier] > TIER_BONUS[old]:
			self.files[t] = tier
		if old is not None:
			if t in self.passed:
				self.passed[t]["tier"] = self.files[t]
			return
		rec = self.c.info.get(t) or {"title": t, "missing": True}
		ok, why, taken = check(rec, self.any_month)
		key = "keyword" if why.startswith("kw:") else why
		self.reasons[key] = self.reasons.get(key, 0) + 1
		if key == "keyword":
			kd = self.reasons.setdefault("keyword_detail", {})
			kd[why[3:]] = kd.get(why[3:], 0) + 1
		if ok:
			self.passed[t] = {"rec": rec, "taken": taken, "author": author_of(rec), "tier": self.files[t]}

	def usable(self) -> int:
		"""Passing files the author cap (3 each) lets through."""
		n: dict[str, int] = {}
		for x in self.passed.values():
			n[x["author"]] = n.get(x["author"], 0) + 1
		return sum(min(v, 3) for v in n.values())

	def run(self, query: str, tier: str, max_pages: int, stop_at: int) -> int:
		if len(query) > MAX_Q:
			query = query[:MAX_Q].rsplit(" ", 1)[0]
		offset, pages, n = 0, 0, 0
		while offset is not None and pages < max_pages and self.usable() < stop_at:
			titles, offset = self.c.search_page(query, offset)
			pages += 1
			n += len(titles)
			for t in titles:
				self._admit(t, tier)
		self.queries.append([query, tier, pages, n])
		if pages:
			log(f"    {tier} {pages}p {n} files -> {len(self.passed)} pass, {self.usable()} usable  | {query[:100]}")
		return n

	def strong_queries(self, root: str) -> list[str]:
		names = [p.format(root) for p in (STRONG_ANY if self.any_month else STRONG)]
		cur = []
		for nm in names:  # one query: as many names as fit
			if len(f'incategory:"{"|".join(cur + [nm])}" {FILT}') > MAX_Q:
				break
			cur.append(nm)
		return [f'incategory:"{"|".join(cur)}" {FILT}']

	def deep_query(self, root: str, word: str = "") -> str:
		parts = [f'deepcat:"{root}"', word, "" if self.any_month else SUMMER, FILT, NEG]
		return " ".join(x for x in parts if x)

	def subcat_queries(self, root: str) -> list[str]:
		"""incategory:"<sub1|sub2|...>" over the root's direct subcategories that are not organs/art/winter."""
		subs = [x.removeprefix("Category:") for x in self.c.subcats("Category:" + root)]
		subs = [x for x in subs if not BAD_CAT.search(x)]
		tail = " ".join(x for x in ("" if self.any_month else SUMMER, FILT) if x)
		out, cur = [], []
		for nm in subs:
			if cur and len(f'incategory:"{"|".join(cur + [nm])}" {tail}') > MAX_Q:
				out.append(cur)
				cur = []
			cur.append(nm)
		if cur:
			out.append(cur)
		return [f'incategory:"{"|".join(ch)}" {tail}' for ch in out[:3]]

	def text_query(self, root: str) -> str:
		"""Full-text fallback (not bound to the category tree)."""
		parts = [f'"{root}" tree', "" if self.any_month else SUMMER, FILT, NEG]
		return " ".join(x for x in parts if x)

	def collect(self, per: int):
		pool = int(1.5 * per)
		for i, root in enumerate(self.roots):
			got = 0
			for q in self.strong_queries(root):
				got += self.run(q, "A", 3, pool)
			got += self.run(self.deep_query(root, "tree"), "B", 2, pool)
			if got == 0:
				target = self.c.redirect_target("Category:" + root)
				if target:
					log(f"  Category:{root} -> Category:{target}")
					self.roots[i] = target
					for q in self.strong_queries(target):
						self.run(q, "A", 3, pool)
					self.run(self.deep_query(target, "tree"), "B", 2, pool)
		if self.usable() < pool:
			for root in self.roots:
				self.run(self.deep_query(root), "C", 2, pool)
		if self.usable() < per:  # deepcat silently cuts off large category trees (Acer platanoides: 4 files)
			for root in self.roots:
				self.run(self.deep_query(root).replace("deepcat:", "incategory:", 1), "C", 2, pool)
				for q in self.subcat_queries(root):
					self.run(q, "C", 2, pool)
				self.run(self.text_query(root), "S", 2, pool)


# --- colour ---------------------------------------------------------------------------------------

def hsv(a: np.ndarray):
	r, g, b = a[..., 0], a[..., 1], a[..., 2]
	mx = a.max(axis=-1)
	mn = a.min(axis=-1)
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
	return hue, sat, mx


def hsl_of(rgb) -> list[float] | None:
	if rgb is None:
		return None
	h, l, s = colorsys.rgb_to_hls(*(x / 255.0 for x in rgb))
	return [round(h * 360, 1), round(s * 100, 1), round(l * 100, 1)]


def to255(v) -> list[int]:
	return [int(round(float(x) * 255)) for x in v]


def analyse(img: Image.Image) -> dict:
	a = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
	H = a.shape[0]
	hue, sat, val = hsv(a)
	top = max(1, int(round(H * 0.08)))
	sky = ((hue >= 180) & (hue <= 250) & (sat > 0.15)) | (val > 0.85)
	start = top if float(sky[:top].mean()) > 0.5 else 0
	fol = (hue >= 50) & (hue <= 170) & (sat >= 0.15) & (val >= 0.10) & (val <= 0.90)
	fol[:start] = False
	share = float(fol.sum()) / ((H - start) * a.shape[1])
	means = a.reshape(-1, 3).mean(axis=0)
	scale = means.mean() / np.maximum(means, 1e-6)
	an = np.clip(a * scale, 0.0, 1.0)
	upper = fol.copy()
	upper[int(round(H * 0.7)):] = False
	# Crown variant: the strict mask drops the darkest and greyest crown pixels (backlit spruce/fir crowns are
	# often V < 0.10 or S < 0.15) and keeps the lawn below them. Here: rows down to the horizon (the end of the
	# first run of rows that are >= 5 % sky, gaps up to 3 % of the height allowed; at least half the height; all
	# rows if there is no sky), S >= 0.10, V >= 0.04.
	sky_any = ((hue >= 180) & (hue <= 250) & (sat > 0.15)) | ((val > 0.85) & (sat < 0.25))
	sky_rows = np.nonzero(sky_any.mean(axis=1) >= 0.05)[0]
	if sky_rows.size:
		end, gap = int(sky_rows[0]), max(2, int(round(H * 0.03)))
		for i in sky_rows[1:]:
			if i - end > gap:
				break
			end = int(i)
		horizon = max(end + 1, int(round(H * 0.5)))
	else:
		horizon = H
	crown = (hue >= 50) & (hue <= 170) & (sat >= 0.10) & (val >= 0.04) & (val <= 0.90) & ~sky_any
	crown[:start] = False
	crown[horizon:] = False
	out = {"foliage_share": round(share, 4), "foliage_px": int(fol.sum()), "sky_rows_dropped": bool(start),
		"grey_world_scale": [round(float(x), 3) for x in scale], "horizon": round(horizon / H, 3),
		"crown_px": int(crown.sum())}
	if fol.sum() >= 500:
		out["raw_rgb"] = to255(np.median(a[fol], axis=0))
		out["norm_rgb"] = to255(np.median(an[fol], axis=0))
		out["norm_upper_rgb"] = to255(np.median(an[upper], axis=0)) if upper.sum() >= 500 else None
		if crown.sum() >= 500:
			out["crown_raw_rgb"] = to255(np.median(a[crown], axis=0))
			out["crown_norm_rgb"] = to255(np.median(an[crown], axis=0))
	return out


MIN_SHARE = 0.10


def gate(st: dict) -> str | None:
	if "raw_rgb" not in st:
		return f"foliage px {st['foliage_px']}"
	if st["foliage_share"] < MIN_SHARE:
		return f"foliage share {st['foliage_share']:.2f}"
	return None


def median_rgb(values):
	v = [x for x in values if x is not None]
	return [int(round(c)) for c in np.median(np.array(v, dtype=float), axis=0)] if v else None


def spread(values):
	v = np.array([x for x in values if x is not None], dtype=float)
	if not len(v):
		return None
	p25, p50, p75 = np.percentile(v, [25, 50, 75])
	rng = np.random.default_rng(0)
	boot = np.median(rng.choice(v, size=(2000, len(v)), replace=True), axis=1)
	lo, hi = np.percentile(boot, [2.5, 97.5])
	return {"median": round(float(p50), 1), "p25": round(float(p25), 1), "p75": round(float(p75), 1),
		"iqr": round(float(p75 - p25), 1), "std": round(float(v.std()), 1), "min": round(float(v.min()), 1),
		"max": round(float(v.max()), 1), "median_ci95": [round(float(lo), 1), round(float(hi), 1)]}


# --- species pipeline -----------------------------------------------------------------------------

def select(c: Commons, passed: list[dict], n: int, max_tries: int):
	for x in passed:
		x["score"], x["hits"] = score_of(x["rec"], x["tier"])
	pool = sorted(passed, key=lambda x: (-x["score"], x["rec"]["title"]))
	chosen, per_author, rejected, tries = [], {}, [], 0
	while pool and len(chosen) < n and tries < max_tries:
		open_pool = [x for x in pool if per_author.get(x["author"], 0) < 3]
		if not open_pool:
			break
		best = max(open_pool, key=lambda x: x["score"] - 1.5 * per_author.get(x["author"], 0))
		pool.remove(best)
		tries += 1
		got = c.thumb(best["rec"])
		if got is None:
			rejected.append([best["rec"]["title"], "download failed"])
			continue
		img, data = got
		st = analyse(img)
		why = gate(st)
		if why:
			rejected.append([best["rec"]["title"], why])
			continue
		per_author[best["author"]] = per_author.get(best["author"], 0) + 1
		chosen.append({**best, "img": img, "data": data, "stats": st})
	return chosen, rejected


def write_photos(key: str, chosen: list[dict]) -> list[dict]:
	sdir = OUT / "photos" / key
	if sdir.exists():
		shutil.rmtree(sdir)
	sdir.mkdir(parents=True)
	out = []
	for i, ch in enumerate(chosen, 1):
		rec, st = ch["rec"], ch["stats"]
		fn = f"{i:02d}_{safe_name(rec['title'])}.jpg"
		(sdir / fn).write_bytes(ch["data"])
		ext = rec.get("ext") or {}
		out.append({
			"species": key,
			"title": rec["title"],
			"page_url": rec.get("descriptionurl"),
			"file": f"photos/{key}/{fn}",
			"author": ch["author"],
			"license": strip_tags(ext.get("LicenseShortName") or "") or None,
			"date_taken": ch["taken"][0] if ch["taken"] else None,
			"date_source": ch["taken"][2] if ch["taken"] else None,
			"gps_lat": gps_lat(ext),
			"width": rec.get("width"),
			"height": rec.get("height"),
			"tier": ch["tier"],
			"score": ch["score"],
			"keywords": ch["hits"],
			**st,
			"raw_hsl": hsl_of(st["raw_rgb"]),
			"norm_hsl": hsl_of(st["norm_rgb"]),
			"crown_norm_hsl": hsl_of(st.get("crown_norm_rgb")),
		})
	return out


def summarise(photos: list[dict]) -> dict:
	raw = median_rgb(p["raw_rgb"] for p in photos)
	norm = median_rgb(p["norm_rgb"] for p in photos)
	upper = median_rgb(p.get("norm_upper_rgb") for p in photos)
	craw = median_rgb(p.get("crown_raw_rgb") for p in photos)
	cnorm = median_rgb(p.get("crown_norm_rgb") for p in photos)
	return {
		"photos": len(photos),
		"raw_rgb": raw, "raw_hsl": hsl_of(raw),
		"norm_rgb": norm, "norm_hsl": hsl_of(norm),
		"norm_upper_rgb": upper, "norm_upper_hsl": hsl_of(upper),
		"crown_raw_rgb": craw, "crown_raw_hsl": hsl_of(craw),
		"crown_norm_rgb": cnorm, "crown_norm_hsl": hsl_of(cnorm),
		"foliage_share": round(float(np.median([p["foliage_share"] for p in photos])), 3) if photos else None,
		"spread": {
			"raw_light": spread(p["raw_hsl"][2] for p in photos),
			"norm_light": spread(p["norm_hsl"][2] for p in photos),
			"norm_hue": spread(p["norm_hsl"][0] for p in photos),
			"norm_sat": spread(p["norm_hsl"][1] for p in photos),
			"crown_norm_light": spread(p["crown_norm_hsl"][2] for p in photos if p.get("crown_norm_hsl")),
			"crown_norm_hue": spread(p["crown_norm_hsl"][0] for p in photos if p.get("crown_norm_hsl")),
		},
	}


# --- contact sheet --------------------------------------------------------------------------------

def font(size):
	for name in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"):
		try:
			return ImageFont.truetype(name, size)
		except OSError:
			pass
	return ImageFont.load_default()


def contact_sheet(key: str, latin: list[str], photos: list[dict], summary: dict, path: Path):
	cols, cw, pad, cap_h, head_h = 4, 300, 8, 40, 62
	thumbs = []
	for p in photos:
		im = Image.open(OUT / p["file"]).convert("RGB")
		im = im.resize((cw, round(im.height * cw / im.width)), Image.LANCZOS)
		thumbs.append((im, p))
	rows = [thumbs[i:i + cols] for i in range(0, len(thumbs), cols)] or [[]]
	row_h = [max((t[0].height for t in r), default=60) + cap_h for r in rows]
	W = cols * cw + (cols + 1) * pad
	H = head_h + sum(row_h) + (len(rows) + 1) * pad
	sheet = Image.new("RGB", (W, H), (24, 24, 24))
	dr = ImageDraw.Draw(sheet)
	fh, fc = font(20), font(12)
	dr.text((pad, 6), f"{key}  ({', '.join(latin)})  {summary['photos']} photos", fill=(255, 255, 255), font=fh)
	x = pad
	for label, rgb in (("raw", summary.get("raw_rgb")), ("normalised", summary.get("norm_rgb")),
			("crown", summary.get("crown_norm_rgb"))):
		if rgb:
			dr.rectangle([x, 34, x + 40, 56], fill=tuple(rgb))
			txt = f"{label} {tuple(rgb)} hsl {tuple(hsl_of(rgb))}"
			dr.text((x + 46, 38), txt, fill=(200, 200, 200), font=fc)
			x += 46 + int(dr.textlength(txt, font=fc)) + 24
	y = head_h + pad
	for r, rh in zip(rows, row_h):
		x = pad
		for im, p in r:
			sheet.paste(im, (x, y))
			cy = y + im.height + 3
			dr.rectangle([x, cy, x + 22, cy + 14], fill=tuple(p["raw_rgb"]))
			dr.rectangle([x + 24, cy, x + 46, cy + 14], fill=tuple(p["norm_rgb"]))
			if p.get("crown_norm_rgb"):
				dr.rectangle([x + 48, cy, x + 70, cy + 14], fill=tuple(p["crown_norm_rgb"]))
			dr.text((x + 76, cy), f"{p['date_taken']}  fol {round(p['foliage_share'] * 100)}%  "
				f"L {p['norm_hsl'][2]:.0f}", fill=(220, 220, 220), font=fc)
			dr.text((x + 2, cy + 17), clean_title(p["title"])[:44], fill=(150, 150, 150), font=fc)
			x += cw + pad
		y += rh + pad
	path.parent.mkdir(parents=True, exist_ok=True)
	sheet.save(path, quality=88)


# --- main -----------------------------------------------------------------------------------------

METHOD = {
	"search": f"generator=search: A incategory:<strong category names>, B deepcat:<species> tree, then while too few: "
		f"C deepcat:<species>, C incategory:<species>, C incategory:<its direct subcategories minus organs/art/"
		f"winter>, S full-text '<species> tree'; all with '{FILT}', B/C/S with "
		f"'{NEG}' and, for northern species, '{SUMMER}'; stop once 1.5x the wanted photos pass the filters (counting "
		"at most 3 per author)",
	"thumbnail": f"{THUMB_W} px wide (Commons standard 960 px thumb, Lanczos-resized)",
	"foliage": "HSV hue 50-170 deg, S >= 0.15, V 0.10-0.90; top 8% rows dropped if >50% of them are sky "
		"(hue 180-250 with S > 0.15, or V > 0.85)",
	"raw_rgb": "per-channel median of the foliage pixels, sRGB 0-255",
	"norm_rgb": "same pixels after a grey-world balance (channels scaled so the whole thumbnail's mean R, G, B "
		"are equal, clipped)",
	"norm_upper_rgb": "as norm_rgb, foliage pixels in the upper 70% of rows only (less lawn/grass)",
	"crown_*_rgb": "hue 50-170, S >= 0.10, V 0.04-0.90, not sky, rows above the horizon (end of the first run of "
		"rows with >= 5% sky, at least half the height; all rows if no sky): keeps dark/grey backlit conifer crowns, "
		"drops most lawn",
	"species": "per-channel median over photos; HSL = [hue deg, sat %, light %] of that median",
	"gate": f"photo kept if foliage pixels >= {MIN_SHARE:.0%} of the analysed rows and >= 500",
	"season": "date taken June-August (December-February if GPS latitude < 0); any month for [any] species",
}


def main():
	ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	ap.add_argument("--species", help="comma-separated keys (default: all)")
	ap.add_argument("--per-species", type=int, default=20)
	ap.add_argument("--max-tries", type=int, default=40, help="thumbnails tried per species")
	args = ap.parse_args()
	sel = set(args.species.split(",")) if args.species else None
	todo = [s for s in SPECIES if sel is None or s[0] in sel]
	if sel and len(todo) != len(sel):
		sys.exit(f"unknown species: {sel - {s[0] for s in todo}}")

	OUT.mkdir(parents=True, exist_ok=True)
	c = Commons(OUT / "cache")
	path = OUT / "species.json"
	old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
	sp_out = old.get("species", {})
	photos_out = [p for p in old.get("photos", []) if p["species"] not in {s[0] for s in todo}]
	order = [s[0] for s in SPECIES]

	for key, latin, any_month in todo:
		t0 = time.monotonic()
		log(f"[{key}] {', '.join(latin)}{' [any]' if any_month else ''}")
		g = Gather(c, latin, any_month)
		g.collect(args.per_species)
		chosen, rejected = select(c, list(g.passed.values()), args.per_species, args.max_tries)
		photos = write_photos(key, chosen)
		summary = summarise(photos)
		sp_out[key] = {
			"latin": latin, "categories": g.roots, "any_month": any_month, "queries": g.queries,
			"candidates": len(g.files), "passed_filters": len(g.passed), "reject_reasons": g.reasons,
			"gate_rejected": rejected, "summary": summary, "sheet": f"sheets/{key}.jpg",
		}
		photos_out = [p for p in photos_out if p["species"] != key] + photos
		if photos:
			contact_sheet(key, latin, photos, summary, OUT / "sheets" / f"{key}.jpg")
		log(f"  -> {len(photos)} photos; raw {summary['raw_rgb']} norm {summary['norm_rgb']} "
			f"hsl {summary['norm_hsl']}  ({time.monotonic() - t0:.0f}s, requests {c.requests})")
		doc = {
			"generated": dt.datetime.now().isoformat(timespec="seconds"),
			"source": "Wikimedia Commons API (generator=search with prop=imageinfo|categories)",
			"method": METHOD,
			"species": {k: sp_out[k] for k in sorted(sp_out, key=lambda k: order.index(k) if k in order else 99)},
			"photos": sorted(photos_out, key=lambda p: (order.index(p["species"]) if p["species"] in order else 99,
				p["file"])),
		}
		path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
	log(f"done: {c.requests}")


if __name__ == "__main__":
	main()
