import os
import tempfile
import unittest

from sqlalchemy import create_engine

from chess_coach import spaced
from chess_coach.spaced import (
    DAY, LEARNED_DAYS, MAX_INTERVAL_DAYS, ReviewError, clean_line, color_of, fen_key, full_fen,
    get_due, init_reviews_table, next_state, record_review,
)

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
AFTER_E4 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"
AFTER_E4_E5 = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq e6 0 2"
T0 = 1_800_000_000


class PositionTests(unittest.TestCase):
    def test_key_drops_move_counters(self):
        self.assertEqual(fen_key("8/8/8/8/8/8/8/8 w - - 12 34"), "8/8/8/8/8/8/8/8 w - -")
        self.assertEqual(fen_key(AFTER_E4), fen_key(AFTER_E4.replace(" 0 1", " 7 9")))

    def test_full_fen_is_a_complete_fen(self):
        self.assertEqual(len(full_fen(fen_key(START)).split(" ")), 6)

    def test_colour_comes_from_the_side_to_move(self):
        self.assertEqual(color_of(fen_key(START)), "white")
        self.assertEqual(color_of(fen_key(AFTER_E4)), "black")

    def test_line_is_cleaned(self):
        self.assertEqual(clean_line("1. e4  e5\n2. Nf3<script>"), "1. e4 e5 2. Nf3script")
        self.assertEqual(clean_line(None), "")
        self.assertEqual(len(clean_line("a" * 1000)), spaced.MAX_LINE_CHARS)


