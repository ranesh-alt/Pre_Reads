"""Mesa PoC pre-read generator.

  LinkedIn URL --> Apify (profile, posts, premium-school colleagues)
               --> Claude Code on the Max plan (web research + writing, no API key)
               --> 28-column row + Final Pre-Read + Summary (.json, .docx, .xlsx row, .html)

CLI:  .venv\\Scripts\\python pipeline.py <linkedin-url> --kam VJ --date "2026-12-23" --time "5:00 PM"
"""
import argparse, collections, datetime as dt, hashlib, json, math, os, re, shutil, subprocess, sys, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

import verify
import facts  # [facts.py hook] deterministic YOE / post age / funding + QA checks

HERE = Path(__file__).parent
KB = HERE / "knowledge"
CACHE = HERE / "cache"
OUT = HERE / "output"
WORK = HERE / "work"
TOKEN_FILE = Path(os.environ.get("APIFY_TOKEN_FILE", r"C:\Users\Admin\secrets\apify_token.txt"))
SETTINGS_FILE = HERE / "settings.json"
DEFAULT_SETTINGS = {"apify_monthly_budget_usd": 25.0,   # hard stop for NEW companies (total plan budget is $30)
                    "colleague_search_off_at": 0.8,      # share of budget at which the colleague search is switched off
                    "writer_effort": "low"}              # claude --effort for the writing call ("" = CLI default).
# "low" cut the Hocco writing call from ~103s to ~59s (12.8k -> 7.6k output tokens, mostly less thinking) with the
# same students, 10 questions, all columns and no new QA issues. Set "medium"/"high" in settings.json to undo.


def settings():
    s = dict(DEFAULT_SETTINGS)
    if SETTINGS_FILE.exists():
        s.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
    return s


def apify_token():
    """APIFY_TOKEN env var (Render/Docker) first, else the local token file (never committed)."""
    tok = os.environ.get("APIFY_TOKEN", "").strip()
    if tok:
        return tok
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text().strip()
    raise RuntimeError("Apify token missing: set the APIFY_TOKEN environment variable.")


def apify_usage():
    """This month's Apify spend in USD (None if the API can't be reached)."""
    try:
        tok = apify_token()
        d = json.load(urllib.request.urlopen(urllib.request.Request(
            "https://api.apify.com/v2/users/me/limits", headers={"Authorization": "Bearer " + tok}), timeout=20))["data"]
        return {"used": round(float(d["current"]["monthlyUsageUsd"]), 2),
                "plan_limit": d.get("limits", {}).get("maxMonthlyUsageUsd"),
                "cycle_end": (d.get("monthlyUsageCycle") or {}).get("endAt", "")[:10]}
    except Exception:
        return None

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
            "relevant_students", "poc_questions", "final_preread", "summary"]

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
    tok = apify_token()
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


# Roster trimming: the roster is ~70% of the writing prompt. Every student stays in the prompt (so Claude can
# still pick anyone), but only a generous shortlist keeps the full 900-char summary: all students with past
# write-ups (the ones with metrics, which the guide prefers) plus the top ROSTER_FULL_TOP by text similarity
# to this PoC. Everyone else gets the first ~ROSTER_SHORT_CHARS of their summary.
ROSTER_FULL_TOP = 50
ROSTER_SHORT_CHARS = 450
_STOPW = set("the and for with from that this into over their have has was were are its our his her she him they them "
             "who what when where which while about after before also more most such than then been being will would "
             "could should across including other these those based years year months month company companies team "
             "teams role roles work worked working led lead built building india indian new using used through within "
             "ltd pvt private limited".split())


def _toks(s):
    return [w for w in re.findall(r"[a-z][a-z0-9+/&\-]{1,}", (s or "").lower()) if w not in _STOPW and len(w) > 2]


def _student_doc(s):
    return " ".join([s.get("best_fit_sector") or ""] * 3 + [s.get("best_fit_function") or ""] * 3 +
                    [s.get("sectors") or ""] * 2 + [s.get("functions") or ""] * 2 +
                    [s.get("highlight") or "", s.get("summary") or ""] + list(s.get("past_writeups") or s.get("writeups") or []))


