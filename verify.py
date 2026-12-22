"""Check that each researched fact is really on its source page.

verify_facts(facts) -> facts with status: verified | not_found | blocked | linkedin
confidence(facts)   -> {field_group: {"level": green|yellow|red, "sources": [...]}}
"""
import hashlib, html, json, re, time, urllib.request
from pathlib import Path
from urllib.parse import urlparse

PAGES = Path(__file__).parent / "cache" / "pages"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
STOP = set("this that with from have been were their there which while about after before into over under than then they them also only more most such what when where will would could should being because between other these those including".split())
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
GROUPS = {
    "Funding": ["total_funding", "latest_round_amount", "latest_round_type", "latest_round_date", "lead_investor"],
    "Valuation": ["valuation"],
    "Revenue": ["revenue", "revenue_fy"],
}


def page_text(url, ttl_days=14):
    PAGES.mkdir(parents=True, exist_ok=True)
    f = PAGES / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".txt")
    if f.exists() and time.time() - f.stat().st_mtime < ttl_days * 86400:
        return f.read_text(encoding="utf-8")
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"}), timeout=25)
        raw = r.read(4_000_000).decode("utf-8", "ignore")
    except Exception:
        return None
    raw = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", raw)
    txt = html.unescape(re.sub(r"(?s)<[^>]+>", " ", raw))
    txt = re.sub(r"\s+", " ", txt).strip()
    f.write_text(txt, encoding="utf-8")
    return txt


def _norm(s):
    s = s.lower().replace("’", "'").replace("–", "-").replace("—", "-").replace("₹", " rs ").replace("inr", " rs ")
    return re.sub(r"\s+", " ", s)


def _nums(s):
    return {n.replace(",", "").rstrip(".") for n in NUM.findall(s) if len(n.replace(",", "")) >= 2 or "." in n}


def check(fact):
    url = (fact.get("source_url") or "").strip()
    host = urlparse(url).netloc.lower()
    if not url.startswith("http"):
        return "not_found", "no source URL"
    if "linkedin.com" in host:
        return "linkedin", "LinkedIn page (not fetched)"
    txt = page_text(url)
    if txt is None or len(txt) < 400:
        return "blocked", "page could not be opened"
    page = re.sub(r"(?<=\d),(?=\d)", "", _norm(txt))
    quote = _norm(fact.get("quote") or "")
    value = _norm(str(fact.get("value") or ""))
    if quote and quote in _norm(txt):
        return "verified", "exact quote found"
    want_nums = sorted(_nums(value) | _nums(quote), key=len, reverse=True)
    words = [w for w in re.findall(r"[a-z][a-z'\-]{3,}", quote + " " + value) if w not in STOP]
    words = list(dict.fromkeys(words))
    if not want_nums:  # names / text facts: most of the wording must appear together somewhere
        anchors = [w for w in words if len(w) >= 5][:3] or words[:1]
        best = 0.0
        for a in anchors:
            for m in re.finditer(re.escape(a), page):
                win = page[max(0, m.start() - 400): m.end() + 400]
                best = max(best, sum(1 for w in words if w in win) / len(words))
        return ("verified", f"{best:.0%} of the wording found together") if best >= 0.6 else ("not_found", f"only {best:.0%} of the wording found together")
    # numbers: every number must be on the page, and the main number must sit next to the claim's wording
    missing = [n for n in want_nums if not re.search(r"(?<![\d.])" + re.escape(n) + r"(?![\d])", page)]
    if missing:
        return "not_found", f"numbers not on page: {', '.join(missing[:4])}"
    best = 0.0
    for m in re.finditer(r"(?<![\d.])" + re.escape(want_nums[0]) + r"(?![\d])", page):
        win = page[max(0, m.start() - 300): m.end() + 300]
        frac = (sum(1 for w in words if w in win) / len(words)) if words else 1.0
        best = max(best, frac)
    if best >= 0.5:
        return "verified", f"number found with {best:.0%} of the claim's wording around it"
    return "not_found", f"number found but not next to the claim's wording ({best:.0%})"


def verify_facts(facts, log=print):
    out = []
    for f in facts:
        st, why = check(f)
        g = dict(f, status=st, why=why, domain=urlparse(f.get("source_url") or "").netloc.replace("www.", ""))
        out.append(g)
    n = {s: sum(1 for x in out if x["status"] == s) for s in ("verified", "blocked", "not_found", "linkedin")}
    log(f"  fact check: {n['verified']} verified, {n['blocked']} site blocked, {n['not_found']} dropped (not on page)")
    return out


def confidence(facts):
    res = {}
    for g, fields in GROUPS.items():
        ok = {f["domain"] for f in facts if f.get("field") in fields and f["status"] == "verified"}
        weak = {f["domain"] for f in facts if f.get("field") in fields and f["status"] == "blocked"}
        level = "green" if len(ok) >= 2 else "yellow" if ok or weak else "red"
        res[g] = {"level": level, "sources": sorted(ok), "unverified": sorted(weak - ok)}
    return res


CR = re.compile(r"(₹|rs\.?|inr|\$|usd)?\s*([\d,]+(?:\.\d+)?)\s*(cr|crore|lakh|l|mn|million|m|bn|billion|b)\b", re.I)


def to_crore(s, usd_inr=85.0):
    """Rough ₹ crore value of an amount string (for sanity checks only)."""
    m = CR.search(s or "")
    if not m:
        return None
    cur, num, unit = (m.group(1) or "").lower(), float(m.group(2).replace(",", "")), m.group(3).lower()
    usd = cur in ("$", "usd") or (unit in ("mn", "million", "m", "bn", "billion", "b") and cur not in ("₹", "rs", "rs.", "inr"))
    if unit in ("cr", "crore"):
        v = num
    elif unit in ("lakh", "l"):
        v = num / 100
    elif unit in ("bn", "billion", "b"):
        v = num * 1000 * (usd_inr if usd else 1) / 10
    else:  # million
        v = num * (usd_inr if usd else 1) / 10
    return v


def sanity(facts):
    issues = []
    good = [f for f in facts if f["status"] in ("verified", "blocked")]
    tot = [to_crore(f["value"]) for f in good if f.get("field") == "total_funding"]
    last = [to_crore(f["value"]) for f in good if f.get("field") == "latest_round_amount"]
    tot = [t for t in tot if t]
    last = [t for t in last if t]
    if tot and last and max(last) > max(tot) * 1.05:
        issues.append(f"Latest round (~₹{max(last):,.0f} Cr) is larger than total funding (~₹{max(tot):,.0f} Cr); check the figures")
    if len(tot) >= 2 and max(tot) > min(tot) * 1.15:
        issues.append(f"Sources disagree on total funding (≈₹{min(tot):,.0f} Cr to ₹{max(tot):,.0f} Cr)")
    return issues
