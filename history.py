"""
Traffic history queries for the dashboard's History tab.

Reads the two tables the backend fills:
  traffic_minute    one row per app per minute
  destination_hour  one row per app per remote address per hour
In both, measured = 1 for real byte counts and 0 for estimates.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Callable

MAX_DESTINATIONS = 200
MAX_BUCKETS = 400


def query(db_path: Path, start: float, end: float, bucket_minutes: int,
          app: "str | None", country_of: Callable[[str], str]) -> dict:
    """
    Summarise traffic from *start* to *end* (epoch seconds), optionally for
    one *app*. Opens its own read-only connection, so it can run in a thread.

    Destinations are stored per hour, so theirs is rounded out to whole hours.
    """
    first, last = int(start // 60), int(-(-end // 60))        # end rounded up
    bucket = int(bucket_minutes)
    if bucket < 1 or last <= first:
        raise ValueError("invalid time range")
    buckets = -(-(last - first) // bucket)
    if buckets > MAX_BUCKETS:
        raise ValueError("time range too long for this step")

    span = (first, last)
    by_app, app_args = ("AND process_name = ?", (app,)) if app else ("", ())
    db = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)
    try:
        apps = [
            {"name": name, "sent": sent, "recv": recv, "estimated": est}
            for name, sent, recv, est in db.execute(
                "SELECT process_name, SUM(bytes_sent), SUM(bytes_recv), "
                "       SUM(CASE WHEN measured = 0 THEN bytes_sent + bytes_recv ELSE 0 END) "
                "FROM traffic_minute WHERE minute >= ? AND minute < ? "
                "GROUP BY process_name HAVING SUM(bytes_sent) + SUM(bytes_recv) > 0 "
                "ORDER BY SUM(bytes_sent) + SUM(bytes_recv) DESC", span)
        ]
        series = [{"t": (first + i * bucket) * 60, "sent": 0, "recv": 0} for i in range(buckets)]
        for i, sent, recv in db.execute(
            f"SELECT (minute - ?) / ?, SUM(bytes_sent), SUM(bytes_recv) FROM traffic_minute "
            f"WHERE minute >= ? AND minute < ? {by_app} GROUP BY 1",
            (first, bucket, *span, *app_args),
        ):
            series[i]["sent"], series[i]["recv"] = sent, recv

        hours = (first // 60, -(-last // 60))
        rows = db.execute(
            f"SELECT remote_ip, MAX(host), JSON_GROUP_ARRAY(DISTINCT process_name), "
            f"       SUM(bytes_sent), SUM(bytes_recv), MIN(hour), MAX(hour) "
            f"FROM destination_hour WHERE hour >= ? AND hour < ? {by_app} "
            f"GROUP BY remote_ip ORDER BY SUM(bytes_sent) + SUM(bytes_recv) DESC LIMIT ?",
            (*hours, *app_args, MAX_DESTINATIONS + 1)).fetchall()
        since = db.execute("SELECT MIN(hour) FROM destination_hour").fetchone()[0]
    finally:
        db.close()

    return {
        "apps": apps,
        "series": series,
        "destinations": [
            {"ip": ip, "host": host or ip, "country": country_of(ip),
             "apps": sorted(json.loads(names)), "sent": sent, "recv": recv,
             "first": lo * 3600, "last": hi * 3600}
            for ip, host, names, sent, recv, lo, hi in rows[:MAX_DESTINATIONS]
        ],
        "more_destinations": len(rows) > MAX_DESTINATIONS,
        "destinations_since": since * 3600 if since is not None else None,
    }
