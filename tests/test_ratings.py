import os
import tempfile
import unittest

from sqlalchemy import create_engine, text

from chess_coach.ratings import (
    MAX_POINTS_PER_CATEGORY, build_history, get_rating_history, pgn_headers, time_category,
)


def pgn(white="sam", black="rival", welo="1500", belo="1480", tc="300+0", date="2026.12.10",
        utc_time="12:00:00", result="1-0", extra=""):
    lines = [
        '[Event "Rated game"]', f'[Date "{date}"]', f'[UTCDate "{date}"]', f'[UTCTime "{utc_time}"]',
        f'[White "{white}"]', f'[Black "{black}"]', f'[Result "{result}"]',
        f'[WhiteElo "{welo}"]', f'[BlackElo "{belo}"]', f'[TimeControl "{tc}"]',
    ]
    return "\n".join(lines) + "\n" + extra + "\n\n1. e4 e5 2. Nf3 1-0\n"


class RatingParsingTests(unittest.TestCase):
    def test_headers_are_read_from_the_top_of_the_pgn(self):
        h = pgn_headers(pgn())
        self.assertEqual(h["WhiteElo"], "1500")
        self.assertEqual(h["TimeControl"], "300+0")
        self.assertNotIn("e4", h)
        self.assertEqual(pgn_headers(None), {})
        self.assertEqual(pgn_headers("").get("White"), None)
        self.assertEqual(pgn_headers(pgn().replace("\n", "\r\n"))["BlackElo"], "1480")

    def test_time_controls_become_categories(self):
        cases = {"60": "bullet", "60+1": "bullet", "120+1": "bullet", "180": "blitz", "180+2": "blitz",
                 "300": "blitz", "300+5": "blitz", "600": "rapid", "600+5": "rapid", "900+10": "rapid",
                 "1800": "rapid", "1/86400": "daily"}
        for tc, expected in cases.items():
            self.assertEqual(time_category(tc), expected, tc)
        for tc in (None, "", "-", "?", "garbage", "5+"):
            self.assertIsNone(time_category(tc), tc)


