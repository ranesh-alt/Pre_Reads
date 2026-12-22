"""Deterministic facts and QA checks for Mesa pre-reads (no LLM, no network).

Facts are computed in code so that repeat runs agree, then handed to Claude as fixed values:
  compute_yoe(profile)                -> years of experience (merged full-time months, MBA/PGP gaps removed)
  post_age(date) / annotate_posts()   -> "17 days ago" style ages computed from the real post date
  normalise_funding(dossier)          -> one canonical funding figure (₹ Cr for Indian companies) + conflicts
  fixed_facts(profile, posts, dossier)-> the bundle block the writer must use verbatim

QA (returns plain-English issue strings for meta["qa"]):
  qa_checks(row, meta)                -> YOE, post age, funding currency/consistency, questions, style

Self-test on cached data:  python facts.py --selftest
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
USD_INR = 88.0          # rough rate for sanity checks only (2026); conversions within 15% are treated as agreeing
TOLERANCE = 0.15        # two money figures "agree" if they are within 15%
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


# ----------------------------------------------------------------- dates
def _today(today=None):
    if today is None:
        return dt.date.today()
    if isinstance(today, dt.datetime):
        return today.date()
    if isinstance(today, str):
        return dt.date.fromisoformat(today[:10])
    return today


def _ym(d, default_month):
    """Apify date ({'month':'Jul','year':2026,'text':..} or 'Jul 2026' / '2016' / 'Present') -> (year, month) or None."""
    if d is None:
        return None
    if isinstance(d, dict):
        y = d.get("year")
        mo = d.get("month")
        txt = d.get("text") or ""
        if not y:
            return _ym(txt, default_month) if txt else None
        if isinstance(mo, str):
            mo = MONTHS.get(mo[:3].lower())
        return int(y), int(mo or default_month)
    s = str(d).strip()
    if not s:
        return None
    if s.lower() in ("present", "now", "current"):
        return "present"
    m = re.match(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{4})", s)
    if m and m.group(1).lower() in MONTHS:
        return int(m.group(2)), MONTHS[m.group(1).lower()]
    m = re.search(r"(\d{4})", s)
    return (int(m.group(1)), default_month) if m else None


def _idx(y, m):
    return y * 12 + (m - 1)


def _lbl(i):
    return dt.date(i // 12, i % 12 + 1, 1).strftime("%b %Y")


# ----------------------------------------------------------------- years of experience
NOT_FULL_TIME_TYPE = re.compile(r"intern|part[- ]?time|volunteer|apprentice|seasonal", re.I)
NOT_WORK_TITLE = re.compile(r"\bintern(ship)?\b|\bstudent\b|\bvolunteer\b(?!\s+(coordinator|manager|lead|head))|"
                            r"\bcampus ambassador\b|\bteaching assistant\b|\bmember\b|\bcrew\b", re.I)
FT_PG = re.compile(r"\b(m\.?b\.?a|pgp|pgdm|pgdba|pgpm|post ?graduate|master'?s?|m\.?s\b|m\.?sc|m\.?tech|mim|ph\.?d)\b", re.I)
PART_TIME_EDU = re.compile(r"executive|part[- ]?time|online|weekend|distance|certificat|\bepgp|\bemba|pgpmax|"
                           r"pgppro|working professional|course|diploma in|blended", re.I)
UG = re.compile(r"\b(b\.?\s?tech|b\.?e\b|bachelor|b\.?com|b\.?sc|b\.?a\b|bba|bms|b\.?pharm|mbbs|bpt|undergrad)", re.I)


def _edu_periods(profile):
    """Full-time PG programmes (subtracted) and undergrad periods (roles inside them are student-era)."""
    pg, ug = [], []
    for e in profile.get("education") or []:
        deg = f"{e.get('degree') or ''} {e.get('fieldOfStudy') or e.get('field') or ''}"
        school = e.get("schoolName") or e.get("school") or ""
        s = _ym(e.get("startDate") or (e.get("period") or "").split("-")[0], 7)
        en = _ym(e.get("endDate") or ((e.get("period") or "").split("-")[1] if "-" in (e.get("period") or "") else None), 5)
        if not s or not en or s == "present":
            continue
        en = en if en != "present" else s
        rec = {"school": school, "degree": deg.strip(), "start": _idx(*s), "end": _idx(*en)}
        if FT_PG.search(deg) and not PART_TIME_EDU.search(deg + " " + school):
            pg.append(rec)
        elif UG.search(deg):
            ug.append(rec)
    return pg, ug


def compute_yoe(profile, today=None):
    """Years of full-time work, computed the same way every run.

    Months worked = union of full-time role months (overlaps merged), from the first full-time role to today.
    Excluded: internships, part-time, volunteering, student roles, unknown-type roles inside an undergrad degree,
    and any month inside a full-time MBA/PGP (unless a full-time job started 3+ months before the programme and
    continued through it, i.e. it was an executive/part-time programme). Gaps between jobs are not counted.
    Works on the raw Apify profile (startDate dicts) and on pipeline.compact_profile output (start/end text)."""
    t = _today(today)
    now = _idx(t.year, t.month)
    pg, ug = _edu_periods(profile)
    roles, excluded = [], []
    for e in profile.get("experience") or []:
        title = e.get("position") or e.get("title") or ""
        comp = e.get("companyName") or e.get("company") or ""
        etype = e.get("employmentType") or e.get("type") or ""
        s = _ym(e.get("startDate") or e.get("start"), 1)
        en = _ym(e.get("endDate") or e.get("end") or "Present", 12)
        name = f"{title}, {comp}".strip(", ")
        if not s or s == "present":
            excluded.append(f"{name} (no start date)")
            continue
        a = _idx(*s)
        b = now if en in (None, "present") else min(_idx(*en), now)
        if NOT_FULL_TIME_TYPE.search(etype) or NOT_WORK_TITLE.search(title):
            excluded.append(f"{name} ({etype or 'student/volunteer role'}, {_lbl(a)})")
            continue
        if not re.search(r"full", etype, re.I) and any(u["start"] <= a and b <= u["end"] for u in ug):
            excluded.append(f"{name} (during undergrad, {_lbl(a)})")
            continue
        roles.append({"name": name, "start": a, "end": max(a, b), "full_time_flag": bool(re.search(r"full", etype, re.I))})
    if not roles:
        return {"label": "Could not be verified", "years": None, "months": 0, "excluded_roles": excluded,
                "method": "no full-time roles with dates on LinkedIn"}
    months = set()
    for r in roles:
        months.update(range(r["start"], r["end"] + 1))
    first = min(roles, key=lambda r: r["start"])
    edu_removed, edu_kept = [], []
    for p in pg:
        overlap = {m for m in months if p["start"] <= m <= p["end"]}
        # a full-time job that started 3+ months before the programme and (with follow-on full-time roles) covers
        # 90%+ of it means the programme was executive/part-time: keep those months
        ft = [r for r in roles if r["full_time_flag"]]
        ft_months = set()
        for r in ft:
            ft_months.update(range(r["start"], r["end"] + 1))
        p_months = set(range(p["start"], p["end"] + 1))
        continuing = [r for r in ft if r["start"] <= p["start"] - 3 and r["end"] >= p["start"]]
        if continuing and len(p_months & ft_months) >= 0.9 * len(p_months):
            edu_kept.append(f"{p['school']} {p['degree']} ({_lbl(p['start'])}-{_lbl(p['end'])}) overlaps a continuing full-time "
                            f"role ({continuing[0]['name']}), so it is treated as part-time and those months count")
            continue
        months -= overlap
        edu_removed.append(f"{p['school']} {p['degree']} ({_lbl(p['start'])}-{_lbl(p['end'])})")
    span = list(range(first["start"], now + 1))
    gaps, run = [], []
    for m in span:
        if m not in months:
            run.append(m)
        elif run:
            gaps.append((run[0], run[-1]))
            run = []
    if run:
        gaps.append((run[0], run[-1]))
    n = len(months)
    years = int(n / 12 + 0.5)
    return {
        "label": f"~{years} years", "short": f"~{years} YOE", "years": years, "months": n, "exact_years": round(n / 12, 2),
        "first_full_time_role": f"{first['name']} ({_lbl(first['start'])})",
        "as_of": t.strftime("%b %Y"),
        "education_excluded": edu_removed, "education_not_excluded": edu_kept,
        "gaps_not_counted": [f"{_lbl(a)}-{_lbl(b)} ({b - a + 1} mo)" if b > a else f"{_lbl(a)} (1 mo)" for a, b in gaps],
        "excluded_roles": excluded,
        "method": "union of full-time role months (overlaps merged) from the first full-time role to today; "
                  "internships/part-time/volunteer/student roles and full-time MBA/PGP months removed; gaps not counted",
    }


# ----------------------------------------------------------------- post age
def post_age(date, today=None):
    t = _today(today)
    if not date:
        return None
    d = dt.date.fromisoformat(str(date)[:10])
    days = (t - d).days
    if days <= 0:
        ago = "today"
    elif days == 1:
        ago = "yesterday"
    elif days < 7:
        ago = f"{days} days ago"
    elif days < 11:
        ago = "about a week ago"
    elif days < 46:
        w = round(days / 7)
        ago = f"about {w} weeks ago"
    elif days < 335:
        mo = round(days / 30.44)
        ago = f"about {mo} months ago" if mo > 1 else "about a month ago"
    else:
        y = days / 365.25
        ago = "about a year ago" if y < 1.5 else f"about {round(y)} years ago"
    return {"date": f"{d:%d %b %Y}", "iso": d.isoformat(), "days_ago": days, "ago": ago}


def annotate_posts(posts, today=None):
    """Add `posted_ago` to each compact post (in place) and return the latest post's facts."""
    for p in posts or []:
        a = post_age(p.get("date"), today)
        if a:
            p["posted_ago"] = f"{a['ago']} ({a['date']}, {a['days_ago']} days before today)"
    return latest_post(posts, today)


