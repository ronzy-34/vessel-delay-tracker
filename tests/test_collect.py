"""Checks the visit rules with made up ships. Run: python -m unittest discover tests"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "collector"))
import collect  # noqa: E402

ZONES = [
    {"port": "Rotterdam", "zone": "berth", "lat_min": 51.85, "lat_max": 52.00, "lon_min": 3.95, "lon_max": 4.50},
    {"port": "Rotterdam", "zone": "anchorage", "lat_min": 51.90, "lat_max": 52.20, "lon_min": 3.20, "lon_max": 3.90},
]
HOUR = 3600
T0 = 1_800_000_000  # a fixed start time

AT_BERTH = (51.96, 4.02)
AT_ANCHOR = (52.02, 3.70)
OPEN_SEA = (53.50, 3.00)


def static(mmsi, name, ship_type, length, dest="HAMBURG"):
    return {"MessageType": "ShipStaticData", "MetaData": {"MMSI": mmsi},
            "Message": {"ShipStaticData": {"UserID": mmsi, "Name": name + "@@@", "ImoNumber": 9000000 + mmsi % 1000,
                                           "Type": ship_type, "Dimension": {"A": length - 40, "B": 40, "C": 10, "D": 20},
                                           "Destination": dest}}}


def pos(mmsi, where, sog=0.1):
    lat, lon = where
    return {"MessageType": "PositionReport", "MetaData": {"MMSI": mmsi},
            "Message": {"PositionReport": {"UserID": mmsi, "Latitude": lat, "Longitude": lon, "Sog": sog}}}


DIRECT = 211000001    # 366 m container ship, sails straight to its berth
WAITER = 211000002    # 300 m container ship, waits at anchor first
TUG = 244000003       # 30 m tug, sitting still at a berth
PASSER = 211000004    # big cargo ship sailing through the anchorage at 12 knots
BACKGROUND = 211000009  # a ship always at berth, so the feed is never "empty"

STATICS = [static(DIRECT, "DIRECT DOVE", 71, 366), static(WAITER, "WAITING WAVE", 70, 300),
           static(TUG, "SMIT TUG", 52, 30), static(PASSER, "PASSING PIKE", 70, 250),
           static(BACKGROUND, "ALWAYS HERE", 70, 200)]


def run_hour(ships, open_calls, h, where_by_ship, empty=False):
    """where_by_ship: {mmsi: (lat, lon) or None}. Returns (run, finished visits)."""
    run = collect.Run(ZONES, ships)
    if not empty:
        msgs = STATICS + [pos(BACKGROUND, AT_BERTH), pos(TUG, AT_BERTH, 0.0), pos(PASSER, AT_ANCHOR, 12.0)]
        msgs += [pos(m, w) for m, w in where_by_ship.items() if w]
        for i, m in enumerate(msgs):
            run.handle(m, T0 + h * HOUR + i)
    return run, collect.finish_run(run, open_calls)


class VisitRules(unittest.TestCase):
    def test_wait_then_berth_and_direct_berth(self):
        ships, open_calls, finished = {}, {}, []
        timeline = {
            # hour: where WAITER is, where DIRECT is
            0: (AT_ANCHOR, None),
            1: (AT_ANCHOR, AT_BERTH),
            2: (AT_ANCHOR, AT_BERTH),
            3: (AT_BERTH, AT_BERTH),
            4: (AT_BERTH, None),
            5: (AT_BERTH, None),
            6: (AT_ANCHOR, None),   # waiter left the berth and anchors outside: visit must not stretch
        }
        for h, (w, d) in timeline.items():
            run, done = run_hour(ships, open_calls, h, {WAITER: w, DIRECT: d})
            finished += done
            if h == 0:
                self.assertEqual(set(run.sightings), {f"{WAITER}|Rotterdam", f"{BACKGROUND}|Rotterdam"},
                                 "the tug and the moving ship must not count")
        # Hour 7: feed outage. Must not count as a missed run.
        _, done = run_hour(ships, open_calls, 7, {}, empty=True)
        finished += done
        for h in range(8, 14):
            _, done = run_hour(ships, open_calls, h, {WAITER: OPEN_SEA})
            finished += done

        by_name = {v["ship_name"]: v for v in finished}
        self.assertEqual(set(by_name), {"DIRECT DOVE", "WAITING WAVE"})

        waiter = by_name["WAITING WAVE"]
        self.assertEqual(waiter["arrival_seen_at"], "anchorage")
        self.assertAlmostEqual(waiter["waiting_hours"], 3.0, places=1)   # anchor 0h, berth 3h
        self.assertAlmostEqual(waiter["hours_at_berth"], 2.0, places=1)  # berth 3h to 5h
        self.assertEqual(waiter["next_port_reported"], "HAMBURG")

        direct = by_name["DIRECT DOVE"]
        self.assertEqual(direct["arrival_seen_at"], "berth")
        self.assertEqual(direct["arrival_utc"], direct["berthed_utc"])
        self.assertEqual(direct["waiting_hours"], 0.0)
        self.assertAlmostEqual(direct["hours_at_berth"], 2.0, places=1)  # berth 1h to 3h

    def test_wait_without_berthing_is_dropped(self):
        ships, open_calls, finished = {}, {}, []
        WANDER = 211000005
        _, done = run_hour(ships, open_calls, 0, {WANDER: AT_ANCHOR})
        finished += done
        for h in range(1, 1 + collect.ANCHOR_GIVE_UP_RUNS):
            _, done = run_hour(ships, open_calls, h, {})
            finished += done
        self.assertNotIn(f"{WANDER}|Rotterdam", open_calls)
        self.assertEqual([v for v in finished if v["mmsi"] == str(WANDER)], [])

    def test_one_berth_sighting_is_not_a_visit(self):
        ships, open_calls, finished = {}, {}, []
        BRIEF = 211000006
        _, done = run_hour(ships, open_calls, 0, {BRIEF: AT_BERTH})
        finished += done
        for h in range(1, 6):
            _, done = run_hour(ships, open_calls, h, {})
            finished += done
        self.assertEqual([v for v in finished if v["mmsi"] == str(BRIEF)], [])

    def test_zones(self):
        self.assertEqual(collect.find_zone(ZONES, *AT_BERTH), ("Rotterdam", "berth"))
        self.assertEqual(collect.find_zone(ZONES, *AT_ANCHOR), ("Rotterdam", "anchorage"))
        self.assertIsNone(collect.find_zone(ZONES, *OPEN_SEA))
        self.assertIsNone(collect.find_zone(ZONES, 91, 181))  # AIS "position not available"


if __name__ == "__main__":
    unittest.main()
