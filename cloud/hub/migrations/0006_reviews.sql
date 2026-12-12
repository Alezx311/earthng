-- 1.3: reviews of edits, the decision to distribute a revision, and the periodic rebuild of the
-- packs it touches (EarthNG-site docs/OPUS_1_3_COMMUNITY.md, sections 3 and 4).
--
-- Three separate things, never mixed:
--   * a reaction is a reader's quick mark, revocable, and changes nothing;
--   * a vote is one participant's answer about one edit of one revision (keep / change / revert);
--   * distribution is a moderator's decision about a whole revision, written as an event.
-- Votes rank the review queue. They never release anything by themselves.
--
-- Every new route and the scheduled close are behind switches of the Worker, all off by default.

CREATE TABLE edit_votes (
  revision_id INTEGER NOT NULL,
  edit_id TEXT NOT NULL,
  author_id INTEGER NOT NULL REFERENCES authors (id),
  choice TEXT NOT NULL CHECK (choice IN ('keep', 'change', 'revert')),
  reason TEXT NOT NULL DEFAULT '',     -- required for change and revert
  at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  PRIMARY KEY (revision_id, edit_id, author_id),
  FOREIGN KEY (revision_id, edit_id) REFERENCES revision_edits (revision_id, edit_id)
);
CREATE INDEX edit_votes_by_author ON edit_votes (author_id);

-- participant is a salted hash (of the author key's row, or of the address for a reader without
-- a key): never the key, never the address.
CREATE TABLE edit_reactions (
  revision_id INTEGER NOT NULL,
  edit_id TEXT NOT NULL,
  participant TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('looks-right', 'checked-in-game', 'nice-detail', 'blocks-driving', 'outdated')),
  at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  PRIMARY KEY (revision_id, edit_id, participant, kind),
  FOREIGN KEY (revision_id, edit_id) REFERENCES revision_edits (revision_id, edit_id)
);

-- Which revision of a layer is in the catalogue, which one a moderator admitted to the official
-- packs, and which one the last finished build carries. A new draft or review revision moves none
-- of them: search and the atlas keep showing the admitted one.
CREATE TABLE layer_publications (
  layer_id INTEGER PRIMARY KEY REFERENCES layers (id),
  catalog_revision INTEGER REFERENCES revisions (id),
  admitted_revision INTEGER REFERENCES revisions (id),
  published_revision INTEGER REFERENCES revisions (id),
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- The log the rebuild reads. seq only grows. An event keeps the coverage of the revision it
-- leaves and of the one it brings, so a withdrawal still rebuilds where the edit used to be.
CREATE TABLE distribution_events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  layer_id INTEGER NOT NULL REFERENCES layers (id),
  from_revision INTEGER REFERENCES revisions (id),
  to_revision INTEGER REFERENCES revisions (id),     -- NULL: the layer leaves the packs
  action TEXT NOT NULL CHECK (action IN ('admit', 'withdraw')),
  reason TEXT NOT NULL DEFAULT '',
  actor_id INTEGER NOT NULL REFERENCES authors (id),
  coverage TEXT NOT NULL,              -- JSON: [[west, south, east, north], ...] before and after, padded
  at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX distribution_by_layer ON distribution_events (layer_id, seq);

-- How far the rebuild has taken the log. One row, name 'handoff'.
CREATE TABLE distribution_cursor (
  name TEXT PRIMARY KEY,
  seq INTEGER NOT NULL
);

-- One closed period: events lo < seq <= hi. id is derived from lo, hi and the selection, so the
-- same close run twice is the same row.
CREATE TABLE build_windows (
  id TEXT PRIMARY KEY,
  lo INTEGER NOT NULL,
  hi INTEGER NOT NULL,
  selection_sha256 TEXT NOT NULL,
  selection TEXT NOT NULL,             -- JSON: ordered slug, revision, zipSha256, coverage of each layer that changed
  closed_at TEXT NOT NULL,
  UNIQUE (lo, hi)
);

-- One rebuild of one pack. fingerprint is the sha256 of the pack, its base and the full ordered
-- set of admitted layers that reach it at hi; time and window number are not part of it. The
-- same fingerprint is one job, however many windows ask for it.
CREATE TABLE pack_builds (
  id INTEGER PRIMARY KEY,
  window_id TEXT NOT NULL REFERENCES build_windows (id),
  pack TEXT NOT NULL,
  sections TEXT NOT NULL,              -- JSON: the section ids the changes reach
  layers TEXT NOT NULL,                -- JSON: the full ordered set the build must carry
  fingerprint TEXT NOT NULL,
  generation INTEGER NOT NULL,         -- per pack; an older generation never replaces a newer one
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'running', 'built', 'published', 'failed', 'superseded')),
  attempts INTEGER NOT NULL DEFAULT 0,
  last_error TEXT NOT NULL DEFAULT '',
  old_index TEXT,
  new_index TEXT,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  UNIQUE (pack, fingerprint),
  UNIQUE (pack, generation)
);
CREATE INDEX pack_builds_by_status ON pack_builds (status, id);