def _poc_doc(bundle):
    pr = bundle.get("profile") or {}
    cd = bundle.get("company_dossier") or {}
    lp = cd.get("linkedin_page") or {}
    parts = [pr.get("headline") or ""] * 2 + [pr.get("about") or ""]
    for i, e in enumerate(pr.get("experience") or []):
        parts += [f"{e.get('title', '')} {e.get('company', '')}"] * (3 if i == 0 else 1) + [(e.get("description") or "")[:300]]
    parts += [lp.get("industry") or ""] * 3 + [lp.get("tagline") or ""] * 2 + [lp.get("description") or ""] + \
             [str(lp.get("specialities") or "")] * 2
    for f in cd.get("facts") or []:
        if f.get("field") in ("sector", "what_it_does", "scale_metric", "sub_brands"):
            parts += [str(f.get("value") or "")] * 2
    return " ".join(parts)


def roster_shortlist(students, bundle, top=ROSTER_FULL_TOP):
    """Names of students who keep their full card (TF-IDF similarity to the PoC + everyone with past write-ups)."""
    if not bundle:
        return None
    docs = [collections.Counter(_toks(_student_doc(s))) for s in students]
    n = len(docs)
    df = collections.Counter(w for d in docs for w in d)
    idf = {w: math.log((n + 1) / (c + 0.5)) for w, c in df.items()}
    q = {w: (1 + math.log(c)) * idf[w] for w, c in collections.Counter(_toks(_poc_doc(bundle))).items() if w in idf}
    qn = math.sqrt(sum(v * v for v in q.values())) or 1
    scores = []
    for s, d in zip(students, docs):
        dv = {w: (1 + math.log(c)) * idf[w] for w, c in d.items()}
        dn = math.sqrt(sum(v * v for v in dv.values())) or 1
        scores.append(sum(q[w] * dv[w] for w in q if w in dv) / (qn * dn))
    order = sorted(range(n), key=lambda i: -scores[i])
    keep = {students[i]["name"] for i in order[:top]}
    keep |= {s["name"] for s in students if s.get("past_writeups") or s.get("writeups")}
    return keep


def _short_summary(t, n=ROSTER_SHORT_CHARS):
    if len(t) <= n:
        return t
    cut = t[:n]
    i = cut.rfind(". ")
    return cut[:i + 1] if i > n // 3 else cut.rstrip() + "…"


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


def knowledge_text(exclude_company="", exclude_poc="", bundle=None):
    xc, xp = exclude_company.strip().lower(), exclude_poc.strip().lower()
    std = kb("standard_blocks.json")
    bsl = kb("bsl.json") + [x for x in kb("extra_bsl.json") if "delete me" not in x.get("sector", "")]
    students = kb("students.json") + [x for x in kb("extra_students.json") if "delete me" not in x.get("name", "")]
    cur = kb("curriculum.json")
    ex = kb("examples.json")
    full = roster_shortlist(students, bundle)

    def card(s):
        c = student_card(s, xc)
        if full is not None and s.get("name") not in full and c.get("summary"):
            c["summary"] = _short_summary(c["summary"])
        return json.dumps(c, ensure_ascii=False)
    parts = ["## Mesa knowledge base", "### Alum brands (standard text)\n" + std.get("alum_brands", ""),
             "### Named alums at brands\n" + std.get("alum_role_families", ""),
             "### Alum career switches\n" + std.get("alum_backgrounds", ""),
             "### AI placements pitch\n" + std.get("ai_partners", ""),
             "### Named AI placements\n" + std.get("ai_roles", ""),
             "### AI tools & skills\n" + std.get("ai_tools", ""),
             "### BSL companies by sector (copy the matching entry exactly)\n" + json.dumps(
                 [{"sector": b["sector"], "bsl_text": b["bsl_text"]} for b in bsl], ensure_ascii=False, indent=0),
             "### Functional curriculum variants (with the PoCs they were used for)\n" + json.dumps(cur, ensure_ascii=False, indent=0),
             "### Current student roster (recommend ONLY these students)\n" + "\n".join(card(st_) for st_ in students)]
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
        knowledge_text(exclude_company, exclude_poc, bundle),
        f"## Today\n{dt.date.today():%d %b %Y}",
        "## Data collected for THIS PoC (LinkedIn via Apify + checked company research)\n" + json.dumps(bundle, ensure_ascii=False),
        "## Task\nWrite the pre-read from the data above only (no web access in this step). Company facts must come from "
        "`company_dossier.facts` (status verified first; status blocked = usable but add a check) or from the company's "
        "LinkedIn page / leader profiles. Return the JSON object with every key filled as described."])


