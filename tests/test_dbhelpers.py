import unittest

from chess_coach.dbhelpers import sqlite_friendly, which_field_clashed


class Wrapped(Exception):
    """Looks like SQLAlchemy's error: the text has the SQL, the real message is in .orig."""

    def __init__(self, orig, statement="INSERT INTO users (username, email, hashed_password) VALUES (?, ?, ?)"):
        super().__init__("(%s) [SQL: %s]" % (orig, statement))
        self.orig = orig


class FieldClashTests(unittest.TestCase):
    def test_sqlite_messages(self):
        self.assertEqual(which_field_clashed(Wrapped(Exception("UNIQUE constraint failed: users.username"))), "username")
        self.assertEqual(which_field_clashed(Wrapped(Exception("UNIQUE constraint failed: users.email"))), "email")

    def test_postgres_messages(self):
        user = 'duplicate key value violates unique constraint "users_username_key"\nDETAIL:  Key (username)=(sam) already exists.'
        mail = 'duplicate key value violates unique constraint "users_email_key"\nDETAIL:  Key (email)=(sam@x.com) already exists.'
        self.assertEqual(which_field_clashed(Wrapped(Exception(user))), "username")
        self.assertEqual(which_field_clashed(Wrapped(Exception(mail))), "email")

    def test_an_email_that_contains_the_word_username_is_still_an_email_clash(self):
        mail = 'duplicate key value violates unique constraint "users_email_key"\nDETAIL:  Key (email)=(username@x.com) already exists.'
        self.assertEqual(which_field_clashed(Wrapped(Exception(mail))), "email")

    def test_other_errors_are_not_mistaken_for_a_clash(self):
        self.assertIsNone(which_field_clashed(Wrapped(Exception("could not connect to server"))))
        self.assertIsNone(which_field_clashed(Exception("disk is full")))


class SqliteIdTests(unittest.TestCase):
    def test_serial_columns_get_a_sqlite_spelling(self):
        sql = "CREATE TABLE t (id SERIAL PRIMARY KEY, name TEXT)"
        self.assertEqual(sqlite_friendly(sql),
                         "CREATE TABLE t (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT)")

    def test_other_statements_are_left_alone(self):
        sql = "SELECT * FROM users WHERE username = :u"
        self.assertEqual(sqlite_friendly(sql), sql)


if __name__ == "__main__":
    unittest.main()
