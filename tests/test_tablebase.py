import unittest

import requests

from chess_coach.openings import TTLCache
from chess_coach.tablebase import (
    TablebaseError, count_pieces, fetch_tablebase, normalize_tablebase, probe_fen,
)

KQK = "8/8/8/3k4/8/8/2Q5/4K3 w - - 0 1"


class FakeResponse:
    def __init__(self, status_code=200, payload=None, bad_json=False):
        self.status_code = status_code
        self._payload = payload
        self._bad_json = bad_json

    def json(self):
        if self._bad_json:
            raise ValueError("not json")
        return self._payload


SAMPLE = {
    "category": "win", "dtz": 15, "dtm": 15, "checkmate": False, "stalemate": False,
    "insufficient_material": False, "variant_win": False,
    "moves": [
        {"uci": "c2c3", "san": "Qc3", "category": "loss", "dtz": -14, "dtm": -14, "zeroing": False},
        {"uci": "c2d2", "san": "Qd2+", "category": "draw", "dtz": 0, "dtm": 0},
        {"san": "no uci"},
    ],
}


class TablebaseTests(unittest.TestCase):
    def test_the_answer_is_trimmed_to_what_the_page_needs(self):
        data = normalize_tablebase(SAMPLE)
        self.assertEqual(data["category"], "win")
        self.assertEqual(data["dtz"], 15)
        self.assertFalse(data["checkmate"])
        self.assertEqual([m["uci"] for m in data["moves"]], ["c2c3", "c2d2"])
        self.assertEqual(data["moves"][0], {"uci": "c2c3", "san": "Qc3", "category": "loss", "dtz": -14, "dtm": -14})

    def test_odd_answers_do_not_crash(self):
        data = normalize_tablebase({"category": "strange", "moves": [{"uci": "a1a2", "category": None}]})
        self.assertEqual(data["category"], "unknown")
        self.assertEqual(data["moves"][0]["category"], "unknown")
        self.assertEqual(data["moves"][0]["san"], "a1a2")
        self.assertEqual(normalize_tablebase(None)["moves"], [])

    def test_finished_positions_are_flagged(self):
        data = normalize_tablebase({"category": "loss", "checkmate": True, "moves": []})
        self.assertTrue(data["checkmate"])
        self.assertEqual(data["moves"], [])

    def test_pieces_are_counted(self):
        self.assertEqual(count_pieces(KQK), 3)
        self.assertEqual(count_pieces("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"), 32)

    def test_move_counters_are_dropped_from_the_lookup(self):
        self.assertEqual(probe_fen("8/8/8/3k4/8/8/2Q5/4K3 w - - 17 40"), "8/8/8/3k4/8/8/2Q5/4K3 w - - 0 1")

    def test_a_position_is_asked_for_once(self):
        calls = []

        def fake_get(url, params=None, headers=None, timeout=None):
            calls.append(params)
            return FakeResponse(200, SAMPLE)

        cache = TTLCache()
        first = fetch_tablebase(KQK, http_get=fake_get, cache=cache)
        again = fetch_tablebase("8/8/8/3k4/8/8/2Q5/4K3 w - - 9 30", http_get=fake_get, cache=cache)
        self.assertEqual(first, again)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0], {"fen": "8/8/8/3k4/8/8/2Q5/4K3 w - - 0 1"})

    def test_bad_positions_never_reach_lichess(self):
        def never(*a, **k):
            raise AssertionError("should not be called")

        for fen in ("nonsense", "", "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"):
            with self.assertRaises(TablebaseError) as ctx:
                fetch_tablebase(fen, http_get=never, cache=TTLCache())
            self.assertEqual(ctx.exception.status_code, 400)

    def test_lichess_problems_become_friendly_errors(self):
        cases = [
            (FakeResponse(429), 429), (FakeResponse(404), 400), (FakeResponse(500), 502),
            (FakeResponse(200, bad_json=True), 502),
        ]
        for response, expected in cases:
            with self.assertRaises(TablebaseError) as ctx:
                fetch_tablebase(KQK, http_get=lambda *a, **k: response, cache=TTLCache())
            self.assertEqual(ctx.exception.status_code, expected)

        def slow(*a, **k):
            raise requests.Timeout()

        def down(*a, **k):
            raise requests.ConnectionError()

        for fn, expected in ((slow, 504), (down, 502)):
            with self.assertRaises(TablebaseError) as ctx:
                fetch_tablebase(KQK, http_get=fn, cache=TTLCache())
            self.assertEqual(ctx.exception.status_code, expected)

    def test_failures_are_not_remembered(self):
        cache = TTLCache()
        with self.assertRaises(TablebaseError):
            fetch_tablebase(KQK, http_get=lambda *a, **k: FakeResponse(500), cache=cache)
        self.assertEqual(len(cache), 0)


if __name__ == "__main__":
    unittest.main()
