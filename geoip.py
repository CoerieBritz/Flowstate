"""
Offline IP geolocation.

Which country an address belongs to comes from the free DB-IP "IP to Country
Lite" database (https://db-ip.com, licensed CC BY 4.0). The whole file is
downloaded about once a month and searched on this PC: no address is ever sent
to a lookup service.

Standard library only.
"""

from __future__ import annotations

import csv
import gzip
import socket
import struct
import time
import urllib.error
import urllib.request
from array import array
from bisect import bisect_right
from pathlib import Path

_URL = "https://download.db-ip.com/free/dbip-country-lite-{month}.csv.gz"
_USER_AGENT = "FlowState (open-source local network monitor)"
_MAX_AGE = 31 * 86400
_TIMEOUT = 60

_V4 = struct.Struct(">I")
_V6 = struct.Struct(">QQ")


class CountryDB:
    """Looks up the ISO country code of an IP address."""

    def __init__(self, folder: Path) -> None:
        self.path = folder / "dbip-country-lite.csv.gz"
        # (IPv4 starts, codes, IPv6 starts, codes), replaced as a whole on load.
        # The ranges have no gaps, so each one ends where the next begins.
        self._tables: "tuple[array, list[str], array, list[str]] | None" = None

    @property
    def ready(self) -> bool:
        return self._tables is not None

    def lookup(self, ip: str) -> str:
        """Return the two-letter country code, or "" if unknown."""
        tables = self._tables
        if tables is None:
            return ""
        try:
            if ":" in ip:
                value = _V6.unpack(socket.inet_pton(socket.AF_INET6, ip))[0]
                starts, codes = tables[2:]
            else:
                value = _V4.unpack(socket.inet_pton(socket.AF_INET, ip))[0]
                starts, codes = tables[:2]
        except OSError:
            return ""
        i = bisect_right(starts, value) - 1
        return codes[i] if i >= 0 else ""

    def load(self) -> bool:
        """Read the downloaded file. Takes a second or two."""
        if not self.path.exists():
            return False
        v4, v4_codes = array("L"), []
        v6, v6_codes = array("Q"), []
        with gzip.open(self.path, "rt", encoding="utf-8", newline="") as fh:
            for start, _end, code in csv.reader(fh):
                code = "" if code == "ZZ" else code
                if ":" in start:
                    # The top 64 bits are precise enough: only 0.2% of the
                    # ranges are smaller, and those are skipped
                    value = _V6.unpack(socket.inet_pton(socket.AF_INET6, start))[0]
                    starts, codes = v6, v6_codes
                    if starts and value == starts[-1]:
                        continue
                else:
                    value = _V4.unpack(socket.inet_pton(socket.AF_INET, start))[0]
                    starts, codes = v4, v4_codes
                if codes and codes[-1] == code:
                    continue                    # same country as the range before
                starts.append(value)
                codes.append(code)
        if not v4:
            raise ValueError("no address ranges in file")
        self._tables = (v4, v4_codes, v6, v6_codes)
        return True

    def stale(self) -> bool:
        return not self.path.exists() or time.time() - self.path.stat().st_mtime > _MAX_AGE

    def download(self) -> None:
        """Fetch the current edition; raise OSError/ValueError if that fails."""
        now = time.gmtime()
        previous = (now.tm_year, now.tm_mon - 1) if now.tm_mon > 1 else (now.tm_year - 1, 12)
        for year, month in ((now.tm_year, now.tm_mon), previous):
            url = _URL.format(month=f"{year}-{month:02d}")
            request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
            try:
                with urllib.request.urlopen(request, timeout=_TIMEOUT) as response:
                    data = response.read()
                break
            except urllib.error.HTTPError as exc:
                if exc.code != 404 or (year, month) == previous:
                    raise                       # 404: not published yet this month
        if data[:2] != b"\x1f\x8b":
            raise ValueError("server did not return the database")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(self.path)

    def update(self) -> None:
        """Load what is on disk, then refresh it if it is old or damaged."""
        try:
            self.load()
        except Exception as exc:
            print(f"[GEO] Could not read the country database: {exc}")
        if self.ready and not self.stale():
            return
        try:
            self.download()
            self.load()
            print("[GEO] Country database updated (IP Geolocation by DB-IP, https://db-ip.com)")
        except Exception as exc:
            print(f"[GEO] Could not update the country database: {exc}")


# ── Places ────────────────────────────────────────────────────────────

