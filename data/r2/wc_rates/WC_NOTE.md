# WC_NOTE: turning a WCIRB pure premium into a real rate (round 4)

Built 2026-12-13 (PT). Sources are cited in wc_rates.csv, wc_carrier_filed_rates.csv and wc_quote_examples.csv.

## The short version
- The WCIRB "pure premium rate" is the expected claim cost per $100 of payroll. It has no insurer expenses, profit or taxes in it. Approved 9/1/2026 average: $1.65 per $100 (+6.6% vs $1.55 on 9/1/2025).
- Each insurer files its own manual base rate. Across all 494 classes, the median filed manual rate in the CDI March 2026 file is about 1.98x the 9/1/2025 pure premium (25th to 75th percentile of the class medians: 1.94x-2.01x). For individual construction classes the insurer-to-insurer spread is wider: about 1.6x-2.6x pure (p25 to p75 across insurers).
- Real quotes come in below manual rates because of schedule credits and other plan credits. CDI says the 2025 average charged rate ($1.56) was 37.1% below the average filed manual rate ($2.48). The average charged rate is about equal to the average pure premium ($1.55 to $1.65).

## Formula BidCheck can use
1. Class rate: find the WCIRB class for each trade, check the hourly wage threshold (dual-wage trades), and take the 9/1/2026 pure premium (PP).
2. Manual rate estimate = PP x multiplier. Use the multiplier range in wc_rates.csv (typical_multiplier_low to high, about 1.6-2.6 for construction). est_rate_low / est_rate_high are exactly that.
3. Charged rate estimate = manual x (1 - credits). Market-average credits are about 37%. est_charged_midpoint_after_avg_credits uses the median manual rate x 0.629. A brand-new small GC with no loss history, no mod and no safety program should expect less than the average credit, so budget between the charged midpoint and the median manual rate.
4. Premium = rate x (payroll / 100) x experience mod. A new small employer is usually at mod 1.00 (experience rating starts only above an annual premium threshold, $11,700 from 9/1/2026). Then subtract the carrier's premium discount (State Fund: 11.3% of premium above $5,000), and add fees/taxes and any minimum premium.
5. Final cost is trued up at the year-end payroll audit. Payroll is split by class code, and dual-wage trades are split by each worker's actual hourly wage.

## What this means for the $12.20 placeholder
$12.20 is almost exactly the pure premium for 5403 low-wage carpentry ($12.075). A real quote for a carpenter payroll will probably land higher than that: estimated charged midpoint about $15.38 per $100, manual about $20.65-$30.67, State Fund manual $20.24 (Mar 2026). If framers are paid $46/hr or more, 5432 applies instead: pure $5.321, est charged about $6.74, manual about $8.99-$13.89.

## Key class pure premiums (9/1/2026, per $100 payroll)
5403 $12.075 | 5432 $5.321 | 5190 $3.729 | 5140 $2.109 | 5183 $5.716 | 5187 $2.732 | 5538 $5.871 | 5542 $3.674 | 5552 $20.827 | 5553 $12.112 | 5474 $8.509 | 5446 $6.233 | 5201 $8.245 | 6220 $3.607 | 5484 $8.447 | 8227 $4.843 | 8810 $0.214.

## Things that are NOT California class codes
- 5645 and 5651 are NCCI (other states) residential carpentry codes. They are not in the WCIRB's USRP Appendix I list or the 9/1/2026 pure premium table (WCIRB pages and Mithril1 confirm). In California house framing, remodel carpentry and trim all report under 5403 (below $46/hr) or 5432 ($46/hr and up). Left NOT FOUND on purpose.
- California carpentry wage threshold moved from $41 to $46/hr on 9/1/2026. Other thresholds moved too (electrical $40, plumbing $35, roofing $33, painting $36, drywall $45, plaster $42, concrete flatwork $36, sheet metal/HVAC duct $37, excavation $45).

## Cautions
- The CDI file lists base rates for the top ~76 insurers, some with territory rows. "n_insurers_filed" counts rate rows.
- Multipliers use 9/1/2025 pure premiums because most March 2026 filings are based on them. Insurers will re-file to the 9/1/2026 pure premiums (State Fund LCM 40 filed an average -1.96% for 12/1/2026, e.g. 5432 $9.66 -> $8.77 and 5553 $24.31 -> $19.99).
- Premium examples from Insureon and NEXT are customer averages (mostly <5 employees, many with no or tiny payroll) and are not rates. Use them only as sanity checks.
- Minimum premiums: State Fund does not publish a dollar amount (varies by class). One program (BTIS/Hartford) shows $500. Needs a quote.
- Phoenix's actual policy rate and mod will replace these estimates once a real quote or policy declaration page is available.
