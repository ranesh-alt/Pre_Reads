"""Formatting for pre-read outputs (web page + Word). No network, no LLM.

  python render.py            re-render every output/*.json with the current design
"""
import html as H
import json, re, sys
from pathlib import Path

HEADINGS = {"Why is this relevant?", "What can we discuss during the call?", "Relevant students:",
            "Relevant students", "Education:", "Questions to ask:", "Questions to ask"}
LABEL = re.compile(r"^((?:\d+[\.\)]\s*)?[A-Z][A-Za-z0-9'’.&/\- ()]{1,45}:)(?=\s|$)")
STUDENT = re.compile(r"^(\d+[\.\)])\s*([A-Z][A-Za-z.'’]+(?:\s[A-Z][A-Za-z.'’]+){0,3}\s*\([^)]*YOE[^)]*\))")
COHORT = re.compile(r"^(C\d\s*->)")
MONEY = re.compile(r"(₹\s?[\d,.]+\s?(?:Cr|L|lakh|K|M|B|crore)?\+?|\$\s?[\d,.]+\s?(?:M|B|K|Mn|Bn|million|billion)?\+?"
                   r"|\b\d+(?:\.\d+)?%\+?|~\d+(?:\.\d+)?\s?(?:years|YOE))")
URL = re.compile(r"(https?://[^\s)]+)")

# research columns grouped like the sheet
GROUPS = [
    ("Basic Details", [("chat_week", "Chat Week"), ("chat_date", "Chat Date"), ("chat_time", "Chat Time"),
                       ("kam", "Mesa POC"), ("company", "Company"), ("poc_name", "POC Name"),
                       ("poc_profile", "POC Designation & Previous Designation")]),
    ("Company Relevancy", [("sector", "Sector"), ("domain", "Domain"), ("funding", "Funding"), ("revenue", "Revenue"),
                           ("founders", "Founder Names & Background"), ("team_pedigree", "Team Pedigree")]),
    ("Stakeholder Management", [("rapport_points", "Profile (common / unique)"), ("linkedin_behavior", "LinkedIn Post Behaviour")]),
    ("Alum Backwards (Big Brands)", [("alum_brands", "Alum Brands"), ("alum_role_families", "Role Families"),
                                     ("alum_backgrounds", "Alum Backgrounds")]),
    ("Competitor Backwards (BSL)", [("bsl", "BSL Companies")]),
    ("AI-First Pitch", [("ai_partners", "AI Hiring Partners"), ("ai_roles", "AI Roles"), ("ai_tools", "AI Tools & Skills")]),
    ("Functional Curriculum", [("functional_curriculum", "Functional Curriculum")]),
    ("Relevant Students", [("relevant_students", "Profiles (Name & reasoning)")]),
]


_LINKS = None


def student_links():
    """name (lower) -> LinkedIn URL, from knowledge/students.json (built from the student roster)."""
    global _LINKS
    if _LINKS is None:
        f = Path(__file__).parent / "knowledge" / "students.json"
        try:
            _LINKS = {x["name"].lower(): x["linkedin"] for x in json.loads(f.read_text(encoding="utf-8")) if x.get("linkedin")}
        except Exception:
            _LINKS = {}
    return _LINKS


def links_in(text):
    """{name: url} for every student named in numbered lines of text."""
    found = {}
    for line in str(text or "").split("\n"):
        m = STUDENT.match(line.strip())
        if m:
            nm = m.group(2).split("(")[0].strip()
            url = student_links().get(nm.lower())
            if url:
                found[nm] = url
    return found