def clean_oauth_token(raw):
    """Undo common copy-paste damage: line breaks/spaces from a wrapped terminal line, quotes, a pasted 'KEY=' prefix."""
    t = (raw or "").strip()
    if t.upper().startswith("CLAUDE_CODE_OAUTH_TOKEN="):
        t = t.split("=", 1)[1]
    t = re.sub(r"\s+", "", t).strip("\"'`")
    m = re.search(r"sk-ant-oat\d*-[A-Za-z0-9_\-]+", t)   # token pasted together with surrounding text
    return m.group(0) if m else t


KNOWN_PREFIXES = [("sk-ant-oat", "Claude setup-token (correct type)"), ("sk-ant-ort", "Claude REFRESH token (wrong one)"),
                  ("sk-ant-api", "Anthropic API KEY"), ("sk-ant-sid", "claude.ai browser session cookie"),
                  ("sk-ant-", "some other Anthropic credential"), ("ghp_", "GitHub token"), ("github_pat_", "GitHub token"),
                  ("apify_api_", "Apify token"), ("eyJ", "a JWT / browser token"), ("sk-", "an OpenAI-style key")]


def oauth_token_diagnosis():
    """Describe the token's SHAPE (never its value) so a bad paste can be spotted in the job log."""
    raw = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "")
    if not raw:
        return "CLAUDE_CODE_OAUTH_TOKEN is not set."
    t = clean_oauth_token(raw)
    notes = [f"token length {len(t)}"]
    if raw != raw.strip() or re.search(r"\s", raw.strip()):
        notes.append("had spaces/line breaks (removed automatically)")
    if t.startswith("sk-ant-api"):
        notes.append("this is an API KEY, not the setup-token OAuth token - run `claude setup-token` and use its sk-ant-oat... output")
    elif not t.startswith("sk-ant-oat"):
        kind = next((name for p, name in KNOWN_PREFIXES if t.startswith(p)), "an unrecognised value")
        notes.append(f"this looks like {kind}, not a `claude setup-token` token (those start with sk-ant-oat)")
    elif len(t) < 90:
        notes.append("looks truncated - copy the whole token")
    else:
        notes.append("format looks right, so the token was probably revoked or expired - run `claude setup-token` again and replace it")
    return "Token check: " + "; ".join(notes) + "."


def find_claude():
    if os.environ.get("CLAUDE_BIN"):
        return os.environ["CLAUDE_BIN"]
    win = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet/Packages/Anthropic.ClaudeCode_Microsoft.Winget.Source_8wekyb3d8bbwe/claude.exe"
    if win.exists():
        return str(win)
    home = Path.home() / ".local" / "bin" / "claude"
    return shutil.which("claude.exe") or shutil.which("claude") or (str(home) if home.exists() else "claude")


