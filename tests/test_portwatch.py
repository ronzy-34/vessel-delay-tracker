"""Checks the PortWatch week logic without touching the internet. Run: python -m unittest discover tests"""

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "portwatch"))
import fetch  # noqa: E402

DS = fetch.DATASETS["chokepoints"]


def fake_fetch(calls):
    def _fetch(ds, monday):
        calls.append(monday)
        return [{"week_start": monday.isoformat(), "portid": "chokepoint1", "portname": "Suez Canal",
                 "container_transits": 100, "container_capacity": 5, "all_transits": 200, "days": 7}]
    return _fetch


class Weeks(unittest.TestCase):
    def test_monday(self):
        self.assertEqual(fetch.monday_of(date(2026, 11, 27)), date(2026, 11, 23))  # a Friday
        self.assertEqual(fetch.monday_of(date(2026, 11, 23)), date(2026, 11, 23))  # a Monday

    def test_weeks_include_partial_last_week(self):
        weeks = fetch.weeks_between(date(2026, 11, 2), date(2026, 11, 27))
        self.assertEqual(weeks, [date(2026, 11, 2), date(2026, 11, 9), date(2026, 11, 16), date(2026, 11, 23)])

    def test_first_run_fetches_everything(self):
        calls = []
        rows = fetch.update_dataset(DS, date(2025, 1, 20), [], fake_fetch(calls))
        self.assertEqual(calls, [date(2024, 12, 30), date(2025, 1, 6), date(2025, 1, 13), date(2025, 1, 20)])
        self.assertEqual(len(rows), 4)

    def test_later_runs_refresh_only_recent_weeks(self):
        calls = []
        old = [{"week_start": w, "portid": "chokepoint1", "container_transits": "1"}
               for w in ("2026-10-26", "2026-11-02", "2026-11-09", "2026-11-16")]
        rows = fetch.update_dataset(DS, date(2026, 11, 29), old, fake_fetch(calls))
        # newest stored week is 16 Nov, so refresh 3 weeks back from it (2, 9, 16 Nov) plus the new week 23 Nov
        self.assertEqual(calls, [date(2026, 11, 2), date(2026, 11, 9), date(2026, 11, 16), date(2026, 11, 23)])
        by_week = {r["week_start"]: r["container_transits"] for r in rows}
        self.assertEqual(by_week["2026-10-26"], "1", "older weeks are kept as they were")
        self.assertEqual(by_week["2026-11-16"], 100, "recent weeks are replaced with fresh numbers")
        self.assertEqual(len(rows), 5)

    def test_empty_answer_never_wipes_data(self):
        old = [{"week_start": "2026-11-16", "portid": "chokepoint1", "container_transits": "1"}]
        with self.assertRaises(RuntimeError):
            fetch.update_dataset(DS, date(2026, 11, 29), old, lambda ds, monday: [])


if __name__ == "__main__":
    unittest.main()
