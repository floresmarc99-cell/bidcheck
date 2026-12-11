"""Re-check cited pages. A blocked page is logged. Nothing is invented to fill a gap."""

from __future__ import annotations

import json
import re
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRICES = ROOT / "data" / "prices.json"
LOG = ROOT / "data" / "fetch_log.json"
UA = "Mozilla/5.0 (compatible; bid-check-refresh/0.1; research)"


def fetch(url: str) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=40) as response:
            body = response.read(2_000_000).decode("utf-8", "replace")
            return response.status, body
    except Exception as exc:
        status = getattr(exc, "code", 0) or 0
        return status, str(exc)


def main():
    catalog = json.loads(PRICES.read_text())
    today = date.today().isoformat()
    attempts = []
    worked = []

    status, body = fetch("https://supreme-concrete.com/pages/price-list")
    if status == 200 and "2500 PSI" in body:
        rows = re.findall(r'data-mix="([^"]+)" data-price="(\d+)"', body)
        fresh = []
        for name, cents in rows:
            name = name.replace("&quot;", '"')
            if "2500" not in name:
                continue
            fresh.append({"item": name, "price": int(cents) / 100})
        by_item = {row["item"]: row["price"] for row in fresh}
        for record in catalog["records"]:
            if record.get("group") == "concrete_2500" and record["item"] in by_item:
                record["price"] = by_item[record["item"]]
                record["date_retrieved"] = today
        worked.append(f"Supreme Concrete mix menu, {len(fresh)} mixes containing 2500, retrieved {today}")
    else:
        attempts.append({"source": "Supreme Concrete", "url": "https://supreme-concrete.com/pages/price-list", "date": today, "result": f"HTTP {status}. Existing snapshot left in place."})

    checks = [
        ("DIR carpenter", "https://www.dir.ca.gov/oprl/2026-2/PWD/Determinations/Southern/SC-023-31-2.pdf", "$84.32"),
        ("DIR drywall installer", "https://www.dir.ca.gov/oprl/2026-2/PWD/Determinations/Southern/SC-031-X-41.pdf", "$84.65"),
        ("DIR cement mason", "https://www.dir.ca.gov/OPRL/2026-2/PWD/Determinations/Southern/SC-023-203-2.pdf", "$80.69"),
        ("DIR Los Angeles subtrades", "https://www.dir.ca.gov/oprl/2026-2/PWD/Determinations/Subtrades/LOS.html", "$83.82"),
    ]
    for name, url, needle in checks:
        status, body = fetch(url)
        if status == 200 and needle in body:
            worked.append(f"{name} still shows {needle} ({today})")
            for record in catalog["records"]:
                if record.get("source_url") == url:
                    record["date_retrieved"] = today
        else:
            attempts.append({"source": name, "url": url, "date": today, "result": f"HTTP {status}. Needle {needle} not confirmed. Previous figure kept."})

    for url in (
        "https://www.homedepot.com/p/2-in-x-4-in-x-96-in-Premium-Kiln-Dried-Whitewood-Stud-161640/202091220",
        "https://www.lowes.com/search?searchTerm=2x4x8%20stud",
        "https://www.bls.gov/oes/special-requests/oesm25ma.zip",
    ):
        status, body = fetch(url)
        if status != 200 or "Access Denied" in body or body.startswith("HTTP"):
            attempts.append({"source": url.split("/")[2], "url": url, "date": today, "result": f"HTTP {status}. No price recorded."})
        else:
            worked.append(f"{url} returned {status} bytes {len(body)}. Review before storing a price; this script does not parse retailer pages.")

    catalog["retrieved"] = today
    PRICES.write_text(json.dumps(catalog, indent=2) + "\n")
    LOG.write_text(json.dumps({"retrieved": today, "attempts": attempts, "worked": worked}, indent=2) + "\n")
    print(json.dumps({"worked": worked, "failed": [row["source"] for row in attempts]}, indent=2))


if __name__ == "__main__":
    main()