def run_claude(prompt, log, schema=None, web=True, label="Claude", timeout=1200, effort=""):
    WORK.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    if env.get("CLAUDE_CODE_OAUTH_TOKEN"):
        env["CLAUDE_CODE_OAUTH_TOKEN"] = clean_oauth_token(env["CLAUDE_CODE_OAUTH_TOKEN"])
    # --tools limits the built-in tools that are even loaded ("" = none for the writer, which needs no tools;
    # structured output still works). --strict-mcp-config skips the user's MCP servers and
    # --disable-slash-commands drops the skills list: together they cut the fixed system-prompt/tool overhead
    # from ~26-52k tokens to ~4k per call and save a few seconds of start-up.
    cmd = [find_claude(), "-p", "--output-format", "json", "--no-session-persistence",
           "--tools", "WebSearch,WebFetch" if web else "", "--strict-mcp-config", "--disable-slash-commands",
           *(["--effort", effort] if effort else []),
           *(["--allowedTools", "WebSearch", "WebFetch"] if web else []),
           "--disallowedTools", "Bash", "Edit", "Write", "NotebookEdit", *([] if web else ["WebSearch", "WebFetch"]),
           "--json-schema", json.dumps(schema or output_schema())]
    log(f"{label}...")
    t = time.time()
    r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                       cwd=WORK, env=env, timeout=timeout)
    if r.returncode != 0 and not r.stdout.strip():
        raise RuntimeError("Claude Code failed: " + (r.stderr or "")[-800:])
    d = json.loads(r.stdout)
    if d.get("is_error"):
        msg = str(d.get("result"))[:800]
        if "401" in msg or "authenticat" in msg.lower():
            msg += " | " + oauth_token_diagnosis()
        raise RuntimeError("Claude Code error: " + msg)
    out = d.get("structured_output")
    if not out:
        m = re.search(r"\{.*\}", d.get("result") or "", re.S)
        out = json.loads(m.group(0)) if m else None
    if not out:
        raise RuntimeError("Claude returned no structured output")
    n_search = sum(int(m.get("webSearchRequests") or 0) for m in (d.get("modelUsage") or {}).values())
    u = d.get("usage") or {}
    n_in = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    log(f"  done in {time.time() - t:.0f}s ({n_search} web searches, prompt {len(prompt):,} chars, "
        f"{n_in:,} input / {int(u.get('output_tokens') or 0):,} output tokens)")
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
    year = dt.date.today().year
    for f in ("%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%d/%m/%Y", "%d %B", "%d %b"):
        try:
            if "%Y" in f:
                return dt.datetime.strptime(s, f).date()
            return dt.datetime.strptime(f"{s} {year}", f + " %Y").date()   # no year-less strptime (3.15, 29 Feb)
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
    if "Functional Curriculum:" not in row["summary"]:
        issues.append("Summary missing Functional Curriculum line")
    for h in ["Why is this relevant?", "What can we discuss during the call?", "Background:", "Alums:",
              "Competitor:", "Functional Curriculum:", "Relevant students"]:
        if h not in row["final_preread"]:
            issues.append(f"Final pre-read missing section '{h}'")
    nq = len(re.findall(r"^\s*\d[\.\)]", row.get("poc_questions", ""), re.M))
    if not 9 <= nq <= 11:
        issues.append(f"Expected 10 questions to ask, got {nq}")
    if "Questions to ask" in row["final_preread"]:
        row["final_preread"] = row["final_preread"].split("Questions to ask")[0].rstrip()
    names = {s["name"].lower() for s in kb("students.json") + kb("extra_students.json")}
    for m in re.findall(r"^\s*\d[\.\)]\s*([A-Z][A-Za-z\.']+(?:\s[A-Z][A-Za-z\.']+){0,3})\s*\(", row["relevant_students"], re.M):
        if m.lower() not in names:
            issues.append(f"Student '{m}' is not in the knowledge base - check")
    if "₹" in row["funding"] + row["founders"] and "$" in row["funding"] + row["founders"]:
        issues.append("Funding appears in both $ and ₹ - confirm they agree")
    issues += facts.qa_checks(row, out)  # [facts.py hook] YOE, post age, funding, questions, style (uses out["fixed_facts"])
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
    row["poc_questions"] = out.get("poc_questions", "")   # extra field (not a sheet column; also inside final_preread)
    return row


# ----------------------------------------------------------------- outputs
def slugify(s):
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")[:60]


_XLSX_LOCK = __import__("threading").Lock()


def append_xlsx(path, row):
    with _XLSX_LOCK:          # read-modify-write: two concurrent runs would otherwise drop a row
        _append_xlsx(path, row)


def _append_xlsx(path, row):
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
    tmp = path.with_name(path.name + ".tmp")
    wb.save(tmp)
    os.replace(tmp, path)



# ----------------------------------------------------------------- company dossier (cached per company)
RESEARCH_FIELDS = ["what_it_does", "sector", "founded_year", "hq_city", "sub_brands", "total_funding", "latest_round_type",
                   "latest_round_amount", "latest_round_date", "lead_investor", "other_investors", "valuation", "revenue",
                   "revenue_fy", "founder_background", "scale_metric", "recent_news"]
