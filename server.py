"""Local web page for the pre-read generator.  Run start.bat, then open http://localhost:8770"""
import html, os, json, threading, time, traceback, urllib.parse, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import auth
import pipeline

PORT = int(os.environ.get("PORT", "8770"))
HOST = os.environ.get("HOST", "127.0.0.1")
JOBS = {}
LOCK = threading.Lock()   # one Claude run at a time (Max plan limits)

PAGE = """<!doctype html><meta charset=utf-8><title>Mesa Pre-Read Generator</title>
<style>
*{box-sizing:border-box} body{font:15px/1.55 'Segoe UI',system-ui,Arial;margin:0;background:#f5f6fa;color:#1d2433}
.wrap{max-width:900px;margin:0 auto;padding:26px 18px 60px}
.hero{background:linear-gradient(135deg,#2f4fd8,#5b3fd1);color:#fff;border-radius:14px;padding:22px 26px;margin-bottom:16px}
.hero h1{margin:0;font-size:26px} .hero p{margin:6px 0 0;opacity:.92}
.card{background:#fff;border:1px solid #e3e6ee;border-radius:12px;padding:20px 22px;margin:14px 0}
.card h2{margin:0 0 12px;font-size:17px}
label.l{display:block;font-weight:700;font-size:13px;color:#5b6478;margin:0 0 4px}
input,select{padding:10px 12px;border:1px solid #c9cfe0;border-radius:8px;font:15px 'Segoe UI',Arial;background:#fff}
.url{width:100%} .grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-top:14px}
.grid input,.grid select{width:100%}
.budget{display:flex;align-items:center;gap:14px;font-size:14px} .meter{flex:1;height:10px;background:#eef0f5;border-radius:6px;overflow:hidden}
.meter span{display:block;height:100%} .opt{margin-top:12px;font-size:14px;color:#5b6478}
button{margin-top:16px;padding:12px 22px;border-radius:9px;border:0;background:#2f4fd8;color:#fff;font:700 15px 'Segoe UI',Arial;cursor:pointer}
button:disabled{background:#9aa3c7;cursor:wait}
pre{background:#0f1730;color:#d7def5;padding:14px 16px;border-radius:10px;white-space:pre-wrap;min-height:46px;font:13px/1.6 Consolas,monospace;margin:0}
table{border-collapse:collapse;width:100%} td{border-top:1px solid #eef0f5;padding:9px 6px;font-size:14px} a{color:#2f4fd8;text-decoration:none;font-weight:600}
@media(max-width:700px){.grid{grid-template-columns:1fr 1fr}}
</style>
<div class=wrap>
<div class=hero><h1>Mesa Pre-Read Generator</h1><p>Paste a PoC's LinkedIn link and get a pre-read in 2-4 minutes.</p>%USER%</div>
<div class=card><form id=f>
<label class=l>LinkedIn profile link</label><input class=url name=url placeholder="https://www.linkedin.com/in/..." required>
<div class=grid>
<div><label class=l>KAM</label><select name=kam><option value="">Select</option><option>VJ</option><option>Vinay</option><option>Aditi</option><option>Firdose</option><option>Apoorva</option></select></div>
<div><label class=l>Pronoun</label><select name=pronoun><option value="">Select</option><option value="she">She</option><option value="he">He</option></select></div>
<div><label class=l>Call date</label><input type=date name=date></div>
<div><label class=l>Call time</label><input name=time placeholder="5:00 PM"></div>
</div>
<div class=opt><label><input type=checkbox name=alums checked> Find IIM / ISB / IIT / XLRI / FMS colleagues at the company (about $0.16 of Apify credit, once per company)</label><br>
<label><input type=checkbox name=refresh> Refresh company research (otherwise reused for 30 days, so every PoC at a company gets the same facts)</label></div>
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
</script>"""


