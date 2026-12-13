# BidCheck cost data, round 2: summary

Built 2026-12-12 (PT). Folder: /workspace/bidcheck-data-r2. Every number cites a URL, publisher, access date and data date; things not found say "needs a quote" or "NOT FOUND". No app code, repo, or Vercel project was touched. Most of what Marc asked for already existed in BidCheck's price book (5,069 LA-area listings checked 2026-12-11, LA County permit fees, WCIRB, OEWS, DIR, PPI series, dumpsters, porta-potties, equipment day rates). This pass adds what was missing and links to the rest instead of copying it.

## What's in each folder (row counts)
See _counts.json. markup 21 + 6; crew_rates 30 + 10 + 21; sub_rates 43; roofing 60 + 11 + 12 + 3 + 7; site_work 39 + 47 + 18 rules; fuel 236 + 4 + 7; lumber 12 + 31 + 1; permits 48 + 1; waste 64 + 7 + 1; equipment 14; contingency 10; mobilization 3; seasonal 57; materials 16 + 7; rerun 36.

## Key numbers
- Overhead and profit: NAHB remodelers FY2024 (national): gross margin 29.9%, overhead 23.6%, net profit 6.3% of revenue. That works out to a 42.7% markup on direct cost (overhead 33.7% plus profit 9.0% of cost). Craftsman NCE 2026 suggests 25% on cost. LA contractor pages say 15-25%, and 18-25% for additions.
- General conditions: 8-12% of hard cost (Benson, LA), 13.8% median on jobs under $500k (MassBid).
- LA burdened crew rates (typical = OEWS May 2025 mean wage + taxes + WCIRB + Craftsman fringe): carpenter $50.49/h (33.6% burden), laborer $40.64, drywall $44.12, concrete finisher $43.62, roofer $46.02 (43.1%), plumber $47.66, electrician $49.31, HVAC $45.56, painter $38.60, plasterer $39.70.
- Subs (LA): shingle roof installed $650-950/square; drywall L4 $1.70-3.20/sf; stucco $9-20/sf; insulation $2-7/sf; LVP $4-8/sf; electrical $4-6.50/sf standard; AC $2,500-4,000/ton.
- Roofing: tear-off $100-200/sq; LA labor-only $358-786/sq (avg $572); concrete tile $1,150-1,375/sq. Title 24 2025: steep reroofs in CZ 4, 8-15 must be cool-rated (aged SR 0.20). Norwalk and Cudahy are CZ 8, East LA is CZ 9.
- Fuel (EIA, Nov 2026): CA gas $5.551 (+21.4% YoY), LA gas $5.523 (+20.3%), CA diesel $7.665 (+54.1%).
- Seasonal / YoY (BLS PPI): softwood lumber summer vs winter +12.4% in 2026 and -2.9% in 2025, latest YoY +10.6%. Steel mill YoY +32.9%, rebar +34.1%, copper wire +25.5%, gypsum +0.9%, ready-mix +2.4%.

## Gaps still open ("needs a quote" / NOT FOUND)
Phoenix's own WC policy and GL premium; LA store prices for OSB 7/16, H2.5A ties, Tyvek, sod; scissor lift and scaffold rental rates, plus most weekly/monthly LA rates; Random Lengths composite; LA franchise hauler rules; LA County road/encroachment permit; gravel-bag BMPs; SCE upgrade fee; cool-shingle price premium; contingency norms for new construction and multifamily; RSMeans city cost index (not public); a regional (CA/LA) split of the NAHB margins.

## Re-run of the two Phoenix jobs (offline, rerun/waterfall.csv)
Starting point: BidCheck v4 with LA sub rates (mid). End: the same direct cost plus the new cited items, with the app's markup chain (x1.2762: 10% OH, 5% contingency, 10% profit, GL) replaced by the NAHB remodeler margin (x1.4265). Quantities marked [assumed] are labeled assumptions because the plans don't show them.

| Job | Before $/sf | After $/sf | Actual $/sf | Remaining gap |
|---|---|---|---|---|
| 545 sf addition | 243.90 | 318.37 | 320.00 | -1.63 |
| 2,726 sf duplex | 231.72 | 291.27 | 320.00 | -28.73 |

545 sf addition waterfall ($/sf moved): site work +28.53 (survey +7.84, soils +5.85, silt fence +2.03, trench +4.21, panel +8.19, cleaning +0.41); crew burden +4.13; equipment +2.04; fuel +0.64; mobilization 2% +5.58; permits, waste and lumber 0; markup to NAHB +33.55. An optional 5% contractor contingency (not in the total) would add +15.92, to $334.29.

2,726 sf duplex waterfall: site work +18.98 (topo +1.99, soils +1.17, temp power +1.45, silt fence +0.94, sewer lateral +4.41, water +0.84, gas +0.98, driveway +3.93, trench +2.81, cleaning +0.45); crew burden +3.36; equipment +0.81; fuel +0.60; mobilization +5.11; markup +30.69. The optional 5% contingency would add +14.56, to $305.84.

