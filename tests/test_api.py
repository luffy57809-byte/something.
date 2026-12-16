"""Tests that call the real app the way the website does: sign up, log in, then use the features.

They use a throwaway SQLite database, so nothing real is touched. These need the packages in
requirements.txt (fastapi and friends).
"""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

SKIP = ""
if "chess_coach.database" in sys.modules:
    SKIP = "the database was already opened by another test; run the whole set with discover, as in the README"
else:
    try:
        from fastapi.testclient import TestClient
    except (ImportError, RuntimeError) as exc:    # the test client raises RuntimeError when httpx is missing
        SKIP = "needs the test packages: pip install -r requirements-dev.txt (%s)" % exc

if not SKIP:
    # Point the app at a throwaway database before it is imported. The folder is left for the
    # operating system to clean up, because later tests in the same run may still hold the engine.
    _TMP = tempfile.mkdtemp()
    os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_TMP, "api_test.db")
    os.environ["JWT_SECRET"] = "test-secret-for-the-api-tests-only-0123456789abcdef"
    for _name in ("BREVO_API_KEY", "BREVO_SENDER_EMAIL", "SENTRY_DSN"):
        os.environ.pop(_name, None)
    from chess_coach.api import app, startup  # noqa: E402

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
PASSWORD = "correct-horse-1"