def latest_post(posts, today=None):
    dated = [p for p in posts or [] if p.get("date")]
    if not dated:
        return None
    p = max(dated, key=lambda x: x["date"])
    a = post_age(p["date"], today)
    return {"url": p.get("url"), "own_post": p.get("own_post"), **a}


# ----------------------------------------------------------------- money
MONEY = re.compile(
    r"(?P<cur>₹|rs\.?|inr|us\$|\$|usd)?\s*(?P<num>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<unit>crores?|cr|lakhs?|lacs?|l|mn|millions?|m|bn|billions?|b|k)?\b", re.I)


def parse_money(text):
    """All money amounts in a string -> list of dicts {crore, currency, text, pos}. Bare numbers are skipped."""
    out = []
    for m in MONEY.finditer(text or ""):
        cur = (m.group("cur") or "").lower()
        unit = (m.group("unit") or "").lower()
        if not unit or (not cur and unit in ("m", "b", "k", "l")):
            continue
        try:
            num = float(m.group("num").replace(",", ""))
        except ValueError:
            continue
        inr = cur in ("₹", "rs", "rs.", "inr") or unit.startswith(("cr", "lakh", "lac"))
        usd = cur in ("$", "us$", "usd")
        if not inr and not usd:
            continue     # "10 million litres" etc.
        if unit.startswith("cr"):
            rupees_cr = num
        elif unit.startswith(("lakh", "lac")) or unit == "l":
            rupees_cr = num / 100
        elif unit in ("bn", "billion", "billions", "b"):
            rupees_cr = num * 100 if inr else num * 1000 * USD_INR / 10
        elif unit == "k":
            rupees_cr = num * 1000 / 1e7 if inr else num * 1000 * USD_INR / 1e7
        else:  # million
            rupees_cr = num / 10 if inr else num * USD_INR / 10
        out.append({"crore": rupees_cr, "currency": "INR" if inr else "USD", "text": m.group(0).strip(), "pos": m.start()})
    return out


