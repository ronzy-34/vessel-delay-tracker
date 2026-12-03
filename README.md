# Read me: Vessel delay tracker

A free tool that records when big cargo ships arrive at a port, when they get a berth, and when they leave, using live ship positions from aisstream.io.

```
aisstream.io live feed  →  collector (runs every hour on GitHub)  →  data/port_calls.csv
```

## Files, in the order to read them

| # | File | Type | What it does |
|---|---|---|---|
| 1 | `ports.csv` | **INPUT: you edit** | The ports to watch. Each row is one rectangle on the map: the port's anchorage or its berths. |
| 2 | `data/port_calls.csv` | **OUTPUT: do not edit** | One row per finished ship visit: arrival, berthed, departure, waiting hours, hours at berth. |
| 3 | `data/open_calls.json` | OUTPUT: do not edit | Ships in port right now (visits not finished yet). |
| 4 | `data/ships.json` | OUTPUT: do not edit | Name, size and type of every ship seen. |
| 5 | `collector/collect.py` | Program | Listens to the feed and turns sightings into visits. |
| 6 | `.github/workflows/collect.yml` | Schedule | Runs the program every hour for free. |
| 7 | `tests/test_collect.py` | Check | Tests the visit rules with made up ships. |

## The rules for a "visit"

| Rule | Value | Plain words |
|---|---|---|
| Stopped | speed 1 knot or less | Moving ships are passing through, not visiting. |
| Big cargo only | AIS type 70 to 79, length 150 m or more | Ignores tugs, ferries and small boats. |
| Arrival | first time seen stopped at the anchorage, or at a berth if it never waited | Times are accurate to about 1 hour. |
| Berthed | first time seen stopped in the berth zone | |
| Waiting hours | berthed minus arrival | 0 means it went straight in. This is port congestion. |
| Departure | last time seen at berth, once it is gone for 4 runs in a row | Anchoring outside after the berth does not stretch the visit. |
| Waited, never berthed | gone for 12 runs | Dropped: it probably went to another port. |
| Ignore brief stops | seen at berth in fewer than 2 runs | Avoids counting a ship that only paused. |

The values sit at the top of `collector/collect.py`.

## Add a port

Add two rows to `ports.csv`, one per zone: `name, zone, lat_min, lat_max, lon_min, lon_max`, where zone is `berth` or `anchorage`. Keep the two rectangles apart. If a berth rectangle covers the anchorage, waiting ships count as berthed.

## Needs

A free aisstream.io API key, saved in GitHub as a secret named `AISSTREAM_API_KEY`.