# Cloud hostnames that name their region give a better position than "US"
_CLOUD_REGIONS: dict[str, tuple[float, float, str]] = {
    # AWS
    "eu-west-1": (53.3, -6.3, "IE"), "eu-west-2": (51.5, -0.1, "GB"),
    "eu-west-3": (48.9, 2.3, "FR"), "eu-central-1": (50.1, 8.7, "DE"),
    "eu-north-1": (59.3, 18.1, "SE"), "eu-south-1": (45.5, 9.2, "IT"),
    "us-east-1": (39.0, -77.5, "US"), "us-east-2": (40.0, -82.9, "US"),
    "us-west-1": (37.8, -122.4, "US"), "us-west-2": (45.5, -122.7, "US"),
    "ap-southeast-1": (1.3, 103.8, "SG"), "ap-southeast-2": (-33.9, 151.2, "AU"),
    "ap-northeast-1": (35.7, 139.7, "JP"), "ap-northeast-2": (37.6, 127.0, "KR"),
    "ap-northeast-3": (34.7, 135.5, "JP"), "ap-south-1": (19.1, 72.9, "IN"),
    "ap-east-1": (22.3, 114.2, "HK"), "ca-central-1": (45.5, -73.6, "CA"),
    "sa-east-1": (-23.5, -46.6, "BR"), "me-south-1": (26.1, 50.5, "BH"),
    "af-south-1": (-33.9, 18.4, "ZA"),
    # Google Cloud
    "europe-west1": (50.4, 3.7, "BE"), "europe-west2": (51.5, -0.1, "GB"),
    "europe-west3": (50.1, 8.7, "DE"), "europe-west4": (53.0, 4.9, "NL"),
    "europe-west6": (47.4, 8.6, "CH"), "europe-north1": (60.6, 27.2, "FI"),
    "us-central1": (41.3, -95.9, "US"), "us-east1": (33.2, -80.0, "US"),
    "us-east4": (39.0, -77.5, "US"), "us-west1": (45.6, -121.2, "US"),
    "us-west2": (34.1, -118.2, "US"), "us-west3": (40.8, -111.9, "US"),
    "asia-east1": (24.1, 120.7, "TW"), "asia-east2": (22.3, 114.2, "HK"),
    "asia-northeast1": (35.7, 139.7, "JP"), "asia-northeast2": (34.7, 135.5, "JP"),
    "asia-northeast3": (37.6, 127.0, "KR"), "asia-southeast1": (1.3, 103.8, "SG"),
    "asia-southeast2": (-6.2, 106.8, "ID"), "asia-south1": (19.1, 72.9, "IN"),
    "australia-southeast1": (-33.9, 151.2, "AU"), "southamerica-east1": (-23.5, -46.6, "BR"),
    # Azure
    "eastus": (37.3, -79.5, "US"), "westus": (37.8, -122.4, "US"),
    "centralus": (41.6, -93.6, "US"), "northcentralus": (41.9, -87.6, "US"),
    "southcentralus": (29.4, -98.5, "US"), "westcentralus": (40.9, -110.4, "US"),
    "westeurope": (52.4, 4.9, "NL"), "northeurope": (53.3, -6.3, "IE"),
    "uksouth": (51.5, -0.1, "GB"), "ukwest": (53.5, -3.0, "GB"),
    "germanywestcentral": (50.1, 8.7, "DE"), "swedencentral": (60.6, 17.1, "SE"),
    "francecentral": (46.3, 2.2, "FR"), "australiaeast": (-33.9, 151.2, "AU"),
    "australiasoutheast": (-37.8, 145.0, "AU"), "japaneast": (35.7, 139.7, "JP"),
    "japanwest": (34.7, 135.5, "JP"), "koreacentral": (37.6, 126.9, "KR"),
    "southeastasia": (1.3, 103.8, "SG"), "eastasia": (22.3, 114.2, "HK"),
    "centralindia": (18.6, 73.9, "IN"), "brazilsouth": (-23.5, -46.6, "BR"),
    "canadacentral": (43.7, -79.4, "CA"), "southafricanorth": (-26.2, 28.0, "ZA"),
    "uaenorth": (25.2, 55.3, "AE"),
}
# Longest first, so "southeastasia" is not taken for "eastasia"
_REGIONS_LONGEST_FIRST = sorted(_CLOUD_REGIONS, key=len, reverse=True)


def cloud_region(hostname: str) -> "tuple[float, float, str] | None":
    """(lat, lon, country) if *hostname* names a cloud region, else None."""
    h = hostname.lower()
    return next((_CLOUD_REGIONS[r] for r in _REGIONS_LONGEST_FIRST if r in h), None)


