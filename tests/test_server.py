"""Route tests against a real ThreadingHTTPServer on an ephemeral port (no Apify / Claude)."""
import http.client, json, os, threading, time, unittest
from http.server import ThreadingHTTPServer
from unittest import mock

from tests._util import tempdir
import auth, pipeline, server

PW = "correct-horse-battery"
SECRET = "TOP-SECRET-OUTSIDE-OUTPUT"


class ServerBase(unittest.TestCase):
    require_login_env = None

    def setUp(self):
        root = tempdir(self)
        self.out = root / "app" / "output"
        self.out.mkdir(parents=True)
        (self.out / "2026-12-22_Acme_Jane_Doe.html").write_text("<!doctype html><div class=wrap><h1>Jane</h1></div>", encoding="utf-8")
        (self.out / "2026-12-22_Acme_Jane_Doe.docx").write_bytes(b"PK-docx")
        (self.out / "notes.txt").write_text(SECRET)
        # files OUTSIDE output/ that traversal must never reach
        (root / "app" / "secret.html").write_text(SECRET)
        (root / "app" / "secret.docx").write_text(SECRET)
        (root / "app" / "secret.json").write_text(SECRET)
        (root / "app" / "data").mkdir()
        self.users = root / "app" / "data" / "users.json"
        env = {"PREREAD_REQUIRE_LOGIN": self.require_login_env} if self.require_login_env else {}
        patches = [mock.patch.object(auth, "USERS", self.users), mock.patch.object(auth, "_ITER", 1000),
                   mock.patch.object(pipeline, "OUT", self.out),
                   mock.patch.object(pipeline, "apify_usage", lambda: None),
                   mock.patch.object(pipeline, "generate", self.fake_generate),
                   mock.patch.dict(os.environ, env)]
        for p in patches:
            p.start(); self.addCleanup(p.stop)
        if not self.require_login_env:
            os.environ.pop("PREREAD_REQUIRE_LOGIN", None)
        auth._sessions.clear(); auth._fails.clear()
        server.JOBS.clear()
        self.generated = []
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        self.port = self.httpd.server_address[1]
        t = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        t.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def fake_generate(self, url, *a, **k):
        self.generated.append(url)
        return "2026-12-22_Acme_Jane_Doe", {}, {}

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": f"127.0.0.1:{self.port}"}
        h.update(headers or {})
        if body is not None and not isinstance(body, bytes):
            body = body.encode()
        c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for k, v in h.items():
            c.putheader(k, v)
        if body is not None:
            c.putheader("Content-Length", str(len(body)))
        c.endheaders(body)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, dict((k.lower(), v) for k, v in r.getheaders()), data

    def login(self, email="kam@mesaschool.co", pw=PW, headers=None):
        st, h, _ = self.req("POST", "/login", f"email={email}&password={pw}",
                            {"Content-Type": "application/x-www-form-urlencoded", **(headers or {})})
        return st, h

    def cookie(self):
        st, h = self.login()
        self.assertEqual(st, 303)
        return h["set-cookie"].split(";")[0]


