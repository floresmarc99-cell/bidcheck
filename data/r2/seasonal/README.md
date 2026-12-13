# seasonal/
ppi_winter_vs_summer.csv: BLS PPI winter vs summer averages and latest YoY for lumber, concrete, cement, steel, rebar, copper wire, gypsum, roofing, insulation, plastic pipe, fixtures.

Rules: every value has a URL, publisher, access date (2026-12-12 unless noted) and data date. Rows marked "carried forward" come from the existing BidCheck data (bidcheck-vercel/data or sbir/estimator/pricebook) and keep their original sources; they are summarized, not duplicated. "needs a quote" / "NOT FOUND" means no cited value was found. Built by build1.py / build2.py in this folder (offline; no repo or app code touched).
