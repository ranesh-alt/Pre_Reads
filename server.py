"""Local web page for the pre-read generator.  Run start.bat, then open http://localhost:8770"""
import html, json, threading, time, traceback, urllib.parse, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pipeline

PORT = 8770
JOBS = {}
LOCK = threading.Lock()   # one Claude run at a time (Max plan limits)

PAGE = """<!doctype html><meta charset=utf-8><title>Mesa Pre-Read Generator</title>
<style>body{font:15px/1.5 Segoe UI,Arial;max-width:900px;margin:30px auto;padding:0 16px;color:#222}
input,select{padding:8px;border:1px solid #bbc;border-radius:6px;font-size:14px}
.url{width:100%;box-sizing:border-box} .row{display:flex;gap:10px;margin:10px 0;flex-wrap:wrap}
button{padding:10px 18px;border-radius:6px;border:0;background:#2f4fd8;color:#fff;font-size:15px;cursor:pointer}
button:disabled{background:#99a} pre{background:#f4f5f8;padding:12px;border-radius:6px;white-space:pre-wrap;min-height:40px}
table{border-collapse:collapse;width:100%} td{border-bottom:1px solid #eee;padding:6px} a{color:#2f4fd8}</style>
<h1>Mesa Pre-Read Generator</h1>
<p>Paste the PoC's LinkedIn link. Takes 4-8 minutes. Uses Apify (about $0.03-0.20 per pre-read from the free $5/month) and Claude Code on the Max plan.</p>
<form id=f><input class=url name=url placeholder="https://www.linkedin.com/in/..." required>
<div class=row><select name=kam><option value="">KAM</option><option>VJ</option><option>Vinay</option><option>Aditi</option><option>Firdose</option><option>Apoorva</option></select>
<select name=pronoun title="Pronoun used in the write-up"><option value="">Pronoun</option><option value="she">She</option><option value="he">He</option></select>
<input type=date name=date title="Call date"><input name=time placeholder="Call time e.g. 5:00 PM" size=16>
<label><input type=checkbox name=alums checked> Search premium-school colleagues (+$0.16)</label></div>
<button id=go>Generate pre-read</button></form>
<pre id=log>Ready.</pre>
<h2>Recent pre-reads</h2><table>%RECENT%</table>
<script>
f.onsubmit=async e=>{e.preventDefault();go.disabled=true;log.textContent='Starting...';
 const r=await fetch('/run',{method:'POST',body:new URLSearchParams(new FormData(f))});const j=await r.json();
 if(j.error){log.textContent=j.error;go.disabled=false;return}
 const t=setInterval(async()=>{const s=await (await fetch('/job/'+j.id)).json();log.textContent=s.log.join('\\n');
  if(s.done){clearInterval(t);go.disabled=false;if(s.name)location.href='/view/'+encodeURIComponent(s.name)}},3000)}
</script>"""


def recent():
    files = sorted(pipeline.OUT.glob("*.html"), key=lambda p: p.stat().st_mtime, reverse=True)[:30]
    return "".join(f"<tr><td><a href='/view/{urllib.parse.quote(p.stem)}'>{html.escape(p.stem)}</a></td>"
                   f"<td><a href='/file/{urllib.parse.quote(p.stem)}.docx'>Word</a></td></tr>" for p in files) or "<tr><td>None yet</td></tr>"


def worker(jid, form):
    job = JOBS[jid]
    log = lambda m: job["log"].append(f"[{time.strftime('%H:%M:%S')}] {m}")
    try:
        if not LOCK.acquire(blocking=False):
            log("Another pre-read is running; waiting for it to finish...")
            LOCK.acquire()
        try:
            name, _, _ = pipeline.generate(form.get("url", ""), form.get("kam", ""), form.get("date", ""),
                                           form.get("time", ""), form.get("alums") == "on", log, form.get("pronoun", ""))
            job["name"] = name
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

    def do_GET(self):
        p = urllib.parse.unquote(self.path)
        if p == "/":
            return self.send(PAGE.replace("%RECENT%", recent()))
        if p.startswith("/job/"):
            j = JOBS.get(p[5:], {"log": ["unknown job"], "done": True})
            return self.send(json.dumps(j), "application/json")
        if p.startswith("/view/"):
            f = pipeline.OUT / (Path(p[6:]).name + ".html")
            if f.exists():
                back = "<p><a href='/'>&larr; New pre-read</a> · <a href='/file/%s.docx'>Download Word</a></p>" % urllib.parse.quote(f.stem)
                return self.send(back + f.read_text(encoding="utf-8"))
        if p.startswith("/file/"):
            f = pipeline.OUT / Path(p[6:]).name
            if f.exists() and f.suffix in (".docx", ".xlsx", ".json"):
                return self.send(f.read_bytes(), "application/octet-stream")
        self.send("Not found", code=404)

    def do_POST(self):
        if self.path != "/run":
            return self.send("Not found", code=404)
        n = int(self.headers.get("Content-Length", 0))
        form = dict(urllib.parse.parse_qsl(self.rfile.read(n).decode()))
        try:
            pipeline.normalise_url(form.get("url", ""))
        except ValueError as e:
            return self.send(json.dumps({"error": str(e)}), "application/json")
        jid = uuid.uuid4().hex[:8]
        JOBS[jid] = {"log": [], "done": False, "name": None}
        threading.Thread(target=worker, args=(jid, form), daemon=True).start()
        self.send(json.dumps({"id": jid}), "application/json")

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"Mesa Pre-Read Generator on http://localhost:{PORT}  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
