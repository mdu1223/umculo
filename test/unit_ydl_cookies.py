"""Nightly 2026-12-08: yt-dlp writes the YouTube cookies back to config/youtube-cookies.txt when it closes, by emptying the
file and writing it again. With several jobs at once another job read it half-written ("does not look like a Netscape
format cookies file", seen on the live server) and could save that half back, losing the sign-in; and a job that started
before a sign-out or a new upload put the old cookies back. Now: whole files only, kept private, and never over a newer one.
Usage: python3 test/unit_ydl_cookies.py"""
import os, stat, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, ytsignin as yt
yt.core = core
core.CONFIG["config"] = T + "/config"
core.log = lambda *a: None
yt.check = lambda quiet=False: {"ok": True}       # YouTube is not asked
yt.save = lambda: None
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

later = int(time.time() + 300 * 86400)
def cookies(login):
    return "\n".join(["# Netscape HTTP Cookie File"] + [f".youtube.com\tTRUE\t/\tTRUE\t{later}\tC{i}\t{'v' * 40}{i}" for i in range(300)]
                     + [f".youtube.com\tTRUE\t/\tTRUE\t{later}\tLOGIN_INFO\t{login}"]) + "\n"
P = yt.cookie_path()
yt.upload(cookies("FIRST"))
check(len(yt.parse(open(P).read())) == 301, "the uploaded file is kept")

# many jobs at once: none of them may read a half-written file, and the file stays whole and private
errs = []
def job():
    for _ in range(15):
        try:
            with core._ydl() as y:
                y.cookiejar
        except Exception as ex:  # noqa: BLE001
            errs.append(repr(ex)[:200])
th = [threading.Thread(target=job) for _ in range(8)]
[t.start() for t in th]; [t.join() for t in th]
check(not errs, f"no job read a half-written cookies file: {errs[:2]}")
text = open(P).read()
check(len(yt.parse(text)) == 301 and "FIRST" in text, f"the file is whole after the jobs ({len(yt.parse(text))} cookies)")
check(stat.S_IMODE(os.stat(P).st_mode) == 0o600, "still readable by the server alone")
check(not [f for f in os.listdir(os.path.dirname(P)) if f.endswith(".tmp")], "no temporary files left behind")

# a job that started before a sign-out doesn't bring the cookies back
y = core._ydl(); y.cookiejar
yt.remove()
y.close()
check(not os.path.exists(P), "signed out: a job that was running doesn't put the cookies back")

# nor writes its older cookies over a new upload
yt.upload(cookies("FIRST"))
y = core._ydl(); y.cookiejar
yt.upload(cookies("SECOND"))
y.close()
check("SECOND" in open(P).read(), "a new upload isn't overwritten by a job that started before it")
print("YDL COOKIES OK" if not bad else "YDL COOKIES FAILED", n - len(bad), "/", n)
sys.exit(1 if bad else 0)
