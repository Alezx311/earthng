-- The hub of community edits. An edit is one entry of an earthng-edits-v1 layer (docs/PACK_EDITS.md).
-- The uploaded layer itself is kept unchanged in R2; these rows are what the review and the
-- compiled layer of a region are made from.

CREATE TABLE authors (
  id INTEGER PRIMARY KEY,
  provider TEXT NOT NULL,              -- 'github' or 'discord': who vouched for the account
  provider_id TEXT NOT NULL,
  name TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'player', -- player, moderator, banned
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  UNIQUE (provider, provider_id)
);

CREATE TABLE layers (
  id INTEGER PRIMARY KEY,
  slug TEXT NOT NULL UNIQUE,           -- the layer's name: letters, digits, - and _, up to 64
  author_id INTEGER NOT NULL REFERENCES authors (id),
  title TEXT NOT NULL,
  country TEXT NOT NULL,               -- the pack the layer was made on
  licence TEXT NOT NULL DEFAULT 'ODbL-1.0',
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- One upload of a layer. The document is never rewritten: a new upload is a new row.
CREATE TABLE revisions (
  id INTEGER PRIMARY KEY,
  layer_id INTEGER NOT NULL REFERENCES layers (id),
  sha256 TEXT NOT NULL,
  object_key TEXT NOT NULL,            -- where the uploaded document lies in R2
  edits INTEGER NOT NULL,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  UNIQUE (layer_id, sha256)
);

CREATE TABLE edits (
  id TEXT PRIMARY KEY,                 -- the edit's own uuid
  layer_id INTEGER NOT NULL REFERENCES layers (id),
  revision_id INTEGER NOT NULL REFERENCES revisions (id),
  op TEXT NOT NULL,                    -- tag, hide, zone, ground, shape, add, node, rule
  kind TEXT,                           -- buildings, roads, ...
  osm_id TEXT,                         -- the feature it changes, when it changes one
  lat REAL,
  lon REAL,
  country TEXT NOT NULL,
  region TEXT NOT NULL,                -- the pack region it falls in, e.g. e0300-n500
  status TEXT NOT NULL DEFAULT 'pending', -- pending, approved, rejected, superseded
  reviewed_by INTEGER REFERENCES authors (id),
  reviewed_at TEXT,
  note TEXT,
  body TEXT NOT NULL                   -- the edit as it was uploaded, JSON
);

CREATE INDEX edits_by_region ON edits (country, region, status);
CREATE INDEX edits_by_feature ON edits (osm_id);
CREATE INDEX edits_by_layer ON edits (layer_id);

-- The approved edits of one region, built into one small layer the players download.
CREATE TABLE compiled (
  country TEXT NOT NULL,
  region TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  object_key TEXT NOT NULL,
  edits INTEGER NOT NULL,
  built_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  PRIMARY KEY (country, region)
);
