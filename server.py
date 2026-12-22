"""Local web page for the pre-read generator.  Run start.bat, then open http://localhost:8770"""
import html, os, json, re, threading, time, traceback, urllib.parse, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import auth
import pipeline

PORT = int(os.environ.get("PORT", "8770"))
HOST = os.environ.get("HOST") or ("0.0.0.0" if os.environ.get("RENDER") else "127.0.0.1")
JOBS = {}
MAX_PARALLEL = int(os.environ.get("PREREAD_MAX_PARALLEL", "1"))   # Claude Max plan + Apify: keep 1-2
MAX_QUEUED = 6                                                     # waiting + running jobs, across all users
LOCK = threading.BoundedSemaphore(MAX_PARALLEL)

STATIC = Path(__file__).parent / "static"
STATIC_TYPES = {".png": "image/png", ".svg": "image/svg+xml", ".ico": "image/x-icon", ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg", ".webp": "image/webp", ".css": "text/css; charset=utf-8", ".woff2": "font/woff2"}

# Mesa brand (mesaschool.co): ink #0B1818, green #6ED190, lime #D9E38A, cream #FEFAF5, Manrope
BRAND_HEAD = """<meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<link rel=preconnect href="https://fonts.googleapis.com"><link rel=preconnect href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Manrope:wght@400;500;600;700;800&display=swap" rel=stylesheet>"""
BRAND_CSS = """
:root{--ink:#0B1818;--text:#333;--muted:#5C6C68;--muted2:#888;--line:#D0D0D0;--line2:#C5C5C5;--bg:#FEFAF5;--green:#6ED190;--green-d:#1F7A4A;--lime:#D9E38A}
*{box-sizing:border-box} body{font:15px/1.55 Manrope,'Segoe UI',system-ui,Arial,sans-serif;margin:0;background:var(--bg);color:var(--text)}
.top{background:var(--ink);color:#fff} .top .in{max-width:920px;margin:0 auto;padding:14px 20px 24px}
.toprow{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:44px}
.brandtxt{font-size:12px;font-weight:700;letter-spacing:1.4px;text-transform:uppercase;color:var(--lime)}
.logo{height:40px;width:auto;display:block;margin-left:auto}
.top h1{margin:14px 0 0;font-size:30px;font-weight:800;letter-spacing:-.3px;color:#fff} .top p{margin:6px 0 0;color:rgba(255,255,255,.8)}
.top a{color:var(--lime)}
a{color:var(--green-d);font-weight:600;text-decoration:none} a:hover{color:var(--ink);text-decoration:underline;text-decoration-color:var(--green)}
@media(max-width:640px){.top .in{padding:12px 14px 20px}.top h1{font-size:24px}.logo{height:32px}}
"""

PAGE = """<!doctype html><html lang=en>""" + BRAND_HEAD + """<title>Mesa Pre-Read Generator</title>
<style>""" + BRAND_CSS + """
.wrap{max-width:920px;margin:0 auto;padding:18px 20px 60px}
.card{background:#fff;border:1px solid var(--line);border-radius:14px;padding:20px 22px;margin:14px 0}
.card h2{margin:0 0 12px;font-size:17px;font-weight:800;color:var(--ink)}
label.l{display:block;font-weight:700;font-size:12px;letter-spacing:.5px;text-transform:uppercase;color:var(--muted);margin:0 0 5px}
input,select{padding:10px 12px;border:1px solid var(--line2);border-radius:10px;font:15px Manrope,'Segoe UI',Arial,sans-serif;background:#fff;color:var(--ink)}
input:focus,select:focus{outline:2px solid var(--green);outline-offset:1px;border-color:var(--green)}
input[type=checkbox]{accent-color:#3fae68;width:16px;height:16px;vertical-align:-3px;margin-right:6px}
.url{width:100%} .grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-top:14px}
.grid input,.grid select{width:100%}
.budget{display:flex;align-items:center;gap:14px;font-size:14px;color:var(--ink)} .meter{flex:1;height:10px;background:#EEE9E1;border-radius:6px;overflow:hidden}
.meter span{display:block;height:100%} .opt{margin-top:14px;font-size:14px;color:var(--muted)} .opt label{display:block;margin:4px 0}
button{margin-top:16px;padding:12px 24px;border-radius:999px;border:0;background:var(--green);color:var(--ink);font:800 15px Manrope,'Segoe UI',Arial,sans-serif;cursor:pointer}
button:hover{background:#5CC481} button:disabled{background:#C5C5C5;color:#555;cursor:wait}
pre{background:var(--ink);color:#E4F5EA;padding:14px 16px;border-radius:10px;white-space:pre-wrap;min-height:46px;font:13px/1.6 Consolas,monospace;margin:0;border-left:4px solid var(--green)}
table{border-collapse:collapse;width:100%} td{border-top:1px solid #EEE9E1;padding:9px 6px;font-size:14px;word-break:break-word}
tr:first-child td{border-top:0} td:last-child{text-align:right;white-space:nowrap}
.wordtag{display:inline-block;background:var(--lime);color:var(--ink);border-radius:999px;padding:1px 10px;font-size:12px}
@media(max-width:700px){.grid{grid-template-columns:1fr 1fr} .budget{flex-wrap:wrap}}
</style>
<header class=top><div class=in><div class=toprow><div class=brandtxt>KAM Pre-Read</div><img class=logo src="/static/mesa-logo.png" alt="Mesa School of Business" width=113 height=40></div>
<h1>Mesa Pre-Read Generator</h1><p>Paste a PoC's LinkedIn link and get a pre-read in 2-4 minutes.</p>%USER%</div></header>
<div class=wrap>
<div class=card><form id=f>
<label class=l>LinkedIn profile link</label><input class=url name=url placeholder="https://www.linkedin.com/in/..." required>
<div class=grid>
<div><label class=l>KAM</label><select name=kam><option value="">Select</option><option>VJ</option><option>Vinay</option><option>Aditi</option><option>Firdose</option><option>Apoorva</option></select></div>
<div><label class=l>Pronoun</label><select name=pronoun><option value="">Select</option><option value="she">She</option><option value="he">He</option></select></div>
<div><label class=l>Call date</label><input type=date name=date></div>
<div><label class=l>Call time</label><input name=time placeholder="5:00 PM"></div>
</div>
<div class=opt><label><input type=checkbox name=alums checked>Find IIM / ISB / IIT / XLRI / FMS colleagues at the company (about $0.16 of Apify credit, once per company)</label>
<label><input type=checkbox name=refresh>Refresh company research (otherwise reused for 30 days, so every PoC at a company gets the same facts)</label></div>
<button id=go>Generate pre-read</button></form></div>
%BUDGET%
<div class=card><h2>Progress</h2><pre id=log>Ready.</pre></div>
<div class=card><h2>Recent pre-reads</h2><table>%RECENT%</table></div></div>
<script>
f.onsubmit=async e=>{e.preventDefault();go.disabled=true;log.textContent='Starting...';
 const r=await fetch('/run',{method:'POST',body:new URLSearchParams(new FormData(f))});const j=await r.json();
 if(j.error){log.textContent=j.error;go.disabled=false;return}
 const t=setInterval(async()=>{const s=await (await fetch('/job/'+j.id)).json();log.textContent=s.log.join('\\n');
  if(s.done){clearInterval(t);go.disabled=false;if(s.name)location.href='/view/'+encodeURIComponent(s.name)}},3000)}
</script></html>"""


LOGIN_PAGE = """<!doctype html><html lang=en>""" + BRAND_HEAD + """<title>Sign in · Mesa Pre-Reads</title>
<style>""" + BRAND_CSS + """
body{min-height:100vh;display:flex;flex-direction:column}
main{flex:1;display:grid;place-items:center;padding:24px 14px}
.box{background:#fff;border:1px solid var(--line);border-radius:16px;padding:28px 30px;width:100%;max-width:360px;box-shadow:0 6px 28px rgba(11,24,24,.07);border-top:5px solid var(--green)}
.box h1{font-size:20px;font-weight:800;margin:0 0 4px;color:var(--ink)} .box p{color:var(--muted);margin:0 0 18px;font-size:14px}
input{width:100%;padding:11px 12px;border:1px solid var(--line2);border-radius:10px;font:15px Manrope,'Segoe UI',Arial,sans-serif;margin-bottom:12px}
input:focus{outline:2px solid var(--green);outline-offset:1px;border-color:var(--green)}
button{width:100%;padding:12px;border:0;border-radius:999px;background:var(--green);color:var(--ink);font:800 15px Manrope,'Segoe UI',Arial,sans-serif;cursor:pointer}
button:hover{background:#5CC481}
.err{color:#a01818;background:#ffe1e1;border-radius:8px;padding:7px 10px;font-size:13.5px;margin-bottom:12px}</style>
<header class=top><div class=in style="padding-bottom:14px"><div class=toprow><div class=brandtxt>KAM Pre-Read</div><img class=logo src="/static/mesa-logo.png" alt="Mesa School of Business" width=113 height=40></div></div></header>
<main><form class=box method=post action=/login><h1>Mesa Pre-Read Generator</h1><p>Sign in with your team account.</p>%ERR%
%EMAIL%<input name=password type=password placeholder="Password" required>
<button>Sign in</button></form></main></html>"""

EMAIL_FIELD = '<input name=email type=email placeholder="you@mesaschool.co" required autofocus>'
NAME_FIELD = '<input name=email type=text maxlength=80 placeholder="Your name (optional)" autofocus>'


def login_page(err=""):
    # shared-password mode (APP_PASSWORD) only needs the password; the name is just for the job log
    field = NAME_FIELD if auth.app_password() and not auth.list_users() else EMAIL_FIELD
    return LOGIN_PAGE.replace("%EMAIL%", field).replace("%ERR%", err)


def recent():
    files = sorted(pipeline.OUT.glob("*.html"), key=lambda p: p.stat().st_mtime, reverse=True)[:30]
    return "".join(f"<tr><td><a href='/view/{urllib.parse.quote(p.stem)}'>{html.escape(p.stem)}</a></td>"
                   f"<td><a class=wordtag href='/file/{urllib.parse.quote(p.stem)}.docx'>Word</a></td></tr>" for p in files) or "<tr><td>None yet</td></tr>"


def budget_html():
    u = pipeline.apify_usage()
    cfg = pipeline.settings()
    b = float(cfg["apify_monthly_budget_usd"])
    if not u:
        return "<div class=card><b>Apify budget:</b> could not read usage right now.</div>"
    pct = min(100, u["used"] / b * 100) if b else 0
    col = "#3fae68" if pct < cfg["colleague_search_off_at"] * 100 else "#c77700" if pct < 100 else "#a01818"
    note = ("Colleague search is switched off automatically above "
            f"{cfg['colleague_search_off_at']:.0%}; new companies stop at 100%.")
    return (f"<div class=card><div class=budget><b>Apify this month</b><div class=meter><span style='width:{pct:.0f}%;background:{col}'></span></div>"
            f"<b style='color:{col}'>${u['used']:.2f} / ${b:g}</b></div>"
            f"<div style='color:#5C6C68;font-size:12.5px;margin-top:6px'>{note} Resets {html.escape(u['cycle_end'] or '')}.</div></div>")


def worker(jid, form):
    job = JOBS[jid]
    log = lambda m: job["log"].append(f"[{time.strftime('%H:%M:%S')}] {m}")
    try:
        if not LOCK.acquire(blocking=False):
            log("Another pre-read is running; waiting for it to finish...")
            LOCK.acquire()
        try:
            name, _, _ = pipeline.generate(form.get("url", ""), form.get("kam", ""), form.get("date", ""),
                                           form.get("time", ""), form.get("alums") == "on", log, form.get("pronoun", ""),
                                           form.get("refresh") == "on")
            job["name"] = name
            log(f"Generated by {form.get('user', '?')}")
        finally:
            LOCK.release()
    except Exception as e:
        log("ERROR: " + str(e))
        log(traceback.format_exc().splitlines()[-1])
    job["done"] = True


def active_jobs():
    return sum(1 for j in JOBS.values() if not j["done"])


def prune_jobs(keep=200):
    done = [k for k, j in JOBS.items() if j["done"]]
    for jid in done[:max(0, len(done) - keep)]:
        JOBS.pop(jid, None)


class H(BaseHTTPRequestHandler):
    timeout = 60   # slow / idle clients can't hold a thread forever

    def send(self, body, ctype="text/html; charset=utf-8", code=200):
        b = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def static(self, name):
        """Serve one file from static/. Plain file names only: no slashes, no '..', no hidden files."""
        ok = re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,100}", name or "") and ".." not in name
        f = (STATIC / name).resolve() if ok else None
        if not f or f.parent != STATIC.resolve() or not f.is_file() or f.suffix.lower() not in STATIC_TYPES:
            return self.send("Not found", "text/plain", code=404)
        b = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", STATIC_TYPES[f.suffix.lower()])
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "public, max-age=86400")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(b)

    def ip(self):
        # trust X-Forwarded-For only from Caddy on loopback, and only its right-most entry
        return auth.client_ip(self.client_address[0], self.headers.get("X-Forwarded-For"))

    def user(self):
        if not auth.enabled():
            return "local"
        return auth.user_for(self.headers.get("Cookie"))

    def redirect(self, to, cookie=None):
        self.send_response(303)
        self.send_header("Location", to)
        if cookie is not None:
            secure = auth.cookie_secure(self.headers.get("X-Forwarded-Proto"), self.client_address[0])
            self.send_header("Set-Cookie", auth.session_cookie(cookie, secure))
        self.end_headers()

    def do_GET(self):
        p = urllib.parse.unquote(self.path.split("?")[0])
        if p == "/login":
            return self.send(login_page(""))
        if p == "/logout":
            auth.logout(self.headers.get("Cookie"))
            return self.redirect("/login", cookie="")
        if p == "/healthz":
            return self.send("ok", "text/plain")
        if p.startswith("/static/"):
            return self.static(p[len("/static/"):])
        if not self.user():
            return self.redirect("/login")
        if p == "/":
            u = self.user()
            who = "" if u == "local" else f"<p style='font-size:13px;margin-top:10px'>Signed in as {html.escape(u)} · <a href='/logout'>Sign out</a></p>"
            return self.send(PAGE.replace("%RECENT%", recent()).replace("%BUDGET%", budget_html()).replace("%USER%", who))
        if p.startswith("/job/"):
            j = JOBS.get(p[5:], {"log": ["unknown job"], "done": True})
            return self.send(json.dumps(j), "application/json")
        if p.startswith("/view/"):
            f = pipeline.OUT / (Path(p[6:]).name + ".html")
            if f.exists():
                q = urllib.parse.quote(f.stem)
                page = f.read_text(encoding="utf-8")
                nav = f"<a href='/'>&larr; New pre-read</a><a href='/file/{q}.docx'>Download Word</a>"
                if "<nav class='nav nocopy'></nav>" in page:   # current design: links in the dark header
                    page = page.replace("<nav class='nav nocopy'></nav>", f"<nav class='nav nocopy'>{nav}</nav>", 1)
                    # served pages use the static logo instead of the embedded copy (smaller, cacheable)
                    page = re.sub(r'<img class=logo src="data:image/png;base64,[^"]*"', '<img class=logo src="/static/mesa-logo.png"', page, count=1)
                else:                                          # older saved pages
                    page = page.replace("<div class=wrap>", f"<div class=wrap><p style='margin:0 0 10px'>{nav}</p>", 1)
                return self.send(page)
        if p.startswith("/file/"):
            f = pipeline.OUT / Path(p[6:]).name
            if f.is_file() and f.suffix in (".docx", ".xlsx", ".json"):
                b = f.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(f.name))
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                return self.wfile.write(b)
        self.send("Not found", code=404)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if not 0 <= n <= 20000:
            if 20000 < n <= 2_000_000:          # drain so the client gets the 413 instead of a reset (Caddy caps bodies at 1 MB anyway)
                left = n
                while left > 0:
                    chunk = self.rfile.read(min(65536, left))
                    if not chunk:
                        break
                    left -= len(chunk)
            self.close_connection = True
            return self.send("Bad request", "text/plain", code=413 if n > 20000 else 400)
        form = dict(urllib.parse.parse_qsl(self.rfile.read(n).decode("utf-8", "replace")))
        if self.path == "/login":
            if auth.throttled(self.ip()):
                return self.send(login_page("<div class=err>Too many attempts. Try again in 15 minutes.</div>"), code=429)
            tok = auth.login(form.get("email"), form.get("password"), self.ip())
            if not tok:
                return self.send(login_page("<div class=err>Wrong email or password.</div>"), code=401)
            return self.redirect("/", cookie=tok)
        if self.path != "/run":
            return self.send("Not found", code=404)
        user = self.user()
        if not user:
            return self.send(json.dumps({"error": "Please sign in again."}), "application/json", code=401)
        origin = self.headers.get("Origin")
        if origin and urllib.parse.urlparse(origin).netloc != self.headers.get("Host"):
            return self.send(json.dumps({"error": "Bad origin"}), "application/json", code=403)
        form["user"] = user
        try:
            pipeline.normalise_url(form.get("url", ""))
        except ValueError as e:
            return self.send(json.dumps({"error": str(e)}), "application/json")
        if active_jobs() >= MAX_QUEUED:
            return self.send(json.dumps({"error": "Too many pre-reads queued; try again in a few minutes."}),
                             "application/json", code=429)
        prune_jobs()
        jid = uuid.uuid4().hex   # 128-bit, unguessable
        JOBS[jid] = {"log": [], "done": False, "name": None, "user": user}
        threading.Thread(target=worker, args=(jid, form), daemon=True).start()
        self.send(json.dumps({"id": jid}), "application/json")

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        cmd = sys.argv[1]
        if cmd == "adduser" and len(sys.argv) > 2:
            print(f"{sys.argv[2]}  password: {auth.add_user(sys.argv[2])}")
        elif cmd == "deluser" and len(sys.argv) > 2:
            auth.del_user(sys.argv[2]); print("removed", sys.argv[2])
        elif cmd == "users":
            print("\n".join(auth.list_users()) or "(no users: site runs without login, localhost only)")
        else:
            print("usage: server.py [adduser EMAIL | deluser EMAIL | users]")
        sys.exit(0)
    if HOST not in ("127.0.0.1", "localhost") and not auth.enabled():
        sys.exit("Refusing to listen on a public address without a login. Set APP_PASSWORD (or run: python server.py adduser you@mesaschool.co)")
    import bootstrap
    bootstrap.prepare()
    print(f"Mesa Pre-Read Generator on http://{HOST}:{PORT}  (login {'ON' if auth.enabled() else 'OFF, localhost only'})", flush=True)
    ThreadingHTTPServer((HOST, PORT), H).serve_forever()
