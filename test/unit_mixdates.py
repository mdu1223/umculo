"""4.10.0: when each mix came out, and which ones this person hasn't played (Mdu, 24 Dec: "I can't see the dates to see
what's new and what's old", and a marker on the cards for mixes not played yet).
Usage: python3 test/unit_mixdates.py"""
import os, sqlite3, sys, tempfile, time, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, mixdates as md, server
md.core = core
logs = []
core.log = lambda *a: logs.append(" ".join(map(str, a)))
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

check([md.iso(x) for x in ("2026-12-20", "20261011", 1793454080, "1793454080", "2026", 0, None, "", "20261399", "rubbish")] ==
      ["2026-12-20", "2026-10-11", "2026-10-31", "2026-10-31", "", "", "", "", "", ""], "dates in every form we hold")
check([server.year(y) for y in (20261011, 2026, 0, None)] == [2026, 2026, None, None], "a whole date in the tags isn't shown as a year")

core.CONFIG["mixes"] = core.CONFIG["music"] + "/mixes"
M = core.CONFIG["mixes"] + "/"
now = time.time()
DB = sqlite3.connect(":memory:", check_same_thread=False); DB.row_factory = sqlite3.Row
DB.execute("CREATE TABLE song (id TEXT, path TEXT, year INTEGER, created REAL, album_id TEXT, lib INTEGER)")
YT = "https://www.youtube.com/watch?v="
DB.executemany("INSERT INTO song VALUES (?,?,?,?,?,1)", [
    ("finder", M + "a.m4a", 0, now, "show"), ("details", M + "b.m4a", 0, now, "show"), ("tag", M + "c.opus", 20261011, now, "show"),
    ("page", M + "d.m4a", 0, now - 5, "show"), ("page2", M + "e.m4a", 0, now - 9, "other"), ("none", M + "f.m4a", 2026, now, "other"),
    ("song", core.CONFIG["music"] + "/x.mp3", 20261011, now, "album")])
q = lambda sql, a=(), one=False: DB.execute(sql, a).fetchall()
ANN = {"boss": {"finder": {"plays": 2, "played": now}, "tag": {"plays": 0, "played": 0}, "details": {"plays": 0, "played": now}}, "kid": {}}
marks = []
core.server = types.SimpleNamespace(db=types.SimpleNamespace(q=q), lib_sql=lambda u, c="lib": "song.lib = 1",
                                    anns=lambda u, ids: {i: a for i, a in ANN[u].items() if i in ids},
                                    touch_ann=lambda u, i, k, **kw: (marks.append((u, i, kw)), ANN[u].setdefault(i, {"plays": 0, "played": 0}).update(kw)))
core.links = types.SimpleNamespace(FINDS={"1": {"file": M + "a.m4a", "entry": {"date": "2026-12-02"}}, "2": {"file": M + "z", "entry": None}})
core.video = types.SimpleNamespace(SRC={M + "b.m4a": {"page": YT + "bbbbbbbbbbb"}, M + "d.m4a": {"page": YT + "ddddddddddd"}, M + "e.m4a": {"page": YT + "eeeeeeeeeee"}})
core.mixfeed = types.SimpleNamespace(DETAILS={"yt:bbbbbbbbbbb": {"date": 1793454080}}, ts_of=lambda i: i)
import mixget
REAL_PAUSE = mixget.PAUSE
core.mixget = types.SimpleNamespace(busy=lambda: False, PAUSE=REAL_PAUSE)

v = md.view("boss")
check({k: x["out"] for k, x in v.items()} == {"finder": "2026-12-02", "details": "2026-10-31", "tag": "2026-10-11", "page": "", "page2": "", "none": ""},
      f"the date from the song finder, the Mixes page's details or the tags: { {k: x['out'] for k, x in v.items()} }")
check("song" not in v and v["none"]["added"] == md.iso(now), "mixes only; the day it was added for the rest")
check({k for k, x in v.items() if x["played"]} == {"finder", "details"}, "played, or marked as played")
check(md.unplayed("boss") == {"show": 2, "other": 2} and md.unplayed("kid") == {"show": 4, "other": 2}, "counted per show, and per person")
core.links.FINDS.clear()
check(md.view("boss")["finder"]["out"] == "2026-12-02", "remembered when the song finder has forgotten the mix")

asked = []
def look(page):
    asked.append(page)
    if "ddd" in page: return "2026-12-23"
    raise RuntimeError("Video unavailable")
md.lookup = look
check(md.fill(gap=0) == 1 and asked == [YT + "ddddddddddd", YT + "eeeeeeeeeee"], f"the rest is looked up from the mix's own page, newest first: {asked}")
check(md.view("boss")["page"]["out"] == "2026-12-23", "and shown")
asked.clear(); md.fill(gap=0)
check(asked == [], "each page once; one without an answer isn't asked again the same week")
md.DATES.clear(); md.known(M + "a.m4a"); asked.clear()
md.lookup = lambda p: (asked.append(p), (_ for _ in ()).throw(RuntimeError("Sign in to confirm you're not a bot")))[0]
md.fill(gap=0)
check(len(asked) == 1 and YT + "ddddddddddd" not in md.DATES, "a bot check ends the round, and the mix is asked again next time")
md.DATES.clear(); md.known(M + "a.m4a"); asked.clear()
def private(p):
    asked.append(p)
    if "ddd" in p: raise RuntimeError("Private video. Sign in if you've been granted access to this video")
    return "2026-12-01"
md.lookup = private
md.fill(gap=0)
check(len(asked) == 2 and md.view("boss")["page2"]["out"] == "2026-12-01", f"a private mix doesn't stop the ones after it: {asked}")
asked.clear(); md.fill(gap=0)
check(asked == [], "and isn't asked again every hour")
core.mixget.busy = lambda: True; asked.clear(); md.fill(gap=0)
check(asked == [], "a download goes first")
check(os.path.exists(md.path()), "kept on disk")

check(md.mark("boss", "show") == 2 and md.unplayed("boss")["show"] == 0 and md.unplayed("boss")["other"] == 2, "Mark all as played: this show only")
check(all("plays" not in kw for _u, _i, kw in marks) and md.unplayed("kid")["show"] == 4, "no plays added to your history, and nobody else's marks change")
print(f"MIX DATES {'OK' if not bad else 'PROBLEMS'} ({n - len(bad)}/{n})")
sys.exit(1 if bad else 0)
