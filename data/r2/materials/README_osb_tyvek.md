# materials/osb_tyvek_prices.csv

Built 2026-12-12 (PT). Columns: row_type (listing or SUMMARY), item, product, seller, price_usd (for SUMMARY rows this is the average), unit, coverage_sf, price_per_sf, store_location_or_zip (as shown by the source), la_area (yes / CA / no/unknown), in_average, source_method, url, data_date, accessed, notes. SUMMARY rows put min / max / median in source_method.

Sources:
- Existing BidCheck price book (prices_raw.csv, checked 2026-12-11) rows carried forward.
- Supply Ontime (LA same-day delivery seller), read today from its public Shopify products.json and search API. This is the only confirmed LA-area source.
- Home Depot, Lowe's, Ace and others: direct page fetches returned HTTP 403 (Home Depot OSB category, Lowe's search, Ace search), so prices come from web-search snippets of their product pages. The store shown in those snippets is usually not LA (Grove City OH, Pompano Beach FL, Cuyahoga Falls OH, Simpsonville).
- Ganahl Lumber: site loads but is a catalog/brochure site with no online prices.
- Excluded from averages: WhiteCap "Tyvek" 9x150 at $120.99 (URL shows Grip-Rite generic wrap), a $135.99 "HomeWrap 9x100" sale on a mirror page that is probably Canadian, and Hayward's mixed-size OSB range.

Caveats: prices exclude sales tax. The average for plastic cap nails mixes pack sizes (280, 2,000 and 3,000), so compare per 1,000 instead. Cap staples: not found.