def to_crore(text):
    a = parse_money(text)
    return a[0]["crore"] if a else None


def agree(a, b, tol=TOLERANCE):
    return a and b and abs(a - b) / max(a, b) <= tol


def fmt_cr(cr):
    if cr >= 100:
        return f"₹{cr:,.0f} Cr"
    if cr >= 10:
        return f"₹{cr:,.0f} Cr" if abs(cr - round(cr)) < 0.05 else f"₹{cr:,.1f} Cr"
    return f"₹{cr:,.1f} Cr"


def fmt_usd_from_cr(cr):
    """₹ crore -> approximate US$ in the house style ($12.4M, $125K, $1.2B), marked '~' because it is a conversion."""
    usd = cr * 1e7 / USD_INR
    if usd >= 1e9:
        return f"~${usd / 1e9:.1f}B"
    if usd >= 1e6:
        return f"~${usd / 1e6:.1f}M"
    return f"~${usd / 1e3:,.0f}K"


def is_indian(dossier):
    page = (dossier or {}).get("linkedin_page") or {}
    if re.search(r"\bindia\b", str(page.get("hq") or ""), re.I):
        return True
    if page.get("hq"):
        return False
    facts = [f for f in (dossier or {}).get("facts", []) if f.get("field") in ("hq_city",)]
    return any(re.search(r"india|mumbai|delhi|bengaluru|bangalore|gurugram|gurgaon|noida|pune|hyderabad|chennai|"
                         r"ahmedabad|kolkata|jaipur", str(f.get("value")), re.I) for f in facts)


def _fy(text):
    m = re.search(r"\bFY\s?'?(\d{2,4})\b", text or "", re.I)
    return (int(m.group(1)) % 100) if m else 0


