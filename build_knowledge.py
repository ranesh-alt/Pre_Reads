"""Build the Mesa knowledge base from the hand-written 'Pre Reads' tab.

Input : csv\\C4_ ToF Tracker\\Pre Reads.csv  (export of the Pre Reads tab, 2 header rows)
Output: knowledge\\standard_blocks.json  - columns that are identical in every pre-read
        knowledge\\curriculum.json       - functional-curriculum variants + who they were used for
        knowledge\\bsl.json              - BSL companies by sector and cohort
        knowledge\\students.json         - every student profile used in a past pre-read
        knowledge\\examples.json         - 5 full rows used as writing examples
Edit knowledge\\extra_students.json / extra_bsl.json by hand to add data not in old pre-reads;
they are merged in and never overwritten.

Student roster: data\\C4_ ToF - Original.xlsx ('Students' tab). Only roster students are recommended.
Run again after updating either file:  python build_knowledge.py [Pre Reads.csv] [roster.xlsx]
"""
import csv, json, re, sys, collections
from pathlib import Path

HERE = Path(__file__).parent
KB = HERE / "knowledge"
DEFAULT_CSV = HERE.parent / "csv" / "C4_ ToF Tracker" / "Pre Reads.csv"
ROSTER_XLSX = HERE / "data" / "C4_ ToF - Original.xlsx"   # 'Students' tab = current student roster
ROSTER_FIELDS = {  # sheet column -> key  (CTC, salary, resume and salary-slip columns are deliberately NOT loaded)
    "Student Name": "name", "SLE Track": "track", "University / College": "college",
    "University / College Tier": "college_tier", "Degree": "degree", "Graduation Year": "grad_year",
    "Full-Time Experience (Post UG)": "experience", "Functional Experience": "functions",
    "Sectoral Experience": "sectors", "Profile Summary": "summary", "Profile Category": "category",
    "Profile Highlight": "highlight", "Sectoral RTW": "best_fit_sector", "Functional RTW": "best_fit_function",
    "LinkedIn": "linkedin",
}


def load_roster(path):
    if not path.exists():
        return []
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb["Students"]
    rows = [r for r in ws.iter_rows(values_only=True) if r and r[0]]
    head = [str(h or "").strip() for h in rows[0]]
    out = []
    for r in rows[1:]:
        d = dict(zip(head, r))
        rec = {}
        for col, key in ROSTER_FIELDS.items():
            v = d.get(col)
            if v in (None, ""):
                continue
            if key == "grad_year" and isinstance(v, float):
                v = int(v)
            rec[key] = str(v).strip()
        if rec.get("name"):
            rec["name"] = " ".join(w if w[:1].isupper() else w.capitalize() for w in rec["name"].split())
            m = re.search(r"linkedin\.com/in/([^/?#\s]+)", rec.get("linkedin", ""))
            rec["linkedin"] = f"https://www.linkedin.com/in/{m.group(1)}/" if m else ""
            rec["yoe"] = re.sub(r"\s*Years?", "", rec.get("experience", "")).replace(" ", "")
            out.append(rec)
    return out

# column index -> key (0-based, matches the sheet's 28 columns)
COLS = ["chat_week", "chat_date", "chat_time", "kam", "company", "poc_name", "poc_profile",
        "sector", "domain", "funding", "revenue", "founders", "team_pedigree",
        "rapport_points", "linkedin_behavior",
        "alum_brands", "alum_role_families", "alum_backgrounds",
        "bsl",
        "ai_partners", "ai_roles", "ai_tools",
        "functional_curriculum", "relevant_students",
        "final_preread", "blank_1", "blank_2", "summary"]
STANDARD = ["alum_brands", "alum_role_families", "alum_backgrounds", "ai_partners", "ai_roles", "ai_tools"]


def clean(s):
    s = (s or "").strip()
    if len(s) > 1 and s[0] == '"' and s[-1] == '"':
        s = s[1:-1].strip()
    return s.replace('""', '"')


def load(path):
    rows = list(csv.reader(open(path, encoding="utf-8")))
    out = []
    for r in rows[2:]:
        r = (r + [""] * 28)[:28]
        d = {k: clean(v) for k, v in zip(COLS, r)}
        if d["poc_name"] and d["final_preread"]:
            out.append(d)
    return out


def split_students(text):
    parts = re.split(r"\n\s*(?=\d[\.\)]\s*[A-Z])", "\n" + text)
    res = []
    for p in parts:
        p = p.strip()
        m = re.match(r"\d[\.\)]\s*(.+)", p, re.S)
        if not m:
            continue
        body = m.group(1).strip()
        nm = re.match(r"([A-Z][A-Za-z\.']+(?:\s[A-Z][A-Za-z\.']+){0,3})\s*\(", body)
        if not nm:
            continue
        yoe = re.search(r"(\d+\s*-\s*\d+|\d+\+?)\s*YOE", body)
        res.append({"name": nm.group(1).strip(), "yoe": yoe.group(1).replace(" ", "") if yoe else "",
                    "text": body})
    return res