def segments(line, links=None):
    """Split one line into [(text, bold, link)] runs."""
    out = []
    m = STUDENT.match(line)
    if m:
        nm = m.group(2).split("(")[0].strip()
        url = (links or {}).get(nm) or student_links().get(nm.lower())
        out.append((m.group(1) + " ", True, None))
        out.append((nm, True, url))
        out.append((m.group(2)[len(nm):], True, None))
        rest = line[m.end():]
    else:
        m = COHORT.match(line)
        if m:
            out.append((m.group(0), True, None))
            rest = line[m.end():]
        else:
            m = LABEL.match(line)
            if m and not line.lower().startswith(("http", "www")):
                out.append((m.group(1), True, None))
                rest = line[m.end():]
            else:
                rest = line
    pos = 0
    for mm in MONEY.finditer(rest):
        if mm.start() > pos:
            out.append((rest[pos:mm.start()], False, None))
        out.append((mm.group(0), True, None))
        pos = mm.end()
    if pos < len(rest):
        out.append((rest[pos:], False, None))
    return out


def blocks(text):
    """Yield ('heading'|'para'|'gap', line)."""
    for line in str(text or "").split("\n"):
        s = line.strip()
        if not s:
            yield ("gap", "")
        elif s in HEADINGS:
            yield ("heading", s.rstrip(":"))
        else:
            yield ("para", s)


# ------------------------------------------------------------------ HTML
def _html_runs(line, links=None):
    parts = []
    for t, b, link in segments(line, links):
        if link:
            e = f"<a class=stu href='{H.escape(link)}' target=_blank title='Open LinkedIn'>{H.escape(t)}</a>"
        else:
            e = URL.sub(lambda m: f"<a href='{m.group(1)}' target=_blank>{m.group(1)}</a>", H.escape(t))
        parts.append(f"<b>{e}</b>" if b else e)
    return "".join(parts)


def rich_html(text, links=None):
    out = []
    for kind, s in blocks(text):
        if kind == "heading":
            out.append(f"<h4>{H.escape(s)}</h4>")
        elif kind == "para":
            out.append(f"<p>{_html_runs(s, links)}</p>")
    return "".join(out)


def sheet_cell(text, links=None):
    """Cell HTML for the Google Sheets paste (bold, student links, line breaks as <br>)."""
    def run(t, b, link):
        e = H.escape(t)
        if link:
            e = f"<a href='{H.escape(link)}'>{e}</a>"
        return f"<b>{e}</b>" if b else e
    lines = []
    for line in str(text or "").split("\n"):
        lines.append("".join(run(*r) for r in segments(line.strip(), links)) if line.strip() else "")
    return "<br>".join(lines)


