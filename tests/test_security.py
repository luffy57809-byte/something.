import unittest

from chess_coach.security import (
    DEV_ORIGINS, LEGACY_PUBLIC_SECRET, cors_settings, load_secret_key,
)


class SecretKeyTests(unittest.TestCase):
    def test_uses_the_configured_secret(self):
        secret, generated = load_secret_key({"JWT_SECRET": "a-real-long-random-value"})
        self.assertEqual(secret, "a-real-long-random-value")
        self.assertFalse(generated)

    def test_missing_secret_gets_a_random_one(self):
        secret, generated = load_secret_key({})
        self.assertTrue(generated)
        self.assertNotEqual(secret, LEGACY_PUBLIC_SECRET)
        self.assertGreaterEqual(len(secret), 40)

    def test_random_secrets_differ_between_runs(self):
        self.assertNotEqual(load_secret_key({})[0], load_secret_key({})[0])

    def test_blank_secret_counts_as_missing(self):
        secret, generated = load_secret_key({"JWT_SECRET": "   "})
        self.assertTrue(generated)
        self.assertNotEqual(secret.strip(), "")

    def test_old_public_placeholder_is_rejected(self):
        secret, generated = load_secret_key({"JWT_SECRET": LEGACY_PUBLIC_SECRET})
        self.assertTrue(generated)
        self.assertNotEqual(secret, LEGACY_PUBLIC_SECRET)


class CorsTests(unittest.TestCase):
    def test_open_when_not_configured(self):
        self.assertEqual(cors_settings({}), (["*"], None))

    def test_locks_to_listed_origins(self):
        origins, regex = cors_settings({
            "CORS_ORIGINS": "https://one.vercel.app, https://two.vercel.app/",
        })
        self.assertIn("https://one.vercel.app", origins)
        self.assertIn("https://two.vercel.app", origins)  # trailing slash removed
        self.assertNotIn("*", origins)
        self.assertIsNone(regex)

    def test_local_development_still_allowed_when_locked(self):
        origins, _ = cors_settings({"CORS_ORIGINS": "https://one.vercel.app"})
        for dev in DEV_ORIGINS:
            self.assertIn(dev, origins)

    def test_frontend_url_is_added_without_duplicates(self):
        origins, _ = cors_settings({
            "CORS_ORIGINS": "https://one.vercel.app",
            "FRONTEND_URL": "https://one.vercel.app/",
        })
        self.assertEqual(origins.count("https://one.vercel.app"), 1)

    def test_regex_passes_through(self):
        _, regex = cors_settings({
            "CORS_ORIGINS": "https://one.vercel.app",
            "CORS_ORIGIN_REGEX": r"https://chesslytic15-.*\.vercel\.app",
        })
        self.assertEqual(regex, r"https://chesslytic15-.*\.vercel\.app")


if __name__ == "__main__":
    unittest.main()
