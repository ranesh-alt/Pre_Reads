"""Team logins for the hosted pre-read site (standard library only).

Users live in data/users.json (git-ignored) as PBKDF2 hashes.
  python server.py adduser name@mesaschool.co     -> prints a generated password
  python server.py deluser name@mesaschool.co
  python server.py users

Fail-closed rules (the public server sits behind Caddy, so every request comes from 127.0.0.1):
  * If PREREAD_REQUIRE_LOGIN=1 (set in /etc/preread.env by deploy/setup.sh) login is ALWAYS required,
    even if users.json is missing, empty or corrupt.
  * If data/users.json exists at all (even empty or unreadable) login is required.
  * Only when the file does not exist and the env var is unset does the site run without login
    (localhost-only use on the PC).
Sessions are tied to the user's current password hash, so `deluser` or re-running `adduser`
(password reset) from the CLI revokes that user's sessions in the running server.
"""
import hashlib, hmac, ipaddress, json, os, re, secrets, tempfile, threading, time
from pathlib import Path

USERS = Path(__file__).parent / "data" / "users.json"
SESSION_HOURS = 24 * 14
MAX_FAILS = 8               # failed logins per IP ...
FAIL_WINDOW = 15 * 60       # ... per 15 minutes
_ITER = 240_000
_sessions = {}          # token -> (email, expiry, password-hash fingerprint)
_fails = {}             # ip -> [timestamps]
_lock = threading.Lock()
_DUMMY_SALT = secrets.token_hex(16)
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,}$")


def require_login():
    return os.environ.get("PREREAD_REQUIRE_LOGIN", "").strip().lower() in ("1", "true", "yes")


def app_password():
    """Shared team password from the APP_PASSWORD env var (Render / Docker). Empty = not used."""
    return os.environ.get("APP_PASSWORD", "")


def _pw_fingerprint(pw):
    # ties sessions to the current password: changing APP_PASSWORD signs everyone out
    return hashlib.sha256(("preread:" + pw).encode("utf-8")).hexdigest()[:16]


def enabled():
    """True when visitors must sign in. Fails closed (see module docstring)."""
    return bool(app_password()) or require_login() or USERS.exists()


def _load():
    try:
        d = json.loads(USERS.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save(d):
    """Atomic write with owner-only permissions (users.json holds password hashes)."""
    USERS.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".users.", suffix=".tmp", dir=str(USERS.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(d, indent=1))
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, USERS)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _hash(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), _ITER).hex()


def _norm(email):
    return (email or "").strip().lower()


def add_user(email, password=None):
    email = _norm(email)
    if not EMAIL.match(email):
        raise ValueError(f"not an email address: {email!r}")
    password = password or secrets.token_urlsafe(12)
    salt = secrets.token_hex(16)
    d = _load()
    d[email] = {"salt": salt, "hash": _hash(password, salt), "created": time.strftime("%Y-%m-%d")}
    _save(d)
    _drop_sessions(email)        # password reset ends existing sessions
    return password


def del_user(email):
    email = _norm(email)
    d = _load()
    d.pop(email, None)
    _save(d)                     # leaves "{}" behind, so the site stays login-only (fail closed)
    _drop_sessions(email)


def _drop_sessions(email):
    with _lock:
        for t in [t for t, s in _sessions.items() if s[0] == email]:
            _sessions.pop(t, None)


def list_users():
    return sorted(_load())


def client_ip(peer, forwarded_for=None):
    """The address to throttle on. X-Forwarded-For is only trusted when the TCP peer is loopback
    (i.e. Caddy on the same box); we take the RIGHT-most entry, the one our proxy appended."""
    try:
        loop = ipaddress.ip_address(peer).is_loopback
    except ValueError:
        loop = False
    # TRUST_PROXY=1: behind a hosting proxy (Render) the TCP peer is the proxy, not loopback
    loop = loop or os.environ.get("TRUST_PROXY", "").strip().lower() in ("1", "true", "yes")
    if loop and forwarded_for:
        last = forwarded_for.split(",")[-1].strip()
        try:
            return str(ipaddress.ip_address(last))
        except ValueError:
            pass
    return peer


def _prune(now):
    for ip in [ip for ip, ts in _fails.items() if not ts or now - ts[-1] >= FAIL_WINDOW]:
        _fails.pop(ip, None)
    for t in [t for t, s in _sessions.items() if s[1] < now]:
        _sessions.pop(t, None)


def throttled(ip):
    now = time.time()
    with _lock:
        _fails[ip] = [t for t in _fails.get(ip, []) if now - t < FAIL_WINDOW]
        return len(_fails[ip]) >= MAX_FAILS


def login(email, password, ip):
    if throttled(ip):
        return None
    email = _norm(email)
    u = _load().get(email)
    shared = app_password()
    if isinstance(u, dict) and u.get("salt") and u.get("hash"):
        ok = hmac.compare_digest(_hash(password or "", u["salt"]), u["hash"])
        fp = u.get("hash", "")[:16]
    elif shared:
        # shared-password mode: any name/email (or none) + APP_PASSWORD
        _hash(password or "", _DUMMY_SALT)   # constant cost
        ok = hmac.compare_digest((password or "").encode("utf-8"), shared.encode("utf-8"))
        email = email[:80] or "team"
        fp = "pw:" + _pw_fingerprint(shared)
    else:
        _hash(password or "", _DUMMY_SALT)   # same cost for unknown emails (no user enumeration by timing)
        ok = False
        fp = ""
    now = time.time()
    with _lock:
        _prune(now)
        if not ok:
            _fails.setdefault(ip, []).append(now)
            return None
        tok = secrets.token_urlsafe(32)
        _sessions[tok] = (email, now + SESSION_HOURS * 3600, fp)
        return tok


def _token(cookie_header):
    tok = None
    for part in (cookie_header or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == "prs" and v:
            tok = v
    return tok


def user_for(cookie_header):
    tok = _token(cookie_header)
    if not tok:
        return None
    with _lock:
        s = _sessions.get(tok)
        if not s or s[1] < time.time():
            _sessions.pop(tok, None)
            return None
    if s[2].startswith("pw:"):
        shared = app_password()
        if shared and hmac.compare_digest(s[2], "pw:" + _pw_fingerprint(shared)):
            return s[0]
        with _lock:                      # APP_PASSWORD changed or removed
            _sessions.pop(tok, None)
        return None
    u = _load().get(s[0])
    if not isinstance(u, dict) or not hmac.compare_digest(str(u.get("hash", ""))[:16], s[2]):
        with _lock:                      # user deleted or password reset (possibly by the CLI)
            _sessions.pop(tok, None)
        return None
    return s[0]


def logout(cookie_header):
    tok = _token(cookie_header)
    if tok:
        with _lock:
            _sessions.pop(tok, None)


def session_cookie(token, secure):
    """Set-Cookie value for the session (token "" clears it). `secure` should be True in production:
    set PREREAD_COOKIE_SECURE=1 rather than trusting a client-supplied X-Forwarded-Proto."""
    age = SESSION_HOURS * 3600 if token else 0
    return f"prs={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={age}" + ("; Secure" if secure else "")


def cookie_secure(forwarded_proto=None, peer="127.0.0.1"):
    if os.environ.get("PREREAD_COOKIE_SECURE", "").strip().lower() in ("1", "true", "yes"):
        return True
    try:
        trusted = ipaddress.ip_address(peer).is_loopback
    except ValueError:
        trusted = False
    return trusted and (forwarded_proto or "").lower() == "https"