CSS = """
:root{--ink:#1d2433;--muted:#5b6478;--line:#e3e6ee;--bg:#f5f6fa;--accent:#2f4fd8;--accent-soft:#eef1fd;--warn:#fff6e0;--warn-line:#f0c36d}
*{box-sizing:border-box} body{font:15px/1.6 'Segoe UI',system-ui,Arial;margin:0;background:var(--bg);color:var(--ink)}
.wrap{max-width:980px;margin:0 auto;padding:22px 18px 60px}
.hero{background:linear-gradient(135deg,#2f4fd8,#5b3fd1);color:#fff;border-radius:14px;padding:22px 26px;margin-bottom:16px}
.hero h1{margin:0;font-size:26px;letter-spacing:.2px} .hero .sub{opacity:.92;font-size:15.5px;margin-top:2px}
.chips{margin-top:12px;display:flex;flex-wrap:wrap;gap:8px} .chip{background:rgba(255,255,255,.17);border-radius:999px;padding:3px 12px;font-size:13px;color:#fff;text-decoration:none}
.bar{position:sticky;top:0;z-index:5;background:rgba(245,246,250,.95);backdrop-filter:blur(4px);padding:8px 0;margin-bottom:6px;display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.bar button,.bar a.btn{padding:8px 14px;border-radius:8px;border:1px solid #c9cfe0;background:#fff;cursor:pointer;font:600 13px 'Segoe UI',Arial;color:var(--ink);text-decoration:none}
.bar button.primary{background:var(--accent);border-color:var(--accent);color:#fff} #msg{color:#1b7f3b;font-weight:600;font-size:13px}
.card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:18px 22px;margin:14px 0;box-shadow:0 1px 2px rgba(20,30,60,.04)}
.card>h2{margin:0 0 10px;font-size:18px;display:flex;align-items:center;gap:8px}
.card>h2 .tag{font-size:11px;font-weight:700;letter-spacing:.6px;text-transform:uppercase;background:var(--accent-soft);color:var(--accent);padding:2px 8px;border-radius:6px}
.sum{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:10px}
.sum div{background:var(--bg);border-radius:10px;padding:10px 14px;border-left:4px solid var(--accent)}
.sum div b:first-child{display:block;color:var(--accent);font-size:12px;text-transform:uppercase;letter-spacing:.5px;margin-bottom:2px}
.rich p{margin:0 0 9px} .rich h4{margin:16px 0 8px;font-size:16px;color:var(--accent);border-bottom:2px solid var(--accent-soft);padding-bottom:4px}
.rich h4:first-child{margin-top:0} .rich b{color:#111a33}
.warn{background:var(--warn);border-color:var(--warn-line)} .warn ul{margin:6px 0 0;padding-left:20px} .warn li{margin:3px 0}
.pill{font-size:11px;font-weight:700;padding:1px 7px;border-radius:5px;margin-right:6px}
.pill.gap{background:#ffe1e1;color:#a01818}.pill.chk{background:#ffeccc;color:#8a5600}
details.grp{border:1px solid var(--line);border-radius:10px;margin:10px 0;background:#fff}
details.grp summary{cursor:pointer;padding:10px 16px;font-weight:700;background:var(--bg);border-radius:10px}
table.rc{border-collapse:collapse;width:100%} table.rc th,table.rc td{border-top:1px solid var(--line);padding:9px 14px;vertical-align:top;text-align:left;font-size:14px}
table.rc th{width:24%;color:var(--muted);font-weight:600} table.rc td p{margin:0 0 6px}
a.stu{color:#0a66c2;text-decoration:none;border-bottom:1px dashed #0a66c2} a.stu:hover{background:#e8f1fb}
a.stu::after{content:'in';display:inline-block;margin-left:5px;background:#0a66c2;color:#fff;font:700 10px/14px Arial;padding:0 4px;border-radius:3px;vertical-align:2px}
@media print{a.stu::after{display:none}}
.qcard{border-left:5px solid #17733a} .qcard .rich p{margin:0 0 6px}
.conf{display:inline-block;font:700 12px 'Segoe UI',Arial;padding:3px 10px;border-radius:999px;margin:0 6px 6px 0}
table.ev{border-collapse:collapse;width:100%} table.ev td{border-top:1px solid var(--line);padding:7px 8px;font-size:13.5px;vertical-align:top}
table.ev td:first-child{width:28px;text-align:center;font-size:15px}
ol.src{padding-left:20px;font-size:13px;word-break:break-all} a{color:var(--accent)}
#row{position:absolute;left:-99999px}
"""


BADGE = {"green": ("#e3f6e8", "#17733a", "2+ sources checked"), "yellow": ("#fff3d6", "#8a5600", "1 source"),
         "red": ("#ffe1e1", "#a01818", "not verified")}
STATUS = {"verified": ("✓", "#17733a", "Confirmed on the source page"), "blocked": ("?", "#8a5600", "Page could not be opened to check"),
          "not_found": ("✗", "#a01818", "Dropped: not supported by the source page"), "linkedin": ("in", "#0a66c2", "LinkedIn")}
FIELD_LABEL = {"total_funding": "Total funding", "latest_round_amount": "Latest round", "latest_round_type": "Round type",
               "latest_round_date": "Round date", "lead_investor": "Lead investor", "other_investors": "Other investors",
               "valuation": "Valuation", "revenue": "Revenue", "revenue_fy": "Revenue year", "what_it_does": "What it does",
               "sector": "Sector", "founded_year": "Founded", "hq_city": "HQ", "sub_brands": "Sub-brands",
               "founder_background": "Founder background", "scale_metric": "Scale", "recent_news": "Recent news"}