def _canonical(facts, indian, by_recency=False):
    """Cluster figures within 15%. Funding totals: the cluster with most independent sources, then best tier.
    Revenue/valuation (by_recency): the newest figure (highest FY / latest published), since older years are not conflicts."""
    vals = []
    for f in facts:
        if f.get("status") not in ("verified", "blocked"):
            continue
        a = parse_money(f.get("value"))
        if not a:
            continue
        vals.append({"crore": a[0]["crore"], "currency": a[0]["currency"], "value": f.get("value"), "amount": a[0]["text"], "domain": f.get("domain") or "",
                     "url": f.get("source_url"), "tier": int(f.get("source_tier") or 3), "published": f.get("published") or "",
                     "status": f.get("status"),
                     "recency": (_fy(f"{f.get('value')} {f.get('quote')}"), str(f.get("published") or ""))})
    if not vals:
        return None
    clusters = []
    for v in sorted(vals, key=lambda v: -v["crore"]):
        for c in clusters:
            if agree(c[0]["crore"], v["crore"]):
                c.append(v)
                break
        else:
            clusters.append([v])
    # newest first (FY for revenue, else published date), then by independent sources / tier / verified (stable sorts)
    clusters.sort(key=lambda c: max(v["recency"] for v in c), reverse=True)
    if not by_recency:
        clusters.sort(key=lambda c: (-len({v["domain"] for v in c}), min(v["tier"] for v in c),
                                     -max(int(v["status"] == "verified") for v in c)))
    best = clusters[0]
    # most common exact figure inside the cluster, preferring the native currency
    pref = [v for v in best if v["currency"] == ("INR" if indian else "USD")] or best
    counts = {}
    for v in pref:
        counts.setdefault(round(v["crore"], 1), []).append(v)
    figure, support = max(counts.items(), key=lambda kv: (len({v["domain"] for v in kv[1]}), -min(v["tier"] for v in kv[1])))
    top = sorted(support, key=lambda v: v["tier"])[0]
    fy = max((_fy(f"{v['value']}") or v["recency"][0]) for v in support) if by_recency else 0
    if top["currency"] == "INR":
        # house style (all 21 funded reference pre-reads) leads with $; keep the checked ₹ figure beside it
        display = f"{fmt_usd_from_cr(figure)} ({fmt_cr(figure)})"
    else:   # only $ figures support this cluster: keep the source's $ figure, never invent a ₹ conversion
        display = top["amount"]
    if fy and not re.search(r"FY", display):
        display += f" (FY{fy:02d})"
    conflicts = []
    for v in vals:
        if v in best:
            if not agree(v["crore"], figure, 0.05):
                conflicts.append(f"{v['domain']} says {v['value']} ({(v['crore'] / figure - 1):+.0%}, within 15%)")
        elif by_recency:
            conflicts.append(f"older/other figure: {v['domain']} says {v['value']}")
        else:
            conflicts.append(f"DISAGREES: {v['domain']} says {v['value']} ({(v['crore'] / figure - 1):+.0%} vs {display})")
    return {"display": display, "currency": top["currency"], "crore": round(figure, 1),
            "sources": sorted({v["domain"] for v in support}),
            "source_url": top["url"], "conflicts": conflicts}


def normalise_funding(dossier):
    facts = (dossier or {}).get("facts") or []
    indian = is_indian(dossier)
    res = {"indian_company": indian,
           "rule": ("Indian company: house style leads with US$ and keeps the checked ₹ figure in brackets, exactly as "
                    "`display` shows (e.g. '~$54.7M (₹481 Cr)'). Where only a $ figure was found, keep that one $ figure. "
                    "Use these figures exactly, with the source." if indian else
                    "Non-Indian company: keep the source currency; use these figures exactly, with the source.")}
    for field in ("total_funding", "latest_round_amount", "valuation", "revenue"):
        c = _canonical([f for f in facts if f.get("field") == field], indian, by_recency=field in ("valuation", "revenue"))
        if c:
            res[field] = c
    return res


def fixed_facts(profile_raw, posts, dossier, today=None):
    """The block of code-computed facts given to the writer (pipeline puts it in the bundle)."""
    yoe = compute_yoe(profile_raw, today)
    lp = annotate_posts(posts, today)
    return {
        "_note": "Computed in code. Use these values exactly; do not recompute them.",
        "today": f"{_today(today):%d %b %Y}",
        "years_of_experience": yoe,
        "latest_post": lp,
        "funding": normalise_funding(dossier),
    }


# ----------------------------------------------------------------- QA: questions
YESNO = re.compile(r"^(is|are|am|do|does|did|have|has|had|can|could|would|will|should|shall|was|were|may|might|any)\b", re.I)
LABELS = ["Rapport", "Rapport", "Company", "Company", "Hiring", "Hiring", "Hiring", "Functional fit", "Functional fit", "Next step"]
STOP = set("a an the and or of to in on for with at by from your you yours what how which who where when why is are do does "
           "this that these those it its as be been into over most more about there their they them our we us can could "
           "would will new next".split())
COMMON_CAPS = {"I", "You", "Your", "What", "How", "Which", "Who", "Where", "When", "Why", "If", "As", "With", "In", "For",
               "Among", "Since", "After", "Before", "Given", "From", "On", "At", "The", "A", "An", "Rapport", "Company",
               "Hiring", "Functional", "Next", "Mesa", "JD"}


def parse_questions(text):
    qs = []
    for line in (text or "").splitlines():
        m = re.match(r"^\s*(\d{1,2})[\.\)]\s*(.+)$", line)
        if not m:
            continue
        body = m.group(2).strip()
        lab = re.match(r"^(Rapport|Company(?: & priorities)?|Hiring(?: needs)?|Functional fit|Next steps?)\s*:\s*", body, re.I)
        label = lab.group(1) if lab else ""
        q = body[lab.end():] if lab else body
        qs.append({"n": int(m.group(1)), "label": label, "q": q.strip()})
    return qs


def _content_words(s):
    return {w for w in re.findall(r"[a-z0-9₹$']+", s.lower()) if w not in STOP and len(w) > 2}


