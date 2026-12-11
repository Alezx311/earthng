-- Orders for custom assets of a real place (docs/COMMISSIONS.md): a player asks for a model or
-- texture of a place, EarthNG quotes it, the player pays through a payment link EarthNG sends
-- (the hub never takes a payment or card data), and the result ships as EarthNG's own art for
-- everyone who drives there (asset_registry.py family `commissioned`).
--
-- Bounds are web order west, south, east, north in degrees, like the rest of the hub.

CREATE TABLE commissions (
  id INTEGER PRIMARY KEY,
  public_id TEXT NOT NULL UNIQUE,            -- c-<10 hex>, shown to the customer
  token_hash TEXT NOT NULL,                  -- sha256 of the customer's status token; the token is shown once
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'new' CHECK (status IN
    ('new', 'quoted', 'accepted', 'paid', 'in_progress', 'delivered', 'closed', 'declined', 'withdrawn')),
  place TEXT NOT NULL,                       -- the place as the customer names it
  west REAL, south REAL, east REAL, north REAL,
  kind TEXT NOT NULL,                        -- landmark, building, facade, textures, street, other
  description TEXT NOT NULL,
  refs TEXT NOT NULL DEFAULT '[]',           -- JSON list of https links to photos or plans the customer gives
  budget TEXT,                               -- the band the customer picked, or null
  contact TEXT NOT NULL,                     -- an email or a Discord name, only to answer; erased 90 days after closing
  public INTEGER NOT NULL DEFAULT 1,         -- may the place and the result be shown on the site
  quote_amount REAL,
  quote_currency TEXT,
  quote_note TEXT,
  due TEXT,                                  -- YYYY-MM-DD the work is promised for
  checkout_url TEXT,                         -- the payment page EarthNG sends (https), set with the quote
  delivery_url TEXT,                         -- the release, pack or layer that carries the result
  rights_confirmed_at TEXT NOT NULL,         -- the customer may share the references and wants the result public
  ip_hash TEXT
);
CREATE INDEX commissions_status ON commissions (status, updated_at);

CREATE TABLE commission_log (
  id INTEGER PRIMARY KEY,
  commission_id INTEGER NOT NULL REFERENCES commissions (id),
  at TEXT NOT NULL,
  actor TEXT NOT NULL,                       -- customer, or the moderator's alias
  action TEXT NOT NULL,                      -- create, quote, accept, paid, start, deliver, close, decline, withdraw, note
  note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX commission_log_of ON commission_log (commission_id, at);