class TestWithUsers(ServerBase):
    def setUp(self):
        super().setUp()
        auth.add_user("kam@mesaschool.co", PW)

    def test_healthz_public(self):
        st, _, body = self.req("GET", "/healthz")
        self.assertEqual((st, body), (200, b"ok"))

    def test_login_required(self):
        for path in ("/", "/view/2026-12-22_Acme_Jane_Doe", "/file/2026-12-22_Acme_Jane_Doe.docx", "/job/abc"):
            st, h, body = self.req("GET", path)
            self.assertEqual(st, 303, path)
            self.assertEqual(h["location"], "/login")
            self.assertNotIn(b"Jane", body)

    def test_login_page(self):
        st, _, body = self.req("GET", "/login")
        self.assertEqual(st, 200)
        self.assertIn(b"Sign in", body)

    def test_wrong_password(self):
        st, h = self.login(pw="nope")
        self.assertEqual(st, 401)
        self.assertNotIn("set-cookie", h)

    def test_login_cookie_flags_and_home(self):
        st, h = self.login()
        self.assertEqual(st, 303)
        c = h["set-cookie"]
        for flag in ("HttpOnly", "SameSite=Lax", "Path=/"):
            self.assertIn(flag, c)
        st, _, body = self.req("GET", "/", headers={"Cookie": c.split(";")[0]})
        self.assertEqual(st, 200)
        self.assertIn(b"kam@mesaschool.co", body)
        self.assertIn(b"2026-12-22_Acme_Jane_Doe", body)

    def test_secure_flag_behind_https_proxy(self):
        _, h = self.login(headers={"X-Forwarded-Proto": "https"})
        self.assertIn("Secure", h["set-cookie"])

    def test_logout(self):
        ck = self.cookie()
        st, h, _ = self.req("GET", "/logout", headers={"Cookie": ck})
        self.assertEqual(st, 303)
        self.assertIn("Max-Age=0", h["set-cookie"])
        st, _, _ = self.req("GET", "/", headers={"Cookie": ck})
        self.assertEqual(st, 303)

    def test_throttle(self):
        for _ in range(auth.MAX_FAILS):
            self.login(pw="bad")
        st, _ = self.login()
        self.assertEqual(st, 429)

    def test_view_and_download(self):
        ck = self.cookie()
        st, _, body = self.req("GET", "/view/2026-12-22_Acme_Jane_Doe", headers={"Cookie": ck})
        self.assertEqual(st, 200)
        self.assertIn(b"Jane", body)
        st, _, body = self.req("GET", "/file/2026-12-22_Acme_Jane_Doe.docx", headers={"Cookie": ck})
        self.assertEqual((st, body), (200, b"PK-docx"))

    def test_traversal_blocked(self):
        ck = self.cookie()
        attempts = ["/view/../secret", "/view/..%2fsecret", "/view/%2e%2e%2fsecret", "/view/..%5csecret",
                    "/view/....//secret", "/view/%2e%2e", "/view/", "/view/a%00b",
                    "/file/../secret.docx", "/file/..%2fsecret.docx", "/file/%2e%2e%2fsecret.json",
                    "/file/..%5csecret.docx", "/file/%2e%2e", "/file/..", "/file/", "/file/notes.txt",
                    "/file//etc/passwd", "/file/%2fetc%2fpasswd", "/file/C:%5cWindows%5cwin.ini",
                    "/file/a%00.docx", "/view/" + "a" * 5000]
        for path in attempts:
            st, _, body = self.req("GET", path, headers={"Cookie": ck})
            self.assertIn(st, (403, 404), path)
            self.assertNotIn(SECRET.encode(), body, path)

    def test_run_requires_session(self):
        st, _, body = self.req("POST", "/run", "url=https://www.linkedin.com/in/jane/")
        self.assertEqual(st, 401)
        self.assertEqual(self.generated, [])

    def test_run_origin_check(self):
        ck = self.cookie()
        st, _, body = self.req("POST", "/run", "url=https://www.linkedin.com/in/jane/",
                               {"Cookie": ck, "Origin": "https://evil.example"})
        self.assertEqual(st, 403)
        self.assertEqual(self.generated, [])

    def test_run_rejects_non_linkedin(self):
        ck = self.cookie()
        st, _, body = self.req("POST", "/run", "url=http://169.254.169.254/latest", {"Cookie": ck})
        self.assertIn("error", json.loads(body))
        self.assertEqual(self.generated, [])

    def test_run_and_job(self):
        ck = self.cookie()
        st, _, body = self.req("POST", "/run", "url=https://www.linkedin.com/in/jane-doe/&kam=VJ",
                               {"Cookie": ck, "Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(st, 200)
        jid = json.loads(body)["id"]
        for _ in range(50):
            st, _, body = self.req("GET", "/job/" + jid, headers={"Cookie": ck})
            j = json.loads(body)
            if j["done"]:
                break
            time.sleep(0.05)
        self.assertTrue(j["done"])
        self.assertEqual(j["name"], "2026-12-22_Acme_Jane_Doe")
        self.assertEqual(self.generated, ["https://www.linkedin.com/in/jane-doe/"])
        self.assertGreaterEqual(len(jid), 12)

    def test_job_errors_do_not_leak_tracebacks(self):
        ck = self.cookie()
        with mock.patch.object(pipeline, "generate", side_effect=RuntimeError("boom")):
            _, _, body = self.req("POST", "/run", "url=https://www.linkedin.com/in/jdoe-x/", {"Cookie": ck})
            jid = json.loads(body)["id"]
            for _ in range(50):
                j = json.loads(self.req("GET", "/job/" + jid, headers={"Cookie": ck})[2])
                if j["done"]:
                    break
                time.sleep(0.05)
        text = "\n".join(j["log"])
        self.assertIn("boom", text)
        self.assertNotIn("Traceback", text)
        self.assertNotIn('File "', text)

    def test_oversized_body_does_not_crash(self):
        ck = self.cookie()
        st, _, _ = self.req("POST", "/run", "url=" + "a" * 200_000, {"Cookie": ck})
        self.assertIn(st, (200, 400, 413))
        st, _, _ = self.req("GET", "/healthz")
        self.assertEqual(st, 200)

    def test_unknown_post(self):
        st, _, _ = self.req("POST", "/nope", "")
        self.assertEqual(st, 404)


class TestFailClosedServer(ServerBase):
    """PREREAD_REQUIRE_LOGIN=1 and no users file: everything except /healthz and /login is locked."""
    require_login_env = "1"

    def test_locked(self):
        self.assertFalse(self.users.exists())
        st, h, _ = self.req("GET", "/")
        self.assertEqual((st, h.get("location")), (303, "/login"))
        st, _, _ = self.req("POST", "/run", "url=https://www.linkedin.com/in/jane/")
        self.assertEqual(st, 401)


class TestNoUsersLocalMode(ServerBase):
    def test_local_mode_open_without_users_file(self):
        st, _, body = self.req("GET", "/")
        self.assertEqual(st, 200)


if __name__ == "__main__":
    unittest.main()