class RatingHistoryTests(unittest.TestCase):
    def history(self, games, user="sam"):
        rows = [(f"g{i}", w, b, res, p) for i, (w, b, res, p) in enumerate(games)]
        return build_history(rows, user)

    def test_no_games_means_no_chart(self):
        self.assertEqual(self.history([]), {"categories": [], "default": None})

    def test_the_players_own_rating_is_used_on_either_side(self):
        out = self.history([
            ("sam", "rival", "1-0", pgn(welo="1500", belo="1480", date="2026.12.01")),
            ("rival", "sam", "1-0", pgn(white="rival", black="sam", welo="1490", belo="1510", date="2026.12.02")),
        ])
        points = out["categories"][0]["points"]
        self.assertEqual([p["rating"] for p in points], [1500, 1510])
        self.assertEqual([p["opponent_rating"] for p in points], [1480, 1490])
        self.assertEqual([p["outcome"] for p in points], ["win", "loss"])
        self.assertEqual(points[1]["opponent"], "rival")

    def test_games_are_in_time_order_whatever_order_they_arrive_in(self):
        out = self.history([
            ("sam", "r", "1-0", pgn(welo="1530", date="2026.12.03")),
            ("sam", "r", "1-0", pgn(welo="1500", date="2026.12.01")),
            ("sam", "r", "1-0", pgn(welo="1520", date="2026.12.02", utc_time="08:00:00")),
            ("sam", "r", "1-0", pgn(welo="1525", date="2026.12.02", utc_time="20:00:00")),
        ])
        self.assertEqual([p["rating"] for p in out["categories"][0]["points"]], [1500, 1520, 1525, 1530])

    def test_ratings_are_kept_apart_by_time_control(self):
        out = self.history([
            ("sam", "r", "1-0", pgn(welo="1500", tc="300+0", date="2026.12.01")),
            ("sam", "r", "1-0", pgn(welo="1510", tc="300+0", date="2026.12.02")),
            ("sam", "r", "0-1", pgn(welo="1700", tc="900+10", date="2026.12.03")),
            ("sam", "r", "1-0", pgn(welo="1200", tc="60", date="2026.12.04")),
        ])
        self.assertEqual([c["key"] for c in out["categories"]], ["bullet", "blitz", "rapid"])
        self.assertEqual([c["games"] for c in out["categories"]], [1, 2, 1])
        self.assertEqual(out["default"], "blitz")

    def test_a_tie_goes_to_the_most_recent_time_control(self):
        out = self.history([
            ("sam", "r", "1-0", pgn(tc="300", date="2026.12.01")),
            ("sam", "r", "1-0", pgn(tc="900", date="2026.12.05")),
        ])
        self.assertEqual(out["default"], "rapid")

    def test_games_without_usable_data_are_skipped(self):
        out = self.history([
            ("sam", "r", "1-0", pgn(welo="?")),                    # no rating
            ("sam", "r", "1-0", pgn(welo="12")),                   # nonsense rating
            ("sam", "r", "1-0", pgn(tc="-")),                      # no clock
            ("a", "b", "1-0", pgn(white="a", black="b")),          # not the player's game
            ("sam", "r", "1-0", ""),                               # no PGN
            ("sam", "r", "1-0", pgn(welo="1500").replace('[Date "2026.12.10"]', '[Date "2026.??.??"]')),
        ])
        self.assertEqual(len(out["categories"]), 1)
        point = out["categories"][0]["points"][0]
        self.assertEqual((point["rating"], point["date"]), (1500, "2026-12-10"))   # UTCDate still known

    def test_a_missing_opponent_rating_is_fine(self):
        out = self.history([("sam", "r", "1/2-1/2", pgn(belo="?"))])
        point = out["categories"][0]["points"][0]
        self.assertIsNone(point["opponent_rating"])
        self.assertEqual(point["outcome"], "draw")

    def test_only_the_latest_points_are_sent(self):
        games = [("sam", "r", "1-0", pgn(welo=str(1000 + n), date="2026.01.01", utc_time="%02d:%02d:00" % (n // 60, n % 60)))
                 for n in range(MAX_POINTS_PER_CATEGORY + 20)]
        points = self.history(games)["categories"][0]["points"]
        self.assertEqual(len(points), MAX_POINTS_PER_CATEGORY)
        self.assertEqual(points[-1]["rating"], 1000 + MAX_POINTS_PER_CATEGORY + 19)

    def test_the_player_name_is_not_case_sensitive(self):
        out = self.history([("Sam", "r", "1-0", pgn(white="Sam"))], user="SAM")
        self.assertEqual(len(out["categories"]), 1)


class RatingDatabaseTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.engine = create_engine("sqlite:///" + self.path)
        with self.engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE games (game_id TEXT PRIMARY KEY, username TEXT NOT NULL, pgn TEXT NOT NULL,
                    white TEXT NOT NULL, black TEXT NOT NULL, result TEXT NOT NULL,
                    time_control TEXT, date TEXT, analyzed INTEGER DEFAULT 0)
            """))
            conn.commit()

    def tearDown(self):
        self.engine.dispose()
        os.remove(self.path)

    def add(self, game_id, username, **kw):
        with self.engine.connect() as conn:
            conn.execute(text("""INSERT INTO games (game_id, username, pgn, white, black, result, date)
                VALUES (:id, :u, :pgn, :w, :b, '1-0', :d)"""),
                         {"id": game_id, "u": username, "pgn": pgn(**kw), "w": kw.get("white", "sam"),
                          "b": kw.get("black", "rival"), "d": kw.get("date", "2026.12.10")})
            conn.commit()

    def test_it_reads_the_saved_games_of_one_player(self):
        self.add("a", "sam", welo="1500", date="2026.12.01")
        self.add("b", "sam", welo="1520", date="2026.12.02")
        self.add("c", "someone", white="someone", welo="2000")
        out = get_rating_history("SAM", engine=self.engine)
        self.assertEqual([p["rating"] for p in out["categories"][0]["points"]], [1500, 1520])
        self.assertEqual(get_rating_history("nobody", engine=self.engine), {"categories": [], "default": None})


if __name__ == "__main__":
    unittest.main()
