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


def safe_href(u):
    """Only http(s) links are ever emitted (blocks javascript:, data:, file:, UNC paths)."""
    u = str(u or "").strip()
    return u if re.match(r"^https?://[^\s]+$", u, re.I) else ""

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
        if safe_href(link):
            e = f"<a class=stu href='{H.escape(safe_href(link))}' target=_blank rel=noopener title='Open LinkedIn'>{H.escape(t)}</a>"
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
        if safe_href(link):
            e = f"<a href='{H.escape(safe_href(link))}'>{e}</a>"
        return f"<b>{e}</b>" if b else e
    lines = []
    for line in str(text or "").split("\n"):
        lines.append("".join(run(*r) for r in segments(line.strip(), links)) if line.strip() else "")
    return "<br>".join(lines)


LOGO_FILE = Path(__file__).parent / "static" / "mesa-logo.png"
LOGO_URL = "/static/mesa-logo.png"


def logo_data_uri():
    """Mesa logo as a data: URI so saved .html files work when opened straight from disk."""
    import base64
    try:
        return "data:image/png;base64," + base64.b64encode(LOGO_FILE.read_bytes()).decode()
    except OSError:
        return LOGO_URL


FONT_LINK = ("<link rel=preconnect href='https://fonts.googleapis.com'><link rel=preconnect href='https://fonts.gstatic.com' crossorigin>"
             "<link href='https://fonts.googleapis.com/css2?family=Manrope:wght@400;500;600;700;800&display=swap' rel=stylesheet>")

