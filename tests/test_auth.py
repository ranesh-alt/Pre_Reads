import json, os, time, unittest
from unittest import mock

from tests._util import tempdir
import auth

PROD_ITER = auth._ITER          # captured before any test patches it

class AuthBase(unittest.TestCase):
    def setUp(self):
        self.dir = tempdir(self)
        p = mock.patch.object(auth, "USERS", self.dir / "data" / "users.json")
        p.start(); self.addCleanup(p.stop)
        auth._sessions.clear(); auth._fails.clear()
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start(); self.addCleanup(env.stop)
        os.environ.pop("PREREAD_REQUIRE_LOGIN", None)
        os.environ.pop("PREREAD_COOKIE_SECURE", None)
        # keep tests fast: fewer PBKDF2 rounds (production value is asserted separately)
        it = mock.patch.object(auth, "_ITER", 1000)
        it.start(); self.addCleanup(it.stop)


class TestUsers(AuthBase):
    def test_production_iterations(self):
        self.assertGreaterEqual(PROD_ITER, 200_000)

    def test_add_and_login(self):
        pw = auth.add_user("  KAM@MesaSchool.co ")
        self.assertGreaterEqual(len(pw), 16)
        self.assertEqual(auth.list_users(), ["kam@mesaschool.co"])
        tok = auth.login("kam@mesaschool.co", pw, "1.2.3.4")
        self.assertTrue(tok)
        self.assertEqual(auth.user_for(f"x=1; prs={tok}; y=2"), "kam@mesaschool.co")

    def test_hash_not_plaintext_and_file_private(self):
        pw = auth.add_user("a@mesaschool.co", "s3cret-password!")
        raw = auth.USERS.read_text()
        self.assertNotIn("s3cret-password!", raw)
        d = json.loads(raw)["a@mesaschool.co"]
        self.assertEqual(set(d) >= {"salt", "hash"}, True)
        if os.name == "posix":
            self.assertEqual(auth.USERS.stat().st_mode & 0o777, 0o600)

    def test_rejects_bad_email(self):
        with self.assertRaises(ValueError):
            auth.add_user("not-an-email")

    def test_wrong_password_and_unknown_user(self):
        auth.add_user("a@mesaschool.co", "right-password")
        self.assertIsNone(auth.login("a@mesaschool.co", "wrong", "1.1.1.1"))
        self.assertIsNone(auth.login("nobody@mesaschool.co", "x", "1.1.1.1"))
        self.assertIsNone(auth.login(None, None, "1.1.1.1"))
        self.assertIsNone(auth.user_for(None))
        self.assertIsNone(auth.user_for("prs="))
        self.assertIsNone(auth.user_for("prs=forged-token"))

    def test_throttle_per_ip(self):
        auth.add_user("a@mesaschool.co", "right-password")
        for _ in range(auth.MAX_FAILS):
            self.assertIsNone(auth.login("a@mesaschool.co", "wrong", "9.9.9.9"))
        self.assertTrue(auth.throttled("9.9.9.9"))
        # even the right password is refused while throttled
        self.assertIsNone(auth.login("a@mesaschool.co", "right-password", "9.9.9.9"))
        # another IP is unaffected
        self.assertTrue(auth.login("a@mesaschool.co", "right-password", "8.8.8.8"))
        # window expires
        real = time.time
        with mock.patch("auth.time.time", lambda: real() + auth.FAIL_WINDOW + 1):
            self.assertFalse(auth.throttled("9.9.9.9"))

    def test_session_expiry(self):
        auth.add_user("a@mesaschool.co", "pw-pw-pw-pw")
        tok = auth.login("a@mesaschool.co", "pw-pw-pw-pw", "1.1.1.1")
        real = time.time
        with mock.patch("auth.time.time", lambda: real() + auth.SESSION_HOURS * 3600 + 5):
            self.assertIsNone(auth.user_for(f"prs={tok}"))
        self.assertNotIn(tok, auth._sessions)

    def test_logout(self):
        auth.add_user("a@mesaschool.co", "pw-pw-pw-pw")
        tok = auth.login("a@mesaschool.co", "pw-pw-pw-pw", "1.1.1.1")
        auth.logout(f"prs={tok}")
        self.assertIsNone(auth.user_for(f"prs={tok}"))
        auth.logout(None)  # no crash

    def test_deluser_revokes_sessions_even_from_another_process(self):
        auth.add_user("a@mesaschool.co", "pw-pw-pw-pw")
        tok = auth.login("a@mesaschool.co", "pw-pw-pw-pw", "1.1.1.1")
        # simulate `server.py deluser` run from the CLI: only the file changes
        d = json.loads(auth.USERS.read_text()); d.pop("a@mesaschool.co")
        auth.USERS.write_text(json.dumps(d))
        self.assertIsNone(auth.user_for(f"prs={tok}"))

    def test_password_reset_revokes_sessions(self):
        auth.add_user("a@mesaschool.co", "old-password")
        tok = auth.login("a@mesaschool.co", "old-password", "1.1.1.1")
        before = dict(auth._sessions)
        auth.add_user("a@mesaschool.co", "new-password")
        auth._sessions.update(before)   # as if the reset ran in another process (the CLI)
        self.assertIsNone(auth.user_for(f"prs={tok}"))

    def test_tokens_unique_and_long(self):
        auth.add_user("a@mesaschool.co", "pw-pw-pw-pw")
        toks = {auth.login("a@mesaschool.co", "pw-pw-pw-pw", "1.1.1.1") for _ in range(20)}
        self.assertEqual(len(toks), 20)
        self.assertTrue(all(len(t) >= 40 for t in toks))


