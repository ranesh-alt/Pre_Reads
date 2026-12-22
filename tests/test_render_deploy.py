"""Shared-password login (APP_PASSWORD) used on Render, plus the knowledge bootstrap."""
import base64, io, os, shutil, tarfile, tempfile, unittest
from pathlib import Path
from unittest import mock

import auth
import bootstrap


class TestAppPassword(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.p = mock.patch.object(auth, "USERS", Path(self.tmp) / "users.json")
        self.p.start()
        auth._sessions.clear(); auth._fails.clear()

    def tearDown(self):
        self.p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_enabled_when_password_set(self):
        with mock.patch.dict(os.environ, {"APP_PASSWORD": "s3cret-pass"}, clear=False):
            self.assertTrue(auth.enabled())

    def test_login_with_shared_password(self):
        with mock.patch.dict(os.environ, {"APP_PASSWORD": "s3cret-pass"}):
            self.assertIsNone(auth.login("", "wrong", "1.1.1.1"))
            tok = auth.login("Vinay", "s3cret-pass", "1.1.1.1")
            self.assertTrue(tok)
            self.assertEqual(auth.user_for(f"prs={tok}"), "vinay")
            tok2 = auth.login("", "s3cret-pass", "1.1.1.1")
            self.assertEqual(auth.user_for(f"prs={tok2}"), "team")

    def test_changing_password_signs_everyone_out(self):
        with mock.patch.dict(os.environ, {"APP_PASSWORD": "old-pass-1"}):
            tok = auth.login("", "old-pass-1", "1.1.1.1")
        with mock.patch.dict(os.environ, {"APP_PASSWORD": "new-pass-2"}):
            self.assertIsNone(auth.user_for(f"prs={tok}"))

    def test_no_password_no_users_means_no_shared_login(self):
        env = {k: v for k, v in os.environ.items() if k != "APP_PASSWORD"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertIsNone(auth.login("", "", "1.1.1.1"))

    def test_throttle_applies(self):
        with mock.patch.dict(os.environ, {"APP_PASSWORD": "s3cret-pass"}):
            for _ in range(auth.MAX_FAILS):
                auth.login("", "nope", "2.2.2.2")
            self.assertIsNone(auth.login("", "s3cret-pass", "2.2.2.2"))

    def test_trust_proxy_uses_forwarded_for(self):
        self.assertEqual(auth.client_ip("10.0.0.5", "9.9.9.9"), "10.0.0.5")
        with mock.patch.dict(os.environ, {"TRUST_PROXY": "1"}):
            self.assertEqual(auth.client_ip("10.0.0.5", "9.9.9.9"), "9.9.9.9")


class TestBootstrap(unittest.TestCase):
    def _bundle(self, members):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            for name, data in members:
                ti = tarfile.TarInfo(name); ti.size = len(data)
                tf.addfile(ti, io.BytesIO(data))
        return base64.b64encode(buf.getvalue()).decode()

    def test_unpacks_knowledge_from_secret_file(self):
        d = Path(tempfile.mkdtemp())
        try:
            f = d / "k.b64"
            f.write_text(self._bundle([("knowledge/students.json", b"[]")]))
            with mock.patch.object(bootstrap, "HERE", d), mock.patch.object(bootstrap, "KB", d / "knowledge"), \
                    mock.patch.dict(os.environ, {"KNOWLEDGE_FILE": str(f)}):
                bootstrap.prepare()
            self.assertTrue((d / "knowledge" / "students.json").exists())
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_rejects_path_traversal(self):
        d = Path(tempfile.mkdtemp())
        try:
            f = d / "k.b64"
            f.write_text(self._bundle([("../evil.txt", b"x")]))
            with mock.patch.object(bootstrap, "HERE", d), mock.patch.object(bootstrap, "KB", d / "knowledge"), \
                    mock.patch.dict(os.environ, {"KNOWLEDGE_FILE": str(f)}):
                with self.assertRaises(RuntimeError):
                    bootstrap.prepare()
            self.assertFalse((d.parent / "evil.txt").exists())
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()


class TestOauthToken(unittest.TestCase):
    def test_clean_removes_paste_damage(self):
        import pipeline
        good = "sk-ant-oat01-" + "A" * 95
        for bad in (good + "\n", "  " + good, good[:40] + "\n" + good[40:], f'"{good}"', f"CLAUDE_CODE_OAUTH_TOKEN={good}", good[:50] + " " + good[50:]):
            self.assertEqual(pipeline.clean_oauth_token(bad), good)

    def test_diagnosis_never_reveals_token(self):
        import pipeline
        tok = "sk-ant-api03-SECRETSECRET" + "B" * 80
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_OAUTH_TOKEN": tok}):
            d = pipeline.oauth_token_diagnosis()
        self.assertIn("API KEY", d)
        self.assertNotIn("SECRET", d)


class TestOauthTokenExtract(unittest.TestCase):
    def test_extracts_token_from_surrounding_text(self):
        import pipeline
        good = "sk-ant-oat01-" + "C" * 95
        self.assertEqual(pipeline.clean_oauth_token("Your OAuth token (valid for 1 year): " + good), good)

    def test_names_wrong_kind(self):
        import pipeline
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_OAUTH_TOKEN": "ghp_" + "D" * 36}):
            self.assertIn("GitHub token", pipeline.oauth_token_diagnosis())