LEADER_PAT = re.compile(r"\bfounder\b|co-?founder|\bceo\b|chief executive|managing director|\bchairman\b|\bchairperson\b", re.I)
NOT_LEADER = re.compile(r"assistant to|office of|founder'?s office|\bea\b|executive assistant|chief of staff", re.I)


def research_schema():
    fact = {"type": "object", "properties": {
        "field": {"type": "string", "enum": RESEARCH_FIELDS}, "value": {"type": "string"},
        "source_url": {"type": "string"}, "quote": {"type": "string"},
        "source_tier": {"type": "integer"}, "published": {"type": "string"}},
        "required": ["field", "value", "source_url", "quote", "source_tier"]}
    return {"type": "object", "properties": {
        "facts": {"type": "array", "items": fact},
        "not_found": {"type": "array", "items": {"type": "string"}},
        "notes": {"type": "array", "items": {"type": "string"}}}, "required": ["facts", "not_found", "notes"]}


def compact_company(c):
    hq = next((l for l in c.get("locations") or [] if l.get("headquarter")), (c.get("locations") or [{}])[0] if c.get("locations") else {})
    return {k: v for k, v in {
        "name": c.get("name"), "linkedin": c.get("linkedinUrl"), "website": (c.get("website") or "").strip(),
        "tagline": c.get("tagline"), "description": (c.get("description") or "")[:1500],
        "industry": ", ".join(i.get("name", "") for i in c.get("industries") or []),
        "specialities": c.get("specialities"), "employees_on_linkedin": c.get("employeeCount"),
        "employee_range": c.get("employeeCountRange"), "followers": c.get("followerCount"),
        "hq": ((hq or {}).get("parsed") or {}).get("text"), "founded": (c.get("foundedOn") or {}).get("year") if isinstance(c.get("foundedOn"), dict) else c.get("foundedOn"),
    }.items() if v}


def compact_leaders(items, company_id):
    out = []
    for p in items:
        cur = (p.get("currentPosition") or [{}])
        cur = [c for c in cur if str(c.get("companyId") or "") == str(company_id)] or cur
        title = (cur[0] if cur else {}).get("position") or p.get("headline") or ""
        if not LEADER_PAT.search(title) or NOT_LEADER.search(title):
            continue
        if company_id and cur and str(cur[0].get("companyId") or company_id) != str(company_id):
            continue
        prof = compact_profile(p)
        prof["experience"] = prof["experience"][:6]
        prof.pop("computed_yoe_hint", None)
        prof.pop("extras", None)
        prof["title_at_company"] = title
        out.append(prof)
    return out


def dossier_path(cur):
    m = re.search(r"/company/([^/?#]+)", cur.get("company_linkedin") or "")
    return CACHE / f"dossier_{slugify(m.group(1) if m else cur.get('company', 'unknown'))}.json"


def dossier_cached(cur):
    f = dossier_path(cur)
    return f.exists() and time.time() - f.stat().st_mtime < 30 * 86400


