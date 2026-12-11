# Assets made to order

One record per order that shipped: `c-<id>.json`, the id the site gave the order. The asset
registry (`asset_registry.py scan`) turns each record into a `commissioned/<id>` entry. Only art
whose rights passed to EarthNG (`"rights": "transferred"`) may ship; it then ships in every
channel. Process and record fields: [docs/COMMISSIONS.md](../../docs/COMMISSIONS.md).
