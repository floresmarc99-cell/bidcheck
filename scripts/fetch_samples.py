"""Download the City of Oakland pre-approved ADU plan sets if they are missing."""

from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
PLANS = {
    "oakland-adu-studio.pdf": "https://www.oaklandca.gov/files/assets/city/v/3/planning-amp-building/documents/sp/adus/pre-approved-adu-studio-plans.pdf",
    "oakland-adu-1bed.pdf": "https://www.oaklandca.gov/files/assets/city/v/3/planning-amp-building/documents/sp/adus/pre-approved-adu-1-bedroom-plans.pdf",
}


def main():
    dest = ROOT / "samples" / "plans"
    dest.mkdir(parents=True, exist_ok=True)
    for name, url in PLANS.items():
        path = dest / name
        if path.exists() and path.stat().st_size > 100_000:
            print(f"have {name}")
            continue
        print(f"get {url}")
        urllib.request.urlretrieve(url, path)
        print(f"wrote {path} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
