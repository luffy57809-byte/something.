import os
import tempfile
import unittest

from sqlalchemy import create_engine

from chess_coach.sharing import (
    MAX_LINKS_PER_USER, ShareError, create_share, game_for_token, get_share, init_share_table,
    looks_like_token, revoke_share,
)


class SharingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.engine = create_engine("sqlite:///" + os.path.join(self.tmp.name, "share.db"))
        init_share_table(self.engine)

    def tearDown(self):
        self.engine.dispose()
        self.tmp.cleanup()

    def test_a_new_link_opens_the_game(self):
        token = create_share(1, "chesscom_123", engine=self.engine)
        self.assertTrue(looks_like_token(token))
        self.assertEqual(game_for_token(token, engine=self.engine), "chesscom_123")

    def test_sharing_twice_gives_the_same_link(self):
        first = create_share(1, "g1", engine=self.engine)
        self.assertEqual(create_share(1, "g1", engine=self.engine), first)
        self.assertEqual(get_share(1, "g1", engine=self.engine), first)

    def test_two_players_get_their_own_links_for_one_game(self):
        a = create_share(1, "g1", engine=self.engine)
        b = create_share(2, "g1", engine=self.engine)
        self.assertNotEqual(a, b)
        self.assertEqual(game_for_token(a, engine=self.engine), game_for_token(b, engine=self.engine))

    def test_unknown_or_odd_tokens_open_nothing(self):
        create_share(1, "g1", engine=self.engine)
        for bad in ("nope", "", None, "x" * 100, "a b c d e f g h i j k l m n o p", "../../etc/passwd"):
            self.assertIsNone(game_for_token(bad, engine=self.engine))

    def test_only_the_owner_can_switch_a_link_off(self):
        token = create_share(1, "g1", engine=self.engine)
        self.assertFalse(revoke_share(2, token, engine=self.engine))
        self.assertEqual(game_for_token(token, engine=self.engine), "g1")
        self.assertTrue(revoke_share(1, token, engine=self.engine))
        self.assertIsNone(game_for_token(token, engine=self.engine))
        self.assertFalse(revoke_share(1, token, engine=self.engine))

    def test_sharing_again_after_switching_off_makes_a_new_link(self):
        old = create_share(1, "g1", engine=self.engine)
        revoke_share(1, old, engine=self.engine)
        new = create_share(1, "g1", engine=self.engine)
        self.assertNotEqual(old, new)
        self.assertIsNone(game_for_token(old, engine=self.engine))

    def test_there_is_a_limit_per_player(self):
        counter = iter(range(10 ** 6))
        make = lambda: "t%015d" % next(counter)
        for i in range(MAX_LINKS_PER_USER):
            create_share(1, "g%d" % i, engine=self.engine, make_token=make)
        with self.assertRaises(ShareError):
            create_share(1, "one-too-many", engine=self.engine, make_token=make)
        # the same game still returns its existing link, and other players are not affected
        self.assertTrue(create_share(1, "g0", engine=self.engine, make_token=make))
        self.assertTrue(create_share(2, "g0", engine=self.engine, make_token=make))

    def test_a_blank_game_is_refused(self):
        for bad in ("", "   ", None, "x" * 301):
            with self.assertRaises(ShareError):
                create_share(1, bad, engine=self.engine)

    def test_a_token_collision_does_not_leak_another_players_link(self):
        create_share(1, "g1", engine=self.engine, make_token=lambda: "SAMETOKEN0123456789")
        with self.assertRaises(Exception):
            create_share(2, "g2", engine=self.engine, make_token=lambda: "SAMETOKEN0123456789")
        self.assertEqual(game_for_token("SAMETOKEN0123456789", engine=self.engine), "g1")


if __name__ == "__main__":
    unittest.main()
