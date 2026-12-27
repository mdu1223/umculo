"""Signing in to YouTube (4.5.0): a cookies file from a browser signed in to YouTube, so YouTube stops asking this
server "are you a bot?" (it refused videos, songs and page look-ups for hours on 3 Dec).

A page can't read another site's cookies (that's what keeps logins safe), so the owner exports them once from a
computer browser and uploads the file here. Umculo keeps only the youtube.com and google.com cookies, stores them
server-side only (mode 600, never sent back to a browser), checks they work and which account they are, re-checks
twice a day, and says so (status page, WhatsApp) when they stop working or are about to expire.

GET  /api/youtube/signin           -> {"have", "ok", "account", "handle", "checked", "message", "days_left", "uploaded"}
POST /api/youtube/signin           {cookies: "<cookies.txt>"}   save it (replacing any), then check it
POST /api/youtube/signin/check     check it now
POST /api/youtube/signin/remove    delete it
Admins only: the cookies are used for everyone's downloads.
"""
import json
import os
import re
import threading
import time
import urllib.request

core = None
LOCK = threading.Lock()
STATE = {"ok": False, "account": "", "handle": "", "checked": 0, "message": "", "uploaded": 0, "warned": ""}
LOGIN = {"SID", "__Secure-1PSID", "__Secure-3PSID", "LOGIN_INFO", "SAPISID", "__Secure-3PAPISID"}
KEEP_DOMAINS = re.compile(r"(^|\.)(youtube\.com|google\.com)$", re.I)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
EVERY = 12 * 3600


def cookie_path():
    return os.path.join(core.CONFIG["config"], "youtube-cookies.txt")


def state_path():
    return os.path.join(core.CONFIG["config"], "ytsignin.json")


def parse(text):
    """Netscape cookies.txt -> [(domain, flag, path, secure, expires, name, value)] for youtube.com / google.com only."""
    out = []
    for line in (text or "").splitlines():
        line = line.strip()
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
        elif not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 7:
            continue
        domain = parts[0].strip()
        if KEEP_DOMAINS.search(domain.lstrip(".")):
            out.append(tuple(parts))
    return out


def check_file_text(text):
    """-> the cookies to keep, as a cookies.txt; raises ValueError with a plain reason."""
    if not text or ("\t" not in text):
        raise ValueError("That isn't a cookies.txt file. Export it with the browser extension, then upload the file it saves.")
    rows = parse(text)
    yt = [r for r in rows if "youtube.com" in r[0]]
    if not yt:
        raise ValueError("There are no YouTube cookies in that file. Export it while youtube.com is open in the browser.")
    if not any(r[5] in LOGIN for r in rows):
        raise ValueError("That browser wasn't signed in to YouTube. Sign in to YouTube first, then export the cookies again.")
    lines = ["# Netscape HTTP Cookie File", "# Kept by Umculo: youtube.com and google.com cookies only"]
    lines += ["\t".join(r) for r in rows]
    return "\n".join(lines) + "\n"


