"""Checks the year-on-year comparison with made up data. Run: python -m unittest discover tests"""

import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "portwatch"))
import compare  # noqa: E402


def week(d, k):
    return (d + timedelta(weeks=k)).isoformat()


LY0 = date(2025, 10, 27)          # first of the 4 weeks a year ago
NOW0 = LY0 + timedelta(weeks=52)  # 2026-10-26, first of the 4 recent weeks


def rows_for(pid, name, ly_per_week, now_per_week, partial_extra=0):
    rows = []
    for k in range(4):
        rows.append({"week_start": week(LY0, k), "portid": pid, "portname": name, "country": "X",
                     "container_calls": str(ly_per_week), "days": "7"})
        rows.append({"week_start": week(NOW0, k), "portid": pid, "portname": name, "country": "X",
                     "container_calls": str(now_per_week), "days": "7"})
    # an unfinished week after the 4 recent weeks: must be ignored
    rows.append({"week_start": week(NOW0, 4), "portid": pid, "portname": name, "country": "X",
                 "container_calls": str(partial_extra), "days": "5"})
    return rows


class Compare(unittest.TestCase):
    def setUp(self):
        self.rows = (rows_for("p1", "Fallingport", 100, 70, partial_extra=999)   # -30%: down
                     + rows_for("p2", "Steadyport", 50, 55)                     # +10%: steady
                     + rows_for("p3", "Busyport", 10, 15)                       # +50%: up
                     + rows_for("p4", "Tinyport", 1, 3))                        # too small a year ago
        # p5 had ships a year ago and none now: missing rows count as 0
        for k in range(4):
            self.rows.append({"week_start": week(LY0, k), "portid": "p5", "portname": "Closedport",
                              "country": "X", "container_calls": "10", "days": "7"})

    def test_ranking_and_signals(self):
        out = compare.compare(self.rows, "container_calls", ["portname", "country"], 20)
        names = [r["portname"] for r in out]
        self.assertEqual(names, ["Closedport", "Fallingport", "Steadyport", "Busyport"])
        by = {r["portname"]: r for r in out}
        self.assertEqual(by["Fallingport"]["last_4_weeks"], 280, "the unfinished week is not counted")
        self.assertEqual(by["Fallingport"]["same_4_weeks_last_year"], 400)
        self.assertEqual(by["Fallingport"]["change_pct"], -30.0)
        self.assertEqual(by["Fallingport"]["signal"], "down")
        self.assertEqual(by["Steadyport"]["signal"], "steady")
        self.assertEqual(by["Busyport"]["signal"], "up")
        self.assertEqual(by["Closedport"]["change_pct"], -100.0)
        self.assertEqual(by["Fallingport"]["period"], "2026-10-26 to 2026-11-22")
        self.assertEqual(by["Fallingport"]["period_last_year"], "2025-10-27 to 2025-11-23")

    def test_needs_year_old_data(self):
        recent_only = [r for r in self.rows if r["week_start"] >= NOW0.isoformat()]
        with self.assertRaises(RuntimeError):
            compare.compare(recent_only, "container_calls", ["portname"], 1)


if __name__ == "__main__":
    unittest.main()
