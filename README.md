# Read me: Vessel delay tracker

A free tool that shows where container shipping is disrupted worldwide, using daily data from IMF PortWatch (about 2,000 ports and 28 chokepoints such as Suez and Panama).

```
IMF PortWatch (free)  →  daily download on GitHub  →  data/portwatch/*.csv  →  website (coming in step 3)
```

## Files, in the order to read them

| # | File | Type | What it does |
|---|---|---|---|
| 1 | `data/portwatch/status.json` | OUTPUT: do not edit | The last day PortWatch has data for. It runs 4 to 6 days behind today. |
| 2 | `data/portwatch/chokepoints_weekly.csv` | OUTPUT: do not edit | Container ships through each chokepoint, per week. |
| 3 | `data/portwatch/ports_weekly.csv` | OUTPUT: do not edit | Container ship calls, imports and exports (tonnes) per port, per week. Ports with no container ships that week are left out. |
| 4 | `portwatch/fetch.py` | Program | Downloads the data and adds it up per week. |
| 5 | `.github/workflows/portwatch.yml` | Schedule | Runs the download every day at 06:23 UTC, for free. |
| 6 | `tests/` | Check | Tests the rules with made up data. |

## Columns you will see

| Column | Meaning |
|---|---|
| `week_start` | The Monday the week starts on (weeks run Monday to Sunday). |
| `days` | Days of data in that week. **Less than 7 means the week is not finished yet**, so do not compare it with full weeks. |
| `container_calls` | Container ship visits to the port that week. |
| `container_transits` | Container ships that passed through the chokepoint that week. |

## Rules

| Rule | Value | Where to change it |
|---|---|---|
| History starts | week of 30 Dec 2024 | `START_WEEK` in `portwatch/fetch.py` |
| Weeks refreshed every day | last 3 | `REFRESH_WEEKS` in `portwatch/fetch.py` |
| Safety | if PortWatch sends an empty week, nothing is overwritten and the run fails (red ✗) | |

## Paused: vessel by vessel tracking

`collector/`, `ports.csv` and `.github/workflows/collect.yml` track single ships (arrival, berthing, waiting time) from a live AIS feed. They are paused because aisstream.io stopped giving out new keys. To restart: add a key as the secret `AISSTREAM_API_KEY` and remove the `#` on the schedule lines in `collect.yml`.

Data source: IMF PortWatch, portwatch.imf.org.