def days_left():
    """Days until the first of the sign-in cookies expires (None when there's no file or no dates)."""
    try:
        with open(cookie_path()) as fh:
            rows = parse(fh.read())
    except OSError:
        return None
    ends = [int(r[4]) for r in rows if r[5] in LOGIN and r[4].isdigit() and int(r[4]) > 0]
    return max(0, int((min(ends) - time.time()) // 86400)) if ends else None


def cookie_header(domain="www.youtube.com"):
    with open(cookie_path()) as fh:
        rows = parse(fh.read())
    now = time.time()
    pairs = [f"{r[5]}={r[6]}" for r in rows if domain.endswith(r[0].lstrip(".")) and not (r[4].isdigit() and 0 < int(r[4]) < now)]
    return "; ".join(pairs)


def fetch(url, cookies):
    rq = urllib.request.Request(url, headers={"User-Agent": UA, "Cookie": cookies, "Accept-Language": "en"})
    with urllib.request.urlopen(rq, timeout=20) as r:
        return r.read(2_000_000).decode("utf-8", "replace")


def find_text(obj, key):
    """The first {"<key>": {"simpleText": ...}} (or a plain string) anywhere in YouTube's JSON."""
    if isinstance(obj, dict):
        v = obj.get(key)
        if isinstance(v, dict) and v.get("simpleText"):
            return v["simpleText"]
        if isinstance(v, str) and v:
            return v
        for x in obj.values():
            t = find_text(x, key)
            if t:
                return t
    elif isinstance(obj, list):
        for x in obj:
            t = find_text(x, key)
            if t:
                return t
    return ""


def signed_in_as(cookies):
    """-> (signed in?, account name, @handle). Asks YouTube which account these cookies are."""
    try:
        raw = fetch("https://www.youtube.com/getAccountSwitcherEndpoint", cookies)
        data = json.loads(raw[raw.index("{"):])
        name, handle = find_text(data, "accountName"), find_text(data, "channelHandle")
        if name:
            return True, name, handle
    except (OSError, ValueError):
        pass
    page = fetch("https://www.youtube.com/", cookies)          # the switcher didn't say: the home page does
    return bool(re.search(r'"LOGGED_IN"\s*:\s*true', page)), "", ""


def check(quiet=False):
    """Does the saved sign-in work? Updates the state (and tells the owner when it stops working)."""
    if not os.path.isfile(cookie_path()):
        with LOCK:
            STATE.update(ok=False, account="", handle="", checked=time.time(), message="Not signed in to YouTube")
        save()
        return view()
    was_ok = STATE.get("ok")
    if os.environ.get("UMCULO_TEST_VIDEO") and not os.environ.get("UMCULO_TEST_YT_SIGNIN"):   # tests: never ask the real YouTube
        with LOCK:
            STATE.update(checked=time.time(), message="Saved (not checked in tests)")
        save()
        return view()
    try:
        ok, name, handle = signed_in_as(cookie_header())
        msg = (f"Signed in as {name}" if name else "Signed in") if ok else \
            "YouTube no longer accepts this sign-in (it was signed out or expired). Sign in again."
    except Exception as ex:  # noqa: BLE001
        ok, name, handle, msg = STATE.get("ok"), STATE.get("account"), STATE.get("handle"), f"Couldn't reach YouTube to check: {str(ex)[:120]}"
    with LOCK:
        STATE.update(ok=bool(ok), account=name or (STATE.get("account") if ok else ""), handle=handle or (STATE.get("handle") if ok else ""),
                     checked=time.time(), message=msg)
    save()
    if was_ok and not ok and not quiet:
        tell("YouTube sign-in stopped working: YouTube may start asking \"are you a bot?\" again. "
             "Sign in again: Umculo → Settings → Connectors → YouTube.", "stopped")
    left = days_left()
    if ok and left is not None and left <= 7 and STATE.get("warned") != f"expiry-{left // 3}" and not quiet:
        tell(f"YouTube sign-in expires in {left} day{'s' if left != 1 else ''}. Sign in again before then: "
             "Umculo → Settings → Connectors → YouTube.", f"expiry-{left // 3}")
    return view()


def tell(text, mark):
    with LOCK:
        STATE["warned"] = mark
    save()
    try:
        core.notify_people.send(core.notify_people.owner_id("admin"), text, "problems", "Umculo")
    except Exception as ex:  # noqa: BLE001
        core.log("youtube sign-in: couldn't send the message:", ex)
    core.log("youtube sign-in:", text)


def view():
    with LOCK:
        s = dict(STATE)
    s.pop("warned", None)
    return {**s, "have": os.path.isfile(cookie_path()), "days_left": days_left()}


def upload(text):
    keep = check_file_text(text)
    p = cookie_path()
    with core.COOKIES["lock"]:                         # a running yt-dlp job won't write its older cookies over these
        with open(os.open(p + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as fh:
            fh.write(keep)
        os.replace(p + ".tmp", p)
        core.COOKIES["gen"] += 1
    with LOCK:
        STATE.update(uploaded=time.time(), warned="", ok=False, account="", handle="")
    core.log("youtube sign-in: a new cookies file was saved")
    return check(quiet=True)


def remove():
    with core.COOKIES["lock"]:                         # nor put them back after a sign-out
        try:
            os.remove(cookie_path())
        except OSError:
            pass
        core.COOKIES["gen"] += 1
    with LOCK:
        STATE.update(ok=False, account="", handle="", message="Not signed in to YouTube", warned="")
    save()
    core.log("youtube sign-in: removed")
    return view()


def save():
    def copy():
        with LOCK:
            return dict(STATE)
    core._save_json("ytsignin.json", copy)


def need_admin():
    if not core.users.is_admin():
        raise PermissionError("Only an admin can sign Umculo in to YouTube")


def handle_get(path, qs):
    if path == "/api/youtube/signin":
        need_admin()
        return view()
    return None


def handle_post(path, b):
    if path == "/api/youtube/signin":
        need_admin()
        return upload((b or {}).get("cookies") or "")
    if path == "/api/youtube/signin/check":
        need_admin()
        return check(quiet=True)
    if path == "/api/youtube/signin/remove":
        need_admin()
        return remove()
    return None


def _loop():
    time.sleep(120)
    while True:
        try:
            if os.path.isfile(cookie_path()):
                check()
        except Exception as ex:  # noqa: BLE001
            core.log("youtube sign-in check:", ex)
        time.sleep(EVERY)


def init(umculo):
    global core
    core = umculo
    STATE.update(core._load_json("ytsignin.json", {}) or {})
    threading.Thread(target=_loop, daemon=True, name="ytsignin").start()
