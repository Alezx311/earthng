-- Sharing layers by link and in the catalogue (docs/EDITS_HUB.md).
--
-- 0001 kept one row per edit uuid for the whole table, so the history of one edit across
-- revisions (and across authors who build on a layer) had no place. Edits are now rows of a
-- revision: (revision_id, edit_id). The legacy table `edits` stays for compatibility and is no
-- longer written; nothing wrote it before this migration (the hub had no API).
--
-- Coordinates: the stored layer keeps its own [lat, lon] (earthng-edits-v1); every bounds column
-- here is web order west, south, east, north in degrees.

-- An author proven by a key the client made (provider 'key', provider_id = sha256 of the key),
-- or by GitHub / Discord once sign-in exists. The alias is what pages show; provider ids and
-- keys are never part of public data.
ALTER TABLE authors ADD COLUMN alias TEXT;
ALTER TABLE authors ADD COLUMN revoked_at TEXT;

ALTER TABLE layers ADD COLUMN visibility TEXT NOT NULL DEFAULT 'link';   -- link, catalog
ALTER TABLE layers ADD COLUMN state TEXT NOT NULL DEFAULT 'active';      -- active, revoked
ALTER TABLE layers ADD COLUMN current_revision INTEGER REFERENCES revisions (id);
ALTER TABLE layers ADD COLUMN description TEXT NOT NULL DEFAULT '';
ALTER TABLE layers ADD COLUMN nature TEXT NOT NULL DEFAULT 'fix';         -- fix (of the real place), variant

-- A revision is immutable once written: a change of status is a row of moderation_log.
ALTER TABLE revisions ADD COLUMN public_id TEXT;            -- the <revision> of /edits/<slug>/<revision>
ALTER TABLE revisions ADD COLUMN parent_id INTEGER REFERENCES revisions (id);
ALTER TABLE revisions ADD COLUMN author_id INTEGER REFERENCES authors (id);
ALTER TABLE revisions ADD COLUMN zip_sha256 TEXT;           -- sha256 is the source JSON's
ALTER TABLE revisions ADD COLUMN zip_key TEXT;
ALTER TABLE revisions ADD COLUMN manifest_key TEXT;
ALTER TABLE revisions ADD COLUMN size INTEGER;
ALTER TABLE revisions ADD COLUMN west REAL;
ALTER TABLE revisions ADD COLUMN south REAL;
ALTER TABLE revisions ADD COLUMN east REAL;
ALTER TABLE revisions ADD COLUMN north REAL;
ALTER TABLE revisions ADD COLUMN global INTEGER NOT NULL DEFAULT 0;   -- holds a rule: acts on the whole map
ALTER TABLE revisions ADD COLUMN ops TEXT;                  -- {"tag": 3, "add": 1}
ALTER TABLE revisions ADD COLUMN base_pack TEXT;            -- the pack id it was made on
ALTER TABLE revisions ADD COLUMN base_revision TEXT;        -- that pack's recipe commit or manifest sha
ALTER TABLE revisions ADD COLUMN min_client TEXT;           -- the oldest EarthNG that applies this layer
ALTER TABLE revisions ADD COLUMN assets TEXT NOT NULL DEFAULT '[]';   -- [{"assetId", "revision"}]
ALTER TABLE revisions ADD COLUMN status TEXT NOT NULL DEFAULT 'checked'; -- checked, review, approved, rejected, revoked
ALTER TABLE revisions ADD COLUMN reason TEXT;               -- of the last decision
ALTER TABLE revisions ADD COLUMN rights_confirmed_at TEXT;

CREATE UNIQUE INDEX revisions_public ON revisions (public_id);
-- the same content from the same author is the same publication (a retried upload returns it)
CREATE UNIQUE INDEX revisions_once ON revisions (author_id, layer_id, sha256);
CREATE INDEX revisions_box ON revisions (status, west, east, south, north);

CREATE TABLE revision_edits (
  revision_id INTEGER NOT NULL REFERENCES revisions (id),
  edit_id TEXT NOT NULL,               -- the edit's uuid: the same across the revisions that keep it
  op TEXT NOT NULL,
  kind TEXT,
  osm_id TEXT,
  west REAL, south REAL, east REAL, north REAL,   -- what the edit can touch; NULL for a rule
  PRIMARY KEY (revision_id, edit_id)
);
CREATE INDEX revision_edits_by_edit ON revision_edits (edit_id);
CREATE INDEX revision_edits_by_feature ON revision_edits (osm_id);

-- One row per pack region an edit's box reaches: an edit on a border or a zone across several
-- regions is found from each of them.
CREATE TABLE edit_regions (
  revision_id INTEGER NOT NULL REFERENCES revisions (id),
  edit_id TEXT NOT NULL,
  region TEXT NOT NULL,                -- e0300-n500: the 1.5 x 1 degree core it reaches
  PRIMARY KEY (revision_id, edit_id, region)
);
CREATE INDEX edit_regions_by_region ON edit_regions (region);

CREATE TABLE reports (
  id INTEGER PRIMARY KEY,
  revision_id INTEGER NOT NULL REFERENCES revisions (id),
  reason TEXT NOT NULL,                -- wrong-place, vandalism, rights, other
  note TEXT NOT NULL DEFAULT '',
  reporter TEXT NOT NULL,              -- a salted hash of the address, never the address
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  resolved_at TEXT,
  UNIQUE (revision_id, reporter)
);

-- Every change of visibility or status, by whom and why.
CREATE TABLE moderation_log (
  id INTEGER PRIMARY KEY,
  revision_id INTEGER NOT NULL REFERENCES revisions (id),
  actor_id INTEGER NOT NULL REFERENCES authors (id),
  action TEXT NOT NULL,                -- publish, request-catalog, approve, reject, revoke, restore
  reason TEXT NOT NULL DEFAULT '',
  at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX moderation_by_revision ON moderation_log (revision_id);
