"""Mesa PoC pre-read generator.

  LinkedIn URL --> Apify (profile, posts, premium-school colleagues)
               --> Claude Code on the Max plan (web research + writing, no API key)
               --> 28-column row + Final Pre-Read + Summary (.json, .docx, .xlsx row, .html)

CLI:  .venv\\Scripts\\python pipeline.py <linkedin-url> --kam VJ --date "2026-12-23" --time "5:00 PM"
"""
import argparse, datetime as dt, hashlib, json, os, re, shutil, subprocess, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
KB = HERE / "knowledge"
CACHE = HERE / "cache"
OUT = HERE / "output"
WORK = HERE / "work"
TOKEN_FILE = Path(r"C:\Users\Admin\secrets\apify_token.txt")

COLS = ["chat_week", "chat_date", "chat_time", "kam", "company", "poc_name", "poc_profile",
        "sector", "domain", "funding", "revenue", "founders", "team_pedigree",
        "rapport_points", "linkedin_behavior",
        "alum_brands", "alum_role_families", "alum_backgrounds",
        "bsl",
        "ai_partners", "ai_roles", "ai_tools",
        "functional_curriculum", "relevant_students",
        "final_preread", "blank_1", "blank_2", "summary"]
GROUP_ROW = ["", "", "Basic Details", "", "", "", "", "Company Relevancy", "", "", "", "", "",
             "Stakeholder Management", "", "Alum Backwards (Big Brands)", "", "", "Competitor Backwards (BSL)",
             "AI-First Pitch", "", "", "Functional Curriculum ", "Relevant Students", "Final Pre-Read", "", "", "Summary"]
HEADER_ROW = ["Chat Week", "Chat Date", "Chat Time", "Mesa POC", "Company Name", "POC Name",
              "POC Designation & Previous Designation", "Sector", "Domain", "Funding", "Revenue",
              "Founder Names & Background", "Team Pedigree", "Profile (common / unique)", "Linkedin post behavior",
              "Alum Brands Name", "Role Families", "Alum Backgrounds", "Company Name", "AI Hiring partners",
              "AI Roles", "AI tools & skills", "", "Profile (Name & reasoning)", "", "", "", ""]
LLM_KEYS = ["company", "poc_profile", "sector", "domain", "funding", "revenue", "founders", "team_pedigree",
            "rapport_points", "linkedin_behavior", "bsl", "pitch_track", "functional_curriculum",
            "relevant_students", "final_preread", "summary"]

PREMIUM_SCHOOLS = [
    "Indian School of Business",
    "Indian Institute of Management, Ahmedabad", "Indian Institute of Management Bangalore",
    "Indian Institute of Management Calcutta", "Indian Institute of Management Lucknow",
    "Indian Institute of Management Kozhikode", "Indian Institute of Management Indore",
    "Indian Institute of Management Mumbai", "XLRI - Xavier School of Management",
    "Faculty of Management Studies, University of Delhi",
    "Indian Institute of Technology, Bombay", "Indian Institute of Technology, Delhi",
    "Indian Institute of Technology, Madras", "Indian Institute of Technology, Kanpur",
    "Indian Institute of Technology, Kharagpur", "Mesa School of Business",
]
PREMIUM_PAT = re.compile(r"Indian School of Business|\bISB\b|Indian Institute of Management|\bIIM\b|NITIE|"
                         r"XLRI|Faculty of Management Studies|\bFMS\b|Indian Institute of Technology|\bIIT\b|"
                         r"Mesa School", re.I)


