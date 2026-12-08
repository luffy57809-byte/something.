import unittest

import requests

from chess_coach import openings
from chess_coach.openings import (
    ExplorerError, RateWindow, TTLCache, cache_key, fetch_explorer,
    normalize_explorer, valid_fen,
)

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
AFTER_E4 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"

SAMPLE = {
    "white": 600, "draws": 100, "black": 300,
    "opening": {"eco": "B00", "name": "King's Pawn Game"},
    "moves": [
        {"uci": "e7e5", "san": "e5", "averageRating": 1700, "white": 300, "draws": 50, "black": 150},
        {"uci": "c7c5", "san": "c5", "averageRating": 1710, "white": 200, "draws": 30, "black": 70},
        {"uci": "g7g6", "san": "g6", "averageRating": 1690, "white": 0, "draws": 0, "black": 0},
    ],
}


class FakeResponse:
    def __init__(self, status=200, payload=None, bad_json=False):
        self.status_code = status
        self._payload = payload
        self._bad_json = bad_json

    def json(self):
        if self._bad_json:
            raise ValueError("not json")
        return self._payload


class FenTests(unittest.TestCase):
    def test_real_positions_pass(self):
        self.assertTrue(valid_fen(START))
        self.assertTrue(valid_fen(AFTER_E4))
        self.assertTrue(valid_fen("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3"))

    def test_junk_is_rejected(self):
        for bad in ["", "hello", START + "; DROP TABLE users", "x" * 300, None, 5,
                    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR x KQkq - 0 1",
                    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq e5 0 1"]:
            self.assertFalse(valid_fen(bad), repr(bad))

    def test_cache_key_ignores_move_counters(self):
        a = cache_key("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1", "club")
        b = cache_key("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 5 9", "club")
        self.assertEqual(a, b)
        self.assertNotEqual(a, cache_key(AFTER_E4, "expert"))


class NormalizeTests(unittest.TestCase):
    def test_shapes_the_answer(self):
        out = normalize_explorer(SAMPLE)
        self.assertEqual(out["total"], 1000)
        self.assertEqual(out["opening"], {"eco": "B00", "name": "King's Pawn Game"})
        self.assertEqual([m["san"] for m in out["moves"]], ["e5", "c5"])  # zero-game move dropped

    def test_share_is_of_games_that_continued(self):
        e5, c5 = normalize_explorer(SAMPLE)["moves"]
        self.assertEqual(e5["games"], 500)
        self.assertEqual(e5["share"], 62.5)   # 500 of 800
        self.assertEqual(c5["share"], 37.5)
        self.assertAlmostEqual(e5["white"] + e5["draws"] + e5["black"], 100, delta=0.2)

    def test_empty_and_missing_data(self):
        self.assertEqual(normalize_explorer({}), {"total": 0, "opening": None, "moves": []})
        self.assertEqual(normalize_explorer(None)["moves"], [])
        self.assertIsNone(normalize_explorer({"opening": {}})["opening"])

    def test_move_list_is_capped(self):
        many = {"moves": [{"san": "m%d" % i, "white": 1, "draws": 0, "black": 0} for i in range(30)]}
        self.assertEqual(len(normalize_explorer(many, max_moves=5)["moves"]), 5)


class CacheTests(unittest.TestCase):
    def test_entries_expire(self):
        c = TTLCache(ttl=10, max_entries=10)
        c.set("a", 1, now=100)
        self.assertEqual(c.get("a", now=105), 1)
        self.assertIsNone(c.get("a", now=111))

    def test_size_is_bounded_and_oldest_goes_first(self):
        c = TTLCache(ttl=1000, max_entries=3)
        for i, k in enumerate("abcd"):
            c.set(k, i, now=100 + i)
        self.assertEqual(len(c), 3)
        self.assertIsNone(c.get("a", now=110))
        self.assertEqual(c.get("d", now=110), 3)


class RateWindowTests(unittest.TestCase):
    def test_blocks_after_the_limit_then_recovers(self):
        r = RateWindow(limit=3, window=60)
        self.assertTrue(all(r.allow("u", now=100 + i) for i in range(3)))
        self.assertFalse(r.allow("u", now=104))
        self.assertTrue(r.allow("u", now=161))   # the first hit has aged out

    def test_users_are_independent(self):
        r = RateWindow(limit=1, window=60)
        self.assertTrue(r.allow("a", now=1))
        self.assertTrue(r.allow("b", now=1))
        self.assertFalse(r.allow("a", now=2))

    def test_memory_is_bounded(self):
        r = RateWindow(limit=1, window=60, max_keys=10)
        for i in range(100):
            r.allow("user%d" % i, now=1)
        self.assertLessEqual(len(r._hits), 10)


class FetchTests(unittest.TestCase):
    def setUp(self):
        self.cache = TTLCache()
        self.calls = []

    def getter(self, response):
        def _get(url, params=None, headers=None, timeout=None):
            self.calls.append((url, params, headers, timeout))
            if isinstance(response, Exception):
                raise response
            return response
        return _get

    def test_success_is_normalized_and_cached(self):
        get = self.getter(FakeResponse(200, SAMPLE))
        first = fetch_explorer(AFTER_E4, "club", "tok", http_get=get, cache=self.cache)
        second = fetch_explorer(AFTER_E4, "club", "tok", http_get=get, cache=self.cache)
        self.assertEqual(first, second)
        self.assertEqual(len(self.calls), 1)          # the second answer came from the cache
        url, params, headers, timeout = self.calls[0]
        self.assertEqual(url, openings.EXPLORER_URL)
        self.assertEqual(params["fen"], AFTER_E4)
        self.assertEqual(params["ratings"], "1600,1800")
        self.assertEqual(headers["Authorization"], "Bearer tok")
        self.assertEqual(timeout, openings.REQUEST_TIMEOUT_SECONDS)

    def test_missing_token_is_a_clear_503(self):
        with self.assertRaises(ExplorerError) as ctx:
            fetch_explorer(START, "club", None, http_get=self.getter(FakeResponse()), cache=self.cache)
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertEqual(self.calls, [])

    def test_unknown_band_is_rejected_before_any_request(self):
        with self.assertRaises(ExplorerError) as ctx:
            fetch_explorer(START, "nope", "tok", http_get=self.getter(FakeResponse()), cache=self.cache)
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(self.calls, [])

    def test_upstream_errors_become_friendly_errors_and_are_not_cached(self):
        cases = [
            (FakeResponse(429), 429),
            (FakeResponse(401), 502),
            (FakeResponse(403), 502),
            (FakeResponse(500), 502),
            (FakeResponse(200, bad_json=True), 502),
            (requests.Timeout(), 504),
            (requests.ConnectionError(), 502),
        ]
        for response, expected in cases:
            with self.assertRaises(ExplorerError, msg=repr(response)) as ctx:
                fetch_explorer(START, "club", "tok", http_get=self.getter(response), cache=self.cache)
            self.assertEqual(ctx.exception.status_code, expected, repr(response))
        self.assertEqual(len(self.cache), 0)


if __name__ == "__main__":
    unittest.main()
