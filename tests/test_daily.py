import os
import tempfile
import unittest
from datetime import datetime, timezone

from sqlalchemy import create_engine

from chess_coach import daily
from chess_coach.daily import (
    DailyError, clamp_offset, get_status, init_daily_tables, local_day, record_activity, set_goal,
)

HOUR = 3600
DAY = 86400


def at(y, m, d, h=12, mi=0):
    return int(datetime(y, m, d, h, mi, tzinfo=timezone.utc).timestamp())


NOON = at(2026, 12, 10)          # noon UTC on 10 December


class TimeTests(unittest.TestCase):
    def test_the_day_follows_the_players_clock(self):
        three_am_utc = at(2026, 12, 10, 3)
        self.assertEqual(local_day(three_am_utc, 0), "2026-12-10")
        self.assertEqual(local_day(three_am_utc, -300), "2026-12-09")     # New York is still on the 9th
        self.assertEqual(local_day(at(2026, 12, 10, 23), 540), "2026-12-11")  # Tokyo is already on the 11th

    def test_offsets_are_kept_sensible(self):
        self.assertEqual(clamp_offset(-300), -300)
        self.assertEqual(clamp_offset(99999), 840)
        self.assertEqual(clamp_offset(-99999), -840)
        self.assertEqual(clamp_offset("abc"), 0)
        self.assertEqual(clamp_offset(None), 0)


class StreakMathTests(unittest.TestCase):
    def test_current_and_best(self):
        days = {"2026-12-05", "2026-12-06", "2026-12-08", "2026-12-09", "2026-12-10"}
        self.assertEqual(daily._streaks(days, "2026-12-10"), (3, 3))
        self.assertEqual(daily._streaks(days, "2026-12-11"), (3, 3))      # today not done yet: still alive
        self.assertEqual(daily._streaks(days, "2026-12-12"), (0, 3))      # a whole day missed
        self.assertEqual(daily._streaks(set(), "2026-12-10"), (0, 0))

    def test_month_and_year_boundaries(self):
        days = {"2026-12-30", "2026-12-31", "2027-01-01"}
        self.assertEqual(daily._streaks(days, "2027-01-01"), (3, 3))


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.engine = create_engine("sqlite:///" + self.path)
        init_daily_tables(self.engine)

    def tearDown(self):
        self.engine.dispose()
        os.remove(self.path)

    def act(self, user, kind, now, times=1):
        for _ in range(times):
            record_activity(user, kind, now=now, engine=self.engine)

    def status(self, user, now, tz=None):
        return get_status(user, tz, now=now, engine=self.engine)

    def test_creating_the_tables_twice_is_fine(self):
        init_daily_tables(self.engine)

    def test_new_player(self):
        s = self.status(1, NOON, tz=0)
        self.assertEqual((s["goal"], s["done"], s["streak"], s["best_streak"]), (10, False, 0, 0))
        self.assertEqual(s["today"]["total"], 0)
        self.assertEqual(len(s["last7"]), 7)
        self.assertEqual(s["last7"][-1]["day"], "2026-12-10")
        self.assertEqual(s["last7"][0]["day"], "2026-12-04")

    def test_counts_both_kinds_and_finishes_at_the_goal(self):
        self.act(1, "puzzles", NOON, 6)
        self.act(1, "openings", NOON, 3)
        s = self.status(1, NOON, tz=0)
        self.assertEqual((s["today"]["puzzles"], s["today"]["openings"], s["today"]["total"]), (6, 3, 9))
        self.assertFalse(s["done"])
        self.act(1, "openings", NOON)
        s = self.status(1, NOON)
        self.assertEqual((s["done"], s["streak"]), (True, 1))

    def test_unknown_kind_is_refused(self):
        with self.assertRaises(ValueError):
            record_activity(1, "puzzles; DROP TABLE daily_activity", now=NOON, engine=self.engine)

    def test_a_streak_over_several_days(self):
        set_goal(1, 2, tz_offset=0, now=NOON, engine=self.engine)
        for back in (3, 2, 1, 0):
            self.act(1, "puzzles", NOON - back * DAY, 2)
        s = self.status(1, NOON)
        self.assertEqual((s["streak"], s["best_streak"]), (4, 4))
        self.assertEqual([d["met"] for d in s["last7"]], [False, False, False, True, True, True, True])

    def test_today_not_done_yet_keeps_the_streak(self):
        set_goal(1, 2, tz_offset=0, now=NOON, engine=self.engine)
        self.act(1, "puzzles", NOON - 2 * DAY, 2)
        self.act(1, "puzzles", NOON - DAY, 2)
        self.act(1, "puzzles", NOON, 1)
        s = self.status(1, NOON)
        self.assertEqual((s["done"], s["streak"]), (False, 2))

    def test_a_missed_day_ends_the_streak_but_not_the_best(self):
        set_goal(1, 1, tz_offset=0, now=NOON, engine=self.engine)
        for back in (5, 4, 3):
            self.act(1, "puzzles", NOON - back * DAY)
        s = self.status(1, NOON)
        self.assertEqual((s["streak"], s["best_streak"]), (0, 3))

    def test_players_do_not_share_progress(self):
        self.act(1, "puzzles", NOON, 10)
        s = self.status(2, NOON, tz=0)
        self.assertEqual((s["today"]["total"], s["done"], s["streak"]), (0, False, 0))

    def test_changing_the_goal(self):
        self.act(1, "puzzles", NOON, 6)
        s = set_goal(1, 5, tz_offset=0, now=NOON, engine=self.engine)       # lowering finishes today
        self.assertEqual((s["goal"], s["done"], s["streak"]), (5, True, 1))
        s = set_goal(1, 30, tz_offset=0, now=NOON, engine=self.engine)      # raising does not undo it
        self.assertEqual((s["goal"], s["done"]), (30, True))

    def test_goal_must_be_a_sensible_whole_number(self):
        for bad in (0, -3, 101, 2.5, "10", None, True):
            with self.assertRaises(DailyError) as ctx:
                set_goal(1, bad, tz_offset=0, now=NOON, engine=self.engine)
            self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(set_goal(1, 1, now=NOON, engine=self.engine)["goal"], 1)
        self.assertEqual(set_goal(1, 100, now=NOON, engine=self.engine)["goal"], 100)

    def test_the_remembered_time_zone_decides_the_day_for_later_counting(self):
        set_goal(1, 3, tz_offset=-300, now=NOON, engine=self.engine)
        late_evening_utc = at(2026, 12, 10, 3)                          # still the 9th in New York
        self.act(1, "puzzles", late_evening_utc, 3)
        s = self.status(1, late_evening_utc)
        self.assertEqual(s["today"]["day"], "2026-12-09")
        self.assertTrue(s["done"])
        self.assertEqual(s["tz_offset"], -300)

    def test_the_time_zone_updates_when_the_player_travels(self):
        self.status(1, NOON, tz=-300)
        self.assertEqual(self.status(1, NOON)["tz_offset"], -300)
        self.assertEqual(self.status(1, NOON, tz=60)["tz_offset"], 60)
        self.assertEqual(self.status(1, NOON)["tz_offset"], 60)

    def test_looking_does_not_change_the_goal(self):
        set_goal(1, 25, tz_offset=0, now=NOON, engine=self.engine)
        self.status(1, NOON, tz=-300)
        self.assertEqual(self.status(1, NOON)["goal"], 25)


if __name__ == "__main__":
    unittest.main()