# Mesa brand (mesaschool.co): ink #0B1818, green #6ED190, lime #D9E38A, cream #FEFAF5
CSS = """
:root{--ink:#0B1818;--ink2:#0E1818;--text:#333333;--muted:#5C6C68;--muted2:#888888;--line:#D0D0D0;--line2:#C5C5C5;
 --bg:#FEFAF5;--green:#6ED190;--green-d:#1F7A4A;--green-soft:#EAF8EF;--lime:#D9E38A;--lime-soft:#F4F7DC;--warn:#FFF6E0;--warn-line:#F0C36D}
*{box-sizing:border-box} html{-webkit-text-size-adjust:100%}
body{font:15px/1.6 Manrope,'Segoe UI',system-ui,Arial,sans-serif;margin:0;background:var(--bg);color:var(--text)}
b,strong{color:var(--ink);font-weight:700}
a{color:var(--green-d);text-decoration-color:rgba(31,122,74,.35);text-underline-offset:2px} a:hover{color:var(--ink);text-decoration-color:var(--green)}
.top{background:var(--ink);color:#fff}
.top .in{max-width:1020px;margin:0 auto;padding:14px 20px 22px}
.toprow{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:44px}
.brandtxt{font-size:12px;font-weight:700;letter-spacing:1.4px;text-transform:uppercase;color:var(--lime)}
.nav{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:13px;font-weight:600} .nav:empty{display:none}
.nav a{color:#fff;text-decoration:none;opacity:.85} .nav a:hover{opacity:1;color:var(--lime)}
.logo{height:40px;width:auto;display:block;flex:0 0 auto;margin-left:auto}
.hero{padding-top:14px} .hero h1{margin:0;font-size:30px;line-height:1.2;font-weight:800;letter-spacing:-.3px;color:#fff}
.hero .sub{color:rgba(255,255,255,.82);font-size:15.5px;margin-top:4px}
.chips{margin-top:14px;display:flex;flex-wrap:wrap;gap:8px}
.chip{background:rgba(255,255,255,.07);border:1px solid rgba(255,255,255,.18);border-radius:999px;padding:3px 12px;font-size:13px;color:#fff;text-decoration:none}
.chips .sep{display:none} .chip i{font-style:normal;color:var(--lime);font-weight:700} a.chip{background:var(--green);border-color:var(--green);color:var(--ink);font-weight:700}
.wrap{max-width:1020px;margin:0 auto;padding:14px 20px 60px}
.badges{margin:2px 0 4px}
.bar{position:sticky;top:0;z-index:5;background:rgba(254,250,245,.96);backdrop-filter:blur(4px);padding:10px 0;margin-bottom:4px;display:flex;gap:8px;flex-wrap:wrap;align-items:center;border-bottom:1px solid #EDE7DD}
.bar button{padding:8px 14px;border-radius:999px;border:1px solid var(--line2);background:#fff;cursor:pointer;font:600 13px Manrope,'Segoe UI',Arial,sans-serif;color:var(--ink)}
.bar button:hover{background:var(--lime-soft);border-color:var(--lime)}
.bar button.primary{background:var(--green);border-color:var(--green);color:var(--ink)} .bar button.primary:hover{background:#5CC481}
.bar button.dark{background:var(--ink);border-color:var(--ink);color:#fff} .bar button.dark:hover{background:#1d2b2b}
.card{background:#fff;border:1px solid var(--line);border-radius:14px;padding:18px 22px;margin:14px 0}
.card h2{margin:0 0 12px;font-size:18px;font-weight:800;color:var(--ink);display:flex;align-items:center;flex-wrap:wrap;gap:8px}
.tag{font-size:10.5px;font-weight:700;letter-spacing:.7px;text-transform:uppercase;background:var(--lime);color:var(--ink);padding:2px 9px;border-radius:999px}
.sum{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:10px}
.sum>div{background:var(--bg);border-radius:10px;padding:10px 14px;border-left:4px solid var(--green)}
.sum>div>b.lbl{display:block;color:var(--muted);font-size:11.5px;text-transform:uppercase;letter-spacing:.7px;margin-bottom:2px}
.sum .colon{display:none}
.rich p{margin:0 0 9px} .rich h4{margin:18px 0 8px;font-size:16px;font-weight:800;color:var(--ink);border-bottom:2px solid var(--lime);padding-bottom:4px}
.rich h4:first-child{margin-top:0}
.warn{background:var(--warn);border-color:var(--warn-line)} .warn ul{margin:6px 0 0;padding-left:20px} .warn li{margin:3px 0}
.pill{font-size:11px;font-weight:700;padding:1px 7px;border-radius:5px;margin-right:6px}
.pill.gap{background:#ffe1e1;color:#a01818}.pill.chk{background:#ffeccc;color:#8a5600}
details.grp{border:1px solid var(--line);border-radius:10px;margin:10px 0;background:#fff;overflow:hidden}
details>summary{cursor:pointer;list-style:none} details>summary::-webkit-details-marker{display:none}
details>summary::before{content:'+';display:inline-block;width:20px;height:20px;line-height:19px;text-align:center;border-radius:50%;background:var(--lime);color:var(--ink);font-weight:800;margin-right:10px;flex:0 0 auto}
details[open]>summary::before{content:'\\2212'}
details.grp>summary{padding:10px 16px;font-weight:700;color:var(--ink);background:var(--bg);display:flex;align-items:center}
details.grp[open]>summary{border-bottom:1px solid var(--line)}
table.rc{border-collapse:collapse;width:100%} table.rc th,table.rc td{border-top:1px solid #EEE9E1;padding:9px 14px;vertical-align:top;text-align:left;font-size:14px}
table.rc tr:first-child th,table.rc tr:first-child td{border-top:0}
table.rc th{width:24%;color:var(--muted);font-weight:700} table.rc td p{margin:0 0 6px}
a.stu{color:#0a66c2;text-decoration:none;border-bottom:1px dashed #0a66c2} a.stu:hover{background:#e8f1fb}
a.stu::after{content:'in';display:inline-block;margin-left:5px;background:#0a66c2;color:#fff;font:700 10px/14px Arial;padding:0 4px;border-radius:3px;vertical-align:2px}
.qcard{border-left:6px solid var(--green);background:linear-gradient(90deg,var(--green-soft),#fff 60%)} .qcard .rich p{margin:0 0 7px}
.conf{display:inline-block;font:700 12px Manrope,'Segoe UI',Arial,sans-serif;padding:3px 10px;border-radius:999px;margin:0 6px 6px 0}
details.evid{padding:0} details.evid>summary{display:flex;align-items:center;padding:16px 22px}
details.evid>summary h2{margin:0;font-size:17px;flex:1} details.evid .body{padding:0 22px 18px}
.evnote{color:var(--muted);font-size:13px;margin:0 0 8px}
.tscroll{overflow-x:auto}
table.ev{border-collapse:collapse;width:100%} table.ev td{border-top:1px solid #EEE9E1;padding:7px 8px;font-size:13.5px;vertical-align:top}
table.ev td:first-child{width:28px;text-align:center;font-size:15px} table.ev td:last-child{white-space:nowrap}
ol.src{padding-left:20px;font-size:13px;word-break:break-all}
.foot{color:var(--muted2);font-size:12.5px}
#row{position:absolute;left:-99999px}
#toast{position:fixed;left:50%;bottom:24px;transform:translateX(-50%) translateY(20px);background:var(--ink);color:#fff;padding:10px 18px;border-radius:999px;
 font-weight:600;font-size:13.5px;box-shadow:0 6px 24px rgba(11,24,24,.25);opacity:0;pointer-events:none;transition:all .2s;z-index:50;max-width:92vw;text-align:center}
#toast.on{opacity:1;transform:translateX(-50%) translateY(0)} #toast::before{content:'\\2713  ';color:var(--green);font-weight:800}
@media(max-width:640px){
 .top .in,.wrap{padding-left:14px;padding-right:14px} .hero h1{font-size:24px} .logo{height:32px}
 .card{padding:14px 15px;border-radius:12px} details.evid>summary{padding:14px 15px} details.evid .body{padding:0 15px 14px}
 .sum{grid-template-columns:1fr} .bar{gap:6px;position:static} .bar button{padding:7px 11px;font-size:12.5px}
 table.rc th,table.rc td{display:block;width:auto;padding:6px 12px} table.rc th{padding-top:10px;border-top:1px solid #EEE9E1} table.rc td{border-top:0}
 table.ev td{font-size:12.5px;padding:6px 5px}
}
@media print{
 @page{margin:12mm 11mm}
 *{-webkit-print-color-adjust:exact;print-color-adjust:exact}
 body{background:#fff;font-size:11.5pt}
 .bar,.nav,#toast,button,.noprint{display:none!important}
 .top .in{padding:10px 16px 14px} .logo{height:34px} .hero h1{font-size:22pt}
 .wrap{max-width:none;padding:8px 0 0}
 .card{border-color:#D0D0D0;margin:10px 0;break-inside:auto}
 .sum>div,.warn,.qcard,table.rc tr,table.ev tr,.rich p{break-inside:avoid;page-break-inside:avoid}
 .card h2,.rich h4,details>summary{break-after:avoid;page-break-after:avoid}
 details>summary::before{display:none}
 details.grp,details.evid{overflow:visible}
 a{color:var(--green-d);text-decoration:underline} a.stu{color:#0a66c2;border-bottom:0;text-decoration:underline} a.stu::after{display:none}
 #row{display:none}
}
"""