# Where to draw each country: label points from Natural Earth (public domain)
COUNTRY_POINTS: dict[str, tuple[float, float]] = {
    "AD": (42.5, 1.5), "AE": (23.5, 54.5), "AF": (34.2, 66.5), "AG": (17.4, -61.8), "AI": (18.2,
    -63.0), "AL": (40.7, 20.1), "AM": (40.5, 44.8), "AO": (-12.2, 18.0), "AQ": (-79.8, 35.9),
    "AR": (-33.5, -64.2), "AS": (-14.3, -170.7), "AT": (47.5, 14.1), "AU": (-24.1, 134.0), "AW":
    (12.5, -70.0), "AX": (60.2, 19.9), "AZ": (40.4, 47.2), "BA": (44.1, 18.1), "BB": (13.2,
    -59.6), "BD": (24.2, 89.7), "BE": (50.8, 4.8), "BF": (12.7, -1.4), "BG": (42.5, 25.2), "BH":
    (26.1, 50.6), "BI": (-3.3, 29.9), "BJ": (10.3, 2.4), "BL": (17.9, -62.8), "BM": (32.3,
    -64.8), "BN": (4.4, 114.6), "BO": (-16.7, -64.6), "BQ": (12.2, -68.3), "BR": (-12.1, -49.6),
    "BS": (26.4, -77.1), "BT": (27.5, 90.0), "BV": (-54.4, 3.4), "BW": (-22.1, 24.2), "BY":
    (53.8, 28.4), "BZ": (17.2, -88.7), "CA": (60.3, -101.9), "CC": (-12.2, 96.8), "CD": (-1.9,
    23.5), "CF": (7.0, 20.9), "CG": (0.1, 15.9), "CH": (46.7, 7.5), "CI": (7.5, -5.6), "CK":
    (-21.2, -159.8), "CL": (-38.2, -72.3), "CM": (4.6, 12.5), "CN": (32.5, 106.3), "CO": (3.4,
    -73.2), "CR": (10.1, -84.1), "CU": (21.3, -78.0), "CV": (15.1, -23.6), "CW": (12.1, -68.9),
    "CX": (-10.5, 105.7), "CY": (34.9, 33.1), "CZ": (49.9, 15.4), "DE": (51.0, 9.7), "DJ":
    (12.0, 42.5), "DK": (56.0, 9.0), "DM": (15.5, -61.3), "DO": (19.1, -70.7), "DZ": (27.4,
    2.8), "EC": (-1.3, -78.2), "EE": (58.7, 25.9), "EG": (26.2, 29.4), "EH": (24.0, -12.6),
    "ER": (15.8, 38.3), "ES": (40.1, -3.5), "ET": (8.0, 39.1), "FI": (63.3, 27.3), "FJ": (-17.8,
    178.0), "FK": (-51.6, -58.7), "FM": (6.9, 158.2), "FO": (62.2, -7.1), "FR": (46.7, 2.6),
    "GA": (-0.4, 11.8), "GB": (54.4, -2.1), "GD": (12.1, -61.7), "GE": (41.9, 43.7), "GF": (4.0,
    -53.1), "GG": (49.5, -2.6), "GH": (7.7, -1.0), "GI": (36.1, -5.3), "GL": (74.3, -39.3),
    "GM": (13.6, -15.0), "GN": (10.6, -10.0), "GP": (16.2, -61.6), "GQ": (2.3, 9.0), "GR":
    (39.5, 21.7), "GS": (-55.7, -31.1), "GT": (15.0, -90.5), "GU": (13.4, 144.7), "GW": (12.2,
    -14.5), "GY": (5.1, -58.9), "HK": (22.4, 114.1), "HM": (-53.1, 73.5), "HN": (14.8, -86.9),
    "HR": (45.8, 16.4), "HT": (19.3, -72.2), "HU": (47.1, 19.4), "ID": (-1.0, 101.9), "IE":
    (53.1, -7.8), "IL": (30.9, 34.8), "IM": (54.2, -4.5), "IN": (22.7, 79.4), "IO": (-6.2,
    71.3), "IQ": (33.1, 43.3), "IR": (32.2, 54.9), "IS": (64.8, -18.7), "IT": (44.7, 11.1),
    "JE": (49.2, -2.1), "JM": (18.1, -77.3), "JO": (30.8, 36.4), "JP": (36.1, 138.4), "KE":
    (0.5, 37.9), "KG": (41.7, 74.5), "KH": (12.6, 104.5), "KI": (1.8, -157.4), "KM": (-11.7,
    43.3), "KN": (17.3, -62.8), "KP": (39.9, 126.4), "KR": (36.4, 128.1), "KW": (29.4, 47.3),
    "KY": (19.3, -81.2), "KZ": (49.1, 68.7), "LA": (19.4, 102.5), "LB": (34.1, 36.0), "LC":
    (13.9, -61.0), "LI": (47.1, 9.6), "LK": (7.6, 80.7), "LR": (6.4, -9.5), "LS": (-29.5, 28.2),
    "LT": (55.1, 24.1), "LU": (49.7, 6.1), "LV": (57.1, 25.5), "LY": (26.6, 18.0), "MA": (31.7,
    -7.2), "MC": (43.7, 7.4), "MD": (47.4, 28.5), "ME": (42.8, 19.1), "MF": (18.1, -63.0), "MG":
    (-18.6, 46.7), "MH": (7.1, 171.2), "MK": (41.6, 21.6), "ML": (18.7, -2.0), "MM": (21.6,
    95.8), "MN": (46.0, 104.2), "MO": (22.1, 113.6), "MP": (15.2, 145.7), "MQ": (14.6, -61.0),
    "MR": (19.6, -9.7), "MS": (16.7, -62.2), "MT": (35.9, 14.4), "MU": (-20.3, 57.6), "MV":
    (4.2, 73.5), "MW": (-13.4, 33.6), "MX": (23.9, -102.3), "MY": (2.5, 113.8), "MZ": (-13.9,
    37.8), "NA": (-20.6, 17.1), "NC": (-21.1, 165.1), "NE": (17.4, 9.5), "NF": (-29.0, 168.0),
    "NG": (9.4, 7.5), "NI": (12.7, -85.1), "NL": (52.4, 5.6), "NO": (61.4, 9.7), "NP": (28.3,
    83.6), "NR": (-0.5, 166.9), "NU": (-19.0, -169.9), "NZ": (-39.8, 172.8), "OM": (22.1, 57.3),
    "PA": (8.7, -80.4), "PE": (-13.0, -72.9), "PF": (-17.6, -149.5), "PG": (-5.7, 143.9), "PH":
    (11.2, 122.5), "PK": (29.3, 68.5), "PL": (52.0, 19.5), "PM": (47.0, -56.3), "PN": (-24.4,
    -128.3), "PR": (18.2, -66.5), "PS": (32.0, 35.3), "PT": (39.6, -8.3), "PW": (7.5, 134.6),
    "PY": (-21.7, -60.1), "QA": (25.2, 51.1), "RE": (-21.1, 55.5), "RO": (45.7, 25.0), "RS":
    (44.2, 20.8), "RU": (58.2, 44.7), "RW": (-1.9, 30.1), "SA": (23.8, 44.7), "SB": (-8.0,
    159.2), "SC": (-4.7, 55.5), "SD": (16.3, 29.3), "SE": (65.9, 19.0), "SG": (1.4, 103.8),
    "SH": (-16.0, -5.7), "SI": (46.1, 14.9), "SJ": (78.6, 16.0), "SK": (48.7, 19.0), "SL": (8.6,
    -11.8), "SM": (43.9, 12.4), "SN": (15.1, -14.8), "SO": (3.6, 45.2), "SR": (4.1, -55.9),
    "SS": (7.2, 30.4), "ST": (1.0, 7.0), "SV": (13.7, -88.9), "SX": (18.0, -63.1), "SY": (35.0,
    38.3), "SZ": (-26.5, 31.5), "TC": (21.8, -71.8), "TD": (15.1, 18.6), "TF": (-49.3, 69.1),
    "TG": (8.8, 1.1), "TH": (15.5, 101.1), "TJ": (38.2, 72.6), "TK": (-9.2, -171.8), "TL":
    (-8.8, 125.9), "TM": (39.9, 58.7), "TN": (33.7, 9.0), "TO": (-21.2, -175.2), "TR": (39.3,
    34.5), "TT": (11.0, -60.9), "TV": (-8.5, 179.2), "TW": (23.7, 120.9), "TZ": (-6.1, 35.0),
    "UA": (49.7, 32.1), "UG": (2.0, 32.9), "US": (39.5, -97.5), "UY": (-33.0, -56.0), "UZ":
    (41.7, 64.0), "VA": (41.9, 12.5), "VC": (13.1, -61.3), "VE": (7.2, -64.6), "VG": (18.4,
    -64.6), "VI": (17.7, -64.8), "VN": (21.7, 105.4), "VU": (-15.4, 166.9), "WF": (-14.3,
    -178.1), "WS": (-13.6, -172.4), "XK": (42.6, 20.9), "YE": (15.3, 45.9), "YT": (-12.8, 45.2),
    "ZA": (-29.7, 23.7), "ZM": (-14.7, 26.4), "ZW": (-18.9, 29.9)
}
