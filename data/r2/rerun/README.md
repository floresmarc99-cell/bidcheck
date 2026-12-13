# rerun/
waterfall.csv: itemized move of each job from the v4 BidCheck number toward $320/sf. results.json: totals. Offline calculation in build2.py using bidcheck-rerun-out/v4_res.json and v3_res.json; no app code run or changed.

Rules: every value has a URL, publisher, access date (2026-12-12 unless noted) and data date. Rows marked "carried forward" come from the existing BidCheck data (bidcheck-vercel/data or sbir/estimator/pricebook) and keep their original sources; they are summarized, not duplicated. "needs a quote" / "NOT FOUND" means no cited value was found. Built by build1.py / build2.py in this folder (offline; no repo or app code touched).