JS = r"""
function toast(t){let el=document.getElementById('toast');el.textContent=t||'Copied';el.classList.add('on');clearTimeout(window._tt);window._tt=setTimeout(()=>el.classList.remove('on'),2600)}
function flash(t){toast(t)}
/* clone a node with every <details> open and UI-only bits removed, so copies include collapsed content */
function prep(node,forHtml){const c=node.cloneNode(true);
 c.querySelectorAll('button,script,style,img,.nocopy,.noprint').forEach(x=>x.remove());
 if(forHtml){c.querySelectorAll('.tag').forEach(x=>x.remove());
  c.querySelectorAll('summary').forEach(s=>{const h=s.querySelector('h2');const n=document.createElement(h?'h2':'h3');n.innerHTML=h?h.innerHTML:s.innerHTML;s.replaceWith(n)});
  c.querySelectorAll('details').forEach(d=>{const n=document.createElement('div');n.innerHTML=d.innerHTML;d.replaceWith(n)})}
 else c.querySelectorAll('details').forEach(d=>d.setAttribute('open',''));
 return c}
const BLOCK=/^(P|DIV|H1|H2|H3|H4|H5|H6|LI|TR|TH|TD|SUMMARY|DETAILS|TABLE|UL|OL|SECTION|HEADER|PRE|BLOCKQUOTE)$/;
/* plain text from the DOM (uses text nodes, not innerText, so hidden/collapsed content is included) */
function toText(root){let out='';const nl=()=>{if(out&&!out.endsWith('\n'))out+='\n'};
 (function walk(n){if(n.nodeType===3){out+=n.nodeValue.replace(/\s+/g,' ');return}
  if(n.nodeType!==1)return;const t=n.tagName;
  if(/^(BUTTON|SCRIPT|STYLE)$/.test(t)||n.classList.contains('nocopy')||n.classList.contains('tag'))return;
  if(t==='BR'){out+='\n';return}
  if(t==='PRE'){nl();out+=n.textContent.trim()+'\n';return}
  if(t==='TR'&&n.closest('table.ev')){nl();out+=[...n.children].map(c=>c.textContent.replace(/\s+/g,' ').trim()).filter(Boolean).join(' | ')+'\n';return}
  const blk=BLOCK.test(t);if(blk)nl();
  if(/^H[1-3]$/.test(t)||t==='SUMMARY'){if(out&&!out.endsWith('\n\n'))out+='\n'}
  if(t==='LI'){const p=n.parentElement;out+=p&&p.tagName==='OL'?([...p.children].indexOf(n)+1)+'. ':'• '}
  n.childNodes.forEach(walk);
  if(t==='TH')out+=':';
  if(blk)nl()})(root);
 return out.split('\n').map(l=>l.replace(/^ +| +$/g,'')).join('\n').replace(/\n{3,}/g,'\n\n').trim()+'\n'}
function legacyCopy(html,text){const d=document.createElement('div');d.contentEditable='true';d.style.cssText='position:fixed;left:-9999px;top:0';
 d.innerHTML=html||'';if(!html)d.textContent=text;document.body.appendChild(d);const r=document.createRange();r.selectNodeContents(d);
 const s=getSelection();s.removeAllRanges();s.addRange(r);let ok=false;try{ok=document.execCommand('copy')}catch(e){}s.removeAllRanges();d.remove();return ok}
function writeClip(html,text,msg){const done=()=>toast(msg);
 if(navigator.clipboard&&window.ClipboardItem&&html){return navigator.clipboard.write([new ClipboardItem({'text/html':new Blob(['<meta charset=utf-8>'+html],{type:'text/html'}),
  'text/plain':new Blob([text],{type:'text/plain'})})]).then(done,()=>{legacyCopy(html,text)?done():toast('Copy blocked by the browser')})}
 if(navigator.clipboard&&!html)return navigator.clipboard.writeText(text).then(done,()=>{legacyCopy('',text)?done():toast('Copy blocked by the browser')});
 legacyCopy(html,text)?done():toast('Copy blocked by the browser')}
function copyRow(){const t=document.getElementById('row');
 writeClip(t.outerHTML,t.innerText,'Row copied: click column A of an empty row in the Pre Reads tab and press Ctrl+V')}
function copyText(id){const el=document.getElementById(id);
 if(el.tagName==='PRE'){writeClip('',el.textContent.trim()+'\n','Copied');return}
 writeClip(prep(el,true).innerHTML,toText(prep(el,false)),'Copied (student names keep their LinkedIn links)')}
function copyAll(){const hs=[],ts=[];document.querySelectorAll('[data-copy]').forEach(s=>{hs.push(prep(s,true).innerHTML);ts.push(toText(prep(s,false)))});
 writeClip(hs.join(''),ts.join('\n'),'Whole pre-read copied (bold + links kept in Docs / Sheets / Gmail)')}
/* print: open every collapsed section, restore afterwards */
let _closed=[];
window.addEventListener('beforeprint',()=>{_closed=[...document.querySelectorAll('details:not([open])')];_closed.forEach(d=>d.open=true)});
window.addEventListener('afterprint',()=>{_closed.forEach(d=>d.open=false);_closed=[]});
function doPrint(){window.dispatchEvent(new Event('beforeprint'));setTimeout(()=>window.print(),50)}
"""


