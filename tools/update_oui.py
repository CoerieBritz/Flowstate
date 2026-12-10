"""
Rebuild flownet/data/oui.tsv.gz from the IEEE's public lists.

    py tools/update_oui.py

Run it now and then by hand; FlowState itself never downloads this list.
"""
import csv
import gzip
import io
import urllib.request
from pathlib import Path

# Blocks of three sizes: 24, 28 and 36 bits (6, 7 and 9 hex digits)
SOURCES = ("oui/oui.csv", "oui28/mam.csv", "oui36/oui36.csv")
TARGET = Path(__file__).resolve().parent.parent / "flownet" / "data" / "oui.tsv.gz"

# The big blocks the IEEE splits up for smaller buyers: the smaller lists name them
SPLIT = "IEEE Registration Authority"


def main() -> None:
    vendors = {}
    for source in SOURCES:
        request = urllib.request.Request(f"https://standards-oui.ieee.org/{source}", headers={"User-Agent": "FlowState"})
        with urllib.request.urlopen(request, timeout=60) as response:
            rows = list(csv.DictReader(io.StringIO(response.read().decode("utf-8"))))
        if len(rows) < 1000:
            raise SystemExit(f"{source}: only {len(rows)} rows, not updating")
        for row in rows:
            name = " ".join(row["Organization Name"].split())
            if name and name != SPLIT:
                vendors[row["Assignment"].lower()] = name
        print(f"{source}: {len(rows):,} blocks")
    text = "".join(f"{prefix}\t{name}\n" for prefix, name in sorted(vendors.items()))
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_bytes(gzip.compress(text.encode("utf-8"), 9, mtime=0))
    print(f"{len(vendors):,} vendors, {TARGET.stat().st_size // 1024} KB -> {TARGET}")


if __name__ == "__main__":
    main()