def badges_html(conf):
    out = []
    for g in ("Funding", "Valuation", "Revenue"):
        c = (conf or {}).get(g)
        if not c:
            continue
        bg, fg, txt = BADGE[c["level"]]
        tip = ", ".join(c.get("sources") or []) or "no checked source"
        out.append(f"<span class=conf style='background:{bg};color:{fg}' title='{H.escape(tip)}'>{g}: {txt}</span>")
    return "".join(out)


def page_html(row, meta, back_link=""):
    e = H.escape
    links = meta.get("student_links") or {}
    title = ""
    first = str(row.get("poc_profile", "")).split("\n")[0]
    if first.startswith("Current:"):
        title = first[len("Current:"):].strip().rstrip(".")
    chips = [f"<span class=chip>KAM: {e(row.get('kam') or '-')}</span>",
             f"<span class=chip>Call: {e(row.get('chat_date') or '-')} {e(row.get('chat_time') or '')}</span>",
             f"<span class=chip>Sector: {e(row.get('sector') or '-')}</span>",
             f"<span class=chip>Pitch: {'AI-First' if meta.get('pitch_track') == 'ai' else 'Functional'}</span>"]
    if meta.get("linkedin"):
        chips.append(f"<a class=chip href='{e(meta['linkedin'])}' target=_blank>LinkedIn ↗</a>")
    # summary cards
    cards = []
    for line in str(row.get("summary", "")).split("\n"):
        s = line.strip()
        if not s:
            continue
        m = re.match(r"^([A-Za-z\- ]{2,30}):\s*(.*)$", s)
        if m:
            cards.append(f"<div><b>{e(m.group(1))}</b>{_html_runs(m.group(2))}</div>")
        else:
            cards.append(f"<div>{_html_runs(s)}</div>")
    warn = "".join(f"<li><span class='pill gap'>GAP</span>{e(g)}</li>" for g in meta.get("gaps", [])) + \
           "".join(f"<li><span class='pill chk'>CHECK</span>{e(g)}</li>" for g in meta.get("checks", []) + meta.get("qa", []))
    groups = []
    for gname, cols in GROUPS:
        rows_html = "".join(f"<tr><th>{e(lbl)}</th><td class=rich>{rich_html(row.get(k, ''), links)}</td></tr>" for k, lbl in cols)
        groups.append(f"<details class=grp><summary>{e(gname)}</summary><table class=rc>{rows_html}</table></details>")
    src = "".join(f"<li><a href='{e(s)}' target=_blank>{e(s)}</a></li>" for s in meta.get("sources", []))
    facts = meta.get("facts") or []
    order = {"verified": 0, "blocked": 1, "linkedin": 2, "not_found": 3}
    ev_rows = "".join(
        f"<tr><td style='color:{STATUS.get(f.get('status'), ('', '#555', ''))[1]};font-weight:800' title='{e(STATUS.get(f.get('status'), ('', '', ''))[2])}'>"
        f"{STATUS.get(f.get('status'), ('•', '', ''))[0]}</td><td><b>{e(FIELD_LABEL.get(f.get('field'), f.get('field', '')))}</b></td>"
        f"<td{' style=text-decoration:line-through;color:#999' if f.get('status') == 'not_found' else ''}>{e(f.get('value', ''))}</td>"
        f"<td><a href='{e(f.get('source_url', ''))}' target=_blank>{e(f.get('domain', ''))}</a></td></tr>"
        for f in sorted(facts, key=lambda x: (order.get(x.get("status"), 9), x.get("field", ""))))
    evidence = (f"<div class=card><h2>Evidence <span class=tag>code-checked</span></h2><div style='margin-bottom:8px'>{badges_html(meta.get('confidence'))}</div>"
                f"<p style='color:var(--muted);font-size:13px;margin:0 0 8px'>✓ confirmed on the source page · ? page could not be opened · ✗ dropped, not on the page</p>"
                f"<table class=ev>{ev_rows}</table></div>") if facts else ""
    from pipeline import COLS
    cells = "".join(f"<td>{sheet_cell(row.get(k, ''), links)}</td>" for k in COLS)
    return f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Pre-Read · {e(row.get('poc_name', ''))} · {e(row.get('company', ''))}</title><style>{CSS}</style>
