# finish_levels/

Built 2026-12-12 (PT) by build5.py. Data only; no app/repo code changed. Every row has a URL, publisher/source, data date and accessed date. 'NOT FOUND' / 'needs a quote' marks gaps. Third-party calculators (buildingpermitcost.com, DevFeeFinder) are labeled and should be verified against the official PDF.

- finish_tiers.csv (21 rows): basic/mid/high low-high ranges per category with unit (per lf, per sf, per unit, per package). LA-localized where the source is an LA contractor (cabinets, countertops, windows, flooring, tile, paint, recessed lights, shower glass); national otherwise (fixtures, doors, trim, appliances).
- tier_selector.csv (3 rows): one row per tier that BidCheck can map to line items; default to 'mid' when plans are silent; treat 'high' as allowances that need client selections.

Gaps: vanity and door-hardware tiers, LA-specific fixture prices (Ferguson/HD store pricing handled separately), paint-grade split (the $2-6/sf range was split into thirds as a BidCheck assumption).


## Round 3 additions
See the *_v2.csv files in this folder (added 2026-12-12). They do not replace the older files; they add official-source rows and explicit NOT FOUND rows.
