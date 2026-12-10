import unittest

from chess_coach.monitoring import init_monitoring


class FakeSdk:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def init(self, **kwargs):
        if self.fail:
            raise ValueError("bad dsn")
        self.calls.append(kwargs)


class MonitoringTests(unittest.TestCase):
    def test_off_without_a_dsn(self):
        sdk = FakeSdk()
        for env in ({}, {"SENTRY_DSN": ""}, {"SENTRY_DSN": "   "}):
            self.assertFalse(init_monitoring(env, sdk))
        self.assertEqual(sdk.calls, [])

    def test_on_with_a_dsn(self):
        sdk = FakeSdk()
        env = {"SENTRY_DSN": " https://key@example.ingest.sentry.io/1 ", "RENDER_GIT_COMMIT": "abc123"}
        self.assertTrue(init_monitoring(env, sdk))
        call = sdk.calls[0]
        self.assertEqual(call["dsn"], "https://key@example.ingest.sentry.io/1")
        self.assertEqual((call["environment"], call["release"]), ("production", "abc123"))

    def test_passwords_never_leave_the_server(self):
        sdk = FakeSdk()
        init_monitoring({"SENTRY_DSN": "https://key@example.ingest.sentry.io/1"}, sdk)
        call = sdk.calls[0]
        self.assertEqual(call["max_request_body_size"], "never")
        self.assertFalse(call["send_default_pii"])
        self.assertIsNone(call["release"])

    def test_a_broken_setup_does_not_stop_the_site(self):
        self.assertFalse(init_monitoring({"SENTRY_DSN": "nonsense"}, FakeSdk(fail=True)))


if __name__ == "__main__":
    unittest.main()