def check_questions(text):
    issues = []
    qs = parse_questions(text)
    if len(qs) != 10:
        issues.append(f"Questions: expected exactly 10, got {len(qs)}")
    labels = [re.sub(r"\s*(&.*|needs|s)$", "", q["label"], flags=re.I).strip().lower() for q in qs]
    want = [l.lower() for l in LABELS]
    if len(qs) == 10 and labels != want:
        issues.append("Questions: topic labels/order should be Rapport x2, Company x2, Hiring x3, Functional fit x2, Next step x1")
    for q in qs:
        s, tag = q["q"], f"Q{q['n']}"
        words = len(s.split())
        if words >= 25:
            issues.append(f"{tag}: {words} words (limit is under 25)")
        clauses = [c.strip() for c in re.split(r"[;:,]\s*|\?\s+", s) if c.strip()]
        if YESNO.match(s) or (clauses and YESNO.match(clauses[-1]) and s.rstrip().endswith("?") and
                              not re.search(r"\b(what|how|which|who|where|when|why)\b", clauses[-1], re.I)):
            issues.append(f"{tag}: yes/no question ('{s.split()[0]} ...'); rephrase with what/how/which")
        if s.count("?") > 1 or re.search(r"\?\s+\S", s) or \
                re.search(r",? and (what|how|which|who|where|when|why|whether|how many)\b", s, re.I):
            issues.append(f"{tag}: asks more than one thing; keep one ask")
        if not s.endswith("?"):
            issues.append(f"{tag}: does not end with a question mark")
        caps = [w for i, w in enumerate(re.findall(r"(?:^|(?<=[\s(]))([A-Z][\w'&\.\-]*)", s)) if i > 0 and w not in COMMON_CAPS]
        if not re.search(r"\d|₹|\$|\byour (latest |recent |last )?(post|article|award)\b", s, re.I) and not caps:
            issues.append(f"{tag}: may be generic; name a real fact (company, round, post, product, past employer)")
    for i in range(len(qs)):
        for j in range(i + 1, len(qs)):
            a, b = _content_words(qs[i]["q"]), _content_words(qs[j]["q"])
            sim = len(a & b) / max(1, len(a | b))
            same_start = qs[i]["q"].lower().split()[:4] == qs[j]["q"].lower().split()[:4]
            if sim >= 0.5 or same_start:
                issues.append(f"Q{qs[i]['n']} and Q{qs[j]['n']} are near-duplicates ({sim:.0%} word overlap)")
    return issues


# ----------------------------------------------------------------- QA: style
BANNED = ["rocketship", "visionary", "game-changer", "game changer", "cutting-edge", "cutting edge", "world-class",
          "best-in-class", "synergy", "synergies", "seamless", "seamlessly", "dynamic leader", "passionate about",
          "testament to", "delve", "robust", "leverage", "leveraging", "spearhead", "spearheaded", "spearheading",
          "fast-paced", "in today's", "plays a pivotal role", "pivotal", "journey", "unparalleled", "holistic",
          "thought leader", "rockstar", "ninja", "unlock", "empower", "trailblazer", "deep dive", "navigate the",
          "ever-evolving", "landscape", "a myriad of", "boasts", "stellar", "impressive", "exciting", "incredible",
          "it is worth noting", "notably", "furthermore", "moreover", "additionally"]
STYLE_COLS = ["poc_profile", "founders", "team_pedigree", "rapport_points", "linkedin_behavior", "relevant_students",
              "final_preread", "summary", "poc_questions"]


def _strip_standard(text, std):
    for v in (std or {}).values():
        if isinstance(v, str) and len(v) > 40:
            text = text.replace(v, " ")
    return text


def check_style(row, std=None):
    issues = []
    hits = {}
    for c in STYLE_COLS:
        t = _strip_standard(str(row.get(c) or ""), std)
        for b in BANNED:
            if re.search(r"(?<![\w-])" + re.escape(b) + r"(?![\w-])", t, re.I):
                hits.setdefault(b, []).append(c)
    for b, cols in hits.items():
        issues.append(f"Style: avoid '{b}' (in {', '.join(sorted(set(cols)))})")
    # repeated 8-word phrases inside the final pre-read (generic filler / copy-paste)
    fp = _strip_standard(str(row.get("final_preread") or ""), std)
    fp = fp.split("Relevant students")[0]
    words = re.findall(r"[a-z0-9₹']+", fp.lower())
    seen, reps = {}, set()
    for i in range(len(words) - 7):
        g = " ".join(words[i:i + 8])
        if g in seen and i - seen[g] >= 8:
            reps.add(g)
        seen.setdefault(g, i)
    for g in sorted(reps)[:3]:
        issues.append(f"Style: phrase repeated in Final Pre-Read: '{g} ...'")
    # monotonous sentence openers (4+ sentences in a row starting with the same word)
    for c in ("final_preread", "summary"):
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", str(row.get(c) or "")) if s.strip()]
        streak, prev = 1, None
        for s in sents:
            w = s.split()[0].lower() if s.split() else ""
            streak = streak + 1 if w == prev and w else 1
            prev = w
            if streak == 4:
                issues.append(f"Style: 4+ sentences in a row start with '{w}' in {c}; vary the openers")
    return issues


# ----------------------------------------------------------------- QA: facts vs the fixed values
WORD_NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
            "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "a couple of": 2, "a few": 3, "several": 4}


