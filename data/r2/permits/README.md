# permits/
la_county_permit_fees.csv: export of the existing cited LA County Public Works B&S 2026-27 fee data (building, plan check, plumbing, electrical, mechanical, grading where found) incl. NOT FOUND rows. reinspection_fee_excerpts.csv: text around 're-inspection' in the 2026-27 fee ordinance copy. Already used by v4 estimate, so no change to the re-run.

Rules: every value has a URL, publisher, access date (2026-12-12 unless noted) and data date. Rows marked "carried forward" come from the existing BidCheck data (bidcheck-vercel/data or sbir/estimator/pricebook) and keep their original sources; they are summarized, not duplicated. "needs a quote" / "NOT FOUND" means no cited value was found. Built by build1.py / build2.py in this folder (offline; no repo or app code touched).
