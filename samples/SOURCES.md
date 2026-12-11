# Sample plan sets

Both files in `samples/plans/` are pre-approved accessory dwelling unit plan sets published by the City of Oakland Planning and Building Department. They were downloaded on 2026-12-10 for this research demo. They are city permit documents, not claimed here as public-domain artwork.

| File | What it is | Source |
|---|---|---|
| `oakland-adu-studio.pdf` | Accessory Dwelling Unit, studio, about 435 sq ft. 9 sheets. | https://www.oaklandca.gov/files/assets/city/v/3/planning-amp-building/documents/sp/adus/pre-approved-adu-studio-plans.pdf |
| `oakland-adu-1bed.pdf` | Accessory Dwelling Unit, 1 bedroom, about 625 sq ft. 8 sheets. | https://www.oaklandca.gov/files/assets/city/v/3/planning-amp-building/documents/sp/adus/pre-approved-adu-1-bedroom-plans.pdf |

`scripts/fetch_samples.py` downloads them again if they are missing.

A USDA public-domain farmhouse set was inspected and not committed: https://www.nal.usda.gov/exhibits/ipd/ruralusa/files/original/e4df2761c9078e52c8e3b4fefa562560.pdf (Plan 7213, 1976, federal work, public domain). On 2026-12-10 it was a 23 MB scan with no vector geometry and a garbled text layer, so it is a poor set for this demo.

The file `samples/references/oakland-studio-author.json` is a hand calculation from the printed overall dimensions, made while building this tool. It is not a takeoff from Phoenix General Construction or any other contractor.

The file `samples/fixtures/880sf-addition-la-wui.csv` is an anonymized lump-sum estimate shaped like one the design partner had drafted. No client name and no street address. The line amounts are the ones in that draft, including the stated total of $325,000 that does not match the lines.
