# fuel/
eia_monthly_fuel_prices.csv: EIA monthly retail $/gal 2022-Nov 2026 for CA gasoline (all grades), LA gasoline, CA diesel, US diesel. fuel_yoy_summary.csv: latest vs same month prior year + annual averages. truck_fuel_method.csv: F-250 14.0 mpg (Fuelly owner data), 30 mi/day and 1 truck/job are HEURISTICS. AAA daily averages not captured (EIA used).

Rules: every value has a URL, publisher, access date (2026-12-12 unless noted) and data date. Rows marked "carried forward" come from the existing BidCheck data (bidcheck-vercel/data or sbir/estimator/pricebook) and keep their original sources; they are summarized, not duplicated. "needs a quote" / "NOT FOUND" means no cited value was found. Built by build1.py / build2.py in this folder (offline; no repo or app code touched).