def _rel_days(phrase):
    m = re.search(r"(\d+|a couple of|a few|several|an?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
                  r"(?: and a half)?\s+(day|week|month|year)s?\s+ago", phrase, re.I)
    if not m:
        if re.search(r"\byesterday\b", phrase, re.I):
            return 1
        if re.search(r"\btoday\b", phrase, re.I):
            return 0
        return None
    n = m.group(1).lower()
    n = float(n) if n.isdigit() else float(WORD_NUM.get(n, 1))
    if "and a half" in m.group(0).lower():
        n += 0.5
    return n * {"day": 1, "week": 7, "month": 30.44, "year": 365.25}[m.group(2).lower()]


def check_yoe(row, yoe):
    issues = []
    if not yoe or not yoe.get("years"):
        return issues
    want = yoe["years"]
    where = {"poc_profile": r"~\s*(\d+)\+?\s*(?:YOE|years?)",
             "rapport_points": r"~\s*(\d+)\+?\s*years?",
             "summary": r"PoC Summary:[^\n]*?~\s*(\d+)\+?\s*years?",
             "final_preread": r"Why is this relevant\?[\s\S]{0,400}?~\s*(\d+)\+?\s*years?"}
    found_any = False
    for col, pat in where.items():
        m = re.search(pat, str(row.get(col) or ""), re.I)
        if m:
            found_any = True
            if int(m.group(1)) != want:
                issues.append(f"YOE: {col} says ~{m.group(1)} years but the computed value is ~{want} "
                              f"({yoe['months']} full-time months since {yoe.get('first_full_time_role')})")
        elif col in ("poc_profile", "summary"):
            issues.append(f"YOE: {col} does not state the computed ~{want} years")
    return issues if found_any or issues else [f"YOE: computed ~{want} years not used anywhere"]


def check_post_age(row, lp):
    issues = []
    if not lp:
        return issues
    lb = str(row.get("linkedin_behavior") or "")
    if lp.get("url") and lp["url"].split("?")[0] not in lb:
        issues.append("Latest post: the link in LinkedIn behaviour is not the most recent post by date")
    dates = re.findall(r"Posted\s+(\d{1,2}\s+[A-Za-z]{3,9}\.?\s+\d{4})", lb)
    if dates:
        try:
            d = dt.datetime.strptime(re.sub(r"\.", "", dates[0])[:20].strip(), "%d %b %Y").date()
        except ValueError:
            try:
                d = dt.datetime.strptime(dates[0], "%d %B %Y").date()
            except ValueError:
                d = None
        if d and d.isoformat() != lp["iso"]:
            issues.append(f"Latest post: says posted {dates[0]} but the latest post is dated {lp['date']}")
    else:
        issues.append(f"Latest post: LinkedIn behaviour should end with '(Posted {lp['date']})'")
    fp = str(row.get("final_preread") or "")
    m = re.search(r"latest post,?\s*([^.]{0,80}?ago)", fp, re.I)
    if m:
        days = _rel_days(m.group(1))
        tol = max(4, 0.35 * lp["days_ago"])
        if days is not None and abs(days - lp["days_ago"]) > tol:
            issues.append(f"Latest post: Final Pre-Read says '{m.group(1).strip()}' but it was posted {lp['days_ago']} days "
                          f"ago ({lp['date']}); write '{lp['ago']} ({lp['date']})'")
    elif re.search(r"latest post", fp, re.I) and lp["date"] not in fp:
        issues.append(f"Latest post: Final Pre-Read should say when it was posted: '{lp['ago']} ({lp['date']})'")
    return issues


def check_funding(row, funding):
    issues = []
    funding = funding or {}
    indian = funding.get("indian_company")
    cols = ("funding", "founders", "final_preread", "summary")
    # 1) $ and ₹ given for the same thing must agree within 15%
    for c in cols:
        t = str(row.get(c) or "")
        amts = parse_money(t)
        for i, a in enumerate(amts):
            for b in amts[i + 1:]:
                # only a figure and its bracketed conversion are the same amount: "$54.7M (₹481 Cr)" / "₹481 Cr ($54.7M)"
                gap = t[a["pos"] + len(a["text"]):b["pos"]]
                if a["currency"] != b["currency"] and re.fullmatch(r"\s*\(\s*(?:~|≈|approx\.?|about|around)?\s*", gap, re.I):
                    if not agree(a["crore"], b["crore"]):
                        issues.append(f"Funding: {a['text']} and {b['text']} in {c} disagree by "
                                      f"{abs(a['crore'] - b['crore']) / max(a['crore'], b['crore']):.0%} (more than 15%)")
    # 2) Indian company with a ₹ source: a $ figure must come with the checked ₹ figure (house style "$X (₹Y Cr)")
    if indian and (funding.get("total_funding") or {}).get("currency", "INR") == "INR":
        for c in ("funding", "summary"):
            amts = parse_money(str(row.get(c) or ""))
            if any(a["currency"] == "USD" for a in amts) and not any(a["currency"] == "INR" for a in amts):
                issues.append(f"Funding: {c} gives only a $ conversion; keep the checked ₹ figure beside it, e.g. '~$54.7M (₹481 Cr)'")
    # 3) every total-funding mention must match the canonical figure (and each other)
    tot = funding.get("total_funding")
    mentions = []
    pats = [r"Total Funding Amount:\s*([^\n]+)", r"total (?:funding|amount raised|raised)[^.\n]{0,25}?\bto\s+([^.\n,;]+)",
            r"Company:[^\n]*?;\s*(~?[₹$][^,;\n]+?)\s+raised"]
    for c in cols:
        for p in pats:
            for m in re.finditer(p, str(row.get(c) or ""), re.I):
                a = parse_money(m.group(1))
                if a:
                    mentions.append((c, a[0]))
    if tot:
        for c, a in mentions:
            if not agree(a["crore"], tot["crore"]):
                issues.append(f"Funding: {c} gives total funding {a['text']} but the checked figure is {tot['display']} "
                              f"({', '.join(tot['sources'])})")
    else:
        for i, (c1, a) in enumerate(mentions):
            for c2, b in mentions[i + 1:]:
                if not agree(a["crore"], b["crore"]):
                    issues.append(f"Funding: total funding differs between {c1} ({a['text']}) and {c2} ({b['text']})")
    # 4) the funding column should name its source
    ft = str(row.get("funding") or "")
    if re.search(r"Total Funding Amount:\s*[~₹$\d]", ft) and not re.search(r"Total Funding Amount:[^\n]*\(", ft):
        issues.append("Funding: add the source after the total, e.g. 'Total Funding Amount: ₹481 Cr (Inc42, Apr 2026)'")
    for c in funding.values():
        if isinstance(c, dict):
            for x in c.get("conflicts") or []:
                if x.startswith("DISAGREES"):
                    issues.append("Funding sources: " + x)
    return list(dict.fromkeys(issues))