def badges_html(conf):
    out = []
    for g in ("Funding", "Valuation", "Revenue"):
        c = (conf or {}).get(g)
        if not c:
            continue
        bg, fg, txt = BADGE.get(c.get("level"), BADGE["red"])
        tip = ", ".join(c.get("sources") or []) or "no checked source"
        out.append(f"<span class=conf style='background:{bg};color:{fg}' title='{H.escape(tip)}'>{g}: {txt}</span>")
    return "".join(out)


BADGE = {"green": ("#e3f6e8", "#17733a", "2+ sources checked"), "yellow": ("#fff3d6", "#8a5600", "1 source"),
         "red": ("#ffe1e1", "#a01818", "not verified")}
STATUS = {"verified": ("✓", "#17733a", "Confirmed on the source page"), "blocked": ("?", "#8a5600", "Page could not be opened to check"),
          "not_found": ("✗", "#a01818", "Dropped: not supported by the source page"), "linkedin": ("in", "#0a66c2", "LinkedIn")}
FIELD_LABEL = {"total_funding": "Total funding", "latest_round_amount": "Latest round", "latest_round_type": "Round type",
               "latest_round_date": "Round date", "lead_investor": "Lead investor", "other_investors": "Other investors",
               "valuation": "Valuation", "revenue": "Revenue", "revenue_fy": "Revenue year", "what_it_does": "What it does",
               "sector": "Sector", "founded_year": "Founded", "hq_city": "HQ", "sub_brands": "Sub-brands",
               "founder_background": "Founder background", "scale_metric": "Scale", "recent_news": "Recent news"}