def log_default(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ----------------------------------------------------------------- Apify
def apify(actor, inp, ttl_days, log, timeout=300):
    CACHE.mkdir(exist_ok=True)
    key = hashlib.sha1((actor + json.dumps(inp, sort_keys=True)).encode()).hexdigest()[:16]
    f = CACHE / f"{actor.split('~')[-1]}_{key}.json"
    if f.exists() and time.time() - f.stat().st_mtime < ttl_days * 86400:
        log(f"  {actor.split('~')[-1]}: cached")
        return json.loads(f.read_text(encoding="utf-8"))
    tok = TOKEN_FILE.read_text().strip()
    url = f"https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items?timeout={timeout}"
    req = urllib.request.Request(url, data=json.dumps(inp).encode(),
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    t = time.time()
    data = json.load(urllib.request.urlopen(req, timeout=timeout + 30))
    log(f"  {actor.split('~')[-1]}: {len(data)} items in {time.time() - t:.0f}s")
    f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def _date(d):
    return (d or {}).get("text") or ""


def compact_profile(p):
    exp = []
    for e in p.get("experience") or []:
        exp.append({k: v for k, v in {
            "title": e.get("position"), "company": e.get("companyName"),
            "company_linkedin": e.get("companyLinkedinUrl"),
            "type": e.get("employmentType"), "start": _date(e.get("startDate")), "end": _date(e.get("endDate")),
            "duration": e.get("duration"), "location": e.get("location"),
            "description": (e.get("description") or "")[:600]}.items() if v})
    edu = []
    for e in p.get("education") or []:
        edu.append({k: v for k, v in {
            "school": e.get("schoolName"), "degree": e.get("degree"), "field": e.get("fieldOfStudy"),
            "period": e.get("period"), "notes": ((e.get("insights") or "") + " " + (e.get("description") or "")).strip()[:500]
        }.items() if v})
    extras = {}
    for k in ("honorsAndAwards", "certifications", "volunteering", "projects", "languages"):
        v = p.get(k)
        if v:
            extras[k] = [{kk: vv for kk, vv in (x.items() if isinstance(x, dict) else [("v", x)])
                          if isinstance(vv, (str, int)) and vv and kk not in ("id",)} for x in v][:8]
    loc = (p.get("location") or {}).get("linkedinText")
    return {
        "name": f"{p.get('firstName', '')} {p.get('lastName', '')}".strip(),
        "linkedin": p.get("linkedinUrl"), "headline": p.get("headline"), "pronoun": p.get("pronoun"),
        "location": loc, "followers": p.get("followerCount"), "connections": p.get("connectionsCount"),
        "about": (p.get("about") or "")[:1500], "experience": exp, "education": edu, "extras": extras,
        "computed_yoe_hint": yoe_hint(p.get("experience") or []),
    }


MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def yoe_hint(exps):
    starts = []
    for e in exps:
        if re.search(r"intern|volunt|student|trainee", f"{e.get('employmentType')} {e.get('position')}", re.I):
            continue
        sd = e.get("startDate") or {}
        if sd.get("year"):
            starts.append(dt.date(int(sd["year"]), MONTHS.get(sd.get("month") or "Jan", 1), 1))
    if not starts:
        return None
    first = min(starts)
    yrs = (dt.date.today() - first).days / 365.25
    return f"first non-intern role started {first:%b %Y}; ~{yrs:.1f} years ago (overlapping roles/gaps not removed)"


def compact_posts(posts, poc_id):
    out = []
    for x in posts:
        a = x.get("author") or {}
        own = a.get("publicIdentifier") == poc_id or a.get("id") and a.get("id") == (x.get("query") or {}).get("profileId")
        out.append({"date": (x.get("postedAt") or {}).get("date", "")[:10], "url": x.get("linkedinUrl"),
                    "type": x.get("type"), "author": a.get("name"), "own_post": bool(own),
                    "reposted_header": (x.get("header") or {}).get("text") if isinstance(x.get("header"), dict) else None,
                    "reactions": (x.get("engagement") or {}).get("likes"),
                    "comments": (x.get("engagement") or {}).get("comments"),
                    "text": (x.get("content") or "")[:1500]})
    return out


def compact_colleagues(items, poc_url):
    res = []
    for x in items:
        edu = [e.get("schoolName") or "" for e in (x.get("education") or [])]
        prem = [s for s in edu if PREMIUM_PAT.search(s)]
        cur = (x.get("currentPosition") or x.get("currentPositions") or [{}])
        cur = cur[0] if cur else {}
        title = cur.get("position") or cur.get("title") or x.get("headline")
        url = x.get("linkedinUrl") or ""
        res.append({"name": f"{x.get('firstName', '')} {x.get('lastName', '')}".strip(), "title": title,
                    "premium_schools": prem, "all_schools": edu, "url": url})
    verified = [r for r in res if r["premium_schools"]]
    return {"matched_by_search": len(res), "with_verified_premium_school": verified,
            "note": "Search was filtered by premium schools; only people whose education list shows the school are verified."}


# ----------------------------------------------------------------- knowledge + prompt
def kb(name):
    f = KB / name
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []


def student_card(s, exclude_company=""):
    c = {k: s[k] for k in ("name", "yoe", "track", "college", "degree", "functions", "sectors", "highlight",
                           "best_fit_sector", "best_fit_function") if s.get(k)}
    if s.get("summary"):
        c["summary"] = s["summary"][:900]
    for k in ("past_writeups", "writeups"):
        if s.get(k):
            c["past_writeups"] = s[k]
    pt = [x for x in s.get("pitched_to", []) if not (exclude_company and x.lower().startswith(exclude_company))]
    if pt:
        c["pitched_to_before"] = pt
    return c


def knowledge_text(exclude_company="", exclude_poc=""):
    xc, xp = exclude_company.strip().lower(), exclude_poc.strip().lower()
    std = kb("standard_blocks.json")
    bsl = kb("bsl.json") + [x for x in kb("extra_bsl.json") if "delete me" not in x.get("sector", "")]
    students = kb("students.json") + [x for x in kb("extra_students.json") if "delete me" not in x.get("name", "")]
    cur = kb("curriculum.json")
    ex = kb("examples.json")
    parts = ["## Mesa knowledge base", "### Alum brands (standard text)\n" + std.get("alum_brands", ""),
             "### Named alums at brands\n" + std.get("alum_role_families", ""),
             "### Alum career switches\n" + std.get("alum_backgrounds", ""),
             "### AI placements pitch\n" + std.get("ai_partners", ""),
             "### Named AI placements\n" + std.get("ai_roles", ""),
             "### AI tools & skills\n" + std.get("ai_tools", ""),
             "### BSL companies by sector (copy the matching entry exactly)\n" + json.dumps(
                 [{"sector": b["sector"], "bsl_text": b["bsl_text"]} for b in bsl], ensure_ascii=False, indent=0),
             "### Functional curriculum variants (with the PoCs they were used for)\n" + json.dumps(cur, ensure_ascii=False, indent=0),
             "### Current student roster (recommend ONLY these students)\n" + "\n".join(
                 json.dumps(student_card(st_, xc), ensure_ascii=False) for st_ in students)]
    exs = []
    for e in ex:
        if (xp and e.get("poc_name", "").strip().lower() == xp) or (xc and e.get("company", "").strip().lower() == xc):
            continue
        keep = {k: e[k] for k in ["company", "poc_name", "poc_profile", "sector", "domain", "funding", "revenue",
                                  "founders", "team_pedigree", "rapport_points", "linkedin_behavior", "bsl",
                                  "functional_curriculum", "relevant_students", "final_preread", "summary"] if k in e}
        exs.append(keep)
    parts.append("## Three finished pre-reads written by Mesa (match this style)\n" + json.dumps(exs, ensure_ascii=False, indent=1))
    return "\n\n".join(parts)


def output_schema():
    props = {k: {"type": "string"} for k in LLM_KEYS}
    props["pitch_track"] = {"type": "string", "enum": ["functional", "ai"]}
    for k in ("gaps", "checks", "sources"):
        props[k] = {"type": "array", "items": {"type": "string"}}
    return {"type": "object", "properties": props, "required": LLM_KEYS + ["gaps", "checks", "sources"]}


def build_prompt(bundle, exclude_company="", exclude_poc=""):
    guide = (HERE / "writing_guide.md").read_text(encoding="utf-8")
    return "\n\n".join([
        guide,
        knowledge_text(exclude_company, exclude_poc),
        f"## Today\n{dt.date.today():%d %b %Y}",
        "## Data collected for THIS PoC (LinkedIn via Apify)\n" + json.dumps(bundle, ensure_ascii=False, indent=1),
        "## Task\nResearch the company on the web, then return the JSON object with every key filled as described. "
        "Return only the structured output."])


def find_claude():
    p = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet/Packages/Anthropic.ClaudeCode_Microsoft.Winget.Source_8wekyb3d8bbwe/claude.exe"
    return str(p) if p.exists() else (shutil.which("claude.exe") or shutil.which("claude") or "claude")


def run_claude(prompt, log, timeout=1200):
    WORK.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    cmd = [find_claude(), "-p", "--output-format", "json", "--no-session-persistence",
           "--allowedTools", "WebSearch", "WebFetch", "--disallowedTools", "Bash", "Edit", "Write",
           "--json-schema", json.dumps(output_schema())]
    log("Claude: researching the company and writing (3-8 min)...")
    t = time.time()
    r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                       cwd=WORK, env=env, timeout=timeout)
    if r.returncode != 0 and not r.stdout.strip():
        raise RuntimeError("Claude Code failed: " + (r.stderr or "")[-800:])
    d = json.loads(r.stdout)
    if d.get("is_error"):
        raise RuntimeError("Claude Code error: " + str(d.get("result"))[:800])
    out = d.get("structured_output")
    if not out:
        m = re.search(r"\{.*\}", d.get("result") or "", re.S)
        out = json.loads(m.group(0)) if m else None
    if not out:
        raise RuntimeError("Claude returned no structured output")
    n_search = sum(int(m.get("webSearchRequests") or 0) for m in (d.get("modelUsage") or {}).values())
    log(f"Claude: done in {time.time() - t:.0f}s ({n_search} web searches, {d.get('num_turns', '?')} turns)")
    return out


# ----------------------------------------------------------------- assembly + checks
def fmt_time(s):
    s = (s or "").strip()
    for f in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I %p", "%I:%M%p", "%I%p"):
        try:
            return dt.datetime.strptime(s.upper().replace("PM PM", "PM"), f).strftime("%I:%M %p").lstrip("0")
        except ValueError:
            pass
    return s


def parse_date(s):
    s = (s or "").strip()
    for f in ("%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%d/%m/%Y", "%d %B", "%d %b"):
        try:
            d = dt.datetime.strptime(s, f).date()
            return d.replace(year=dt.date.today().year) if "%Y" not in f else d
        except ValueError:
            pass
    return None


def fmt_day(d):
    return f"{d.day} {d:%B}"


def quality_checks(row, out):
    issues = []
    for k in COLS:
        if k.startswith("blank"):
            continue
        if not str(row.get(k, "")).strip():
            issues.append(f"Empty column: {k}")
    labels = ["PoC Summary:", "Company:", "Rapport Build:", "Mesa Outcomes:", "BSL Competitors:"]
    for l in labels:
        if l not in row["summary"]:
            issues.append(f"Summary missing line '{l}'")
    if "Functional Curriculum:" not in row["summary"] and "AI-First:" not in row["summary"]:
        issues.append("Summary missing Functional Curriculum / AI-First line")
    for h in ["Why is this relevant?", "What can we discuss during the call?", "Background:", "Alums:",
              "Competitor:", "Relevant students"]:
        if h not in row["final_preread"]:
            issues.append(f"Final pre-read missing section '{h}'")
    names = {s["name"].lower() for s in kb("students.json") + kb("extra_students.json")}
    for m in re.findall(r"^\s*\d[\.\)]\s*([A-Z][A-Za-z\.']+(?:\s[A-Z][A-Za-z\.']+){0,3})\s*\(", row["relevant_students"], re.M):
        if m.lower() not in names:
            issues.append(f"Student '{m}' is not in the knowledge base - check")
    if "₹" in row["funding"] + row["founders"] and "$" in row["funding"] + row["founders"]:
        issues.append("Funding appears in both $ and ₹ - confirm they agree")
    return issues


def assemble(basics, out):
    std = kb("standard_blocks.json")
    row = {k: "" for k in COLS}
    row.update(basics)
    for k in ("alum_brands", "alum_role_families", "alum_backgrounds", "ai_partners", "ai_roles", "ai_tools"):
        row[k] = std.get(k, "")
    for k in LLM_KEYS:
        if k in row and k != "company":
            row[k] = out.get(k, "")
    row["company"] = out.get("company") or basics.get("company", "")
    return row


# ----------------------------------------------------------------- outputs
def slugify(s):
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")[:60]


def write_docx(path, row, meta):
    from docx import Document
    from docx.shared import Pt, Cm
    d = Document()
    d.styles["Normal"].font.name = "Calibri"
    d.styles["Normal"].font.size = Pt(10.5)
    for s in d.sections:
        s.left_margin = s.right_margin = Cm(2)
    d.add_heading(f"Pre-Read: {row['poc_name']} ({row['company']})", 0)
    d.add_paragraph(f"KAM: {row['kam']}   |   Call: {row['chat_date']}, {row['chat_time']}   |   Generated {meta['generated']}").runs[0].italic = True

    def block(title, text):
        d.add_heading(title, 1)
        for para in text.split("\n"):
            if para.strip():
                p = d.add_paragraph()
                m = re.match(r"^([A-Za-z' &\-]{2,40}:)(.*)$", para)
                if m and title in ("Summary", "Final Pre-Read"):
                    p.add_run(m.group(1)).bold = True
                    p.add_run(m.group(2))
                elif para.strip() in ("Why is this relevant?", "What can we discuss during the call?", "Relevant students:"):
                    p.add_run(para).bold = True
                else:
                    p.add_run(para)

    block("Summary", row["summary"])
    block("Final Pre-Read", row["final_preread"])
    if meta.get("gaps") or meta.get("checks") or meta.get("qa"):
        d.add_heading("Check before the call", 1)
        for g in meta.get("gaps", []):
            d.add_paragraph("Gap: " + g, style="List Bullet")
        for g in meta.get("checks", []) + meta.get("qa", []):
            d.add_paragraph("Check: " + g, style="List Bullet")
    d.add_heading("Research columns", 1)
    t = d.add_table(rows=0, cols=2)
    t.style = "Table Grid"
    for k, h in zip(COLS, HEADER_ROW):
        if k.startswith("blank") or k in ("final_preread", "summary"):
            continue
        c = t.add_row().cells
        c[0].text = h or k.replace("_", " ").title()
        c[1].text = str(row[k])
        c[0].width, c[1].width = Cm(4), Cm(13)
    if meta.get("sources"):
        d.add_heading("Sources", 1)
        for s in meta["sources"]:
            d.add_paragraph(s, style="List Bullet")
    d.save(path)


def append_xlsx(path, row):
    import openpyxl
    from openpyxl.styles import Alignment, Font
    if path.exists():
        wb = openpyxl.load_workbook(path)
        ws = wb.active
    else:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Pre Reads"
        ws.append(GROUP_ROW)
        ws.append(HEADER_ROW)
        for c in ws[1] + ws[2]:
            c.font = Font(bold=True)
    ws.append([row[k] for k in COLS])
    for c in ws[ws.max_row]:
        c.alignment = Alignment(wrap_text=True, vertical="top")
    wb.save(path)


def write_html(path, row, meta):
    import html as H
    esc = lambda s: H.escape(str(s)).replace("\n", "<br>")
    cells = "".join(f"<td>{esc(row[k])}</td>" for k in COLS)
    research = "".join(f"<tr><th>{esc(h or k)}</th><td>{esc(row[k])}</td></tr>"
                       for k, h in zip(COLS, HEADER_ROW) if not k.startswith("blank") and k not in ("final_preread", "summary"))
    warn = "".join(f"<li>Gap: {esc(g)}</li>" for g in meta.get("gaps", [])) + \
           "".join(f"<li>Check: {esc(g)}</li>" for g in meta.get("checks", []) + meta.get("qa", []))
    src = "".join(f"<li><a href='{H.escape(s)}' target=_blank>{esc(s)}</a></li>" for s in meta.get("sources", []))
    path.write_text(f"""<!doctype html><meta charset=utf-8><title>Pre-Read: {esc(row['poc_name'])}</title>
<style>body{{font:15px/1.5 Segoe UI,Arial;max-width:960px;margin:24px auto;padding:0 16px;color:#222}}
.box{{background:#f6f7fb;border:1px solid #dde;border-radius:8px;padding:14px 18px;margin:12px 0}}
.warn{{background:#fff7e6;border-color:#f0c36d}} table{{border-collapse:collapse;width:100%}}
th,td{{border:1px solid #ddd;padding:6px 8px;vertical-align:top;text-align:left;font-size:13px}} th{{width:22%;background:#fafafa}}
button{{padding:8px 14px;margin:4px 6px 4px 0;border-radius:6px;border:1px solid #889;background:#fff;cursor:pointer}}
#row{{position:absolute;left:-99999px}}</style>
<h1>{esc(row['poc_name'])} · {esc(row['company'])}</h1>
<p><i>KAM {esc(row['kam'])} · Call {esc(row['chat_date'])}, {esc(row['chat_time'])} · generated {esc(meta['generated'])}</i></p>
<button onclick="copyRow()">Copy row for Google Sheets</button>
<button onclick="copyText('fin')">Copy Final Pre-Read</button><button onclick="copyText('sum')">Copy Summary</button>
<span id=msg></span>
{f"<div class='box warn'><b>Check before the call</b><ul>{warn}</ul></div>" if warn else ""}
<h2>Summary</h2><div class=box id=sum>{esc(row['summary'])}</div>
<h2>Final Pre-Read</h2><div class=box id=fin>{esc(row['final_preread'])}</div>
<h2>Research columns</h2><table>{research}</table>
<h2>Sources</h2><ul>{src}</ul>
<table id=row><tr>{cells}</tr></table>
<script>
function flash(t){{document.getElementById('msg').textContent=t;setTimeout(()=>msg.textContent='',2500)}}
function copyRow(){{const h=document.getElementById('row').outerHTML;
 navigator.clipboard.write([new ClipboardItem({{'text/html':new Blob([h],{{type:'text/html'}}),'text/plain':new Blob([document.getElementById('row').innerText],{{type:'text/plain'}})}})]).then(()=>flash('Row copied: click column A of an empty row in the Pre Reads tab and paste'))}}
function copyText(id){{navigator.clipboard.writeText(document.getElementById(id).innerText).then(()=>flash('Copied'))}}
</script>""", encoding="utf-8")


# ----------------------------------------------------------------- main entry
def normalise_url(u):
    u = u.strip()
    m = re.search(r"linkedin\.com/in/([^/?#]+)", u)
    if not m:
        raise ValueError("Paste a LinkedIn profile link like https://www.linkedin.com/in/<name>/")
    return f"https://www.linkedin.com/in/{m.group(1)}/", m.group(1)


def generate(url, kam="", chat_date="", chat_time="", alum_search=True, log=log_default, pronoun=""):
    url, slug_id = normalise_url(url)
    t0 = time.time()
    log("Apify: fetching LinkedIn profile and posts...")
    prof_raw = apify("harvestapi~linkedin-profile-scraper",
                     {"profileScraperMode": "Profile details no email ($4 per 1k)", "queries": [url]}, 14, log)
    if not prof_raw or not prof_raw[0].get("firstName"):
        raise RuntimeError("Apify could not read that profile (private, wrong link, or out of credit).")
    prof = compact_profile(prof_raw[0])
    posts = compact_posts(apify("harvestapi~linkedin-profile-posts", {"targetUrls": [url], "maxPosts": 10}, 7, log), slug_id)
    cur = next((e for e in prof["experience"] if not e.get("end") or e.get("end") == "Present"), prof["experience"][0] if prof["experience"] else {})
    colleagues = {"skipped": True}
    if alum_search and cur.get("company_linkedin"):
        log(f"Apify: searching premium-school colleagues at {cur.get('company')}...")
        try:
            items = apify("harvestapi~linkedin-profile-search",
                          {"profileScraperMode": "Full", "currentCompanies": [cur["company_linkedin"]],
                           "schools": PREMIUM_SCHOOLS, "maxItems": 15, "takePages": 1}, 30, log, timeout=400)
            colleagues = compact_colleagues(items, url)
        except Exception as e:
            log(f"  colleague search failed: {e}")
            colleagues = {"skipped": True, "error": str(e)[:200]}

    cd = parse_date(chat_date) if chat_date else None
    basics = {"chat_week": fmt_day(cd - dt.timedelta(days=cd.weekday())) if cd else "",
              "chat_date": fmt_day(cd) if cd else (chat_date or ""), "chat_time": fmt_time(chat_time),
              "kam": kam, "company": cur.get("company", ""), "poc_name": prof["name"]}
    pron = {"she": "she/her", "he": "he/him"}.get((pronoun or "").strip().lower(), "")
    if pron:
        prof["pronoun"] = pron
    bundle = {"pronoun_to_use": pron or "not given - use the name", "poc_linkedin_url": url, "kam": kam, "call": f"{basics['chat_date']} {basics['chat_time']}".strip(),
              "profile": prof, "recent_posts": posts, "premium_school_colleagues": colleagues}
    prompt = build_prompt(bundle, basics["company"], prof["name"])
    out = run_claude(prompt, log)
    row = assemble(basics, out)
    qa = quality_checks(row, out)
    meta = {"generated": dt.datetime.now().strftime("%d %b %Y %H:%M"), "linkedin": url,
            "gaps": out.get("gaps", []), "checks": out.get("checks", []), "sources": out.get("sources", []),
            "qa": qa, "pitch_track": out.get("pitch_track"), "seconds": round(time.time() - t0)}
    OUT.mkdir(exist_ok=True)
    name = f"{dt.date.today():%Y-%m-%d}_{slugify(row['company'])}_{slugify(row['poc_name'])}"
    (OUT / f"{name}.json").write_text(json.dumps({"row": row, "meta": meta, "bundle": bundle}, ensure_ascii=False, indent=1), encoding="utf-8")
    write_docx(OUT / f"{name}.docx", row, meta)
    write_html(OUT / f"{name}.html", row, meta)
    try:
        append_xlsx(OUT / "Pre-Reads (auto).xlsx", row)
    except PermissionError:
        log("Pre-Reads (auto).xlsx is open in Excel - row not appended (close it and regenerate, or copy from the page)")
    log(f"Done in {meta['seconds']}s -> {name}  ({len(meta['gaps'])} gaps, {len(qa) + len(meta['checks'])} checks)")
    return name, row, meta


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--kam", default="")
    ap.add_argument("--date", default="", help="call date, e.g. 2026-12-23 or '23 December'")
    ap.add_argument("--time", default="", help="call time, e.g. '5:00 PM' or 17:00")
    ap.add_argument("--pronoun", default="", choices=["", "she", "he"])
    ap.add_argument("--no-alum-search", action="store_true", help="skip the $0.16 colleague search")
    a = ap.parse_args()
    name, row, meta = generate(a.url, a.kam, a.date, a.time, not a.no_alum_search, pronoun=a.pronoun)
    print(str(OUT / f"{name}.docx"))