Read with care: the biggest single lever is markup, and that's a national average applied as an assumption. Site work quantities are assumed. Mobilization may overlap general conditions. Lumber seasonality isn't applied because the job takeoffs don't break out a lumber subtotal. Building in summer would add about 12% to lumber cost, based on the 2026 PPI swing. The duplex's remaining ~$29/sf gap points to sub pricing (real quotes) and duplex-specific scope, such as a second kitchen and laundry, as the next things to check.


## Update 2026-12-12 (late), after Marc's request: OSB/Tyvek prices and equipment rental rates

Files: materials/osb_tyvek_prices.csv (52 listings + 9 summaries), materials/README_osb_tyvek.md, equipment/equipment_rates_la_v2.csv (95 rows), equipment/equipment_rates_summary_v2.csv (17 types), equipment/README_v2.md.

OSB and Tyvek (average / min / max; LA-area = Supply Ontime):

| Item | Avg | Min | Max | Avg $/sf | LA-area price |
|---|---|---|---|---|---|
| OSB 7/16 4x8 | $14.68 | $11.47 | $19.98 | $0.46 | $17.63 |
| OSB 23/32 4x8 T&G (generic) | $26.79 | $21.89 | $31.52 | $0.84 | $28.16-$31.52 |
| AdvanTech 23/32 4x8 T&G | $50.65 | $39.99 | $61.99 | $1.58 | not found |
| Tyvek HomeWrap 9x100 | $219.22 | $199.99 | $269.99 | $0.24 | $199.99 |
| Tyvek HomeWrap 9x150 | $246.01 | $224.00 | $269.99 | $0.18 | $234.08 |
| Tyvek tape 1.88-2 in x 164 ft | $17.90 | $15.72 | $19.99 | | $19.99 |
| Tyvek tape 3 in x 164 ft | $33.33 | $32.88 | $34.11 | | $32.99 |
| Generic house wrap 9x100/150 | $129.21 | $97.68 | $159.88 | $0.10 | $123.31-$144.21 |
| Plastic cap nails | | $13.81 (280) | $39.90 (3,000) | | pack sizes differ |

Equipment (LA-area yards; day / week / 4-week):
- 19 ft scissor: $125-200 / $395-500 / $795-1,000. 26 ft scissor: $145-275 / $525-625 / $995-1,400.
- Boom 40 ft: $295-500 per day.
- Mini excavator: avg $408/day ($240-630).
- Skid steer/CTL: avg $394/day.
- Trencher: $100-375/day.
- Plate compactor: about $112/day. Rammer: about $120/day.
- Mixer: $63-107/day.
- Walk-behind concrete saw: $125/day.
- Dump trailer: $195/day, $780/week, $1,595/4-week.
- Backhoe: $260/day (Economy Rentals).
- Scaffold: 5 ft Baker $72/day, $288/week, $864/4-week.

Still missing:
- Home Depot, Lowe's and Ace LA store prices (pages returned 403; snippets are from non-LA stores).
- Ganahl online prices (none published).
- Cap staples.
- Home Depot rental prices for scissor lifts and scaffold.
- Public LA rates from Sunbelt, United Rentals and Herc.
- 4-hour rates from LA yards.
- Delivery, fuel and damage-waiver terms.

Workers' comp: Marc will get his dad's policy premium (monthly or yearly) tomorrow. Once it's in, the crew rates can use the real WC cost instead of the WCIRB base rates.


## Update 2026-12-12 (night), finish levels, city permits, school fees, utility fees, site conditions, refresh

Built by build5.py. Data only.

| Folder | Files (rows) |
|---|---|
| finish_levels/ | finish_tiers.csv (21), tier_selector.csv (3) |
| city_permits/ | city_permit_fees.csv (15), icc_bvd_feb2026.csv (2) |
| school_fees/ | school_fees.csv (17) |
| utility_fees/ | utility_fees_la.csv (18) |
| site_conditions/ | site_conditions.csv (9) |
| refresh/ | refresh_series.csv (30) |

Key numbers:
- School fees: state cap $5.38/sf; LAUSD, Long Beach USD, Glendale USD and Paramount USD charge $5.38; Pasadena USD $2.24. Additions of 500 sf or less are exempt.
- Utilities: SCE average new-residential connection invoice $276.81. SoCalGas new single-family service $500-4,500. LADWP 1 in water service + meter $7,407. LA City sewer facilities charge $950 (3-bed house). LACSD connection fee example $3,609 per house.
- Permits: LADBS plan check 90% of permit; Norwalk 85%; Pico Rivera 100%. ICC Feb 2026 R-3 type VB $175.92/sf.
- Finish tiers: cabinets $300-660 / $700-1,200 / $900-2,200+ per lf; countertops $22-45 / $50-95 / $95-140 per sf; windows $800-1,200 / $1,300-1,900 / $2,000-3,500 each; flooring $5-12 / $6-20 / $12-40 per sf; appliances $4-8k / $8-16k / $16k+.
- Wildfire (Ch. 7A): Enhanced +$2,800, Optimum +$27,080 over baseline (SoCal, Headwaters/IBHS).

