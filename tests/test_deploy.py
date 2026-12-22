"""Static checks of the deploy kit and repo hygiene (offline)."""
import re, shutil, subprocess, unittest

from tests._util import ROOT

DEPLOY = ROOT / "deploy"
SECRET_PAT = re.compile(rb"apify_api_[A-Za-z0-9]{10,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-ant-[A-Za-z0-9_-]{20,}")


class TestDeployFiles(unittest.TestCase):
    def test_lf_line_endings(self):
        for f in list(DEPLOY.glob("*.sh")) + list(DEPLOY.glob("*.service")):
            self.assertNotIn(b"\r\n", f.read_bytes(), f"{f.name} has CRLF; it would break on Linux")

    def test_shell_syntax(self):
        bash = shutil.which("bash")
        if not bash:
            self.skipTest("bash not available")
        for f in DEPLOY.glob("*.sh"):
            r = subprocess.run([bash, "-n", str(f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{f.name}: {r.stderr}")

    def test_service_hardening(self):
        s = (DEPLOY / "preread.service").read_text()
        for d in ("NoNewPrivileges=yes", "PrivateTmp=yes", "ProtectSystem=full", "User=ubuntu",
                  "PREREAD_REQUIRE_LOGIN=1", "IPAddressDeny=169.254.0.0/16", "UMask=0077"):
            self.assertIn(d, s)
        deny = re.search(r"^IPAddressDeny=(.*)$", s, re.M).group(1)
        self.assertNotIn("127.0.0.0/8", deny, "loopback must stay open for Caddy -> app")

    def test_setup_script(self):
        s = (DEPLOY / "setup.sh").read_text()
        self.assertIn("set -euo pipefail", s)
        self.assertIn("HOST 127.0.0.1", s)
        self.assertIn("iptables-persistent", s)
        self.assertNotRegex(s, r"iptables -I INPUT 6\b", "hard-coded rule position")
        self.assertIn("chmod 600", s)
        for h in ("Strict-Transport-Security", "Content-Security-Policy", "X-Frame-Options", "max_size"):
            self.assertIn(h, s)
        caddyfile = s.split("<<EOF", 1)[1].split("\nEOF", 1)[0]
        self.assertFalse("trusted_proxies" in caddyfile, "Caddy must not trust client X-Forwarded-For")

    def test_no_secrets_in_tracked_files(self):
        git = shutil.which("git")
        if not git:
            self.skipTest("git not available")
        r = subprocess.run([git, "-C", str(ROOT), "ls-files", "-z"], capture_output=True)
        if r.returncode != 0:
            self.skipTest("not a git checkout")
        files = [f for f in r.stdout.decode().split("\0") if f]
        for f in files:
            self.assertFalse(re.match(r"^(data|cache|output|knowledge|work)/", f), f"private data tracked: {f}")
            p = ROOT / f
            if p.is_file() and p.stat().st_size < 2_000_000:
                self.assertIsNone(SECRET_PAT.search(p.read_bytes()), f"secret-looking token in {f}")

    def test_gitignore_covers_private_dirs(self):
        g = (ROOT / ".gitignore").read_text()
        for d in ("data/", "cache/", "output/", "knowledge/", "work/", ".venv/"):
            self.assertIn(d, g)


if __name__ == "__main__":
    unittest.main()
