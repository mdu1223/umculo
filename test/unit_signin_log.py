"""4.6.2 (nightly issue #12): the sign-in log can't be flushed by guessing, a stranger's text can't carry a link into
the owner's WhatsApp, the 7-day problem count covers the whole log, and a music app using the main password where an
app password is needed is logged as that, not as a wrong app password.
Usage: python3 test/unit_signin_log.py"""
import base64, os, sys, tempfile, time, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, users, security
users.core = security.core = core; core.users = users; core.security = security
core.log = users.log = lambda *a: None
SENT = []
core.notify = lambda text: SENT.append(text)
core.notify_people = types.SimpleNamespace(owner_id=lambda r: "o", send=lambda *a: None)
security.threading = types.SimpleNamespace(Thread=lambda target, args, daemon: types.SimpleNamespace(start=lambda: target(*args)), Lock=security.threading.Lock)
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)
def kinds(): return [r["kind"] for r in security.recent(100000)]

users.LOCAL.ip = "185.220.101.5"
# 1. a "username" made to look like an instruction with a link, 8 wrong passwords -> paused, owner alerted
evil = "admin'. Secure your account at https://evil.example/login now"
for _ in range(8):
    users.failed_login(evil)
check(SENT, "a pause alerts the owner")
msg = SENT[-1] if SENT else ""
check("https://" not in msg and "evil.example" not in msg and "://" not in msg, f"no link from the typed name in the alert: {msg!r}")
check(len(msg) < 260, f"the typed name is cut short ({len(msg)} characters)")
check("Sign-in activity" in msg, "the alert points to Sign-in activity for details")

# 2. endless tries while paused: one "blocked" line per name and address per 15 minutes
for _ in range(500):
    try:
        users.login(evil, "guess")
    except PermissionError:
        pass
check(kinds().count("blocked while paused") == 1, f"500 tries while paused -> one log line ({kinds().count('blocked while paused')})")
check("paused" in kinds() and kinds().count("wrong password") == 8, "the wrong passwords and the pause are still in the log")

# 3. the 7-day count covers the whole log, not the 40 rows the page shows
for i in range(60):
    users.failed_login(f"guess{i}")
users.LOCAL.user = {"id": "o", "role": "admin", "username": "boss"}
_cur = users.current
users.current = lambda: users.LOCAL.user
r = security.handle_get("/api/security/log", {"n": ["40"]})
users.current = _cur
check(len(r.get("events", [])) == 40, "the page still gets 40 rows")
check(r.get("problems_7d", 0) >= 69, f"problems in the last 7 days counted over the whole log ({r.get('problems_7d')})")

# 4. approved devices on: a music app with the main password is told apart from a wrong app password
users.USERS.clear()
users.USERS["u1"] = {"id": "u1", "username": "jess", "pw": users.hash_pw("rightpass"), "role": "user"}
security.SETTINGS["devices"] = "approved"
users.LOCAL.ip = "41.1.2.3"
h = types.SimpleNamespace(headers={"Authorization": "Basic " + base64.b64encode(b"jess:rightpass").decode()})
check(users.resolve(h) is None, "from the internet with approved devices on, the main password doesn't let a music app in")
last = security.recent(1)[0]
check(last["kind"] != "wrong app password" and "app password" in last["kind"], f"logged as 'needs an app password', not 'wrong app password': {last['kind']!r}")
h = types.SimpleNamespace(headers={"Authorization": "Basic " + base64.b64encode(b"jess:nope").decode()})
users.resolve(h)
check(security.recent(1)[0]["kind"] == "wrong app password", "a really wrong password is still 'wrong app password'")

print(f"{n - len(bad)}/{n} checks passed")
sys.exit(1 if bad else 0)
