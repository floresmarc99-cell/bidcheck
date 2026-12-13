# lumber/
lumber_ppi_seasonality_yoy.csv: BLS PPI softwood lumber, plywood, OSB proxy - winter (Dec-Feb) vs summer (Jun-Aug) and latest YoY (from existing ppi_series.csv). retail_snapshots.csv: dated HD/Lowe's 2x4x8 and OSB rows from the price book + one new OSB snapshot (non-LA store). framing_lumber_composite.csv: Random Lengths is subscription - needs a source.

Rules: every value has a URL, publisher, access date (2026-12-12 unless noted) and data date. Rows marked "carried forward" come from the existing BidCheck data (bidcheck-vercel/data or sbir/estimator/pricebook) and keep their original sources; they are summarized, not duplicated. "needs a quote" / "NOT FOUND" means no cited value was found. Built by build1.py / build2.py in this folder (offline; no repo or app code touched).
