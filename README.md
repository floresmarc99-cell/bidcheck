# Bid-check

A bid-check app for a small general contractor. Marc Flores is the owner. The design partner is Phoenix General Construction, his father's Los Angeles general contracting business. The app is a demo for an NSF SBIR Project Pitch. It is a checked takeoff with a calibration log, not a full estimating system.

Sign in to a company account. The sidebar opens Dashboard, Jobs, New Bid Check, Price Book, and Win/Loss. Settings sits at the bottom with the account. A job opens into Overview, Takeoff, Pricing, Profit, Checklist, Permits, Code, and Client Proposal.

Gap-fill prices (systems, subs, countertops, appliances, stucco, Simpson hardware) sit beside the price book with their sources. Cost-guide rows are labeled cost guide (not official). Norwalk permit bands and school-district fees are a city option next to unincorporated LA County. A job can estimate duration from cited hours and a crew size, price dumpster, porta-potty, fence, and an optional supervision rate for that duration, and carry exclusions and allowances onto the client proposal in plain language. Reprice compares a saved material amount with the current price-book average and keeps the snapshot.

The plan reader takes the sheet number, title, and scale from the title block and checks them against the cover sheet index. A cover scope block (areas, occupancy, construction type, climate zone, and legalize or as-built items) becomes the job's scope and stays editable. Scanned sheets with no text layer are read with Tesseract, and each field keeps an OCR confidence. Window and door schedule rows become takeoff lines with the sheet cited. The same space stated at two areas, or a note that is not in the scope, is flagged. A legalize or as-built scope tags the lines so pricing can keep that work separate. A missing or low-confidence number is a check, and no quantity is invented.

You upload a plan PDF or an estimate, pick a trade, and get:

