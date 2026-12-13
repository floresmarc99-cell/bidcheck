# city_permits/

Built 2026-12-12 (PT) by build5.py. Data only; no app/repo code changed. Every row has a URL, publisher/source, data date and accessed date. 'NOT FOUND' / 'needs a quote' marks gaps. Third-party calculators (buildingpermitcost.com, DevFeeFinder) are labeled and should be verified against the official PDF.

- city_permit_fees.csv (15 rows): schedule, effective date, valuation basis, key bracket formulas, plan-check %, and valuation source per city. LA County unincorporated is linked to permits/la_county_permit_fees.csv.
- icc_bvd_feb2026.csv (2 rows): ICC Building Valuation Data Feb 2026, R-3 and R-2 by construction type (R-3 VB = $175.92/sf). Norwalk and Pico Rivera say they use ICC; Whittier uses LA County valuation factors; Downey and South Gate use their own $/sf tables.
- Partial or not found: Bell Gardens, Cudahy (only FY2015-16 online), Huntington Park (PDF empty), Bellflower (new Res 26-32 amounts), South Gate brackets. Pasadena's posted schedule is dated 2017.


## Round 3 additions
See the *_v2.csv files in this folder (added 2026-12-12). They do not replace the older files; they add official-source rows and explicit NOT FOUND rows.