Gaps:
- School fees: Downey, NLMUSD, Montebello, ABC, Bellflower and Whittier Union HSD rates; Level 2 amounts.
- Permits: Bell Gardens, Cudahy, Huntington Park and Bellflower amounts; current Pasadena schedule.
- Utilities: SCE upgrade fee; Cal Water, Golden State and Long Beach Water connection fees; southeast-LA LACSD rates.
- Finishes: vanity and door-hardware tiers.
- Site conditions: foundation premiums for liquefaction, expansive soil and flood.


## Round 3 update (2026-12-12): gap fill + gap audit

New or changed files are listed in DELTA_round3.md.

**Part A (gap fill)**
- Permits: Huntington Park official FY2025-26 schedule parsed (two fee columns, order flagged); Long Beach official 10/1/2026 schedule VERIFIES the third-party numbers for $50-100k and CORRECTS the $100k+ bracket ($1,264 + $6/$1,000); Pasadena FY2027 recommended schedule (brackets, plan check, add-on fees). Still unverified/NOT FOUND: Downey, Whittier, Bell Gardens, Cudahy current, Bellflower Oct 2026, South Gate brackets (city sites block fetch).
- School fees: Level 1 cap $5.38 res / $0.87 comm (SAB Jan 28 2026); Norwalk-La Mirada $4.08 (May 2025 brochure). Whittier Union HSD raised fees Oct 13 2026 (amount not found). Downey, Montebello, ABC, Bellflower, Level 2 amounts: NOT FOUND.
- Utilities: SCE Rule 15 residential allowance $3,084 per dwelling unit; CPUC upsizing cap $10,000 per single-family project. Cal Water Rule 15 shows no East LA/Dominguez lot fee. Golden State, Long Beach Water, LACSD southeast districts, Rule 20 dollars: NOT FOUND.
- Finishes: vanity tiers ($400-1,500 / $1,200-3,000 / $3,000-8,000+ installed) and door hardware tiers (big-box $31-44, designer $96-348, median $88).
- Site conditions: PT slab $8-16/sf vs standard slab $6-12/sf (San Diego proxy); flood elevation $10-90/sf ($20k-80k typical); liquefaction premium NOT FOUND.

**Part B (new folders)**: energy_compliance, fire_sprinklers, design_engineering, survey_soils, demolition_hazmat, insurance_bonding, mep_equipment, escalation, gap_audit.
Already covered elsewhere: sales tax, payroll burden, prevailing wage, ready-mix and rebar, temp facilities.

Honesty note: Part B ranges come from contractor/vendor pages and consumer cost sites (source_type column), not bids. Treat as budgeting ranges and get quotes for firm numbers.

## Round 4 update (2026-12-13): workers' comp, GL, fees, allowances, store prices

New or changed files are listed in DELTA_round4.md. Workers' comp note: wc_rates/WC_NOTE.md.

- WC (WCIRB 9/1/2026 pure premium per $100): carpentry 5403 $12.075 / 5432 $5.321; electrical 5190 $3.729 / 5140 $2.109; plumbing 5183 $5.716 / 5187 $2.732; roofing 5552 $20.827 / 5553 $12.112; painting 5474 $8.509; drywall 5446 $6.233; concrete 5201 $8.245; excavation 6220 $3.607. 5645 and 5651 are not California class codes (CA uses 5403/5432). Insurers' filed manual rates are about 1.6x-2.6x pure; average charged rates are 37% below filed manual (CDI). The old $12.20 placeholder is about the 5403 pure premium; est. charged midpoint $15.38, manual $20.65-$30.67.
- GL: Insureon GC average $1,950/yr (CA GC $1,728); Simply Business GC median $972/yr; CA broker ranges $500-$5,000/yr by trade; small residential GC ($500K revenue) $4,500-$9,000 (derived $9-$18 per $1,000 revenue). No filed per-$1,000 GL rate found.
- Builder's risk 0.17%-0.5% realistic (guides up to 1%-4%); contract bonds 0.5%-5%.
- Fees: Downey/Whittier/Bellflower permit schedules (third-party transcription), South Gate official (brackets blank); school Level 1 max $5.38; LACSD connection fee $1,781-$1,813 per single-family parcel; South Gate water impact fee $4,477.70 (3/4 in, SFR).
- Allowance defaults with low/mid/high and sources in allowance_defaults/allowance_defaults.csv.
- materials/la_store_prices.csv now 114 rows: items 101-163 are online retailer prices (no LA store selected) plus NOT RETRIEVED rows for the browser run.

Gaps: see the 'Still NOT FOUND' list in DELTA_round4.md.
