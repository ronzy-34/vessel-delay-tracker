"""
Vessel delay tracker: collector.

What it does, in plain words:
  1. Reads the ports to watch from ports.csv.
  2. Listens to the free aisstream.io live ship feed for a few minutes.
  3. Notes which large cargo ships are stopped at a port's anchorage
     (waiting) or at a berth (being worked).
  4. Joins those sightings across runs into port visits:
     arrival (first stop, anchorage or berth), berthed, departure.
  5. Adds each finished visit as one row in data/port_calls.csv.

Run it:  python collector/collect.py --minutes 10
It needs the environment variable AISSTREAM_API_KEY (your free key).
"""

import argparse
import asyncio
import csv
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORTS_FILE = ROOT / "ports.csv"
DATA_DIR = ROOT / "data"
CALLS_FILE = DATA_DIR / "port_calls.csv"
OPEN_FILE = DATA_DIR / "open_calls.json"
SHIPS_FILE = DATA_DIR / "ships.json"

FEED_URL = "wss://stream.aisstream.io/v0/stream"

# ---- Rules: change these to tune what counts as a port visit ----
MAX_SPEED_STOPPED_KNOTS = 1.0  # slower than this = stopped (at anchor or at berth)
MIN_LENGTH_M = 150             # ignore tugs, ferries and small craft
CARGO_TYPES = range(70, 80)    # AIS ship types 70 to 79 are cargo ships
CLOSE_AFTER_MISSED_RUNS = 4    # a berthed visit ends after this many runs with no berth sighting
ANCHOR_GIVE_UP_RUNS = 12       # a ship that waited, then vanished without berthing, is dropped
MIN_RUNS_SEEN = 2              # seen at berth in fewer runs than this = not a real visit
ZONES = ("anchorage", "berth")

CALL_COLUMNS = [
    "port", "ship_name", "imo", "mmsi",
    "arrival_utc", "berthed_utc", "departure_utc",
    "waiting_hours", "hours_at_berth", "arrival_seen_at",
    "length_m", "ship_type", "next_port_reported", "runs_at_berth",
]


class FeedError(Exception):
    """The feed refused us, for example because the API key is wrong."""


def fmt(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def clean(text):
    # AIS pads text with '@' and spaces.
    return (text or "").replace("@", " ").strip()


def load_ports(path=PORTS_FILE):
    """Each row of ports.csv is one zone (anchorage or berth) of one port."""
    zones = []
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            if not row.get("port", "").strip():
                continue
            zone = row["zone"].strip().lower()
            if zone not in ZONES:
                raise ValueError(f"ports.csv: zone must be anchorage or berth, got {zone!r}")
            zones.append({
                "port": row["port"].strip(), "zone": zone,
                "lat_min": float(row["lat_min"]), "lat_max": float(row["lat_max"]),
                "lon_min": float(row["lon_min"]), "lon_max": float(row["lon_max"]),
            })
    return zones


def find_zone(zones, lat, lon):
    """Return (port, zone) for a position, or None. Berth zones win over anchorage."""
    hit = None
    for z in zones:
        if z["lat_min"] <= lat <= z["lat_max"] and z["lon_min"] <= lon <= z["lon_max"]:
            if z["zone"] == "berth":
                return z["port"], "berth"
            hit = hit or (z["port"], z["zone"])
    return hit


def is_big_cargo(info):
    """True / False when we know the ship, None when we have no static data yet."""
    if not info or info.get("type") is None or info.get("length") is None:
        return None
    return info["type"] in CARGO_TYPES and info["length"] >= MIN_LENGTH_M


class Run:
    """Everything seen during one listening window."""

    def __init__(self, ports, ships):
        self.ports = ports
        self.ships = ships          # mmsi -> static info, kept between runs
        self.sightings = {}         # "mmsi|port" -> {"anchorage": {first, last}, "berth": {first, last}}
        self.messages = 0
        self.positions_in_ports = 0

    def handle(self, msg, now):
        self.messages += 1
        mtype = msg.get("MessageType")
        body = (msg.get("Message") or {}).get(mtype) or {}
        meta = msg.get("MetaData") or {}
        mmsi = body.get("UserID") or meta.get("MMSI")
        if not mmsi:
            return
        mmsi = str(mmsi)

        if mtype == "ShipStaticData":
            dim = body.get("Dimension") or {}
            length = (dim.get("A") or 0) + (dim.get("B") or 0)
            self.ships[mmsi] = {
                "name": clean(body.get("Name")) or clean(meta.get("ShipName")),
                "imo": body.get("ImoNumber") or "",
                "type": body.get("Type"),
                "length": length or None,
                "destination": clean(body.get("Destination")),
            }
            return

        if mtype != "PositionReport":
            return
        lat, lon, sog = body.get("Latitude"), body.get("Longitude"), body.get("Sog")
        if lat is None or lon is None:
            return
        hit = find_zone(self.ports, lat, lon)
        if hit is None:
            return
        port, zone = hit
        self.positions_in_ports += 1
        if sog is None or sog > MAX_SPEED_STOPPED_KNOTS:
            return  # moving: passing through, not stopped
        if is_big_cargo(self.ships.get(mmsi)) is False:
            return  # known small craft or not cargo
        if mmsi not in self.ships and meta.get("ShipName"):
            self.ships[mmsi] = {"name": clean(meta["ShipName"]), "imo": "", "type": None,
                                "length": None, "destination": ""}
        key = f"{mmsi}|{port}"
        s = self.sightings.setdefault(key, {"mmsi": mmsi, "port": port})
        z = s.setdefault(zone, {"first": now, "last": now})
        z["last"] = now


def hours(a, b):
    return round((b - a) / 3600, 1)


def finish_run(run, open_calls):
    """Join this run's sightings into open visits. Return the visits that ended."""
    refreshed = set()
    for key, s in run.sightings.items():
        call = open_calls.get(key)
        if call is None:
            call = open_calls[key] = {"mmsi": s["mmsi"], "port": s["port"],
                                      "first_anchor": None, "last_anchor": None,
                                      "first_berth": None, "last_berth": None,
                                      "runs_at_berth": 0, "missed_runs": 0}
        if "anchorage" in s and call["first_berth"] is None:
            # Waiting before berthing. Anchoring AFTER berthing means the ship has left.
            if call["first_anchor"] is None:
                call["first_anchor"] = s["anchorage"]["first"]
            call["last_anchor"] = s["anchorage"]["last"]
            refreshed.add(key)
        if "berth" in s:
            if call["first_berth"] is None:
                call["first_berth"] = s["berth"]["first"]
            call["last_berth"] = s["berth"]["last"]
            call["runs_at_berth"] += 1
            refreshed.add(key)
    for key in refreshed:
        open_calls[key]["missed_runs"] = 0

    finished = []
    # Only count a "missed" run when the feed actually delivered port traffic,
    # so a feed outage never closes visits by mistake.
    if run.positions_in_ports == 0:
        return finished
    for key in list(open_calls):
        if key in refreshed:
            continue
        call = open_calls[key]
        call["missed_runs"] += 1
        berthed = call["first_berth"] is not None
        if call["missed_runs"] < (CLOSE_AFTER_MISSED_RUNS if berthed else ANCHOR_GIVE_UP_RUNS):
            continue
        del open_calls[key]
        info = run.ships.get(call["mmsi"]) or {}
        if not berthed or call["runs_at_berth"] < MIN_RUNS_SEEN or is_big_cargo(info) is False:
            continue
        waited = call["first_anchor"] is not None
        arrival = call["first_anchor"] if waited else call["first_berth"]
        finished.append({
            "port": call["port"],
            "ship_name": info.get("name", ""),
            "imo": info.get("imo", ""),
            "mmsi": call["mmsi"],
            "arrival_utc": fmt(arrival),
            "berthed_utc": fmt(call["first_berth"]),
            "departure_utc": fmt(call["last_berth"]),
            "waiting_hours": hours(arrival, call["first_berth"]),
            "hours_at_berth": hours(call["first_berth"], call["last_berth"]),
            "arrival_seen_at": "anchorage" if waited else "berth",
            "length_m": info.get("length") or "",
            "ship_type": info.get("type") if info.get("type") is not None else "",
            "next_port_reported": info.get("destination", ""),
            "runs_at_berth": call["runs_at_berth"],
        })
    return finished


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text())
    except FileNotFoundError:
        return default


