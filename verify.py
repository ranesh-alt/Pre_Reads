"""Check that each researched fact is really on its source page.

verify_facts(facts) -> facts with status: verified | not_found | blocked | linkedin
confidence(facts)   -> {field_group: {"level": green|yellow|red, "sources": [...]}}
"""
import hashlib, html, ipaddress, json, re, socket, time, urllib.error, urllib.request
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


def public_url(url):
    """True only for http(s) URLs on ports 80/443 whose host resolves exclusively to public addresses
    (blocks localhost, 169.254.169.254 cloud metadata, private/VCN ranges, file:// etc.)."""
    try:
        u = urlparse(url)
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
            return False
        if (u.port or (443 if u.scheme == "https" else 80)) not in (80, 443):
            return False
        infos = socket.getaddrinfo(u.hostname, None, proto=socket.IPPROTO_TCP)
    except (ValueError, OSError):
        return False
    addrs = {ipaddress.ip_address(i[4][0].split("%")[0]) for i in infos}
    return bool(addrs) and all(a.is_global and not a.is_multicast for a in addrs)


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not public_url(newurl):
            raise urllib.error.URLError(f"redirect to non-public address blocked: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_SafeRedirect)


def page_text(url, ttl_days=14):
    PAGES.mkdir(parents=True, exist_ok=True)
    f = PAGES / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".txt")
    if f.exists() and time.time() - f.stat().st_mtime < ttl_days * 86400:
        return f.read_text(encoding="utf-8")
    if not public_url(url):
        return None
    try:
        r = _OPENER.open(urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"}), timeout=25)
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
    best, unit_ok = 0.0, False
    want_unit = _unit_class(value)
    for m in re.finditer(r"(?<![\d.])" + re.escape(want_nums[0]) + r"(?![\d])", page):
        win = page[max(0, m.start() - 300): m.end() + 300]
        frac = (sum(1 for w in words if w in win) / len(words)) if words else 1.0
        best = max(best, frac)
        # money: the unit right next to the number must match the claim (₹481 Cr is not $481 million)
        near = page[max(0, m.start() - 12): m.end() + 14]
        unit_ok = unit_ok or not want_unit or _unit_class(near) in (want_unit, None)
    if best >= 0.5 and not unit_ok:
        return "not_found", f"number found but with a different currency/unit than claimed ({want_unit})"
    if best >= 0.5:
        return "verified", f"number found with {best:.0%} of the claim's wording around it"
    return "not_found", f"number found but not next to the claim's wording ({best:.0%})"


def _unit_class(s):
    """'INR' / 'USD' for a money string (normalised text: ₹ -> rs), None if no money unit."""
    s = s.lower()
    if re.search(r"\b(rs\.?|crores?|cr|lakhs?)\b", s):
        return "INR"
    if re.search(r"\$|\busd\b|\b(mn|million|bn|billion)\b", s):
        return "USD"
    return None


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


def to_crore(s, usd_inr=None):
    """Rough ₹ crore value of an amount string (for sanity checks only). Delegates to facts.parse_money."""
    import facts
    return facts.to_crore(s)


def _money(f):
    import facts
    a = facts.parse_money(f.get("value") or "")
    return a[0] if a else None


def sanity(facts_list):
    """Code checks on the researched figures. Funding figures that disagree by more than 15% (also across $ and ₹,
    converted at facts.USD_INR) are reported so the writer and the KAM see them."""
    import facts as F
    issues = []
    good = [f for f in facts_list if f["status"] in ("verified", "blocked")]
    for field, label in (("total_funding", "total funding"), ("latest_round_amount", "the latest round")):
        vals = [(f, _money(f)) for f in good if f.get("field") == field]
        vals = [(f, a) for f, a in vals if a]
        if len(vals) < 2:
            continue
        lo = min(vals, key=lambda x: x[1]["crore"])
        hi = max(vals, key=lambda x: x[1]["crore"])
        if not F.agree(lo[1]["crore"], hi[1]["crore"]):
            mixed = lo[1]["currency"] != hi[1]["currency"]
            issues.append(f"Sources disagree on {label}: {lo[0]['value']} ({lo[0].get('domain', '')}) vs {hi[0]['value']} "
                          f"({hi[0].get('domain', '')}), ≈₹{lo[1]['crore']:,.0f} Cr vs ₹{hi[1]['crore']:,.0f} Cr"
                          + (f" at ₹{F.USD_INR:g}/$; one may be a stale or converted figure" if mixed else ""))
    tot = [a["crore"] for f, a in ((f, _money(f)) for f in good if f.get("field") == "total_funding") if a]
    last = [a["crore"] for f, a in ((f, _money(f)) for f in good if f.get("field") == "latest_round_amount") if a]
    if tot and last and max(last) > max(tot) * 1.05:
        issues.append(f"Latest round (~₹{max(last):,.0f} Cr) is larger than total funding (~₹{max(tot):,.0f} Cr); check the figures")
    return issues
