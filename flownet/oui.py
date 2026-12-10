"""Offline MAC vendor lookup in the bundled IEEE list (see tools/update_oui.py)."""

from __future__ import annotations

import functools
import gzip
from pathlib import Path

# PyInstaller unpacks flownet/data next to this module, so this path always works
_LIST = Path(__file__).parent / "data" / "oui.tsv.gz"


@functools.cache
def _vendors() -> "dict[str, str]":
    try:
        with gzip.open(_LIST, "rt", encoding="utf-8") as fh:
            return dict(line.rstrip("\n").split("\t", 1) for line in fh)
    except OSError as exc:
        print(f"[NET] Vendor list unavailable: {exc}")
        return {}


def is_private(mac: str) -> bool:
    """
    True for an address the device made up itself, as phones do for privacy.
    It says nothing about the maker, and may change later.
    """
    return bool(int(mac[:2], 16) & 0b10)


def vendor(mac: str) -> "str | None":
    """Maker of a device, from "aa:bb:cc:dd:ee:ff"; None if not known."""
    if is_private(mac):
        return None
    digits = mac.replace(":", "")
    return next((v for n in (9, 7, 6) if (v := _vendors().get(digits[:n]))), None)