<div class=wrap>{back_link}
<div class=hero><h1>{e(row.get('poc_name', ''))}</h1><div class=sub>{e(title) or e(row.get('company', ''))}</div>
<div class=chips>{''.join(chips)}</div></div>
{f"<div style='margin:-4px 0 8px'>{badges_html(meta.get('confidence'))}</div>" if meta.get('confidence') else ""}
<div class=bar><button class=primary onclick="copyRow()">Copy row for Google Sheets</button>
<button onclick="copyText('fin')">Copy Final Pre-Read</button><button onclick="copyText('sumtxt')">Copy Summary</button>
<button onclick="copyText('qs')">Copy Questions</button><button onclick="window.print()">Print / PDF</button><span id=msg></span></div>
{f"<div class='card warn'><h2>⚠ Check before the call</h2><ul>{warn}</ul></div>" if warn else ""}
<div class=card><h2>Summary <span class=tag>for the call</span></h2><div class=sum>{''.join(cards)}</div></div>
{f"<div class='card qcard'><h2>Questions to ask <span class=tag>during the call</span></h2><div class=rich id=qs>{rich_html(row.get('poc_questions', ''), links)}</div></div>" if row.get('poc_questions') else ""}
<div class=card><h2>Final Pre-Read <span class=tag>read before</span></h2><div class=rich id=fin>{rich_html(row.get('final_preread', ''), links)}</div></div>
<div class=card><h2>Research columns <span class=tag>sheet view</span></h2>{''.join(groups)}</div>
{evidence}
{f"<div class=card><h2>Sources</h2><ol class=src>{src}</ol></div>" if src and not facts else ""}
<p style="color:var(--muted);font-size:12.5px">Generated {e(meta.get('generated', ''))}{' in ' + str(meta.get('seconds')) + 's' if meta.get('seconds') else ''}.</p>
<pre id=sumtxt style="display:none">{e(row.get('summary', ''))}</pre>
<table id=row><tr>{cells}</tr></table></div>
<script>
function flash(t){{const m=document.getElementById('msg');m.textContent=t;setTimeout(()=>m.textContent='',3000)}}
function copyRow(){{const t=document.getElementById('row');
 navigator.clipboard.write([new ClipboardItem({{'text/html':new Blob(['<meta charset=utf-8>'+t.outerHTML],{{type:'text/html'}}),'text/plain':new Blob([t.innerText],{{type:'text/plain'}})}})])
 .then(()=>flash('Row copied: click column A of an empty row in the Pre Reads tab and press Ctrl+V'))}}
function copyText(id){{const el=document.getElementById(id);
 if(el.tagName==='PRE'){{navigator.clipboard.writeText(el.textContent).then(()=>flash('Copied'));return}}
 navigator.clipboard.write([new ClipboardItem({{'text/html':new Blob(['<meta charset=utf-8>'+el.innerHTML],{{type:'text/html'}}),'text/plain':new Blob([el.innerText],{{type:'text/plain'}})}})])
 .then(()=>flash('Copied (student names keep their LinkedIn links in Docs / Gmail / Sheets)'))}}
