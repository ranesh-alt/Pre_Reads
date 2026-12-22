"""Team logins for the hosted pre-read site (standard library only).

Users live in data/users.json (git-ignored) as PBKDF2 hashes.
  python server.py adduser name@mesaschool.co     -> prints a generated password
  python server.py deluser name@mesaschool.co
  python server.py users
If data/users.json does not exist, the site runs without login and only on localhost.
"""
import hashlib, hmac, json, secrets, threading, time
from pathlib import Path

USERS = Path(__file__).parent / "data" / "users.json"
SESSION_HOURS = 24 * 14
_sessions = {}          # token -> (email, expiry)
_fails = {}             # ip -> [timestamps]
_lock = threading.Lock()


def enabled():
    return USERS.exists() and bool(_load())


def _load():
    try:
        return json.loads(USERS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(d):
    USERS.parent.mkdir(exist_ok=True)
    USERS.write_text(json.dumps(d, indent=1), encoding="utf-8")


def _hash(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 240_000).hex()


def add_user(email, password=None):
    email = email.strip().lower()
    password = password or secrets.token_urlsafe(12)
    salt = secrets.token_hex(16)
    d = _load()
    d[email] = {"salt": salt, "hash": _hash(password, salt), "created": time.strftime("%Y-%m-%d")}
    _save(d)
    return password


def del_user(email):
    d = _load()
    d.pop(email.strip().lower(), None)
    _save(d)
    with _lock:
        for t in [t for t, (e, _) in _sessions.items() if e == email.strip().lower()]:
            _sessions.pop(t, None)


def list_users():
    return sorted(_load())


def throttled(ip):
    now = time.time()
    with _lock:
        _fails[ip] = [t for t in _fails.get(ip, []) if now - t < 900]
        return len(_fails[ip]) >= 8


def login(email, password, ip):
    if throttled(ip):
        return None
    u = _load().get((email or "").strip().lower())
    ok = bool(u) and hmac.compare_digest(_hash(password or "", u["salt"]), u["hash"])
    with _lock:
        if not ok:
            _fails.setdefault(ip, []).append(time.time())
            return None
        tok = secrets.token_urlsafe(32)
        _sessions[tok] = (email.strip().lower(), time.time() + SESSION_HOURS * 3600)
        return tok


def user_for(cookie_header):
    tok = None
    for part in (cookie_header or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == "prs":
            tok = v
    if not tok:
        return None
    with _lock:
        s = _sessions.get(tok)
        if not s or s[1] < time.time():
            _sessions.pop(tok, None)
            return None
        return s[0]


def logout(cookie_header):
    for part in (cookie_header or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == "prs":
            with _lock:
                _sessions.pop(v, None)