def company_dossier(cur, log, alum_search=True, refresh=False):
    url = cur.get("company_linkedin") or ""
    m = re.search(r"/company/([^/?#]+)", url)
    key = slugify(m.group(1) if m else cur.get("company", "unknown"))
    f = CACHE / f"dossier_{key}.json"
    if f.exists() and not refresh and time.time() - f.stat().st_mtime < 30 * 86400:
        d = json.loads(f.read_text(encoding="utf-8"))
        if alum_search and d.get("colleagues", {}).get("skipped") and url:
            d["colleagues"] = colleague_search(url, log)
            f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        log(f"Company dossier for {cur.get('company')}: reused (researched {d.get('researched', '?')}; tick 'Refresh' to redo)")
        return d
    d = {"researched": dt.date.today().isoformat(), "company_linkedin": url}
    pool = ThreadPoolExecutor(max_workers=3)
    f_coll = None
    try:
        if url:
            # The three Apify calls only need the company URL, so they run at the same time. The colleague
            # search is not used by the research step, so it keeps running while Claude researches.
            log("Apify: company LinkedIn page + founders/CEO profiles" + (" + premium-school colleagues" if alum_search else "") + "...")
            f_page = pool.submit(apify, "harvestapi~linkedin-company", {"companies": [url]}, 30, log)
            f_lead = pool.submit(apify, "harvestapi~linkedin-company-employees",
                                 {"profileScraperMode": "Full ($8 per 1k)", "companies": [url], "maxItems": 6,
                                  "jobTitles": ["Founder", "Co-Founder", "Co-founder", "CEO", "Chief Executive Officer",
                                                "Managing Director", "Chairman"]}, 30, log)
            f_coll = pool.submit(colleague_search, url, log) if alum_search else None
            page = f_page.result()
            d["linkedin_page"] = compact_company(page[0]) if page else {}
            cid = (page[0].get("id") if page else "") or ""
            try:
                d["leaders"] = compact_leaders(f_lead.result(), cid)
            except Exception as e:
                log(f"  leader search failed: {e}")
                d["leaders"] = []
        else:
            d.update(linkedin_page={}, leaders=[], colleagues={"skipped": True})
        guide = (HERE / "research_guide.md").read_text(encoding="utf-8")
        known = {"company_name": cur.get("company"), "linkedin_page": d.get("linkedin_page"),
                 "leaders_from_linkedin": [{"name": l["name"], "title": l["title_at_company"],
                                            "education": [e.get("school") for e in l.get("education", [])]} for l in d["leaders"]]}
        prompt = f"{guide}\n\n## Today\n{dt.date.today():%d %b %Y}\n\n## What we already know (LinkedIn)\n" + \
                 json.dumps(known, ensure_ascii=False, indent=1) + "\n\n## Task\nResearch this company and return the facts JSON."
        res = run_claude(prompt, log, schema=research_schema(), web=True, label="Claude: researching the company with sources (1-3 min)")
        t = time.time()
        prefetch_pages(res.get("facts", []), log)
        facts = verify.verify_facts(res.get("facts", []), log)
        log(f"  fact check took {time.time() - t:.0f}s")
        if url:
            d["colleagues"] = f_coll.result() if f_coll else {"skipped": True}
    finally:
        pool.shutdown(wait=False)
    d.update(facts=facts, not_found=res.get("not_found", []), notes=res.get("notes", []),
             confidence=verify.confidence(facts), sanity=verify.sanity(facts))
    CACHE.mkdir(exist_ok=True)
    f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return d


# ----------------------------------------------------------------- parallel page fetch for the fact check
PAGE_WORKERS = 6        # total concurrent page fetches (across different sites)
PER_DOMAIN = 1          # politeness: one request at a time per site, as before (inc42 answers 429 to bursts)
RETRY_WAIT = 4          # seconds before one retry of a page that failed (e.g. 429)
_page_memo = {}         # url -> (time, text or None); lets verify skip URLs that already failed this run
_page_memo_lock = threading.Lock()
_orig_page_text = getattr(verify, "page_text", None)
_orig_page_text = getattr(_orig_page_text, "_wrapped", _orig_page_text)   # safe if this module is reloaded


def _memo_page_text(url, *a, **kw):
    with _page_memo_lock:
        hit = _page_memo.get(url)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    txt = _orig_page_text(url, *a, **kw)
    with _page_memo_lock:
        _page_memo[url] = (time.time(), txt)
    return txt


_memo_page_text._wrapped = _orig_page_text
if _orig_page_text:
    verify.page_text = _memo_page_text   # verify.check() looks page_text up at call time


def prefetch_pages(facts, log=log_default):
    """Fetch every source page in parallel (bounded pool, per-domain limit) so verify_facts runs from cache.
    Each URL is fetched once per run, even if it failed (verify would otherwise retry it per fact)."""
    if not _orig_page_text:
        return
    urls = list(dict.fromkeys((f.get("source_url") or "").strip() for f in facts))
    urls = [u for u in urls if u.startswith("http") and "linkedin.com" not in urlparse(u).netloc.lower()]
    if not urls:
        return
    sems, lock = {}, threading.Lock()

    def one(u):
        host = urlparse(u).netloc.lower()
        with lock:
            sem = sems.setdefault(host, threading.Semaphore(PER_DOMAIN))
        with sem:
            try:
                if _memo_page_text(u) is None:
                    time.sleep(RETRY_WAIT)
                    with _page_memo_lock:
                        _page_memo.pop(u, None)
                    _memo_page_text(u)
            except Exception:
                pass

    t = time.time()
    with ThreadPoolExecutor(max_workers=min(PAGE_WORKERS, len(urls))) as ex:
        list(ex.map(one, urls))
    log(f"  fetched {len(urls)} source pages in {time.time() - t:.0f}s")


