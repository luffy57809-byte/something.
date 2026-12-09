import os
import tempfile
import unittest

from sqlalchemy import create_engine, text

from chess_coach import opening_report as r
from chess_coach.opening_report import (
    get_opening_report, name_opening, summarize, training_moves,
)


def game(color, result, sans, slip=None):
    return {"color": color, "result": result, "sans": sans.split(), "first_slip_move": slip}


class NamingTests(unittest.TestCase):
    def test_longest_line_wins(self):
        self.assertEqual(name_opening("e4 e5 Nf3 Nc6 Bb5 a6".split(), "white")[0], "Ruy Lopez")
        self.assertEqual(name_opening("e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6".split(), "black")[0], "Sicilian: Najdorf")
        self.assertEqual(name_opening("e4 c5 Nf3 g6".split(), "black")[0], "Sicilian Defence")

    def test_check_and_capture_marks(self):
        self.assertEqual(name_opening("e4 e6 d4 d5 exd5".split(), "white")[0], "French: Exchange")
        self.assertEqual(name_opening("e4 e5 Nf3 Nc6 Bb5+".split(), "white")[0], "Ruy Lopez")

    def test_unknown_games_are_grouped_by_first_move(self):
        self.assertEqual(name_opening(["g4", "d5"], "white")[0], "1.g4 (other lines)")
        self.assertEqual(name_opening(["g4", "d5"], "black")[0], "Against 1.g4 (other lines)")
        self.assertEqual(name_opening(["g4", "d5"], "white")[1], ["g4"])

    def test_every_named_line_is_one_the_table_can_find(self):
        for name, moves in r.LINES:
            found = name_opening(list(moves), "white")
            self.assertEqual((found[0], found[1]), (name, list(moves)))

    def test_training_moves_end_before_the_players_turn(self):
        self.assertEqual(training_moves(["e4", "e5", "Nf3", "Nc6", "Bb5"], "white"), ["e4", "e5", "Nf3", "Nc6"])
        self.assertEqual(training_moves(["e4", "e5", "Nf3", "Nc6", "Bb5"], "black"), ["e4", "e5", "Nf3", "Nc6", "Bb5"])
        self.assertEqual(training_moves(["e4", "c5"], "black"), ["e4"])
        self.assertEqual(training_moves(["e4"], "white"), [])
        self.assertEqual(training_moves(["d4", "d5", "c4", "e6"], "white"), ["d4", "d5", "c4", "e6"])


class SummaryTests(unittest.TestCase):
    def test_groups_and_scores(self):
        rows = summarize([
            game("white", "1-0", "e4 e5 Nf3 Nc6 Bb5"),
            game("white", "1/2-1/2", "e4 e5 Nf3 Nc6 Bb5"),
            game("white", "0-1", "e4 e5 Nf3 Nc6 Bb5", slip=6),
            game("white", "0-1", "e4 e5 Nf3 Nc6 Bb5", slip=8),
            game("black", "0-1", "d4 d5 c4 e6"),
        ])
        ruy = rows[0]
        self.assertEqual((ruy["name"], ruy["color"], ruy["games"]), ("Ruy Lopez", "white", 4))
        self.assertEqual((ruy["wins"], ruy["draws"], ruy["losses"]), (1, 1, 2))
        self.assertEqual(ruy["score"], 38)                     # 1.5 of 4
        self.assertTrue(ruy["weak"])
        self.assertEqual((ruy["slip_games"], ruy["typical_slip_move"]), (2, 7))
        self.assertEqual(ruy["train_moves"], ["e4", "e5", "Nf3", "Nc6"])
        qgd = rows[1]
        self.assertEqual((qgd["name"], qgd["score"], qgd["weak"]), ("Queen's Gambit Declined", 100, False))

    def test_colours_are_separate(self):
        rows = summarize([game("white", "1-0", "e4 e5"), game("black", "1-0", "e4 e5")])
        self.assertEqual(len(rows), 2)

    def test_unfinished_and_empty_games_are_skipped(self):
        rows = summarize([game("white", "*", "e4 e5"), game("white", "1-0", ""), game("white", "?", "e4")])
        self.assertEqual(rows, [])

    def test_a_few_games_are_never_flagged(self):
        rows = summarize([game("white", "0-1", "e4 e5"), game("white", "0-1", "e4 e5")])
        self.assertFalse(rows[0]["weak"])

    def test_most_played_first(self):
        rows = summarize([game("white", "1-0", "d4 d5")] + [game("white", "1-0", "e4 c5")] * 3)
        self.assertEqual(rows[0]["name"], "Sicilian Defence")


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.engine = create_engine("sqlite:///" + self.path)
        with self.engine.connect() as c:
            c.execute(text("CREATE TABLE games (game_id TEXT PRIMARY KEY, username TEXT, white TEXT, black TEXT, result TEXT)"))
            c.execute(text("CREATE TABLE moves (id INTEGER PRIMARY KEY AUTOINCREMENT, game_id TEXT, move_number INTEGER, "
                           "color TEXT, move_san TEXT, classification TEXT)"))
            c.commit()

    def tearDown(self):
        self.engine.dispose()
        os.remove(self.path)

    def add(self, game_id, owner, white, black, result, plies):
        """plies: list of (san, classification), White first."""
        with self.engine.connect() as c:
            c.execute(text("INSERT INTO games VALUES (:g, :u, :w, :b, :r)"),
                      {"g": game_id, "u": owner, "w": white, "b": black, "r": result})
            for i, (san, rating) in enumerate(plies):
                c.execute(text("INSERT INTO moves (game_id, move_number, color, move_san, classification) "
                               "VALUES (:g, :n, :c, :s, :k)"),
                          {"g": game_id, "n": i // 2 + 1, "c": "white" if i % 2 == 0 else "black",
                           "s": san, "k": rating})
            c.commit()

    def test_report_from_stored_games(self):
        ruy = [("e4", "good"), ("e5", "good"), ("Nf3", "good"), ("Nc6", "good"), ("Bb5", "good"), ("a6", "mistake")]
        self.add("g1", "Me", "me", "bob", "1-0", ruy)
        self.add("g2", "me", "bob", "ME", "1-0", [("e4", "good"), ("c5", "blunder")])   # I am Black, lost
        self.add("g3", "other", "x", "y", "1-0", ruy)                                    # someone else's game
        rep = get_opening_report("ME", engine=self.engine)
        self.assertEqual(rep["games"], 2)
        by = {(o["color"], o["name"]): o for o in rep["openings"]}
        self.assertEqual(by[("white", "Ruy Lopez")]["score"], 100)
        self.assertEqual(by[("white", "Ruy Lopez")]["slip_games"], 0)             # the mistake was Black's
        sic = by[("black", "Sicilian Defence")]
        self.assertEqual((sic["losses"], sic["slip_games"], sic["typical_slip_move"]), (1, 1, 1))

    def test_moves_after_move_ten_are_ignored(self):
        plies = [("e4", "good"), ("e5", "good")] * 12
        self.add("g1", "me", "me", "bob", "1-0", plies)
        with self.engine.connect() as c:
            n = c.execute(text("SELECT COUNT(*) FROM moves")).fetchone()[0]
        self.assertEqual(n, 24)
        self.assertEqual(get_opening_report("me", engine=self.engine)["games"], 1)

    def test_no_games(self):
        self.assertEqual(get_opening_report("nobody", engine=self.engine), {"games": 0, "openings": []})


if __name__ == "__main__":
    unittest.main()