def write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=1, sort_keys=True))


def append_calls(rows, path=CALLS_FILE):
    new_file = not Path(path).exists()
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CALL_COLUMNS)
        if new_file:
            w.writeheader()
        w.writerows(rows)


async def listen(url, api_key, ports, seconds, on_message):
    from websockets.asyncio.client import connect
    from websockets.exceptions import WebSocketException

    boxes = [[[p["lat_min"], p["lon_min"]], [p["lat_max"], p["lon_max"]]] for p in ports]
    subscription = {"APIKey": api_key, "BoundingBoxes": boxes,
                    "FilterMessageTypes": ["PositionReport", "ShipStaticData"]}
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            async with connect(url, max_size=2**22) as ws:
                await ws.send(json.dumps(subscription))
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
                    except asyncio.TimeoutError:
                        return
                    msg = json.loads(raw)
                    if isinstance(msg, dict) and msg.get("error"):
                        raise FeedError(msg["error"])
                    on_message(msg, int(time.time()))
        except FeedError:
            raise
        except (OSError, WebSocketException) as e:
            wait = min(5, max(0, deadline - time.monotonic()))
            print(f"Connection problem ({e}). Retrying in {wait:.0f}s.")
            await asyncio.sleep(wait)


def main():
    ap = argparse.ArgumentParser(description="Collect port visits from the aisstream.io feed.")
    ap.add_argument("--minutes", type=float, default=10, help="how long to listen")
    ap.add_argument("--url", default=FEED_URL, help=argparse.SUPPRESS)
    args = ap.parse_args()

    api_key = os.environ.get("AISSTREAM_API_KEY", "").strip()
    if not api_key:
        sys.exit("AISSTREAM_API_KEY is not set. Add your free key as a secret.")

    DATA_DIR.mkdir(exist_ok=True)
    ports = load_ports()
    ships = read_json(SHIPS_FILE, {})
    open_calls = read_json(OPEN_FILE, {})
    run = Run(ports, ships)

    try:
        asyncio.run(listen(args.url, api_key, ports, args.minutes * 60, run.handle))
    except FeedError as e:
        sys.exit(f"The feed refused the connection: {e}")

    finished = finish_run(run, open_calls)
    if finished:
        append_calls(finished)
    write_json(SHIPS_FILE, ships)
    write_json(OPEN_FILE, open_calls)

    print(f"Messages received: {run.messages}")
    print(f"Ship positions inside watched ports: {run.positions_in_ports}")
    print(f"Ships waiting at anchor this run: {sum('berth' not in v for v in run.sightings.values())}")
    print(f"Ships at berth this run: {sum('berth' in v for v in run.sightings.values())}")
    print(f"Visits still open: {len(open_calls)}")
    print(f"Visits finished and saved: {len(finished)}")
    if run.messages == 0:
        sys.exit("No messages at all. Check the API key, or whether aisstream.io is down.")


if __name__ == "__main__":
    main()