@unittest.skipIf(bool(SKIP), SKIP)
class ApiTests(unittest.TestCase):
    counter = 0

    @classmethod
    def setUpClass(cls):
        startup()                                  # creates every table (safe to run twice)
        cls._context = TestClient(app)
        cls.client = cls._context.__enter__()      # entering runs the startup step that creates the tables

    @classmethod
    def tearDownClass(cls):
        cls._context.__exit__(None, None, None)

    @staticmethod
    def avoid_midnight():
        """These tests ask for the day in UTC, so do not run across UTC midnight."""
        now = time.gmtime()
        left = 86400 - (now.tm_hour * 3600 + now.tm_min * 60 + now.tm_sec)
        if left < 15:
            time.sleep(left + 1)

    def signup(self):
        """A new account. Returns (username, headers for logged-in requests)."""
        type(self).counter += 1
        name = "player%d" % type(self).counter
        res = self.client.post("/auth/register", json={
            "username": name, "email": name + "@example.com", "password": PASSWORD})
        self.assertEqual(res.status_code, 200, res.text)
        return name, {"Authorization": "Bearer " + res.json()["access_token"]}

    # ----- basics -----

    def test_health_and_root(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        res = self.client.get("/health")
        self.assertEqual((res.status_code, res.json()), (200, {"status": "ok"}))
        self.assertEqual(self.client.head("/health").status_code, 200)

    # ----- accounts -----

    def test_signup_gives_a_real_id_and_a_token(self):
        res = self.client.post("/auth/register", json={
            "username": "idcheck", "email": "idcheck@example.com", "password": PASSWORD})
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertTrue(body["access_token"])
        self.assertIsNotNone(body["user"]["id"])           # an empty id once broke every per-account feature on SQLite

    def test_signup_rules(self):
        base = {"username": "rules1", "email": "rules1@example.com", "password": PASSWORD}
        short = self.client.post("/auth/register", json={**base, "password": "short"})
        self.assertEqual(short.status_code, 400)
        bad_email = self.client.post("/auth/register", json={**base, "email": "not-an-email"})
        self.assertEqual(bad_email.status_code, 400)
        self.assertEqual(self.client.post("/auth/register", json=base).status_code, 200)
        again = self.client.post("/auth/register", json={**base, "email": "other@example.com"})
        self.assertEqual(again.status_code, 400)
        self.assertIn("taken", again.json()["detail"].lower())
        same_email = self.client.post("/auth/register", json={**base, "username": "rules2"})
        self.assertEqual(same_email.status_code, 400)
        self.assertIn("email", same_email.json()["detail"].lower())

    def test_login_and_me(self):
        name, _ = self.signup()
        wrong = self.client.post("/auth/login", json={"username": name, "password": "wrong-password-1"})
        self.assertEqual(wrong.status_code, 401)
        ok = self.client.post("/auth/login", json={"username": name, "password": PASSWORD})
        self.assertEqual(ok.status_code, 200, ok.text)
        me = self.client.get("/auth/me", headers={"Authorization": "Bearer " + ok.json()["access_token"]})
        self.assertEqual((me.status_code, me.json()["username"]), (200, name))

    def test_features_need_a_login(self):
        review = {"fen": START, "correct": True, "line": ""}
        calls = [
            ("get", "/daily", None),
            ("post", "/daily/goal", {"goal": 5}),
            ("get", "/openings/review/due", None),
            ("post", "/openings/review", review),
            ("get", "/puzzles/stats", None),
            ("get", "/user/someone/openings", None),
            ("get", "/endgames/probe?fen=8/8/8/3k4/8/8/2Q5/4K3 w - - 0 1", None),
            ("get", "/puzzles/eval?fen=8/8/8/3k4/8/8/2Q5/4K3 w - - 0 1", None),
            ("get", "/endgames/progress", None),
            ("get", "/user/someone/ratings", None),
            ("post", "/endgames/progress", {"lesson": "kq-vs-k", "mistakes": 0}),
        ]
        for method, path, body in calls:
            kwargs = {"json": body} if body is not None else {}
            self.assertEqual(getattr(self.client, method)(path, **kwargs).status_code, 401, path)
            bad = getattr(self.client, method)(path, headers={"Authorization": "Bearer garbage"}, **kwargs)
            self.assertEqual(bad.status_code, 401, path)

    # ----- daily goal -----

    def test_daily_goal_counts_puzzles(self):
        self.avoid_midnight()
        _, headers = self.signup()
        first = self.client.get("/daily", params={"tz": 0}, headers=headers)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual((first.json()["goal"], first.json()["streak"], first.json()["done"]), (10, 0, False))

        goal = self.client.post("/daily/goal", json={"goal": 2, "tz": 0}, headers=headers)
        self.assertEqual((goal.status_code, goal.json()["goal"]), (200, 2))

        attempt = {"puzzle_id": "p1", "puzzle_source": "game", "solved": True}
        for _ in range(2):
            self.assertEqual(self.client.post("/puzzles/attempt", json=attempt, headers=headers).status_code, 200)

        status = self.client.get("/daily", params={"tz": 0}, headers=headers).json()
        self.assertEqual((status["today"]["puzzles"], status["done"], status["streak"]), (2, True, 1))

    def test_daily_goal_rejects_silly_goals(self):
        _, headers = self.signup()
        for bad in (0, 101, -5):
            res = self.client.post("/daily/goal", json={"goal": bad}, headers=headers)
            self.assertEqual(res.status_code, 400, bad)
        self.assertEqual(self.client.post("/daily/goal", json={"goal": "lots"}, headers=headers).status_code, 422)

    def test_each_account_has_its_own_progress(self):
        _, one = self.signup()
        _, two = self.signup()
        self.client.post("/puzzles/attempt", headers=one,
                         json={"puzzle_id": "p9", "puzzle_source": "game", "solved": False})
        mine = self.client.get("/daily", params={"tz": 0}, headers=one).json()
        theirs = self.client.get("/daily", params={"tz": 0}, headers=two).json()
        self.assertEqual((mine["today"]["total"], theirs["today"]["total"]), (1, 0))

    # ----- opening practice -----

    def test_opening_review_flow(self):
        self.avoid_midnight()
        _, headers = self.signup()
        empty = self.client.get("/openings/review/due", params={"limit": 0}, headers=headers)
        self.assertEqual((empty.status_code, empty.json()["total"]), (200, 0))

        saved = self.client.post("/openings/review", headers=headers,
                                 json={"fen": START, "correct": True, "line": "start"})
        self.assertEqual((saved.status_code, saved.json()["stored"]), (200, True), saved.text)
        after = self.client.get("/openings/review/due", params={"limit": 0}, headers=headers).json()
        self.assertEqual(after["total"], 1)

        # practising an opening position also counts towards the daily goal
        today = self.client.get("/daily", params={"tz": 0}, headers=headers).json()["today"]
        self.assertEqual(today["openings"], 1)

    def test_opening_review_refuses_a_bad_position(self):
        _, headers = self.signup()
        res = self.client.post("/openings/review", headers=headers,
                               json={"fen": "nonsense", "correct": True, "line": ""})
        self.assertEqual(res.status_code, 400)

    def test_my_openings_starts_empty(self):
        name, headers = self.signup()
        res = self.client.get("/user/%s/openings" % name, headers=headers)
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual((body["games"], body["openings"]), (0, []))

    # ----- share links -----

    @staticmethod
    def fake_report(game_id):
        if game_id != "game-100":
            return None
        return {"game_id": "game-100", "white": "alice", "black": "bob", "result": "1-0",
                "date": "2026.12.01", "summary": {"accuracy_pct": 90}, "flagged_moves": [], "moves": []}

    def test_share_link_flow(self):
        _, mine = self.signup()
        _, other = self.signup()
        with mock.patch("chess_coach.api.get_game_report", side_effect=self.fake_report):
            self.assertEqual(self.client.post("/share", json={"game_id": "game-100"}).status_code, 401)
            self.assertEqual(self.client.post("/share", json={"game_id": "nope"}, headers=mine).status_code, 404)

            made = self.client.post("/share", json={"game_id": "game-100"}, headers=mine)
            self.assertEqual(made.status_code, 200, made.text)
            token = made.json()["token"]
            again = self.client.post("/share", json={"game_id": "game-100"}, headers=mine)
            self.assertEqual(again.json()["token"], token)

            status = self.client.get("/share", params={"game_id": "game-100"}, headers=mine)
            self.assertEqual(status.json()["token"], token)
            theirs = self.client.get("/share", params={"game_id": "game-100"}, headers=other)
            self.assertIsNone(theirs.json()["token"])

            # anyone can open the link, with no login at all
            public = self.client.get("/shared/" + token)
            self.assertEqual(public.status_code, 200, public.text)
            self.assertEqual(public.json()["white"], "alice")
            self.assertEqual(public.headers.get("cache-control"), "no-store")

            # only the owner can switch it off
            self.assertEqual(self.client.delete("/share/" + token, headers=other).status_code, 404)
            self.assertEqual(self.client.get("/shared/" + token).status_code, 200)
            self.assertEqual(self.client.delete("/share/" + token, headers=mine).status_code, 200)
            self.assertEqual(self.client.get("/shared/" + token).status_code, 404)

    def test_shared_links_that_do_not_exist(self):
        with mock.patch("chess_coach.api.get_game_report", side_effect=self.fake_report):
            for bad in ("nope", "x" * 40, "a%20b"):
                self.assertEqual(self.client.get("/shared/" + bad).status_code, 404, bad)

    # ----- weekly summary -----

    def test_weekly_summary(self):
        self.avoid_midnight()
        _, headers = self.signup()
        self.assertEqual(self.client.get("/weekly").status_code, 401)

        empty = self.client.get("/weekly", params={"tz": 0}, headers=headers)
        self.assertEqual(empty.status_code, 200, empty.text)
        body = empty.json()
        self.assertEqual(len(body["days"]), 7)
        self.assertEqual(body["this_week"]["total"], 0)

        attempt = {"puzzle_id": "w1", "puzzle_source": "game", "solved": True}
        self.assertEqual(self.client.post("/puzzles/attempt", json=attempt, headers=headers).status_code, 200)
        week = self.client.get("/weekly", params={"tz": 0}, headers=headers).json()
        self.assertEqual(week["this_week"]["puzzles"], 1)
        self.assertEqual(week["this_week"]["puzzle_attempts"], 1)
        self.assertEqual(week["this_week"]["solve_pct"], 100)

    def test_weekly_summary_lists_the_weakest_openings_first(self):
        _, headers = self.signup()
        report = {"games": 12, "openings": [
            {"name": "A", "color": "white", "games": 4, "score": 30, "weak": True},
            {"name": "B", "color": "black", "games": 5, "score": 10, "weak": True},
            {"name": "C", "color": "white", "games": 3, "score": 80, "weak": False},
        ]}
        with mock.patch("chess_coach.api.get_opening_report", return_value=report):
            body = self.client.get("/weekly", params={"tz": 0}, headers=headers).json()
        self.assertEqual([o["name"] for o in body["weak_openings"]], ["B", "A"])

    def test_weekly_summary_survives_a_broken_opening_report(self):
        _, headers = self.signup()
        with mock.patch("chess_coach.api.get_opening_report", side_effect=RuntimeError("boom")):
            res = self.client.get("/weekly", params={"tz": 0}, headers=headers)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["weak_openings"], [])

    # ----- puzzle eval bar -----

    def test_puzzle_eval_returns_the_engine_answer(self):
        _, headers = self.signup()
        with mock.patch("chess_coach.api.evaluate_position", return_value={"eval": -170, "best": "Kb2"}) as fake:
            res = self.client.get("/puzzles/eval", params={"fen": START}, headers=headers)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json(), {"eval": -170, "best": "Kb2"})
        fake.assert_called_once_with(START)

    def test_puzzle_eval_refuses_junk_and_reports_a_busy_engine(self):
        _, headers = self.signup()
        bad = self.client.get("/puzzles/eval", params={"fen": "nonsense"}, headers=headers)
        self.assertEqual(bad.status_code, 400)
        from chess_coach.position_eval import PositionEvalError
        with mock.patch("chess_coach.api.evaluate_position", side_effect=PositionEvalError(503, "busy")):
            res = self.client.get("/puzzles/eval", params={"fen": START}, headers=headers)
        self.assertEqual(res.status_code, 503)
        self.assertEqual(res.json()["detail"], "busy")

    # ----- endgame trainer -----

    def test_endgame_probe_returns_the_tablebase_answer(self):
        _, headers = self.signup()
        fen = "8/8/8/3k4/8/8/2Q5/4K3 w - - 0 1"
        answer = {"category": "win", "dtz": 15, "dtm": 15, "checkmate": False, "stalemate": False,
                  "insufficient_material": False, "moves": []}
        with mock.patch("chess_coach.api.fetch_tablebase", return_value=answer) as fake:
            res = self.client.get("/endgames/probe", params={"fen": fen}, headers=headers)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["category"], "win")
        fake.assert_called_once_with(fen)

    def test_endgame_probe_refuses_bad_positions(self):
        _, headers = self.signup()
        res = self.client.get("/endgames/probe", params={"fen": "nonsense"}, headers=headers)
        self.assertEqual(res.status_code, 400)
        too_many = self.client.get("/endgames/probe", params={"fen": START}, headers=headers)
        self.assertEqual(too_many.status_code, 400)
        self.assertIn("7 pieces", too_many.json()["detail"])

    def test_endgame_progress_flow(self):
        _, headers = self.signup()
        self.assertEqual(self.client.get("/endgames/progress", headers=headers).json(), {"lessons": {}})
        saved = self.client.post("/endgames/progress", json={"lesson": "kq-vs-k", "mistakes": 3}, headers=headers)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json(), {"completions": 1, "best_mistakes": 3})
        self.client.post("/endgames/progress", json={"lesson": "kq-vs-k", "mistakes": 1}, headers=headers)
        lessons = self.client.get("/endgames/progress", headers=headers).json()["lessons"]
        self.assertEqual((lessons["kq-vs-k"]["completions"], lessons["kq-vs-k"]["best_mistakes"]), (2, 1))
        bad = self.client.post("/endgames/progress", json={"lesson": "Not Valid!", "mistakes": 0}, headers=headers)
        self.assertEqual(bad.status_code, 400)
        _, other = self.signup()
        self.assertEqual(self.client.get("/endgames/progress", headers=other).json(), {"lessons": {}})

    # ----- rating history -----

    def test_rating_history_for_a_player_with_no_games(self):
        self.assertEqual(self.client.get("/user/nobody-at-all/ratings").status_code, 401)
        _, headers = self.signup()
        res = self.client.get("/user/nobody-at-all/ratings", headers=headers)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json(), {"categories": [], "default": None})


if __name__ == "__main__":
    unittest.main()
