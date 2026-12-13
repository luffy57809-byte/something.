import os
import tempfile
import unittest

from sqlalchemy import create_engine

from chess_coach.endgames import (
    MAX_LESSONS_PER_USER, EndgameError, get_progress, init_endgame_table, record_result, valid_lesson_id,
)


class EndgameProgressTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.engine = create_engine("sqlite:///" + os.path.join(self.tmp.name, "endgames.db"))
        init_endgame_table(self.engine)

    def tearDown(self):
        self.engine.dispose()
        self.tmp.cleanup()

    def test_a_new_player_has_finished_nothing(self):
        self.assertEqual(get_progress(1, engine=self.engine), {"lessons": {}})

    def test_finishing_a_lesson_is_remembered(self):
        result = record_result(1, "kq-vs-k", 2, now=1000, engine=self.engine)
        self.assertEqual(result, {"completions": 1, "best_mistakes": 2})
        saved = get_progress(1, engine=self.engine)["lessons"]["kq-vs-k"]
        self.assertEqual(saved, {"completions": 1, "best_mistakes": 2, "last_completed_at": 1000})

    def test_the_best_run_is_kept(self):
        record_result(1, "lucena", 4, now=1, engine=self.engine)
        worse = record_result(1, "lucena", 7, now=2, engine=self.engine)
        self.assertEqual(worse, {"completions": 2, "best_mistakes": 4})
        better = record_result(1, "lucena", 0, now=3, engine=self.engine)
        self.assertEqual(better, {"completions": 3, "best_mistakes": 0})
        self.assertEqual(get_progress(1, engine=self.engine)["lessons"]["lucena"]["last_completed_at"], 3)

    def test_players_do_not_share_progress(self):
        record_result(1, "kr-vs-k", 1, engine=self.engine)
        self.assertEqual(get_progress(2, engine=self.engine), {"lessons": {}})

    def test_odd_lesson_ids_and_counts_are_refused_or_clamped(self):
        for bad in ("", "Has Spaces", "../x", "a" * 41, None, 5, "-start"):
            with self.assertRaises(EndgameError):
                record_result(1, bad, 0, engine=self.engine)
        with self.assertRaises(EndgameError):
            record_result(1, "ok-id", "many", engine=self.engine)
        self.assertEqual(record_result(1, "ok-id", -5, engine=self.engine)["best_mistakes"], 0)
        self.assertEqual(record_result(1, "big", 10 ** 9, engine=self.engine)["best_mistakes"], 999)
        self.assertTrue(valid_lesson_id("kbb-vs-k"))

    def test_there_is_a_limit_on_saved_lessons(self):
        for n in range(MAX_LESSONS_PER_USER):
            record_result(1, "lesson-%d" % n, 0, engine=self.engine)
        with self.assertRaises(EndgameError):
            record_result(1, "one-too-many", 0, engine=self.engine)
        # a lesson already saved can still be finished again
        self.assertEqual(record_result(1, "lesson-0", 0, engine=self.engine)["completions"], 2)


if __name__ == "__main__":
    unittest.main()
