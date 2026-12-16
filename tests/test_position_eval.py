import unittest

from chess_coach import position_eval as pe

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


class ToBarTests(unittest.TestCase):
    def test_plain_score_passes_through(self):
        self.assertEqual(pe.to_bar(cp_white=35), 35)
        self.assertEqual(pe.to_bar(cp_white=-170), -170)

    def test_big_scores_stay_below_the_mate_range(self):
        self.assertEqual(pe.to_bar(cp_white=5000), 899)
        self.assertEqual(pe.to_bar(cp_white=-5000), -899)

    def test_mate_is_one_thousand_minus_ten_per_move(self):
        self.assertEqual(pe.to_bar(mate_white=3), 970)
        self.assertEqual(pe.to_bar(mate_white=-1), -990)

    def test_long_mates_stay_in_the_mate_range(self):
        self.assertEqual(pe.to_bar(mate_white=40), 900)
        self.assertEqual(pe.to_bar(mate_white=-40), -900)

    def test_nothing_given_is_equal(self):
        self.assertEqual(pe.to_bar(), 0)


class EvaluateTests(unittest.TestCase):
    def setUp(self):
        pe._cache = pe.TTLCache(ttl=60, max_entries=10)

    def test_returns_value_and_best_move(self):
        got = pe.evaluate_position(START, evaluator=lambda fen: (25, "e4"))
        self.assertEqual(got, {"eval": 25, "best": "e4"})

    def test_second_ask_comes_from_the_cache(self):
        calls = []

        def fake(fen):
            calls.append(fen)
            return 10, "d4"

        pe.evaluate_position(START, evaluator=fake)
        pe.evaluate_position(START.replace("0 1", "7 12"), evaluator=fake)   # same position, other counters
        self.assertEqual(len(calls), 1)

    def test_errors_are_not_cached(self):
        def boom(fen):
            raise pe.PositionEvalError(503, "down")

        with self.assertRaises(pe.PositionEvalError):
            pe.evaluate_position(START, evaluator=boom)
        got = pe.evaluate_position(START, evaluator=lambda fen: (0, None))
        self.assertEqual(got["eval"], 0)

    def test_the_engine_slot_is_given_back_after_an_error(self):
        def boom(fen):
            raise pe.PositionEvalError(400, "bad")

        for _ in range(3):
            with self.assertRaises(pe.PositionEvalError):
                pe.evaluate_position(START, evaluator=boom)

    def test_busy_engine_gives_a_clear_error(self):
        old = pe.WAIT_FOR_ENGINE_SECONDS
        pe.WAIT_FOR_ENGINE_SECONDS = 0.05
        pe._engine_slot.acquire()
        try:
            with self.assertRaises(pe.PositionEvalError) as ctx:
                pe.evaluate_position(START, evaluator=lambda fen: (0, None))
            self.assertEqual(ctx.exception.status_code, 503)
        finally:
            pe._engine_slot.release()
            pe.WAIT_FOR_ENGINE_SECONDS = old


if __name__ == "__main__":
    unittest.main()