def colleague_search(company_url, log):
    log("Apify: premium-school colleagues...")
    try:
        items = apify("harvestapi~linkedin-profile-search",
                      {"profileScraperMode": "Full", "currentCompanies": [company_url],
                       "schools": PREMIUM_SCHOOLS, "maxItems": 15, "takePages": 1}, 30, log, timeout=400)
        return compact_colleagues(items, "")
    except Exception as e:
        log(f"  colleague search failed: {e}")
        return {"skipped": True, "error": str(e)[:200]}


def dossier_for_writer(d):
    keep = [{k: f.get(k) for k in ("field", "value", "source_url", "published", "status")}
            for f in d.get("facts", []) if f["status"] in ("verified", "blocked", "linkedin")]
    return {"linkedin_page": d.get("linkedin_page"), "leaders": d.get("leaders"), "facts": keep,
            "not_found": d.get("not_found"), "research_notes": d.get("notes"), "sanity_warnings": d.get("sanity")}

# ----------------------------------------------------------------- main entry
def normalise_url(u):
    u = u.strip()
    m = re.match(r"^(?:https?://)?(?:[a-z]{2,3}\.|www\.)?linkedin\.com/in/([A-Za-z0-9\-_%]{2,100})/?(?:[/?#].*)?$", u, re.I)
    if not m:
        raise ValueError("Paste a LinkedIn profile link like https://www.linkedin.com/in/<name>/")
    return f"https://www.linkedin.com/in/{m.group(1)}/", m.group(1)