def page_html(row, meta, back_link="", logo_src=None):
    """Standalone pre-read page. back_link: optional nav HTML for the header; logo_src defaults to an embedded data URI."""
    e = H.escape
    links = meta.get("student_links") or {}
    logo_src = logo_src or logo_data_uri()
    title = ""
    first = str(row.get("poc_profile", "")).split("\n")[0]
    if first.startswith("Current:"):
        title = first[len("Current:"):].strip().rstrip(".")
    chips = [f"<span class=chip><i>KAM:</i> {e(row.get('kam') or '-')}</span>",
             f"<span class=chip><i>Call:</i> {e(row.get('chat_date') or '-')} {e(row.get('chat_time') or '')}</span>",
             f"<span class=chip><i>Sector:</i> {e(row.get('sector') or '-')}</span>",
             f"<span class=chip><i>Pitch:</i> {'AI-First' if meta.get('pitch_track') == 'ai' else 'Functional'}</span>"]
    if safe_href(meta.get("linkedin")):
        chips.append(f"<a class=chip href='{e(safe_href(meta['linkedin']))}' target=_blank rel=noopener>LinkedIn ↗</a>")
    # summary cards
    cards = []
    for line in str(row.get("summary", "")).split("\n"):
        s = line.strip()
        if not s:
            continue
        m = re.match(r"^([A-Za-z\- ]{2,30}):\s*(.*)$", s)
        if m:
            cards.append(f"<div><b class=lbl>{e(m.group(1))}<span class=colon>:</span></b> {_html_runs(m.group(2))}</div>")
        else:
            cards.append(f"<div>{_html_runs(s)}</div>")
    warn = "".join(f"<li><span class='pill gap'>GAP</span> {e(g)}</li>" for g in meta.get("gaps", [])) + \
           "".join(f"<li><span class='pill chk'>CHECK</span> {e(g)}</li>" for g in meta.get("checks", []) + meta.get("qa", []))
    groups = []
    for gname, cols in GROUPS:
        rows_html = "".join(f"<tr><th>{e(lbl)}</th><td class=rich>{rich_html(row.get(k, ''), links)}</td></tr>" for k, lbl in cols)
        groups.append(f"<details class=grp><summary>{e(gname)}</summary><table class=rc>{rows_html}</table></details>")
    src = "".join(f"<li><a href='{e(safe_href(s))}' target=_blank rel=noopener>{e(s)}</a></li>" if safe_href(s) else f"<li>{e(s)}</li>"
                  for s in meta.get("sources", []))
    facts = meta.get("facts") or []
    order = {"verified": 0, "blocked": 1, "linkedin": 2, "not_found": 3}
    ev_rows = "".join(
        f"<tr><td style='color:{STATUS.get(f.get('status'), ('', '#555', ''))[1]};font-weight:800' title='{e(STATUS.get(f.get('status'), ('', '', ''))[2])}'>"
        f"{STATUS.get(f.get('status'), ('•', '', ''))[0]}</td><td><b>{e(FIELD_LABEL.get(f.get('field'), f.get('field', '')))}</b></td>"
        f"<td{' style=text-decoration:line-through;color:#999' if f.get('status') == 'not_found' else ''}>{e(f.get('value', ''))}</td>"
        + (f"<td><a href='{e(safe_href(f.get('source_url')))}' target=_blank rel=noopener>{e(f.get('domain', ''))}</a></td></tr>"
           if safe_href(f.get("source_url")) else f"<td>{e(f.get('domain', ''))}</td></tr>")
        for f in sorted(facts, key=lambda x: (order.get(x.get("status"), 9), x.get("field", ""))))
    n_ver = sum(1 for f in facts if f.get("status") == "verified")
    if facts:
        evidence = (f"<details class='card evid' id=evidence data-copy><summary><h2>Evidence &amp; sources ({len(facts)} facts, {n_ver} verified)"
                    f" <span class=tag>code-checked</span></h2></summary><div class=body>"
                    f"<div style='margin-bottom:8px'>{badges_html(meta.get('confidence'))}</div>"
                    f"<p class=evnote>✓ confirmed on the source page · ? page could not be opened · ✗ dropped, not on the page</p>"
                    f"<div class=tscroll><table class=ev>{ev_rows}</table></div></div></details>")
    elif src:
        evidence = (f"<details class='card evid' id=evidence data-copy><summary><h2>Evidence &amp; sources ({len(meta.get('sources', []))} sources, 0 verified)</h2>"
                    f"</summary><div class=body><ol class=src>{src}</ol></div></details>")
    else:
        evidence = ""
    from pipeline import COLS
    cells = "".join(f"<td>{sheet_cell(row.get(k, ''), links)}</td>" for k in COLS)
    conf = badges_html(meta.get("confidence"))
    return f"""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Pre-Read · {e(row.get('poc_name', ''))} · {e(row.get('company', ''))}</title>{FONT_LINK}<style>{CSS}</style>
<header class=top data-copy><div class=in>
<div class=toprow><div><div class='brandtxt nocopy'>KAM Pre-Read</div><nav class='nav nocopy'>{back_link}</nav></div><img class=logo src="{logo_src}" alt="Mesa School of Business" width=113 height=40></div>
<div class=hero><h1>{e(row.get('poc_name', ''))}</h1><div class=sub>{e(title) or e(row.get('company', ''))}</div>
<div class=chips>{'<span class=sep> · </span>'.join(chips)}</div></div></div></header>
<div class=wrap>
{f"<div class=badges>{conf}</div>" if conf else ""}
<div class=bar><button class=dark onclick="copyAll()">Copy all</button><button class=primary onclick="copyRow()">Copy row for Google Sheets</button>
<button onclick="copyText('fin')">Copy Final Pre-Read</button><button onclick="copyText('sumtxt')">Copy Summary</button>
{"<button onclick=\"copyText('qs')\">Copy Questions</button>" if row.get('poc_questions') else ""}<button onclick="doPrint()">Print / PDF</button></div>
{f"<div class='card warn' data-copy><h2>⚠ Check before the call</h2><ul>{warn}</ul></div>" if warn else ""}
<div class=card data-copy><h2>Summary <span class=tag>for the call</span></h2><div class=sum>{''.join(cards)}</div></div>
{f"<div class='card qcard' data-copy><h2>Questions to ask <span class=tag>during the call</span></h2><div class=rich id=qs>{rich_html(row.get('poc_questions', ''), links)}</div></div>" if row.get('poc_questions') else ""}
<div class=card data-copy><h2>Final Pre-Read <span class=tag>read before</span></h2><div class=rich id=fin>{rich_html(row.get('final_preread', ''), links)}</div></div>
<div class=card data-copy><h2>Research columns <span class=tag>sheet view</span></h2>{''.join(groups)}</div>
{evidence}
<p class=foot>Generated {e(meta.get('generated', ''))}{' in ' + str(meta.get('seconds')) + 's' if meta.get('seconds') else ''}.</p>
<pre id=sumtxt style="display:none">{e(row.get('summary', ''))}</pre>
<table id=row><tr>{cells}</tr></table></div>
<div id=toast role=status aria-live=polite></div>
<script>{JS}</script></html>"""


