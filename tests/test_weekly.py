import os
import tempfile
import unittest
from datetime import datetime, timezone

from sqlalchemy import create_engine, text

from chess_coach.daily import init_daily_tables, record_activity, set_goal
from chess_coach.spaced import init_reviews_table, record_review
from chess_coach.weekly import get_weekly

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


def at(y, m, d, hh=12, mm=0):
    return int(datetime(y, m, d, hh, mm, tzinfo=timezone.utc).timestamp())


class WeeklyTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.engine = create_engine("sqlite:///" + self.path)
        init_daily_tables(self.engine)
        init_reviews_table(self.engine)
        with self.engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE puzzle_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL, puzzle_id TEXT NOT NULL,
                    puzzle_source TEXT NOT NULL, solved INTEGER NOT NULL, attempted_at TEXT)
            """))
            conn.commit()

    def tearDown(self):
        self.engine.dispose()
        os.remove(self.path)

    def act(self, kind, now, times=1, user=1):
        for _ in range(times):
            record_activity(user, kind, now=now, engine=self.engine)

    def attempt(self, when, solved, user="sam"):
        with self.engine.connect() as conn:
            conn.execute(text("INSERT INTO puzzle_attempts (username, puzzle_id, puzzle_source, solved, attempted_at) "
                              "VALUES (:u, 'p', 'game', :s, :t)"), {"u": user, "s": solved, "t": when})
            conn.commit()

    def weekly(self, now, tz=None, **kw):
        return get_weekly(1, "sam", tz, now=now, engine=self.engine, **kw)

    NOW = at(2026, 12, 12)        # Saturday 12 December, UTC noon

    def test_a_new_player_gets_zeros_and_seven_days(self):
        w = self.weekly(self.NOW)
        self.assertEqual((w["start"], w["end"]), ("2026-12-06", "2026-12-12"))
        self.assertEqual([d["day"] for d in w["days"]][0::6], ["2026-12-06", "2026-12-12"])
        self.assertEqual(len(w["days"]), 7)
        self.assertEqual(w["this_week"]["total"], 0)
        self.assertEqual((w["streak"], w["best_streak"]), (0, 0))
        self.assertIsNone(w["this_week"]["solve_pct"])
        self.assertEqual(w["openings"], {"total": 0, "due": 0, "learned": 0})
        self.assertEqual(w["weak_openings"], [])

    def test_this_week_and_last_week_are_counted_separately(self):
        set_goal(1, 3, tz_offset=0, now=self.NOW, engine=self.engine)
        self.act("puzzles", at(2026, 12, 12), 2)       # today
        self.act("openings", at(2026, 12, 12), 1)      # today: goal of 3 reached
        self.act("puzzles", at(2026, 12, 10), 1)       # this week, goal not reached
        self.act("puzzles", at(2026, 12, 6), 4)        # first day of this week
        self.act("puzzles", at(2026, 12, 5), 5)        # last day of last week
        self.act("openings", at(2026, 11, 29), 2)      # first day of last week
        self.act("puzzles", at(2026, 11, 28), 9)       # too old: in neither week
        w = self.weekly(self.NOW)
        self.assertEqual(w["this_week"]["puzzles"], 7)
        self.assertEqual(w["this_week"]["openings"], 1)
        self.assertEqual(w["this_week"]["total"], 8)
        self.assertEqual(w["this_week"]["active_days"], 3)
        self.assertEqual(w["this_week"]["goal_days"], 2)      # Dec 12 (3 of 3) and Dec 6 (4 puzzles)
        self.assertEqual(w["last_week"]["total"], 7)
        self.assertEqual(w["last_week"]["active_days"], 2)
        self.assertEqual(w["goal"], 3)
        by_day = {d["day"]: d for d in w["days"]}
        self.assertEqual(by_day["2026-12-12"]["total"], 3)
        self.assertTrue(by_day["2026-12-12"]["met"])
        self.assertFalse(by_day["2026-12-10"]["met"])
        self.assertEqual(by_day["2026-12-08"]["total"], 0)

    def test_streak_comes_from_the_daily_goal(self):
        set_goal(1, 1, tz_offset=0, now=self.NOW, engine=self.engine)
        for day in (10, 11, 12):
            self.act("puzzles", at(2026, 12, day))
        w = self.weekly(self.NOW)
        self.assertEqual((w["streak"], w["best_streak"]), (3, 3))

    def test_the_week_follows_the_players_own_midnight(self):
        # 03:00 UTC on 12 Dec is still the evening of 11 Dec in New York (UTC-5)
        now = at(2026, 12, 12, 3, 0)
        w = self.weekly(now, tz=-300)
        self.assertEqual(w["end"], "2026-12-11")
        self.assertEqual(w["start"], "2026-12-05")
        self.assertEqual(w["tz_offset"], -300)
        w2 = self.weekly(now)                              # the zone is remembered for later visits
        self.assertEqual(w2["end"], "2026-12-11")

    def test_puzzle_solve_rate_uses_the_same_week(self):
        self.attempt("2026-12-12 10:00:00", 1)
        self.attempt("2026-12-11 10:00:00", 1)
        self.attempt("2026-12-09 10:00:00", 0)
        self.attempt("2026-12-06 00:00:00", 1)             # first moment of the week
        self.attempt("2026-12-05 23:59:59", 0)             # last week
        self.attempt("2026-12-01 10:00:00", 1)             # last week
        self.attempt("2026-11-20 10:00:00", 0)             # too old
        self.attempt("2026-12-10 10:00:00", 0, user="someone-else")
        w = self.weekly(self.NOW)
        self.assertEqual((w["this_week"]["puzzle_attempts"], w["this_week"]["puzzles_solved"]), (4, 3))
        self.assertEqual(w["this_week"]["solve_pct"], 75)
        self.assertEqual((w["last_week"]["puzzle_attempts"], w["last_week"]["solve_pct"]), (2, 50))

    def test_puzzle_week_edges_move_with_the_time_zone(self):
        # New York: the week of 11 Dec starts at 05:00 UTC on 5 Dec
        now = at(2026, 12, 12, 3, 0)
        self.attempt("2026-12-05 04:59:59", 1)             # still last week in New York
        self.attempt("2026-12-05 05:00:00", 1)             # first moment of this week in New York
        w = self.weekly(now, tz=-300)
        self.assertEqual(w["this_week"]["puzzle_attempts"], 1)
        self.assertEqual(w["last_week"]["puzzle_attempts"], 1)

    def test_opening_practice_numbers(self):
        for n, correct in enumerate((True, False)):
            fen = START if n == 0 else "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
            record_review(1, fen, correct, "", now=self.NOW - 3 * 86400, engine=self.engine)
        w = self.weekly(self.NOW)
        self.assertEqual(w["openings"]["total"], 2)
        self.assertEqual(w["openings"]["due"], 2)

    def test_weak_openings_are_passed_through_and_capped(self):
        weak = [{"name": "Opening %d" % i, "color": "white", "games": 5, "score": 20} for i in range(5)]
        w = self.weekly(self.NOW, weak_openings=weak)
        self.assertEqual([o["name"] for o in w["weak_openings"]], ["Opening 0", "Opening 1", "Opening 2"])

    def test_other_players_are_not_mixed_in(self):
        self.act("puzzles", at(2026, 12, 12), 3, user=2)
        self.assertEqual(self.weekly(self.NOW)["this_week"]["total"], 0)


if __name__ == "__main__":
    unittest.main()
