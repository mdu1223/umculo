"""4.5.0: signing in to YouTube with a cookies file. The file is checked (and only youtube.com / google.com cookies are
kept, readable by the server alone), YouTube is asked which account it is, the owner hears when it stops working or is
about to expire, it's admins only, and no cookie value ever goes back to a browser. YouTube is stood in for.
Usage: python3 test/unit_ytsignin.py"""
import json, os, stat, sys, tempfile, time, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, ytsignin as yt
yt.core = core
core.CONFIG["config"] = T + "/config"
core.log = lambda *a: None
SENT = []
core.notify_people = types.SimpleNamespace(send=lambda uid, text, kind, title="": SENT.append((kind, text)), owner_id=lambda k: "u-admin")
ADMIN = {"v": True}
core.users = types.SimpleNamespace(is_admin=lambda u=None: ADMIN["v"])
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

soon, later = int(time.time() + 5 * 86400), int(time.time() + 300 * 86400)
GOOD = "\n".join(["# Netscape HTTP Cookie File",
    f".youtube.com\tTRUE\t/\tTRUE\t{later}\t__Secure-3PSID\tSECRETVALUE3P",
    f".youtube.com\tTRUE\t/\tTRUE\t{later}\tLOGIN_INFO\tSECRETLOGIN",
    f"#HttpOnly_.youtube.com\tTRUE\t/\tTRUE\t{later}\tVISITOR_INFO1_LIVE\tvisitor",
    f".google.com\tTRUE\t/\tTRUE\t{later}\tSID\tSECRETSID",
    f".mybank.co.za\tTRUE\t/\tTRUE\t{later}\tsession\tBANKSECRET"])
# YouTube, stood in for
YT = {"switcher": json.dumps({"data": {"actions": [{"getMultiPageMenuAction": {"menu": {"accountItem": {"accountName": {"simpleText": "Umculo Music"},
      "channelHandle": {"simpleText": "@umculomusic"}}}}}]}}), "home": '{"LOGGED_IN":true}', "seen": []}
def fetch(url, cookies):
    YT["seen"].append((url, cookies))
    if "getAccountSwitcherEndpoint" in url:
        if YT["switcher"] is None: raise OSError("no")
        return ")]}'\n" + YT["switcher"]
    return YT["home"]
yt.fetch = fetch

# 1. the file is checked, with plain reasons
for text, want in (("hello", "isn't a cookies.txt"), ("a\tb\tc\td\te\tf\tg", "no YouTube cookies"),
                   (f".youtube.com\tTRUE\t/\tTRUE\t{later}\tPREF\tx", "wasn't signed in")):
    try:
        yt.upload(text); check(False, f"{want}: accepted")
    except ValueError as e:
        check(want in str(e), f"{want}: {e}")
check(not os.path.exists(yt.cookie_path()), "a refused file isn't saved")

# 2. a good file: saved (server only), checked, signed in as the right account
v = yt.upload(GOOD)
saved = open(yt.cookie_path()).read()
check(v["ok"] and v["account"] == "Umculo Music" and v["handle"] == "@umculomusic", f"signed in as the account: {v}")
check("BANKSECRET" not in saved and "SECRETVALUE3P" in saved and "VISITOR_INFO1_LIVE" in saved, "only youtube.com and google.com cookies kept")
check(stat.S_IMODE(os.stat(yt.cookie_path()).st_mode) == 0o600, "readable by the server only")
check(not any(s in json.dumps(v) for s in ("SECRET", "BANK", "visitor")), f"no cookie value in what the page gets: {v}")
check(v["days_left"] is not None and v["days_left"] >= 299, f"days left: {v['days_left']}")
check("LOGIN_INFO=SECRETLOGIN" in YT["seen"][-1][1] and "SID=SECRETSID" not in YT["seen"][-1][1], "youtube.com cookies sent to YouTube, google.com ones not")
check(not SENT, "no message on a good sign-in")

# 3. the switcher doesn't say: the home page does
YT["switcher"] = None
v = yt.check(quiet=True)
check(v["ok"] and v["account"] == "Umculo Music", f"signed in (from the home page; the name is kept): {v}")

# 4. YouTube signs it out: the owner hears, once
YT["home"] = '{"LOGGED_IN":false}'
v = yt.check()
check(not v["ok"] and "no longer accepts" in v["message"], f"signed out: says so: {v['message']}")
check(len(SENT) == 1 and SENT[0][0] == "problems" and "stopped working" in SENT[0][1], f"a message to the owner: {SENT}")
yt.check()
check(len(SENT) == 1, "not again on the next check while it's still out")

# 5. about to expire: a warning, not repeated every check
YT["switcher"] = json.dumps({"accountName": {"simpleText": "Umculo Music"}}); YT["home"] = '{"LOGGED_IN":true}'
yt.upload(GOOD.replace(f"{later}\tLOGIN_INFO", f"{soon}\tLOGIN_INFO"))
SENT.clear()
v = yt.check(); yt.check()
check(v["days_left"] in (4, 5) and len(SENT) == 1 and "expires in" in SENT[0][1], f"expiry warning once: {v['days_left']} {SENT}")

# 6. YouTube can't be reached: keeps what it knew, says it couldn't check
def down(url, cookies): raise OSError("network is unreachable")
yt.fetch = down
v = yt.check(quiet=True)
check(v["ok"] and "Couldn't reach YouTube" in v["message"], f"YouTube unreachable: not marked broken: {v}")
yt.fetch = fetch

# 7. admins only; remove
ADMIN["v"] = False
for path in ("/api/youtube/signin",):
    try:
        yt.handle_get(path, {}); check(False, "a non-admin can read the sign-in")
    except PermissionError:
        check(True, "")
try:
    yt.handle_post("/api/youtube/signin", {"cookies": GOOD}); check(False, "a non-admin can upload")
except PermissionError:
    check(True, "")
ADMIN["v"] = True
v = yt.handle_post("/api/youtube/signin/remove", {})
check(not v["have"] and not os.path.exists(yt.cookie_path()) and not v["ok"], f"removed: {v}")

print("OK" if not bad else f"{len(bad)} of {n} failed", f"({n} checks)")
sys.exit(1 if bad else 0)
