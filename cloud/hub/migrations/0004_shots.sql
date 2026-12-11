-- Players' screenshots of an atlas photograph (EarthNG-site worker/shots.ts): a player who drove
-- the place in EarthNG adds a screenshot beside the real photograph, so everyone sees how it looks
-- in the game. A screenshot waits for a moderator before it shows; its author can withdraw it.
-- The image sits in the hub's private R2 bucket under shots/v1/<atlas>/<photo>/<public_id>.<ext>
-- and is served only through the API, which checks the status first.

CREATE TABLE shots (
  id INTEGER PRIMARY KEY,
  public_id TEXT NOT NULL UNIQUE,            -- s-<10 hex>
  atlas TEXT NOT NULL CHECK (atlas IN ('places', 'streets', 'monuments')),
  photo TEXT NOT NULL,                       -- the atlas entry's id
  author_id INTEGER NOT NULL REFERENCES authors(id),
  created_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'shown', 'hidden', 'withdrawn')),
  object_key TEXT NOT NULL,
  mime TEXT NOT NULL,
  bytes INTEGER NOT NULL,
  width INTEGER, height INTEGER,
  caption TEXT NOT NULL DEFAULT '',
  pack TEXT,                                 -- the pack or edit layer the screenshot was taken in, as the player names it
  rights_confirmed_at TEXT NOT NULL,         -- the player took it and lets EarthNG show it (CC BY 4.0, credited to the alias)
  moderated_by INTEGER REFERENCES authors(id),
  moderated_at TEXT,
  reason TEXT
);
CREATE INDEX shots_by_photo ON shots (atlas, photo, status);
CREATE INDEX shots_pending ON shots (status, created_at);