class TestFailClosed(AuthBase):
    def test_no_file_no_env_is_open_localhost_mode(self):
        self.assertFalse(auth.enabled())

    def test_env_forces_login(self):
        os.environ["PREREAD_REQUIRE_LOGIN"] = "1"
        self.assertTrue(auth.enabled())

    def test_empty_or_corrupt_file_keeps_login_on(self):
        auth.add_user("a@mesaschool.co", "x-x-x-x-x")
        auth.del_user("a@mesaschool.co")          # last user removed
        self.assertTrue(auth.enabled())
        auth.USERS.write_text("{not json")
        self.assertTrue(auth.enabled())
        self.assertIsNone(auth.login("a@mesaschool.co", "x-x-x-x-x", "1.1.1.1"))


class TestProxyHelpers(AuthBase):
    def test_client_ip_ignores_xff_from_untrusted_peer(self):
        self.assertEqual(auth.client_ip("203.0.113.9", "1.2.3.4"), "203.0.113.9")

    def test_client_ip_uses_rightmost_xff_from_loopback(self):
        # attacker-supplied left part is ignored; Caddy appends the real address on the right
        self.assertEqual(auth.client_ip("127.0.0.1", "6.6.6.6, 198.51.100.7"), "198.51.100.7")
        self.assertEqual(auth.client_ip("::1", "198.51.100.7"), "198.51.100.7")
        self.assertEqual(auth.client_ip("127.0.0.1", "garbage"), "127.0.0.1")
        self.assertEqual(auth.client_ip("127.0.0.1", None), "127.0.0.1")

    def test_cookie(self):
        c = auth.session_cookie("abc", True)
        for part in ("prs=abc", "HttpOnly", "SameSite=Lax", "Secure", "Path=/"):
            self.assertIn(part, c)
        self.assertIn("Max-Age=0", auth.session_cookie("", False))
        self.assertNotIn("Secure", auth.session_cookie("abc", False))

    def test_cookie_secure_decision(self):
        self.assertFalse(auth.cookie_secure("https", "203.0.113.9"))   # spoofed header from the internet
        self.assertTrue(auth.cookie_secure("https", "127.0.0.1"))
        os.environ["PREREAD_COOKIE_SECURE"] = "1"
        self.assertTrue(auth.cookie_secure(None, "203.0.113.9"))


if __name__ == "__main__":
    unittest.main()
