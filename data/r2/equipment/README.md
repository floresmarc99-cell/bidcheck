# equipment/
equipment_rental_rates.csv: existing LA day rates (mini ex, skid steer, compactors, mixers) + Hoskins SoCal 40 ft boom ($350/day, $1,150/wk, $2,950/mo) + Sunbelt trencher (2024 Florida price sheet, not LA). Scissor lift and scaffold prices: needs a quote. Weekly/monthly LA rates mostly not captured.

Rules: every value has a URL, publisher, access date (2026-12-12 unless noted) and data date. Rows marked "carried forward" come from the existing BidCheck data (bidcheck-vercel/data or sbir/estimator/pricebook) and keep their original sources; they are summarized, not duplicated. "needs a quote" / "NOT FOUND" means no cited value was found. Built by build1.py / build2.py in this folder (offline; no repo or app code touched).