# ------------------------------------------------------------------ Word
def write_docx(path, row, meta):
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    # Mesa brand: ink #0B1818, green #6ED190, lime #D9E38A, cream #FEFAF5
    FONT = "Manrope"          # Word falls back to a similar sans if Manrope isn't installed
    INK = RGBColor(0x0B, 0x18, 0x18)
    ACCENT = INK
    TEXT = RGBColor(0x33, 0x33, 0x33)
    MUTED = RGBColor(0x5C, 0x6C, 0x68)
    GREEN_D = RGBColor(0x1F, 0x7A, 0x4A)

    def shade(cell, fill):
        pr = cell._tc.get_or_add_tcPr()
        sh = OxmlElement("w:shd")
        sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), fill)
        pr.append(sh)

    def set_font(style_font, name):
        """Set a font everywhere (ascii/hAnsi/cs/eastAsia) and drop theme-font overrides."""
        style_font.name = name
        rpr = style_font._element.get_or_add_rPr()
        rf = rpr.find(qn("w:rFonts"))
        if rf is None:
            rf = OxmlElement("w:rFonts"); rpr.append(rf)
        for k in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            rf.set(qn(k), name)
        for k in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme", "w:eastAsiaTheme"):
            if rf.get(qn(k)) is not None:
                del rf.attrib[qn(k)]

    def rule(p, color="6ED190", size=12, space=4):
        """Bottom border on a paragraph (accent rule under headings)."""
        ppr = p._p.get_or_add_pPr()
        bd = OxmlElement("w:pBdr")
        bt = OxmlElement("w:bottom")
        bt.set(qn("w:val"), "single"); bt.set(qn("w:sz"), str(size)); bt.set(qn("w:space"), str(space)); bt.set(qn("w:color"), color)
        bd.append(bt); ppr.append(bd)

    def borders(tbl, color="D0D0D0"):
        tblpr = tbl._tbl.tblPr
        bd = OxmlElement("w:tblBorders")
        for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
            el = OxmlElement(f"w:{side}")
            el.set(qn("w:val"), "single"); el.set(qn("w:sz"), "4"); el.set(qn("w:space"), "0"); el.set(qn("w:color"), color)
            bd.append(el)
        tblpr.append(bd)

    def no_borders(tbl):
        tblpr = tbl._tbl.tblPr
        bd = OxmlElement("w:tblBorders")
        for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
            el = OxmlElement(f"w:{side}"); el.set(qn("w:val"), "nil"); bd.append(el)
        tblpr.append(bd)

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
            if safe_href(link):
                add_link(p, t, safe_href(link), size)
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
        h.paragraph_format.space_before = Pt(16)
        h.paragraph_format.space_after = Pt(6)
        h.paragraph_format.keep_with_next = True
        rule(h)
        for r in h.runs:
            r.font.color.rgb = INK
            r.font.size = Pt(15)
            r.font.bold = True

    d = Document()
    st = d.styles["Normal"]
    set_font(st.font, FONT)
    st.font.size = Pt(10.5)
    st.font.color.rgb = TEXT
    for sname in ("Heading 1", "Heading 2", "Title", "List Bullet", "List Number"):
        try:
            set_font(d.styles[sname].font, FONT)
            if sname.startswith("Heading") or sname == "Title":
                d.styles[sname].font.color.rgb = INK
        except KeyError:
            pass
    for s in d.sections:
        s.left_margin = s.right_margin = Cm(1.9)
        s.top_margin = Cm(1.4); s.bottom_margin = Cm(1.6)
        s.header_distance = Cm(0.7)
        # header bar: dark ink band, label left, Mesa logo top-right (white logo needs the dark fill)
        hdr = s.header
        hdr.is_linked_to_previous = False
        ht = hdr.add_table(rows=1, cols=2, width=s.page_width - s.left_margin - s.right_margin)
        no_borders(ht)
        hl, hr = ht.rows[0].cells
        hl.width, hr.width = Cm(12.2), Cm(5.2)
        for c in (hl, hr):
            shade(c, "0B1818")
        from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
        hl.vertical_alignment = hr.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        lp = hl.paragraphs[0]
        lr = lp.add_run("KAM PRE-READ"); lr.bold = True; lr.font.size = Pt(8.5); lr.font.color.rgb = RGBColor(0xD9, 0xE3, 0x8A)
        lr2 = lp.add_run(f"   {row.get('poc_name', '')} · {row.get('company', '')}"); lr2.font.size = Pt(8.5); lr2.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        rp = hr.paragraphs[0]
        rp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        rp.paragraph_format.space_before = Pt(3); rp.paragraph_format.space_after = Pt(3)
        if LOGO_FILE.exists():
            rp.add_run().add_picture(str(LOGO_FILE), height=Cm(0.95))
        else:
            rr = rp.add_run("Mesa School of Business"); rr.bold = True; rr.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        hp = hdr.paragraphs[0]
        hp.paragraph_format.space_after = Pt(0)
        hp.paragraph_format.line_spacing = Pt(1)
        ftr = s.footer.paragraphs[0]
        fr = ftr.add_run("Mesa School of Business · KAM pre-read · internal")
        fr.font.size = Pt(8); fr.font.color.rgb = MUTED

    # title block
    t = d.add_paragraph()
    t.paragraph_format.space_before = Pt(6)
    r = t.add_run(row.get("poc_name", ""))
    r.bold = True; r.font.size = Pt(24); r.font.color.rgb = INK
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
        add_link(p, meta["linkedin"], meta["linkedin"], 10.5)
    rule(p, color="D9E38A", size=18, space=6)

    # summary as a shaded 2-col table
    section("Summary")
    tb = d.add_table(rows=0, cols=2)
    tb.alignment = WD_TABLE_ALIGNMENT.CENTER
    tb.style = "Table Grid"
    borders(tb)
    for line in str(row.get("summary", "")).split("\n"):
        s = line.strip()
        if not s:
            continue
        m = re.match(r"^([A-Za-z\- ]{2,30}):\s*(.*)$", s)
        c = tb.add_row().cells
        c[0].width, c[1].width = Cm(3.8), Cm(13.6)
        shade(c[0], "F4F7DC")
        lb = c[0].paragraphs[0].add_run(m.group(1) if m else ""); lb.bold = True; lb.font.color.rgb = INK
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
    borders(tb)
    for gname, cols in GROUPS:
        c = tb.add_row().cells
        m = c[0].merge(c[1])
        shade(m, "0B1818")
        r = m.paragraphs[0].add_run(gname.upper())
        r.bold = True; r.font.color.rgb = RGBColor(0x6E, 0xD1, 0x90); r.font.size = Pt(10)
        for k, lbl in cols:
            c = tb.add_row().cells
            c[0].width, c[1].width = Cm(4.2), Cm(13.2)
            shade(c[0], "FEFAF5")
            c[0].paragraphs[0].add_run(lbl).bold = True
            rich(c[1], row.get(k, ""), size=9.5, space=2, is_cell=True)

    facts = meta.get("facts") or []
    if facts:
        section(f"Evidence & sources ({len(facts)} facts, {sum(1 for x in facts if x.get('status') == 'verified')} verified)")
        conf = meta.get("confidence") or {}
        p = d.add_paragraph()
        for g in ("Funding", "Valuation", "Revenue"):
            if g in conf:
                fg = {"green": RGBColor(0x17, 0x73, 0x3A), "yellow": RGBColor(0x8A, 0x56, 0x00), "red": RGBColor(0xA0, 0x18, 0x18)}[conf[g]["level"]]
                a = p.add_run(f"{g}: {BADGE[conf[g]['level']][2]}    "); a.bold = True; a.font.color.rgb = fg
        tb = d.add_table(rows=1, cols=4)
        tb.style = "Table Grid"
        borders(tb)
        for i, h in enumerate(("", "Fact", "Value", "Source")):
            c = tb.rows[0].cells[i]; shade(c, "6ED190"); hr_ = c.paragraphs[0].add_run(h); hr_.bold = True; hr_.font.color.rgb = INK
        order = {"verified": 0, "blocked": 1, "linkedin": 2, "not_found": 3}
        for f in sorted(facts, key=lambda x: (order.get(x.get("status"), 9), x.get("field", ""))):
            c = tb.add_row().cells
            sym, _, _ = STATUS.get(f.get("status"), ("•", "", ""))
            c[0].paragraphs[0].add_run(sym).bold = True
            c[1].paragraphs[0].add_run(FIELD_LABEL.get(f.get("field"), f.get("field", ""))).bold = True
            rv = c[2].paragraphs[0].add_run(f.get("value", ""))
            rv.font.strike = f.get("status") == "not_found"
            if safe_href(f.get("source_url")):
                add_link(c[3].paragraphs[0], f.get("domain") or f["source_url"], safe_href(f["source_url"]), 9)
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
    _declare_font(d, FONT, "Segoe UI")
    d.save(path)


def _declare_font(doc, name, alt):
    """Declare `name` in word/fontTable.xml as a sans (swiss) font with altName `alt`, so Word on a machine
    without Manrope substitutes a sans font instead of its default serif."""
    import re as _re
    for part in doc.part.package.iter_parts():
        if str(part.partname) != "/word/fontTable.xml":
            continue
        xml = part.blob.decode("utf-8")
        if f'w:name="{name}"' in xml:
            return
        entry = (f'<w:font w:name="{name}"><w:altName w:val="{alt}"/><w:panose1 w:val="020B0604020202020204"/>'
                 f'<w:charset w:val="00"/><w:family w:val="swiss"/><w:pitch w:val="variable"/></w:font>')
        xml = _re.sub(r"(</w:fonts>)", entry + r"\1", xml, count=1)
        part._blob = xml.encode("utf-8")
        return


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