</script>"""


# ------------------------------------------------------------------ Word
def write_docx(path, row, meta):
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    ACCENT = RGBColor(0x2F, 0x4F, 0xD8)
    MUTED = RGBColor(0x5B, 0x64, 0x78)

    def shade(cell, fill):
        pr = cell._tc.get_or_add_tcPr()
        sh = OxmlElement("w:shd")
        sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), fill)
        pr.append(sh)

    links = meta.get("student_links") or {}

    def add_link(p, text, url, size=None):
        rid = p.part.relate_to(url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True)
        hl = OxmlElement("w:hyperlink")
        hl.set(qn("r:id"), rid)
        r = OxmlElement("w:r")
        rpr = OxmlElement("w:rPr")
        for tag, val in (("w:b", None), ("w:color", "0A66C2"), ("w:u", "single")):
            el = OxmlElement(tag)
            if val:
                el.set(qn("w:val"), val)
            rpr.append(el)
        if size:
            sz = OxmlElement("w:sz")
            sz.set(qn("w:val"), str(int(size * 2)))
            rpr.append(sz)
        r.append(rpr)
        t = OxmlElement("w:t")
        t.text = text
        t.set(qn("xml:space"), "preserve")
        r.append(t)
        hl.append(r)
        p._p.append(hl)

    def add_runs(p, line, size=None):
        for t, b, link in segments(line, links):
            if link:
                add_link(p, t, link, size)
                continue
            r = p.add_run(t)
            r.bold = b
            if size:
                r.font.size = Pt(size)

    def rich(container, text, size=None, space=4, is_cell=False):
        use_first = is_cell
        for kind, s in blocks(text):
            if kind == "gap":
                continue
            if use_first:
                p, use_first = container.paragraphs[0], False
            else:
                p = container.add_paragraph()
            p.paragraph_format.space_after = Pt(space)
            if kind == "heading":
                r = p.add_run(s)
                r.bold = True
                r.font.color.rgb = ACCENT
                r.font.size = Pt((size or 10.5) + 1.5)
                p.paragraph_format.space_before = Pt(8)
            else:
                add_runs(p, s, size)

    def section(title):
        h = d.add_heading(title, level=1)
        for r in h.runs:
            r.font.color.rgb = ACCENT
            r.font.size = Pt(15)

    d = Document()
    st = d.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(10.5)
    for s in d.sections:
        s.left_margin = s.right_margin = Cm(1.9)
        s.top_margin = s.bottom_margin = Cm(1.6)

    # title block
    t = d.add_paragraph()
    r = t.add_run(row.get("poc_name", ""))
    r.bold = True; r.font.size = Pt(22); r.font.color.rgb = ACCENT
    first = str(row.get("poc_profile", "")).split("\n")[0].replace("Current:", "").strip().rstrip(".")
    p = d.add_paragraph()
    r = p.add_run(first or row.get("company", ""))
    r.font.size = Pt(12); r.bold = True
    p = d.add_paragraph()
    for lbl, val in (("KAM", row.get("kam")), ("Call", f"{row.get('chat_date', '')} {row.get('chat_time', '')}".strip()),
                     ("Sector", row.get("sector")), ("Pitch", "AI-First" if meta.get("pitch_track") == "ai" else "Functional")):
        a = p.add_run(f"{lbl}: "); a.bold = True; a.font.color.rgb = MUTED
        b = p.add_run(f"{val or '-'}    "); b.font.color.rgb = MUTED
    if meta.get("linkedin"):
        a = p.add_run("LinkedIn: "); a.bold = True; a.font.color.rgb = MUTED
        p.add_run(meta["linkedin"]).font.color.rgb = MUTED

    # summary as a shaded 2-col table
    section("Summary")
    tb = d.add_table(rows=0, cols=2)
    tb.alignment = WD_TABLE_ALIGNMENT.CENTER
    tb.style = "Table Grid"
    for line in str(row.get("summary", "")).split("\n"):
        s = line.strip()
        if not s:
            continue
        m = re.match(r"^([A-Za-z\- ]{2,30}):\s*(.*)$", s)
        c = tb.add_row().cells
        c[0].width, c[1].width = Cm(3.8), Cm(13.6)
        shade(c[0], "EEF1FD")
        c[0].paragraphs[0].add_run(m.group(1) if m else "").bold = True
        add_runs(c[1].paragraphs[0], m.group(2) if m else s)

    if row.get("poc_questions"):
        section("Questions to ask")
        rich(d, row["poc_questions"], space=3)

    section("Final Pre-Read")
    rich(d, row.get("final_preread", ""), space=5)

    if meta.get("gaps") or meta.get("checks") or meta.get("qa"):
        section("Check before the call")
        for g in meta.get("gaps", []):
            p = d.add_paragraph(style="List Bullet")
            a = p.add_run("GAP  "); a.bold = True; a.font.color.rgb = RGBColor(0xA0, 0x18, 0x18)
            p.add_run(g)
        for g in meta.get("checks", []) + meta.get("qa", []):
            p = d.add_paragraph(style="List Bullet")
            a = p.add_run("CHECK  "); a.bold = True; a.font.color.rgb = RGBColor(0x8A, 0x56, 0x00)
            p.add_run(g)

    section("Research columns")
    tb = d.add_table(rows=0, cols=2)
    tb.style = "Table Grid"
    for gname, cols in GROUPS:
        c = tb.add_row().cells
        m = c[0].merge(c[1])
        shade(m, "2F4FD8")
        r = m.paragraphs[0].add_run(gname.upper())
        r.bold = True; r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF); r.font.size = Pt(10)
        for k, lbl in cols:
            c = tb.add_row().cells
            c[0].width, c[1].width = Cm(4.2), Cm(13.2)
            shade(c[0], "F5F6FA")
            c[0].paragraphs[0].add_run(lbl).bold = True
            rich(c[1], row.get(k, ""), size=9.5, space=2, is_cell=True)

    facts = meta.get("facts") or []
    if facts:
        section("Evidence (code-checked)")
        conf = meta.get("confidence") or {}
        p = d.add_paragraph()
        for g in ("Funding", "Valuation", "Revenue"):
            if g in conf:
                fg = {"green": RGBColor(0x17, 0x73, 0x3A), "yellow": RGBColor(0x8A, 0x56, 0x00), "red": RGBColor(0xA0, 0x18, 0x18)}[conf[g]["level"]]
                a = p.add_run(f"{g}: {BADGE[conf[g]['level']][2]}    "); a.bold = True; a.font.color.rgb = fg
        tb = d.add_table(rows=1, cols=4)
        tb.style = "Table Grid"
        for i, h in enumerate(("", "Fact", "Value", "Source")):
            c = tb.rows[0].cells[i]; shade(c, "EEF1FD"); c.paragraphs[0].add_run(h).bold = True
        order = {"verified": 0, "blocked": 1, "linkedin": 2, "not_found": 3}
        for f in sorted(facts, key=lambda x: (order.get(x.get("status"), 9), x.get("field", ""))):
            c = tb.add_row().cells
            sym, _, _ = STATUS.get(f.get("status"), ("•", "", ""))
            c[0].paragraphs[0].add_run(sym).bold = True
            c[1].paragraphs[0].add_run(FIELD_LABEL.get(f.get("field"), f.get("field", ""))).bold = True
            rv = c[2].paragraphs[0].add_run(f.get("value", ""))
            rv.font.strike = f.get("status") == "not_found"
            if f.get("source_url"):
                add_link(c[3].paragraphs[0], f.get("domain") or f["source_url"], f["source_url"], 9)
            for cell, w in zip(c, (Cm(0.8), Cm(3.4), Cm(9), Cm(4.2))):
                cell.width = w
    elif meta.get("sources"):
        section("Sources")
        for s in meta["sources"]:
            p = d.add_paragraph(style="List Number")
            r = p.add_run(s); r.font.size = Pt(9)
    f = d.add_paragraph()
    r = f.add_run(f"Generated {meta.get('generated', '')}")
    r.italic = True; r.font.size = Pt(8.5); r.font.color.rgb = MUTED
    d.save(path)


def rerender_all():
    import pipeline
    n = 0
    for j in sorted(pipeline.OUT.glob("*.json")):
        d = json.loads(j.read_text(encoding="utf-8"))
        row, meta = d["row"], d["meta"]
        meta["student_links"] = links_in(row.get("relevant_students", "") + "\n" + row.get("final_preread", ""))
        j.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        (j.with_suffix(".html")).write_text(page_html(row, meta), encoding="utf-8")
        write_docx(j.with_suffix(".docx"), row, meta)
        n += 1
    print(f"re-rendered {n} pre-reads")


if __name__ == "__main__":
    rerender_all()
