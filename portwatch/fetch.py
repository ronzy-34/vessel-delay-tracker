"""
PortWatch fetcher: downloads free IMF PortWatch data and saves weekly totals.

What it does, in plain words:
  1. Asks PortWatch for the latest day it has data for.
  2. For every week (Monday to Sunday) since START_WEEK it adds up:
       per port:       container ship calls, container imports and exports (tonnes)
       per chokepoint: container ship transits (Suez, Panama, Cape of Good Hope ...)
  3. Saves the totals to data/portwatch/. Later runs only refresh the last
     few weeks, because PortWatch fills in recent days late.

Run it:  python portwatch/fetch.py
No key needed. Source: IMF PortWatch (portwatch.imf.org).
"""

import csv
import json
import time
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "portwatch"
STATUS_FILE = OUT_DIR / "status.json"

API = "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services"
START_WEEK = date(2024, 12, 30)  # Monday of the first week of 2025
REFRESH_WEEKS = 3                # re-download this many recent weeks on every run
PAGE = 1000                      # PortWatch returns at most 1000 rows per request

DATASETS = {
    "ports": {
        "layer": "Daily_Ports_Data",
        "file": OUT_DIR / "ports_weekly.csv",
        "group": ["portid", "portname", "country", "ISO3"],
        "sums": {"container_calls": "portcalls_container",
                 "import_container_t": "import_container",
                 "export_container_t": "export_container"},
        "keep_only_if_positive": "container_calls",  # skip ports with no container ships that week
    },
    "chokepoints": {
        "layer": "Daily_Chokepoints_Data",
        "file": OUT_DIR / "chokepoints_weekly.csv",
        "group": ["portid", "portname"],
        "sums": {"container_transits": "n_container",
                 "container_capacity": "capacity_container",
                 "all_transits": "n_total"},
        "keep_only_if_positive": None,
    },
}


def columns(ds):
    return ["week_start", *ds["group"], *ds["sums"], "days"]


def query(layer, params):
    """One request to PortWatch, retried a few times if the network hiccups."""
    url = f"{API}/{layer}/FeatureServer/0/query?" + urllib.parse.urlencode({**params, "f": "json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                data = json.load(r)
            if "error" in data:
                raise RuntimeError(f"PortWatch error: {data['error']}")
            return data
        except Exception as e:  # network error, timeout or API error
            if attempt == 3:
                raise
            wait = 10 * (attempt + 1)
            print(f"  request failed ({e}); retrying in {wait}s")
            time.sleep(wait)


def latest_day(layer):
    stats = [{"statisticType": "max", "onStatisticField": "date", "outStatisticFieldName": "latest"}]
    data = query(layer, {"where": "1=1", "outStatistics": json.dumps(stats)})
    return date.fromisoformat(data["features"][0]["attributes"]["latest"])


def monday_of(day):
    return day - timedelta(days=day.weekday())


def weeks_between(first_monday, last_day):
    """All Mondays from first_monday up to the week that contains last_day."""
    weeks, w = [], first_monday
    while w <= last_day:
        weeks.append(w)
        w += timedelta(days=7)
    return weeks


def fetch_week(ds, monday):
    """Weekly totals for one dataset and one week, as a list of rows."""
    stats = [{"statisticType": "sum", "onStatisticField": src, "outStatisticFieldName": out}
             for out, src in ds["sums"].items()]
    stats.append({"statisticType": "count", "onStatisticField": "date", "outStatisticFieldName": "days"})
    where = f"date >= DATE '{monday}' AND date <= DATE '{monday + timedelta(days=6)}'"
    rows, offset = [], 0
    while True:
        data = query(ds["layer"], {
            "where": where,
            "outStatistics": json.dumps(stats),
            "groupByFieldsForStatistics": ",".join(ds["group"]),
            "orderByFields": ",".join(ds["group"]),
            "resultOffset": offset,
            "resultRecordCount": PAGE,
        })
        page = [f["attributes"] for f in data.get("features", [])]
        for a in page:
            row = {"week_start": monday.isoformat()}
            row.update({g: a.get(g) or "" for g in ds["group"]})
            row.update({k: int(round(a.get(k) or 0)) for k in ds["sums"]})
            row["days"] = int(a.get("days") or 0)
            key = ds["keep_only_if_positive"]
            if key is None or row[key] > 0:
                rows.append(row)
        if len(page) < PAGE and not data.get("exceededTransferLimit"):
            return rows
        offset += PAGE


def read_rows(path):
    try:
        with open(path, newline="") as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        return []


def write_rows(path, ds, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = sorted(rows, key=lambda r: (r["week_start"], r["portid"]))
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns(ds))
        w.writeheader()
        w.writerows(rows)


def weeks_to_fetch(existing_rows, last_day):
    """Everything on the first run; afterwards only the most recent weeks."""
    if not existing_rows:
        return weeks_between(START_WEEK, last_day)
    newest = date.fromisoformat(max(r["week_start"] for r in existing_rows))
    first = max(START_WEEK, newest - timedelta(days=7 * (REFRESH_WEEKS - 1)))
    return weeks_between(first, last_day)


def update_dataset(ds, last_day, existing_rows, fetch=fetch_week):
    """Return all rows after refreshing the recent weeks. Never wipes a week with empty data."""
    weeks = weeks_to_fetch(existing_rows, last_day)
    refreshed = {}
    for monday in weeks:
        rows = fetch(ds, monday)
        if not rows:
            raise RuntimeError(f"{ds['layer']}: no rows for week {monday}; keeping old data and stopping")
        refreshed[monday.isoformat()] = rows
        print(f"  {ds['layer']} week {monday}: {len(rows)} rows")
    kept = [r for r in existing_rows if r["week_start"] not in refreshed]
    return kept + [r for rows in refreshed.values() for r in rows]


def main():
    status = {}
    for name, ds in DATASETS.items():
        last = latest_day(ds["layer"])
        print(f"{name}: PortWatch has data up to {last}")
        rows = update_dataset(ds, last, read_rows(ds["file"]))
        write_rows(ds["file"], ds, rows)
        status[f"{name}_data_up_to"] = last.isoformat()
    STATUS_FILE.write_text(json.dumps(status, indent=1) + "\n")
    print("Saved:", ", ".join(str(ds["file"].relative_to(ROOT)) for ds in DATASETS.values()))


if __name__ == "__main__":
    main()
