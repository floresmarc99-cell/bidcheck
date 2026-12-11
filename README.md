# Bid-check

A v1 bid-check report for a small general contractor. Marc Flores is the owner. The design partner is Phoenix General Construction, his father's Los Angeles general contracting business. The app is a demo for an NSF SBIR Project Pitch. It is a checked takeoff with a calibration log, not a full estimating system.

You upload a plan PDF, pick a trade, and get:

- quantities with the scale, the dimensions, the sheet, and a crop of the region
- Accept / Check / Unknown on every line, with a plain reason when it is not Accept
- conflicts between sheets, with both citations and a draft RFI
- material, labor, and a cost-to-bid waterfall when a cited price or your own price exists
- a per-square-foot check against contractor-published Los Angeles ranges, which does not generate the bid
- CSV and two PDFs: a contractor copy and a client proposal
- a place to store a reference takeoff and a metrics page
- a one-prompt baseline when a model key is set
- win/loss and actual cost, and a missed-scope checklist

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/fetch_samples.py   # only if the PDFs are missing
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000

On the home page, **Run the Oakland studio sample** reads the City of Oakland studio ADU set. **Import an estimate** with both fields empty loads the anonymized 880 sq ft addition fixture. That fixture's lines add to $327,000. The stated total is $325,000.

To put dollars on the waterfall, type your overhead, contingency, and profit on the home page. Those boxes start empty on purpose.

## Environment variables

| Variable | Purpose |
|---|---|
| `BIDCHECK_LLM_API_KEY` | Key for the single-prompt baseline. If it is unset, the baseline is not run and nothing is invented. |
| `BIDCHECK_LLM_BASE_URL` | OpenAI-compatible base URL. Default `https://api.openai.com/v1`. |
| `BIDCHECK_LLM_MODEL` | Model name. Required together with the key. |
| `BIDCHECK_DATA` | Directory for the SQLite file and job crops. Default `data/`. |

No key is written into the repo.

## Prices

`data/prices.json` is the cited database. `python scripts/refresh_prices.py` re-reads the pages it can and writes `data/fetch_log.json`.

Read on 2026-12-10:

- California DIR prevailing wages, issue date 2026-08-22. Carpenter $84.32, drywall installer $84.65, cement mason $80.69, drywall finisher $83.82 outside Antelope Valley and $79.69 inside the footnote L area, resilient tile layer $67.51. These are public-works totals (basic wage plus published employer payments). They are not applied unless you select public works. They are older than 30 days.
- Supreme Concrete's published mix menu, https://supreme-concrete.com/pages/price-list . Five 2,500 PSI mixes from $123.75 to $133.65 per cubic yard. The page has no effective date. Delivery and the environmental fee in the page's Burbank example are stored and are not added to a slab. The app does not pick a mix for you.
- Per-square-foot ballparks from APLA Construction (published 2026-06-10), YD Group (published 2026-03-18, page modified 2026-12-07), Green Design and Build (published 2026-09-05), and NP Line Design (page says last updated 2026-04-17). These are contractor-published ranges, not an official index. They are labeled that way. NP Line's other hourly sentences were not copied.

Not read, and not filled in:

- Home Depot product pages returned HTTP 403.
- Lowe's search returned HTTP 403 Access Denied.
- The BLS OEWS May 2025 metro file and the Los Angeles HTML table returned HTTP 403 or a table index, not the wage rows. There is no BLS wage in the database.

A retail shelf price, when one is present, is a ceiling. Your own number is labeled **your price** and overrides the cited one. A line with no price is **needs price**, stays out of the total, and is counted in dollars at risk. Production rates are contractor input. None were estimated.

Prices older than 30 days are marked. The client proposal says **Price valid through** a date you can edit (30 days unless you change it). The contractor view warns when a cited price on that job is already older than the validity window, or will pass 30 days before the proposal expires.

## Sample plans

See `samples/SOURCES.md`. Both PDFs are City of Oakland pre-approved ADU sets. The reference file `samples/references/oakland-studio-author.json` is a hand calculation from the printed dimensions, made while building this demo. It is not a Phoenix takeoff and not field-counted. The stud line uses the same length-divided-by-spacing arithmetic as the app, so a match there is not evidence of field accuracy.

The 880 sq ft fixture is an anonymized lump-sum draft. No client name and no address.

## Trades

Framing, drywall, concrete, and flooring run. Roofing, plumbing, HVAC, electrical, and whole job are named on the home page as not in this version.

## What the buckets mean

Accept means the printed overall dimensions and the vector rectangle at the sheet scale agree within 8 percent, and the slab thickness or the area is read from the sheet. Check means a number exists but something is open: openings not deducted, plate lines not traced, ceiling assumed equal to the footprint, or the elevation height disagrees with the braced-wall schedule. Unknown means the sheet does not give the input, and no number is stated.

## Win / loss

Each job can be marked pending, won, or lost. On a won job you can enter actual dollars by trade. The dashboard shows counts and, once three won jobs of one type have a bid and square footage, their min and max bid per square foot. That range overrides the published ballpark and is labeled **your history**. The button that inserts three additions is labeled DEMO. Those rows are fictional. They are not Phoenix jobs and not market prices. Real won jobs are used instead of demo rows when three real ones exist.

## Known limits

- Interior partitions are drawn and not measured. Footing volume is not computed. Floor finish is not named. Tile backer has no area. Those lines are Unknown.
- One path is the text dimensions. The second is vector geometry at the detected scale. There is no vision model in the default run. A single plain prompt runs only when the key and model are set, and it is stored as the baseline, separate from the report.
- Stacked fractions such as 1/2 inch gypsum are not trusted as a thickness.
- The 1-bedroom Oakland set produces a footprint the cover area does not confirm. That line stays Check. The studio set agrees: 22 ft 4 in by 19 ft 6 in is 435.5 sq ft, and the cover says 435.
- DIR rates are for the public-works scopes printed on the determinations. They are not a private residential billed rate.
- Ready-mix delivery is not in the slab price.
- A single-trade report is marked **Not comparable** against a whole-building $/sq ft range. The range is not used to create the bid.
- The client PDF has scope and price only. It does not include sources, wages, overhead, profit, margin, or the checklist's open items. Excluded checklist items are listed as not included. Totals are the contractor bid, with internal lines such as a named contingency spread across the scope lines so the client total matches.
- No login. The company profile is one local row, defaulted to Marc Flores and Phoenix General Construction, with the license number empty.
- This is not a claim that the research bar in the validation memo has been met. The metrics page measures this demo. It does not say the Accept bucket is calibrated.

## Tests

```bash
pytest
```
