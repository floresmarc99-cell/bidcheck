# markup/
markup_benchmarks.csv: metric, scope, low/typical/high, unit, basis (of revenue vs of cost), geography, data period, source, quote. Key: NAHB remodelers FY2024 gross margin 29.9%, opex 23.6%, net 6.3% (national) = 42.7% markup on direct cost; Craftsman NCE 2026 suggests 25% on cost; LA contractor pages 15-25%.
markup_by_job_size.csv: GC markup by project type/size (APLA LA; Pro Remodeler small jobs 65-75%; MassBid GC share 13.8% under $500k).
Caveats: NAHB is national with no CA split; LA contractor pages are marketing sources. Margin->markup: markup = GM/(1-GM).

Rules: every value has a URL, publisher, access date (2026-12-12 unless noted) and data date. Rows marked "carried forward" come from the existing BidCheck data (bidcheck-vercel/data or sbir/estimator/pricebook) and keep their original sources; they are summarized, not duplicated. "needs a quote" / "NOT FOUND" means no cited value was found. Built by build1.py / build2.py in this folder (offline; no repo or app code touched).
