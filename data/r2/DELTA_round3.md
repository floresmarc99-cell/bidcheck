# DELTA round 3 (2026-12-12) - for the coding agent

Data only. No app code touched. Common CSV columns: item, detail, low, high, typical, unit, source_type, source_name, source_url, data_date, accessed, notes. Rows whose notes start "NOT FOUND / needs a quote" have empty numbers on purpose: do not default them to zero.

## NEW files (rows)
- city_permits/city_permit_fees_v2.csv (37) - Huntington Park, Long Beach (official, verified), Pasadena FY27, NOT FOUND rows for 6 cities
- school_fees/school_fees_v2.csv (10)
- utility_fees/utility_fees_v2.csv (10)
- finish_levels/vanity_tiers_v2.csv (6)
- finish_levels/door_hardware_tiers_v2.csv (5)
- site_conditions/foundation_premiums_v2.csv (9)
- energy_compliance/energy_compliance.csv (14)
- fire_sprinklers/fire_sprinklers.csv (8)
- design_engineering/design_engineering_fees.csv (12)
- survey_soils/survey_soils_fees.csv (7)
- demolition_hazmat/demolition_hazmat.csv (12)
- insurance_bonding/insurance_bonding.csv (4)
- mep_equipment/mep_equipment.csv (13)
- escalation/escalation.csv (3)
- gap_audit/gap_audit.csv (19; different columns: category, where_in_data, status_this_round, notes)
- counts_round3.json, build6.py (generator)
- README.md in each new folder: energy_compliance, fire_sprinklers, design_engineering, survey_soils, demolition_hazmat, insurance_bonding, mep_equipment, escalation, gap_audit

## CHANGED files
- SUMMARY.md (appended "Round 3 update")
- README.md appended in: city_permits, school_fees, utility_fees, finish_levels, site_conditions

## Behavior notes for the app
- Long Beach: use the official 10/1/2026 brackets (v2). The $100,001-$1M bracket is $1,264 + $6/$1,000, which corrects the older third-party calculator number.
- Huntington Park v2 has two fee columns with unconfirmed order; use as a low-high range.
- Downey, Whittier, Bell Gardens, Cudahy, Bellflower, South Gate permit numbers are STILL from earlier (third-party or older) sources.
- Not duplicated this round (already exist): sales tax (costfactors/sales_tax_la.csv), payroll burden (labor/labor_burden.csv), prevailing wage (crew_rates/dir_residential_prevailing_ref.csv), ready-mix and rebar (la_concrete_site.csv), temp facilities (site_work/).
