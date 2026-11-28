import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp())

from app.scheduler import active_schedule, schedule_matches, to_plex_path  # noqa: E402


def S(**kw):
    base = {"id": 1, "name": "t", "enabled": True, "priority": 0, "yearly": True,
            "days_of_week": [], "start_date": None, "end_date": None,
            "start_time": None, "end_time": None}
    base.update(kw)
    return base


class MatchTests(unittest.TestCase):
    def test_always(self):
        self.assertTrue(schedule_matches(S(), datetime(2026, 5, 5, 12)))

    def test_disabled(self):
        self.assertFalse(schedule_matches(S(enabled=False), datetime(2026, 5, 5, 12)))

    def test_yearly_range(self):
        s = S(start_date="12-01", end_date="12-26")
        self.assertTrue(schedule_matches(s, datetime(2030, 12, 26, 23, 59)))
        self.assertFalse(schedule_matches(s, datetime(2030, 12, 27, 0, 0)))

    def test_yearly_wrap_new_year(self):
        s = S(start_date="12-31", end_date="01-01")
        self.assertTrue(schedule_matches(s, datetime(2026, 12, 31, 10)))
        self.assertTrue(schedule_matches(s, datetime(2027, 1, 1, 10)))
        self.assertFalse(schedule_matches(s, datetime(2027, 1, 2, 10)))

    def test_absolute_range(self):
        s = S(yearly=False, start_date="2026-07-01", end_date="2026-07-04")
        self.assertTrue(schedule_matches(s, datetime(2026, 7, 4, 10)))
        self.assertFalse(schedule_matches(s, datetime(2027, 7, 2, 10)))

    def test_time_window(self):
        s = S(start_time="18:00", end_time="22:00")
        self.assertTrue(schedule_matches(s, datetime(2026, 1, 1, 18, 0)))
        self.assertFalse(schedule_matches(s, datetime(2026, 1, 1, 22, 0)))

    def test_overnight_window_belongs_to_start_day(self):
        # Friday 22:00 -> 02:00; 2026-11-27 is a Friday
        s = S(days_of_week=[4], start_time="22:00", end_time="02:00")
        self.assertTrue(schedule_matches(s, datetime(2026, 11, 27, 23, 0)))   # Fri night
        self.assertTrue(schedule_matches(s, datetime(2026, 11, 28, 1, 30)))   # Sat early = Fri window
        self.assertFalse(schedule_matches(s, datetime(2026, 11, 27, 1, 30)))  # Fri early = Thu window

    def test_until_midnight(self):
        s = S(start_time="20:00", end_time="00:00")
        self.assertTrue(schedule_matches(s, datetime(2026, 1, 1, 23, 59)))
        self.assertFalse(schedule_matches(s, datetime(2026, 1, 1, 0, 30)))

    def test_priority(self):
        a = S(id=1, name="base", priority=0)
        b = S(id=2, name="xmas", priority=20, start_date="12-01", end_date="12-26")
        self.assertEqual(active_schedule([a, b], datetime(2026, 12, 10, 12))["name"], "xmas")
        self.assertEqual(active_schedule([a, b], datetime(2026, 11, 10, 12))["name"], "base")
        self.assertIsNone(active_schedule([], datetime(2026, 11, 10, 12)))


class PathTests(unittest.TestCase):
    def test_linux_mapping(self):
        s = {"local_preroll_root": "/prerolls", "plex_preroll_root": "/data/prerolls"}
        self.assertEqual(to_plex_path("/prerolls/xmas/a.mp4", s), "/data/prerolls/xmas/a.mp4")

    def test_windows_mapping(self):
        s = {"local_preroll_root": "/prerolls", "plex_preroll_root": "D:\\Prerolls"}
        self.assertEqual(to_plex_path("/prerolls/xmas/a.mp4", s), "D:\\Prerolls\\xmas\\a.mp4")


if __name__ == "__main__":
    unittest.main()