- quantities with the scale, the dimensions, the sheet, and a crop of the region
- Accept / Check / Unknown on every line, with a plain reason when it is not Accept
- conflicts between sheets, with both citations and a draft RFI
- material, labor, and a cost-to-bid waterfall when a cited price or your own price exists
- a per-square-foot check against contractor-published Los Angeles ranges, which does not generate the bid
- CSV and two PDFs: a contractor copy and a client proposal
- a place to store a reference takeoff and a metrics page
- a one-prompt baseline when a model key is set
- win/loss and actual cost, and a missed-scope checklist
- a Price Book labor section (OEWS wages beside DIR prevailing totals, payroll and workers' comp burden, and cited hours), company crew rates under Bid Defaults, waste and LA County sales tax on the takeoff, optional utility fees, national PPI price trends, and a code checklist filtered by the addition

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/fetch_samples.py   # only if the PDFs are missing
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000

The sign-in page shows a **DEMO** login, labeled as a seeded demo and not a customer account:

- Email `demo@bidcheck.local`
- Password `demo-bidcheck`

Create your own account from the same page. A new company starts at 10% overhead, 5% contingency, and 10% profit, valid for 30 days. Change those under Settings → Bid Defaults. Leave a percent blank and the waterfall waits. Those percents are yours. They are not a published rate.

On **New Bid Check**, **Run the Oakland studio sample** reads the City of Oakland studio ADU set. **Load the DEMO 880 sq ft fixture** loads the anonymized 880 sq ft addition. That fixture's lines add to $327,000. The stated total is $325,000. DEMO rows and the DEMO login are labeled. They are not real bids.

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

Permit fees for unincorporated LA County are a separate cited schedule in `data/permit_fees.json`, with the County valuation table in `data/permit_valuation_table.json`. The Permits tab on a job looks up building permit and plan check from that table, adds issuance, CBSC, and any electrical, plumbing, or mechanical counts you enter. Optional school, fire, and planning lines stay off until you confirm they apply to the parcel. Anything without a source is marked not found. The total is an estimate; DAPTS is the official fee. It is one direct-cost line in the waterfall. The client proposal shows that line as Permits & fees, with no sources and no formulas.

Whole-house material listings are in `data/prices_raw.csv` and `data/pricebook_summary.csv`, checked Dec 11, 2026: 5,069 prices and 1,149 items in 15 categories. The Materials section can be searched and filtered by category, LA-local, and single source. A price in `$/listing as sold` is the package as titled, not a per-unit rate, and it is never used as a job reference. `data/not_found_pass2.csv` lists searches that found no usable price. `data/la_concrete_site.csv` is the LA concrete and site group (ready-mix, delivery, pumping, toilets, dumpsters, base, fence, rentals). Only rows marked for the average are averaged. On a job, a takeoff line that matches an item with a real unit shows that average as a reference only. It is not written into the line, and it is not on the client proposal.

When a Huntington Park Home Depot, Pico Rivera Lowe's, Norwalk Lowe's, or Maywood Ace row covers that item, the reference uses the store average instead. Lowe's item numbers are not a shared list, so a row is matched on the product text. Pico Rivera and Norwalk are separate stores. The package is converted first (a batt bag becomes dollars per square foot). Each store keeps its own price, date, and URL. Stores are averaged only when they share that unit. A missing shelf price stays blank. The Dec 11 national average remains on the item as the fallback. Later store files in `data/r2/materials/` with the same columns are picked up on the next load.

`data/r2/` is the cited round-2 and round-3 cost book (markup, crew rates, subs, roofing, site work, permits, school fees, utilities, finishes, and the newer soft-cost folders). Every priced line keeps its source URL and dates. A NOT FOUND row is an allowance, not a zero. `data/r2/refresh/refresh_series.csv` is the quarterly update list: PPI and fuel monthly, ICC valuation each February and August, school fees in January of even years, WCIRB each September 1, and DIR wages each February 22 and August 22. The job waterfall starts from the cited NAHB remodeler margin. Bid Defaults can turn that off and use the company's own percents. A job's Cost book tab adds site quantities the plans do not show (those lines are marked assumed), sub rates, roofing when that trade or the roof box is on, a basic/mid/high finish level, and the soft-cost allowances. A missing number stays blank. Workers' comp shows the WCIRB placeholder until a policy rate is typed. General liability stays blank until then.

On the two Phoenix samples, the v4 bids were $243.90 and $231.72 per square foot. The job waterfall, which also adds mid-tier flooring and paint, one HERS visit, and builder's risk, is about $345.11 and $317.05 per square foot against a $320 actual. Sub rates and a second roof are not stacked on those samples, because the v4 direct already included them. The earlier research reprice without those extras was $318.38 and $291.28.

A retail shelf price, when one is present, is a ceiling. Your own number is labeled **your price** and overrides the cited one. A line with no price is **needs price**, stays out of the total, and is counted in dollars at risk. Production rates are contractor input. None were estimated.

Prices older than 30 days are marked. The client proposal says **Price valid through** a date you can edit (30 days unless you change it). The contractor view warns when a cited price on that job is already older than the validity window, or will pass 30 days before the proposal expires.

## Sample plans

See `samples/SOURCES.md`. Both PDFs are City of Oakland pre-approved ADU sets. The reference file `samples/references/oakland-studio-author.json` is a hand calculation from the printed dimensions, made while building this demo. It is not a Phoenix takeoff and not field-counted. The stud line uses the same length-divided-by-spacing arithmetic as the app, so a match there is not evidence of field accuracy.

The 880 sq ft fixture is an anonymized lump-sum draft. No client name and no address.

## Trades

Framing, drywall, concrete, and flooring run. Roofing, plumbing, HVAC, and electrical have cited sub and roof rates in the cost book. The plan reader still does not measure those trades off the sheets.

## What the buckets mean

Accept means the printed overall dimensions and the vector rectangle at the sheet scale agree within 8 percent, and the slab thickness or the area is read from the sheet. Check means a number exists but something is open: openings not deducted, plate lines not traced, ceiling assumed equal to the footprint, or the elevation height disagrees with the braced-wall schedule. Unknown means the sheet does not give the input, and no number is stated.

## Win / loss

Each job can be marked Draft, Sent, Won, or Lost. On a won job you can enter actual dollars by trade. Win/Loss shows counts and, once three won jobs of one type have a bid and square footage, their min and max bid per square foot. That range overrides the published ballpark and is labeled **your history**. The button that inserts three additions is labeled DEMO. Those rows are fictional. They are not Phoenix jobs and not market prices. Real won jobs are used instead of demo rows when three real ones exist.

## Known limits

- Interior partitions are drawn and not measured. Footing volume is not computed. Floor finish is not named. Tile backer has no area. Those lines are Unknown.
- One path is the text dimensions. The second is vector geometry at the detected scale. There is no vision model in the default run. A single plain prompt runs only when the key and model are set, and it is stored as the baseline, separate from the report.
- Stacked fractions such as 1/2 inch gypsum are not trusted as a thickness.
- The 1-bedroom Oakland set produces a footprint the cover area does not confirm. That line stays Check. The studio set agrees: 22 ft 4 in by 19 ft 6 in is 435.5 sq ft, and the cover says 435.
- DIR rates are for the public-works scopes printed on the determinations. They are not a private residential billed rate.
- Ready-mix delivery is not in the slab price.
- A single-trade report is marked **Not comparable** against a whole-building $/sq ft range. The range is not used to create the bid.
- The client PDF has scope and price only. It does not include sources, wages, overhead, profit, margin, or the checklist's open items. Excluded checklist items are listed as not included. Totals are the contractor bid, with internal lines such as a named contingency spread across the scope lines so the client total matches.
- Accounts are local. Passwords are hashed in the SQLite file. There is no mail server, so a team invitation is recorded and not sent. The license number stays empty until you type it. Nothing here looks up a license.
- This is not a claim that the research bar in the validation memo has been met. The metrics page measures this demo. It does not say the Accept bucket is calibrated.

## Tests

```bash
pytest
```
