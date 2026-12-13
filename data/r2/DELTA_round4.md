# DELTA round 4 (2026-12-13, PT)

Authorized by the owner ("find some workers comp websites ... you can find pricing on that"). No Vercel, GitHub, email or message action was taken. All access dates 2026-12-13. Round-3 files were not changed except the append to materials/la_store_prices.csv.

## New files
| File | Rows | What |
|---|---|---|
| wc_rates/wc_rates.csv | 33 | The 11 requested columns. WCIRB 9/1/2026 pure premium, multiplier range, est_rate low/high per class. 5645 and 5651 are NOT California classes (blank, not zero). |
| wc_rates/wc_rates_detail.csv | 33 | Same rows plus wage thresholds, 9/1/2025 pure premium, insurer filed manual min/p25/median/p75/max, State Fund manual, charged-midpoint estimate |
| wc_rates/wc_carrier_filed_rates.csv | 120 | CDI March 2026 insurer filed manual rates for 12 key classes (5 cheapest, median, 3 priciest, State Fund) |
| wc_rates/wc_quote_examples.csv | 20 | Broker premium averages, CDI average charged vs filed, State Fund 12/1/2026 advisory changes, experience-mod threshold, premium discount, minimum premium |
| wc_rates/WC_NOTE.md | - | How to turn a pure premium into a real rate |
| gl_rates/gl_rates.csv | 19 | GL averages, CA ranges, rate bases (derived), limits |
| gl_rates/builders_risk_and_bonds_r4.csv | 7 | Builder's risk and contract bond data (round 3 values carried forward where nothing better) |
| city_permits/city_permit_fees_v3.csv | 67 | Downey, Whittier, Bellflower (third-party transcription), South Gate (official PDF, brackets blank) |
| school_fees/school_fees_v3.csv | 13 | Level 1 max, Downey, Paramount, Lynwood; others NOT FOUND |
| water_sewer/water_sewer_hookup.csv | 21 | LACSD FY26/27 connection fees (Districts 1, 2, 3, 15, 18), ADU law, South Gate water impact fees |
| allowance_defaults/allowance_defaults.csv | 18 | low / mid / high with cited basis |
| materials/la_store_prices.csv | +63 (now 114) | Items 101-163: retailer online prices (NOT LA store prices) + NOT RETRIEVED rows |

## Key numbers
- WC pure premium per $100 payroll (9/1/2026): 5403 $12.075; 5432 $5.321; 5190 $3.729 (5140 $2.109); 5183 $5.716 (5187 $2.732); 5552 $20.827 (5553 $12.112); 5474 $8.509; 5446 $6.233; 5201 $8.245; 6220 $3.607 (6218 $5.386); 5484 $8.447; 5538 $5.871; 8227 $4.843; 8810 $0.214; 5606 $0.842; 5610 $3.624.
- Insurer filed manual rates run about 1.6x-2.6x pure premium (median across all classes 1.98x). 5403 est. $20.65-$30.67 per $100; State Fund manual $20.24. Average charged rates are 37.1% below filed manual (CDI), so est. charged midpoint for 5403 about $15.38; for 5552 about $26.19; 5190 about $4.40; 5183 about $6.86. The placeholder $12.20 is about the 5403 pure premium, below any filed manual rate.
- WC premium examples: Insureon contractors $160/mo ($1,916/yr); GCs $196/mo; CA GCs $590/mo; CDI average charged $1.56 vs filed $2.48 per $100.
- GL: Insureon contractors $83/mo ($990/yr); GCs $162/mo ($1,950/yr); CA GCs $144/mo ($1,728/yr); Simply Business GC median $81/mo; Capco CA ranges $500-$5,000/yr by trade class; Morrow small residential GC ($500K revenue) $4,500-$9,000 (derived 0.9%-1.8% of revenue; about $9-$18 per $1,000).
- Builder's risk: LA $300K home about $516 (0.172%); round 3 0.25%-0.5%; one guide says 1%-4%. Contract bonds 0.5%-5%.
- Permits: Downey application $60.01, plan review 85% of permit, example 400 sf addition about $4,069 (+$394 fire, +$184 energy). Whittier plan review 65%, example $75K addition $3,141. Bellflower example 400 sf addition $2,486.
- School: state Level 1 max $5.38/sf (SAB 1/28/2026); Paramount $5.38 (additions >= 500 sf); Lynwood $5.38 (Level 1 resolution); Downey USD $5.17 (2024 schedule).
- Sewer: LACSD connection fee single-family $1,781-$1,813 per parcel (FY26/27, by district); South Gate water development impact fee 3/4 in single-family $4,477.70.

## Still NOT FOUND
- WC: classes 5645/5651 (not CA codes); State Fund minimum premium dollar amount; ghost-policy premium; Pie and Simply Business WC pages (fetch failed); class-specific State Fund 12/1/2026 advisory rates for 5403/5190/5183/5552 (only 5432 and 5553 shown).
- GL: filed per-$1,000 GL rates; Hiscox/Pie figures; GC-specific NEXT pricing is old (2023) and national.
- Permits: Bell Gardens and Cudahy schedules; South Gate valuation bracket amounts and plan-check percentage (blank in the PDF text); Bellflower full plan-check table; city sites return 403 to scripted fetch. Whittier bracket values look coarse (flat per bracket): confirm.
- School: Montebello USD, ABC USD, Bellflower USD, Whittier Union HSD, Whittier City / East Whittier / South Whittier / Los Nietos amounts; Downey USD current rate; any Level 2 amount.
- Water/sewer: Downey, Whittier, Bellflower, Bell Gardens, Cudahy, Norwalk, Montebello connection/capacity charges; Golden State Water LA-district connection fee; LACSD ADU line.
- Allowances: LA-specific liquefaction cost (Bay Area proxy only); FEMA-zone flood defaults; fire sprinkler $/sf is Maryland-based.

## Needs a browser run
- La_store_prices.csv items 101-163 are retailer online prices from a product search (no LA store). Real Lowe's Pico Rivera/Norwalk, Home Depot Downey/South Gate/Norwalk and Ace Maywood prices and stock need a browser with the store selected. 48x60 single-hung window: no listing found. A few Lowe's rows have title/URL mismatches (flagged in stock_status).
- South Gate Master Fee Schedule bracket table (read as image/browser). Bell Gardens and Cudahy city fee pages.