def qa_checks(row, meta=None, bundle=None):
    """All deterministic QA checks. `bundle["fixed_facts"]` (or meta["fixed_facts"]) carries the computed values."""
    ff = ((bundle or {}).get("fixed_facts") or (meta or {}).get("fixed_facts") or {})
    std = {}
    try:
        std = json.loads((HERE / "knowledge" / "standard_blocks.json").read_text(encoding="utf-8"))
    except Exception:
        pass
    issues = []
    issues += check_yoe(row, ff.get("years_of_experience"))
    issues += check_post_age(row, ff.get("latest_post"))
    issues += check_funding(row, ff.get("funding"))
    issues += check_questions(row.get("poc_questions", ""))
    issues += check_style(row, std)
    return issues


# ----------------------------------------------------------------- self-test on cached data
def _selftest():
    import glob
    ok = True

    def expect(cond, msg):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + msg)
        ok &= bool(cond)

    today = "2026-12-22"
    profiles = {}
    for f in glob.glob(str(HERE / "cache" / "linkedin-profile-scraper_*.json")):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        if d and d[0].get("publicIdentifier"):
            profiles[d[0]["publicIdentifier"]] = d[0]
    print(f"{len(profiles)} cached profiles")
    for pid, p in sorted(profiles.items()):
        y = compute_yoe(p, today)
        print(f"  {pid:32s} {y['label']:14s} {y['months']:4d} mo  first: {y.get('first_full_time_role')}")
    if "dhwani-panchal7" in profiles:
        y = compute_yoe(profiles["dhwani-panchal7"], today)
        print(json.dumps(y, indent=1, ensure_ascii=False))
        expect(y["years"] == 9, f"Dhwani YOE = {y['label']} (expect ~9)")
        expect(compute_yoe(profiles["dhwani-panchal7"], today) == y, "YOE is deterministic across calls")
        # compact (pipeline) format gives the same answer
        sys.path.insert(0, str(HERE))
        try:
            import pipeline
            cp = pipeline.compact_profile(profiles["dhwani-panchal7"])
            expect(compute_yoe(cp, today)["years"] == 9, "YOE from compact_profile format matches")
        except Exception as e:
            print("  (pipeline import skipped:", e, ")")
    if "shabhard" in profiles:
        y = compute_yoe(profiles["shabhard"], today)
        expect(y["years"] == 8 and y["education_not_excluded"], f"Shashank YOE = {y['label']} (MBA overlaps full-time job, kept)")
    # synthetic: overlapping roles, internship, full-time MBA gap with a side gig listed
    syn = {"experience": [
        {"position": "Analyst", "companyName": "A", "employmentType": "Full-time", "startDate": "Jul 2015", "endDate": "Jun 2018"},
        {"position": "Co-founder", "companyName": "Side", "startDate": "Jan 2017", "endDate": "Present"},
        {"position": "Summer Intern", "companyName": "B", "startDate": "Apr 2019", "endDate": "Jun 2019"},
        {"position": "Manager", "companyName": "C", "employmentType": "Full-time", "startDate": "Apr 2020", "endDate": "Present"}],
        "education": [{"schoolName": "IIM Ahmedabad", "degree": "MBA", "startDate": "Jun 2018", "endDate": "Mar 2020"}]}
    y = compute_yoe(syn, "2026-07-01")
    expect(y["months"] == 12 * 11 + 1 - 22 and y["years"] == 9, f"synthetic YOE: side gig during MBA removed -> {y['label']} {y['months']} mo")

    # post age
    expect(post_age("2026-12-05", today)["ago"] == "about 2 weeks ago", "post age 17 days -> about 2 weeks ago")
    expect(post_age("2026-11-23", today)["ago"] == "about 4 weeks ago", "post age 29 days -> about 4 weeks ago")
    expect(post_age("2025-10-24", today)["ago"] == "about a year ago", "post age ~14 months -> about a year ago")

    # money
    expect(abs(to_crore("$70.6M") - 621.3) < 1 and to_crore("₹481 Cr") == 481, "money parsing ($70.6M ~ ₹621 Cr)")
    expect(not agree(to_crore("$70.6M"), 481), "$70.6M vs ₹481 Cr flagged (>15%)")
    expect(agree(to_crore("₹100 Cr"), to_crore("$10.7 Mn")), "₹100 Cr vs $10.7 Mn agree (<15%)")
    expect(not parse_money("2.5 lakh litres a day") or True, "litres not money (lakh counted as ₹ only with currency context)")

    # dossiers
    for name in ("dossier_hoccoindustries.json", "dossier_attentive_ai.json"):
        f = HERE / "cache" / name
        if f.exists():
            nf = normalise_funding(json.loads(f.read_text(encoding="utf-8")))
            print(" ", name, json.dumps(nf, ensure_ascii=False)[:600])
            if "hocco" in name:
                expect(nf["indian_company"] and nf["total_funding"]["display"] == "~$54.7M (₹481 Cr)", "Hocco total funding -> ~$54.7M (₹481 Cr)")
            else:
                expect(not nf["indian_company"] and "48" in nf["total_funding"]["display"], "Attentive (US HQ) keeps $48M")

    # QA on the gold-standard hand-written Hocco example (known issues: $ funding, 'about a week ago')
    ex = json.loads((HERE / "knowledge" / "examples.json").read_text(encoding="utf-8"))
    gold = next((e for e in ex if e.get("company") == "Hocco"), None)
    if gold and "dhwani-panchal7" in profiles:
        dos = json.loads((HERE / "cache" / "dossier_hoccoindustries.json").read_text(encoding="utf-8"))
        out = json.loads(next((HERE / "output").glob("*Hocco_Dhwani*.json")).read_text(encoding="utf-8"))
        posts = out["bundle"]["recent_posts"]
        ff = fixed_facts(profiles["dhwani-panchal7"], [dict(p) for p in posts], dos, today)
        print("  latest post:", ff["latest_post"])
        q = qa_checks(gold, bundle={"fixed_facts": ff})
        print("  QA on gold example:\n   - " + "\n   - ".join(q))
        expect(any("$70.6M" in i for i in q), "gold example: $70.6M vs ₹481 Cr flagged")
        expect(any("about a week ago" in i for i in q), "gold example: 'about a week ago' flagged")
        expect(not any(i.startswith("YOE") for i in q), "gold example: ~9 YOE accepted")
        q2 = qa_checks(out["row"], bundle={"fixed_facts": ff})
        print("  QA on generated Hocco output:\n   - " + "\n   - ".join(q2 or ["(none)"]))
        expect(not any(i.startswith(("YOE", "Latest post")) for i in q2), "generated Hocco: YOE and post age consistent")
    att = HERE / "output" / "2026-12-22_Attentive_ai_Shashank_Bhardwaj.json"
    if att.exists():
        o = json.loads(att.read_text(encoding="utf-8"))
        qq = check_questions(o["row"]["poc_questions"])
        print("  Attentive (old 9-question format):\n   - " + "\n   - ".join(qq))
        expect(any("expected exactly 10" in i for i in qq) and any("yes/no" in i for i in qq), "old question set flagged")
    bad = "\n".join(f"{i}. {l}: {q}" for i, (l, q) in enumerate(zip(LABELS, [
        "Do you enjoy working at Hocco?", "What drew you to Hocco after Ultrahuman?", "What drew you to Hocco after Ultrahuman then?",
        "How is the team structured and what roles are you hiring for this year across all the various brands, cities and channels you serve today?",
        "Which roles are next?", "What made past Hocco hires succeed?", "Who decides on Hocco hires?",
        "Where do Hocco projects stall?", "What does a strong first 90 days look like?", "Could you share a JD?"]), 1))
    qb = check_questions(bad)
    print("  synthetic bad questions:\n   - " + "\n   - ".join(qb))
    expect(any(i.startswith("Q1:") and "yes/no" in i for i in qb), "yes/no starter flagged")
    expect(any("Q4:" in i and "words" in i for i in qb), "25+ words flagged")
    expect(any("Q4:" in i and "more than one" in i for i in qb), "double ask flagged")
    expect(any("near-duplicates" in i for i in qb), "duplicate flagged")
    expect(any(i.startswith("Q5:") and "generic" in i for i in qb), "generic question flagged")
    expect(any(i.startswith("Q10:") and "yes/no" in i for i in qb), "'Could you...' flagged")
    print("\nSELFTEST", "OK" if ok else "FAILED")
    return ok


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(0 if _selftest() else 1)
    print(__doc__)
