# roofing/
roofing_materials.csv: shingles, underlayment, ice & water, drip edge, flashing, vents, ridge, nails (carried from the LA price book) + OSB 7/16 snapshot (non-LA store).
roofing_installed_labor_tearoff.csv: installed $/square (LA), tear-off $100-200/sq, LA labor only $358-786/sq, tile and metal, Craftsman 1.83 mh/sq, tear-off weight 240-292 lb/sq.
slope_multipliers.csv: sqrt(1+(rise/12)^2). roofing_waste_factors.csv: 10-15%.
title24_cool_roof.csv: 2025 Energy Code - reroof steep slope in CZ 4, 8-15 needs aged SR 0.20/TE 0.75 (or SRI 16); low slope CZ 4, 6-15 needs 0.63/0.75 (SRI 75); additions >300 sf follow new-construction rule (steep CZ 10-15). Norwalk and Cudahy are CZ 8, East LA CZ 9, so steep reroofs there trigger the rule unless an exception applies. Cool-shingle cost premium: needs a quote.

Rules: every value has a URL, publisher, access date (2026-12-12 unless noted) and data date. Rows marked "carried forward" come from the existing BidCheck data (bidcheck-vercel/data or sbir/estimator/pricebook) and keep their original sources; they are summarized, not duplicated. "needs a quote" / "NOT FOUND" means no cited value was found. Built by build1.py / build2.py in this folder (offline; no repo or app code touched).