def generate(url, kam="", chat_date="", chat_time="", alum_search=True, log=log_default, pronoun="", refresh_company=False):
    url, slug_id = normalise_url(url)
    t0 = time.time()
    cfg = settings()
    budget = float(cfg["apify_monthly_budget_usd"])
    # Usage check, profile and posts are independent: run them together. The company dossier only needs the
    # profile, so it starts as soon as the profile is in, while the posts may still be loading.
    pool = ThreadPoolExecutor(max_workers=4)
    try:
        log("Apify: fetching LinkedIn profile and posts...")
        f_usage = pool.submit(apify_usage)
        f_prof = pool.submit(apify, "harvestapi~linkedin-profile-scraper",
                             {"profileScraperMode": "Profile details no email ($4 per 1k)", "queries": [url]}, 14, log)
        f_posts = pool.submit(apify, "harvestapi~linkedin-profile-posts", {"targetUrls": [url], "maxPosts": 8}, 7, log)
        usage0 = f_usage.result()
        if usage0:
            log(f"Apify this month: ${usage0['used']:.2f} of ${budget:g} budget")
            if usage0["used"] >= budget * float(cfg["colleague_search_off_at"]) and alum_search:
                alum_search = False
                log(f"  {cfg['colleague_search_off_at']:.0%} of budget used: colleague search switched off to save credit")
        prof_raw = f_prof.result()
        if not prof_raw or not prof_raw[0].get("firstName"):
            raise RuntimeError("Apify could not read that profile (private, wrong link, or out of credit).")
        prof = compact_profile(prof_raw[0]); prof.pop("computed_yoe_hint", None)  # [facts.py hook] replaced by fixed_facts
        cur = next((e for e in prof["experience"] if not e.get("end") or e.get("end") == "Present"), prof["experience"][0] if prof["experience"] else {})
        if usage0 and usage0["used"] >= budget and not dossier_cached(cur):
            raise RuntimeError(f"Apify budget reached (${usage0['used']:.2f} of ${budget:g} this month). "
                               f"PoCs at companies already researched still work; new companies resume on {usage0['cycle_end'] or 'the next cycle'}. "
                               "Raise the budget in settings.json if needed.")
        f_dossier = pool.submit(company_dossier, cur, log, alum_search, refresh_company)
        posts = compact_posts(f_posts.result(), slug_id)
        dossier = f_dossier.result()
    finally:
        pool.shutdown(wait=False)
    log(f"Data collected in {time.time() - t0:.0f}s")

    cd = parse_date(chat_date) if chat_date else None
    basics = {"chat_week": fmt_day(cd - dt.timedelta(days=cd.weekday())) if cd else "",
              "chat_date": fmt_day(cd) if cd else (chat_date or ""), "chat_time": fmt_time(chat_time),
              "kam": kam, "company": cur.get("company", ""), "poc_name": prof["name"]}
    pron = {"she": "she/her", "he": "he/him"}.get((pronoun or "").strip().lower(), "")
    if pron:
        prof["pronoun"] = pron
    bundle = {"pronoun_to_use": pron or "not given - use the name", "poc_linkedin_url": url, "kam": kam, "call": f"{basics['chat_date']} {basics['chat_time']}".strip(),
              "profile": prof, "recent_posts": posts,
              "premium_school_colleagues": dossier.get("colleagues", {"skipped": True}),
              "company_dossier": dossier_for_writer(dossier)}
    bundle["fixed_facts"] = facts.fixed_facts(prof_raw[0], posts, dossier)  # [facts.py hook] also adds posts[i]["posted_ago"]
    prompt = build_prompt(bundle, basics["company"], prof["name"])
    out = run_claude(prompt, log, web=False, label="Claude: writing the pre-read (1-2 min)", effort=cfg.get("writer_effort") or "")
    row = assemble(basics, out)
    out["fixed_facts"] = bundle["fixed_facts"]  # [facts.py hook] for facts.qa_checks inside quality_checks
    qa = quality_checks(row, out)
    meta = {"generated": dt.datetime.now().strftime("%d %b %Y %H:%M"), "linkedin": url,
            "gaps": out.get("gaps", []), "checks": dossier.get("sanity", []) + out.get("checks", []),
            "sources": sorted({f["source_url"] for f in dossier.get("facts", []) if f["status"] in ("verified", "blocked")}),
            "confidence": dossier.get("confidence", {}),
            "facts": [{k: f.get(k) for k in ("field", "value", "source_url", "status", "why", "domain")} for f in dossier.get("facts", [])],
            "qa": qa, "pitch_track": out.get("pitch_track"), "seconds": round(time.time() - t0)}
    import render
    dropped = [f for f in dossier.get("facts", []) if f["status"] == "not_found"]
    if dropped:
        meta["checks"].append(f"{len(dropped)} researched claim(s) were dropped because their source page did not support them: "
                              + "; ".join(f"{f['field']} = {f['value']} ({f['domain']})" for f in dropped[:5]))
    usage1 = apify_usage()
    if usage0 and usage1:
        meta["apify_cost_usd"] = round(usage1["used"] - usage0["used"], 3)
        log(f"Apify cost of this pre-read: ${meta['apify_cost_usd']:.3f} (month: ${usage1['used']:.2f} of ${budget:g})")
    meta["student_links"] = render.links_in(row["relevant_students"] + "\n" + row["final_preread"])
    OUT.mkdir(exist_ok=True)
    name = f"{dt.date.today():%Y-%m-%d}_{slugify(row['company'])}_{slugify(row['poc_name'])}"
    (OUT / f"{name}.json").write_text(json.dumps({"row": row, "meta": meta, "bundle": bundle}, ensure_ascii=False, indent=1), encoding="utf-8")
    render.write_docx(OUT / f"{name}.docx", row, meta)
    (OUT / f"{name}.html").write_text(render.page_html(row, meta), encoding="utf-8")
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
    ap.add_argument("--refresh-company", action="store_true", help="redo company research even if cached")
    ap.add_argument("--no-alum-search", action="store_true", help="skip the $0.16 colleague search")
    a = ap.parse_args()
    name, row, meta = generate(a.url, a.kam, a.date, a.time, not a.no_alum_search, pronoun=a.pronoun, refresh_company=a.refresh_company)
    print(str(OUT / f"{name}.docx"))
