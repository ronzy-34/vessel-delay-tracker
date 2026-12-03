"""
Compare: the last 4 complete weeks against the same 4 weeks one year earlier.

What it does, in plain words:
  1. Finds the newest weeks that have all 7 days of data.
  2. Adds up container ships for those 4 weeks, per port and per chokepoint.
  3. Adds up the same 4 weeks one year earlier (52 weeks back, so the same
     season and the same weekdays).
  4. Saves the change, sorted from the biggest drop to the biggest rise:
       data/portwatch/changes_ports.csv
       data/portwatch/changes_chokepoints.csv

Run it:  python portwatch/compare.py   (after portwatch/fetch.py)
"""

import csv
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "portwatch"

# ---- Rules: change these to tune the comparison ----
WEEKS = 4                    # how many recent complete weeks to add up
SIGNAL_PCT = 20              # a change of 20% or more, up or down, is flagged
MIN_PORT_CALLS_LAST_YEAR = 20  # skip ports with fewer calls a year ago (too small to compare)

YEAR = timedelta(weeks=52)


def complete_weeks(rows):
    """Weeks where the data has all 7 days, oldest first."""
    best = {}
    for r in rows:
        best[r["week_start"]] = max(best.get(r["week_start"], 0), int(r["days"]))
    return sorted(w for w, d in best.items() if d >= 7)


def compare(rows, value_col, label_cols, min_last_year):
    weeks = complete_weeks(rows)
    if len(weeks) < WEEKS:
        raise RuntimeError("not enough complete weeks to compare")
    now_weeks = weeks[-WEEKS:]
    ly_weeks = [(date.fromisoformat(w) - YEAR).isoformat() for w in now_weeks]
    if ly_weeks[0] < weeks[0]:
        raise RuntimeError(f"no data a year before {now_weeks[0]}; download more history")

    now, ly, labels = {}, {}, {}
    for r in rows:
        pid, w, v = r["portid"], r["week_start"], int(r[value_col])
        if w in now_weeks:
            now[pid] = now.get(pid, 0) + v
            labels[pid] = {c: r[c] for c in label_cols}
        elif w in ly_weeks:
            ly[pid] = ly.get(pid, 0) + v
            labels.setdefault(pid, {c: r[c] for c in label_cols})

    end = lambda first: (date.fromisoformat(first) + timedelta(weeks=WEEKS) - timedelta(days=1)).isoformat()
    period_now = f"{now_weeks[0]} to {end(now_weeks[0])}"
    period_ly = f"{ly_weeks[0]} to {end(ly_weeks[0])}"

    out = []
    for pid in set(now) | set(ly):
        n, b = now.get(pid, 0), ly.get(pid, 0)
        if b < max(min_last_year, 1):
            continue  # too small a year ago to give a fair percentage
        pct = round((n - b) / b * 100, 1)
        signal = "down" if pct <= -SIGNAL_PCT else "up" if pct >= SIGNAL_PCT else "steady"
        out.append({"portid": pid, **labels[pid], "last_4_weeks": n, "same_4_weeks_last_year": b,
                    "change": n - b, "change_pct": pct, "signal": signal,
                    "period": period_now, "period_last_year": period_ly})
    return sorted(out, key=lambda r: (r["change_pct"], -r["same_4_weeks_last_year"]))


def read(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def write(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main():
    jobs = [
        ("ports_weekly.csv", "changes_ports.csv", "container_calls",
         ["portname", "country"], MIN_PORT_CALLS_LAST_YEAR),
        ("chokepoints_weekly.csv", "changes_chokepoints.csv", "container_transits",
         ["portname"], 1),
    ]
    for src, dst, col, labels, minimum in jobs:
        rows = compare(read(DATA / src), col, labels, minimum)
        write(DATA / dst, rows)
        counts = {s: sum(r["signal"] == s for r in rows) for s in ("down", "steady", "up")}
        print(f"{dst}: {len(rows)} places, period {rows[0]['period']}, {counts}")


if __name__ == "__main__":
    main()
