-- Players' suggestions to the encyclopedia of map marks (EarthNG-site worker/encyclopedia.ts,
-- earthng.com/encyclopedia/). Two kinds:
--   type     better words for a mark of earthng/poi_types.py (its name or its two sentences, in
--            Ukrainian or English), or a mark the game does not know yet
--   article  a field-guide article about one real place, in the game's guide.json form
-- A suggestion waits for a moderator ('pending'). An approved one goes out with the next weekly
-- update (earthng/encyclopedia_week.py): articles into guide.json of the pack sections that hold
-- the place, marks into encyclopedia.json beside index.json. The update marks what it shipped
-- ('shipped', with the update's id), so the site can say since when the game shows it.

CREATE TABLE encyclopedia_suggestions (
  id INTEGER PRIMARY KEY,
  public_id TEXT NOT NULL UNIQUE,            -- e-<10 hex>
  kind TEXT NOT NULL CHECK (kind IN ('type', 'article')),
  type_key TEXT,                             -- kind 'type': the mark as key=value
  lat REAL, lon REAL,                        -- kind 'article': the place
  body TEXT NOT NULL,                        -- the checked suggestion as JSON (src/encyclopedia.ts checkSuggestion)
  author_id INTEGER NOT NULL REFERENCES authors(id),
  created_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'shipped', 'rejected', 'withdrawn')),
  rights_confirmed_at TEXT NOT NULL,         -- the author wrote it and lets EarthNG ship it (CC BY 4.0, credited to the alias)
  moderated_by INTEGER REFERENCES authors(id),
  moderated_at TEXT,
  reason TEXT,
  shipped_in TEXT,                           -- the weekly update that put it in the packs (YYYY-MM-DD)
  shipped_at TEXT
);
CREATE INDEX encyclopedia_by_type ON encyclopedia_suggestions (type_key, status);
CREATE INDEX encyclopedia_by_status ON encyclopedia_suggestions (status, created_at);