class ScheduleTests(unittest.TestCase):
    def test_first_correct_answer_is_due_tomorrow(self):
        s = next_state(None, True, T0)
        self.assertEqual((s["reps"], s["interval_days"], s["lapses"]), (1, 1, 0))
        self.assertEqual(s["due_at"], T0 + DAY)

    def test_gaps_grow(self):
        s = next_state(None, True, T0)
        gaps = [s["interval_days"]]
        for _ in range(5):
            s = next_state(s, True, T0)
            gaps.append(s["interval_days"])
        self.assertEqual(gaps[:4], [1, 3, 8, 21])    # the gap is multiplied by an ease that creeps up
        self.assertEqual(gaps, sorted(gaps))
        self.assertGreater(gaps[-1], 30)

    def test_gap_is_capped(self):
        s = {"ease": 3.0, "interval_days": 170, "reps": 9, "lapses": 0}
        self.assertEqual(next_state(s, True, T0)["interval_days"], MAX_INTERVAL_DAYS)

    def test_a_miss_starts_over(self):
        s = {"ease": 2.5, "interval_days": 20, "reps": 6, "lapses": 0}
        n = next_state(s, False, T0)
        self.assertEqual((n["reps"], n["interval_days"], n["lapses"]), (0, 1, 1))
        self.assertEqual(n["ease"], 2.3)

    def test_ease_stays_in_range(self):
        s = None
        for _ in range(20):
            s = next_state(s, False, T0)
        self.assertEqual(s["ease"], spaced.MIN_EASE)
        for _ in range(60):
            s = next_state(s, True, T0)
        self.assertEqual(s["ease"], spaced.MAX_EASE)


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.engine = create_engine("sqlite:///" + self.path)
        init_reviews_table(self.engine)

    def tearDown(self):
        self.engine.dispose()
        os.remove(self.path)

    def rec(self, user, fen, correct, now, line=""):
        return record_review(user, fen, correct, line, now=now, engine=self.engine)

    def due(self, user, now, limit=10):
        return get_due(user, limit, now=now, engine=self.engine)

    def test_creating_the_table_twice_is_fine(self):
        init_reviews_table(self.engine)

    def test_new_position_is_saved_and_due_the_next_day(self):
        r = self.rec(1, AFTER_E4, True, T0, "1. e4")
        self.assertEqual((r["stored"], r["early"], r["interval_days"]), (True, False, 1))
        self.assertEqual(self.due(1, T0)["due"], 0)
        d = self.due(1, T0 + DAY)
        self.assertEqual((d["total"], d["due"]), (1, 1))
        card = d["cards"][0]
        self.assertEqual(card["color"], "black")
        self.assertEqual(card["line"], "1. e4")
        self.assertEqual(len(card["fen"].split(" ")), 6)

    def test_move_counters_do_not_make_a_second_card(self):
        self.rec(1, AFTER_E4, True, T0)
        self.rec(1, AFTER_E4.replace(" 0 1", " 4 9"), False, T0)
        self.assertEqual(self.due(1, T0)["total"], 1)

    def test_practising_early_does_not_move_the_date(self):
        self.rec(1, AFTER_E4, True, T0)
        r = self.rec(1, AFTER_E4, True, T0 + 3600)
        self.assertTrue(r["early"])
        self.assertEqual(r["due_at"], T0 + DAY)
        again = self.rec(1, AFTER_E4, True, T0 + 7200)
        self.assertEqual(again["due_at"], T0 + DAY)

    def test_a_miss_counts_even_when_early(self):
        self.rec(1, AFTER_E4, True, T0)
        self.rec(1, AFTER_E4, True, T0 + DAY)                  # second right answer: 3 days
        r = self.rec(1, AFTER_E4, False, T0 + DAY + 60)        # not due yet, but it was forgotten
        self.assertEqual((r["early"], r["interval_days"]), (False, 1))
        self.assertEqual(r["due_at"], T0 + DAY + 60 + DAY)

    def test_a_due_position_moves_on_when_answered(self):
        self.rec(1, AFTER_E4, True, T0)
        r = self.rec(1, AFTER_E4, True, T0 + DAY)
        self.assertEqual((r["early"], r["interval_days"]), (False, 3))
        self.assertEqual(r["due_at"], T0 + DAY + 3 * DAY)

    def test_line_is_kept_when_a_later_answer_has_none(self):
        self.rec(1, AFTER_E4, True, T0, "1. e4")
        self.rec(1, AFTER_E4, False, T0 + DAY, "")
        self.assertEqual(self.due(1, T0 + 3 * DAY)["cards"][0]["line"], "1. e4")

    def test_users_have_separate_schedules(self):
        self.rec(1, AFTER_E4, True, T0)
        self.assertEqual(self.due(2, T0 + 5 * DAY)["total"], 0)

    def test_due_cards_come_oldest_first_and_respect_the_limit(self):
        self.rec(1, AFTER_E4, True, T0 + 100)
        self.rec(1, AFTER_E4_E5, True, T0)
        later = T0 + 5 * DAY
        d = self.due(1, later)
        self.assertEqual([c["fen"].split(" ")[0] for c in d["cards"]],
                         [AFTER_E4_E5.split(" ")[0], AFTER_E4.split(" ")[0]])
        self.assertEqual(len(self.due(1, later, limit=1)["cards"]), 1)
        counts_only = self.due(1, later, limit=0)
        self.assertEqual((counts_only["cards"], counts_only["due"], counts_only["total"]), ([], 2, 2))

    def test_counts_and_next_due(self):
        self.rec(1, AFTER_E4, True, T0)              # due T0 + 1 day
        self.rec(1, AFTER_E4_E5, True, T0 + 3600)    # due T0 + 1 day + 1 hour
        d = self.due(1, T0 + 10)
        self.assertEqual((d["total"], d["due"], d["learned"]), (2, 0, 0))
        self.assertEqual(d["next_due_at"], T0 + DAY)
        d2 = self.due(1, T0 + DAY + 1)
        self.assertEqual((d2["due"], d2["next_due_at"]), (1, T0 + DAY + 3600))

    def test_learned_means_a_long_gap(self):
        now = T0
        gaps = []
        for _ in range(4):                      # answer correctly each time the position comes due
            r = self.rec(1, AFTER_E4, True, now)
            gaps.append(r["interval_days"])
            self.assertEqual(self.due(1, T0)["learned"], 1 if r["interval_days"] >= LEARNED_DAYS else 0)
            now = r["due_at"]
        self.assertEqual(gaps, [1, 3, 8, 21])
        self.assertGreaterEqual(gaps[-1], LEARNED_DAYS)

    def test_empty_account(self):
        d = self.due(1, T0)
        self.assertEqual((d["total"], d["due"], d["learned"], d["next_due_at"], d["cards"]),
                         (0, 0, 0, None, []))

    def test_bad_positions_are_refused(self):
        for bad in ["", "nonsense", AFTER_E4 + "; DROP TABLE opening_reviews"]:
            with self.assertRaises(ReviewError) as ctx:
                self.rec(1, bad, True, T0)
            self.assertEqual(ctx.exception.status_code, 400)

    def test_card_limit(self):
        old = spaced.MAX_CARDS_PER_USER
        spaced.MAX_CARDS_PER_USER = 1
        try:
            self.rec(1, AFTER_E4, True, T0)
            self.rec(1, AFTER_E4, False, T0)            # an existing card can still change
            with self.assertRaises(ReviewError):
                self.rec(1, AFTER_E4_E5, True, T0)
            self.rec(2, AFTER_E4_E5, True, T0)          # other users are not affected
        finally:
            spaced.MAX_CARDS_PER_USER = old


if __name__ == "__main__":
    unittest.main()
