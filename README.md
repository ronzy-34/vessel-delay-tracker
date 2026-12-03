# Read me: Vessel delay tracker

A free tool that shows where container shipping is disrupted worldwide, using daily data from IMF PortWatch (about 2,000 ports and 28 chokepoints such as Suez and Panama).

```
IMF PortWatch (free)  →  daily download on GitHub  →  data/portwatch/*.csv  →  website (coming in step 3)
```

## Files, in the order to read them

| # | File | Type | What it does |
|---|---|---|---|
| 1 | `data/portwatch/changes_chokepoints.csv` | OUTPUT: do not edit | **Start here.** Each chokepoint: last 4 complete weeks vs the same 4 weeks a year ago, biggest drop first. |
| 2 | `data/portwatch/changes_ports.csv` | OUTPUT: do not edit | The same comparison for every container port, biggest drop first. |
| 3 | `data/portwatch/status.json` | OUTPUT: do not edit | The last day PortWatch has data for. It runs 4 to 6 days behind today. |
| 4 | `data/portwatch/chokepoints_weekly.csv` | OUTPUT: do not edit | Container ships through each chokepoint, per week. |
| 5 | `data/portwatch/ports_weekly.csv` | OUTPUT: do not edit | Container ship calls, imports and exports (tonnes) per port, per week. Ports with no container ships that week are left out. |
| 6 | `portwatch/fetch.py` | Program | Downloads the data and adds it up per week. |
| 7 | `portwatch/compare.py` | Program | Makes the two `changes_*.csv` files. |
| 8 | `.github/workflows/portwatch.yml` | Schedule | Runs both programs every day at 06:23 UTC, for free. |
| 9 | `tests/` | Check | Tests the rules with made up data. |

## Columns you will see

| Column | Meaning |
|---|---|
| `week_start` | The Monday the week starts on (weeks run Monday to Sunday). |
| `days` | Days of data in that week. **Less than 7 means the week is not finished yet**, so do not compare it with full weeks. |
| `container_calls` | Container ship visits to the port that week. |
| `container_transits` | Container ships that passed through the chokepoint that week. |
| `last_4_weeks` | Container ships in the 4 newest complete weeks (shown in `period`). |
| `same_4_weeks_last_year` | The same 4 weeks, 52 weeks earlier (shown in `period_last_year`). Same season, same weekdays. |
| `change_pct` | How much higher (+) or lower (−) than last year, in %. |
| `signal` | `down` = 20% or more lower, `up` = 20% or more higher, otherwise `steady`. |

## Rules

| Rule | Value | Where to change it |
|---|---|---|
| History starts | week of 30 Dec 2024 | `START_WEEK` in `portwatch/fetch.py` |
| Weeks refreshed every day | last 3 | `REFRESH_WEEKS` in `portwatch/fetch.py` |
| Weeks compared | 4 newest complete weeks | `WEEKS` in `portwatch/compare.py` |
| Signal threshold | 20% up or down | `SIGNAL_PCT` in `portwatch/compare.py` |
| Smallest port compared | 20 container calls in the year-ago 4 weeks | `MIN_PORT_CALLS_LAST_YEAR` in `portwatch/compare.py` |
| Safety | if PortWatch sends an empty week, nothing is overwritten and the run fails (red ✗) | |

## Paused: vessel by vessel tracking

`collector/`, `ports.csv` and `.github/workflows/collect.yml` track single ships (arrival, berthing, waiting time) from a live AIS feed. They are paused because aisstream.io stopped giving out new keys. To restart: add a key as the secret `AISSTREAM_API_KEY` and remove the `#` on the schedule lines in `collect.yml`.

Data source: IMF PortWatch, portwatch.imf.org.