def main():
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_CSV
    rows = load(src)
    KB.mkdir(exist_ok=True)

    # 1. standard blocks: most common value per column
    std = {}
    for k in STANDARD:
        std[k] = collections.Counter(r[k] for r in rows if r[k]).most_common(1)[0][0]
    (KB / "standard_blocks.json").write_text(json.dumps(std, indent=1, ensure_ascii=False), encoding="utf-8")

    # 2. curriculum variants
    cur = collections.OrderedDict()
    for r in rows:
        t = r["functional_curriculum"]
        if not t:
            continue
        key = t[:120]
        title = r["poc_profile"].split("\n")[0].replace("Current:", "").strip()
        cur.setdefault(key, {"text": t, "used_for": []})["used_for"].append(
            f"{title} @ {r['company']} ({r['sector']})")
    (KB / "curriculum.json").write_text(json.dumps(list(cur.values()), indent=1, ensure_ascii=False), encoding="utf-8")

    # 3. BSL by sector
    bsl = collections.OrderedDict()
    for r in rows:
        if not r["bsl"]:
            continue
        sec = r["sector"].strip()
        bsl.setdefault(sec.lower(), {"sector": sec, "bsl_text": r["bsl"], "seen_for": []})["seen_for"].append(r["company"])
    extra = KB / "extra_bsl.json"
    if not extra.exists():
        extra.write_text(json.dumps([{"sector": "Example sector (delete me)", "bsl_text": "C2 -> ...\n\nC3 -> ...\n\nC4 -> ..."}], indent=1), encoding="utf-8")
    (KB / "bsl.json").write_text(json.dumps(list(bsl.values()), indent=1, ensure_ascii=False), encoding="utf-8")

    # 4. students (keep every write-up; newest last)
    st = collections.OrderedDict()
    for r in rows:
        for s in split_students(r["relevant_students"]):
            e = st.setdefault(s["name"], {"name": s["name"], "yoe": s["yoe"], "writeups": [], "pitched_to": []})
            if s["text"] not in e["writeups"]:
                e["writeups"].append(s["text"])
            e["yoe"] = s["yoe"] or e["yoe"]
            e["pitched_to"].append(f"{r['company']} ({r['sector']})")
    extra_s = KB / "extra_students.json"
    if not extra_s.exists():
        extra_s.write_text(json.dumps([{"name": "Example Student (delete me)", "yoe": "2-4",
                                        "writeups": ["Example Student (2-4 YOE) was most recently ... at ..., where ... (add numbers)."]}],
                                      indent=1), encoding="utf-8")
    # merge with the full roster: roster = source of truth for who is a current student
    roster = load_roster(Path(sys.argv[2]) if len(sys.argv) > 2 else ROSTER_XLSX)
    merged = []
    if roster:
        past = {k.lower(): v for k, v in st.items()}
        for rec in roster:
            p = past.pop(rec["name"].lower(), None)
            if p:
                rec["past_writeups"] = p["writeups"]
                rec["pitched_to"] = p["pitched_to"]
            merged.append(rec)
        not_in_roster = sorted(v["name"] for v in past.values())
        (KB / "students_not_in_roster.txt").write_text("\n".join(not_in_roster), encoding="utf-8")
    else:
        merged = [{"name": v["name"], "yoe": v["yoe"], "past_writeups": v["writeups"], "pitched_to": v["pitched_to"]}
                  for v in st.values()]
    (KB / "students.json").write_text(json.dumps(merged, indent=1, ensure_ascii=False), encoding="utf-8")

    # 5. writing examples: Hocco (functional, F&B), Verifast (AI pitch), RISA (recent format),
    #    Trackk (fintech / product PoC, $ funding format), Storylane (US SaaS, founder lineage in "Why is this relevant?")
    pick = []
    for want, poc in [("Hocco", ""), ("Verifast AI", ""), ("RISA", ""), ("Trackk", "Pranay Joshi"), ("Storylane", "Shankar Ganesh")]:
        for r in rows:
            if r["company"].strip() == want and (not poc or r.get("poc_name", "").strip() == poc) and r.get("final_preread", "").strip():
                pick.append(r)
                break
    (KB / "examples.json").write_text(json.dumps(pick, indent=1, ensure_ascii=False), encoding="utf-8")

    print(json.dumps({"pre_reads": len(rows), "curriculum_variants": len(cur), "bsl_sectors": len(bsl),
                      "students": len(merged), "roster": len(roster),
                      "with_past_writeups": sum(1 for m in merged if m.get("past_writeups")), "examples": [r["company"] for r in pick]}))


if __name__ == "__main__":
    main()