LOGIN_PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Sign in · Mesa Pre-Reads</title>
<style>body{font:15px 'Segoe UI',system-ui,Arial;background:#f5f6fa;margin:0;display:grid;place-items:center;min-height:100vh;color:#1d2433}
.box{background:#fff;border:1px solid #e3e6ee;border-radius:14px;padding:28px 30px;width:340px;box-shadow:0 4px 20px rgba(20,30,60,.06)}
h1{font-size:20px;margin:0 0 4px} p{color:#5b6478;margin:0 0 18px;font-size:14px}
input{width:100%;box-sizing:border-box;padding:11px 12px;border:1px solid #c9cfe0;border-radius:8px;font-size:15px;margin-bottom:12px}
button{width:100%;padding:12px;border:0;border-radius:9px;background:#2f4fd8;color:#fff;font:700 15px 'Segoe UI',Arial;cursor:pointer}
.err{color:#a01818;font-size:13.5px;margin-bottom:10px}</style>
<form class=box method=post action=/login><h1>Mesa Pre-Read Generator</h1><p>Sign in with your team account.</p>%ERR%
<input name=email type=email placeholder="you@mesaschool.co" required autofocus><input name=password type=password placeholder="Password" required>
<button>Sign in</button></form>"""


def recent():
    files = sorted(pipeline.OUT.glob("*.html"), key=lambda p: p.stat().st_mtime, reverse=True)[:30]
    return "".join(f"<tr><td><a href='/view/{urllib.parse.quote(p.stem)}'>{html.escape(p.stem)}</a></td>"
                   f"<td><a href='/file/{urllib.parse.quote(p.stem)}.docx'>Word</a></td></tr>" for p in files) or "<tr><td>None yet</td></tr>"


def budget_html():
    u = pipeline.apify_usage()
    cfg = pipeline.settings()
    b = float(cfg["apify_monthly_budget_usd"])
    if not u:
        return "<div class=card><b>Apify budget:</b> could not read usage right now.</div>"
    pct = min(100, u["used"] / b * 100) if b else 0
    col = "#17733a" if pct < cfg["colleague_search_off_at"] * 100 else "#c77700" if pct < 100 else "#a01818"
    note = ("Colleague search is switched off automatically above "
            f"{cfg['colleague_search_off_at']:.0%}; new companies stop at 100%.")
    return (f"<div class=card><div class=budget><b>Apify this month</b><div class=meter><span style='width:{pct:.0f}%;background:{col}'></span></div>"
            f"<b style='color:{col}'>${u['used']:.2f} / ${b:g}</b></div>"
            f"<div style='color:#5b6478;font-size:12.5px;margin-top:6px'>{note} Resets {html.escape(u['cycle_end'] or '')}.</div></div>")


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


class H(BaseHTTPRequestHandler):
    def send(self, body, ctype="text/html; charset=utf-8", code=200):
        b = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def ip(self):
        return (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()

    def user(self):
        if not auth.enabled():
            return "local"
        return auth.user_for(self.headers.get("Cookie"))

    def redirect(self, to, cookie=None):
        self.send_response(303)
        self.send_header("Location", to)
        if cookie is not None:
            secure = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
            self.send_header("Set-Cookie", f"prs={cookie}; Path=/; HttpOnly; SameSite=Lax; Max-Age={auth.SESSION_HOURS * 3600 if cookie else 0}{secure}")
        self.end_headers()

    def do_GET(self):
        p = urllib.parse.unquote(self.path.split("?")[0])
        if p == "/login":
            return self.send(LOGIN_PAGE.replace("%ERR%", ""))
        if p == "/logout":
            auth.logout(self.headers.get("Cookie"))
            return self.redirect("/login", cookie="")
        if p == "/healthz":
            return self.send("ok", "text/plain")
        if not self.user():
            return self.redirect("/login")
        if p == "/":
            u = self.user()
            who = "" if u == "local" else f"<p style='font-size:13px;margin-top:10px'>Signed in as {html.escape(u)} · <a href='/logout' style='color:#fff'>Sign out</a></p>"
            return self.send(PAGE.replace("%RECENT%", recent()).replace("%BUDGET%", budget_html()).replace("%USER%", who))
        if p.startswith("/job/"):
            j = JOBS.get(p[5:], {"log": ["unknown job"], "done": True})
            return self.send(json.dumps(j), "application/json")
        if p.startswith("/view/"):
            f = pipeline.OUT / (Path(p[6:]).name + ".html")
            if f.exists():
                back = ("<p style='margin:0 0 10px'><a href='/'>&larr; New pre-read</a> &nbsp;·&nbsp; "
                        "<a href='/file/%s.docx'>Download Word</a></p>" % urllib.parse.quote(f.stem))
                return self.send(f.read_text(encoding="utf-8").replace("<div class=wrap>", "<div class=wrap>" + back, 1))
        if p.startswith("/file/"):
            f = pipeline.OUT / Path(p[6:]).name
            if f.exists() and f.suffix in (".docx", ".xlsx", ".json"):
                return self.send(f.read_bytes(), "application/octet-stream")
        self.send("Not found", code=404)

    def do_POST(self):
        n = min(int(self.headers.get("Content-Length", 0)), 20000)
        form = dict(urllib.parse.parse_qsl(self.rfile.read(n).decode()))
        if self.path == "/login":
            if auth.throttled(self.ip()):
                return self.send(LOGIN_PAGE.replace("%ERR%", "<div class=err>Too many attempts. Try again in 15 minutes.</div>"), code=429)
            tok = auth.login(form.get("email"), form.get("password"), self.ip())
            if not tok:
                return self.send(LOGIN_PAGE.replace("%ERR%", "<div class=err>Wrong email or password.</div>"), code=401)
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
        jid = uuid.uuid4().hex[:12]
        JOBS[jid] = {"log": [], "done": False, "name": None}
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
        sys.exit("Refusing to listen on a public address without users. Run: python server.py adduser you@mesaschool.co")
    print(f"Mesa Pre-Read Generator on http://{HOST}:{PORT}  (login {'ON' if auth.enabled() else 'OFF, localhost only'})")
    ThreadingHTTPServer((HOST, PORT), H).serve_forever()
