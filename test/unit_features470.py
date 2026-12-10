"""4.7.0: the server parts of the new features: the newest mixes in your library (kept on a phone by themselves), the
family's mix of the week in the Sunday note (with a link that plays it), and data saver's cap on a song's quality.
Usage: python3 test/unit_features470.py"""
import os, sqlite3, sys, tempfile, time, types, urllib.parse
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, mixfeed, notify, users
mixfeed.core = notify.core = users.core = core; core.users = users
core.log = lambda *a: None
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

DB = sqlite3.connect(":memory:", check_same_thread=False); DB.row_factory = sqlite3.Row
DB.executescript("""CREATE TABLE song (id TEXT, path TEXT, title TEXT, artist TEXT, album TEXT, album_id TEXT, duration REAL, created REAL, lib INTEGER);
                    CREATE TABLE listen (user TEXT, song TEXT, secs INTEGER, at REAL, artist TEXT DEFAULT '');""")
def q(sql, args=(), one=False):
    cur = DB.execute(sql, args); rows = cur.fetchall()
    return (rows[0] if rows else None) if one else rows
core.CONFIG["mixes"] = core.CONFIG["music"] + "/mixes"
M = core.CONFIG["mixes"] + "/"
now = time.time()
DB.executemany("INSERT INTO song VALUES (?,?,?,?,?,?,?,?,1)", [
    ("m1", M + "a.m4a", "Old Mix", "DJ A", "Show", "al1", 3600, now - 30 * 86400),
    ("m2", M + "b.m4a", "Newer Mix", "DJ B", "Show", "al2", 3000, now - 2 * 86400),
    ("m3", M + "c.m4a", "Newest Mix", "DJ C", "Show", "al3", 4000, now - 3600),
    ("m4", M + "d.m4a", "A Short Clip", "DJ D", "Show", "al4", 120, now - 60),          # not a mix (2 minutes)
    ("s1", core.CONFIG["music"] + "/x/song.mp3", "A Song", "Singer", "Album", "al5", 200, now - 10)])
core.server = types.SimpleNamespace(db=types.SimpleNamespace(q=q), lib_sql=lambda u: "song.lib = 1", uid=lambda u: u.get("id"))
U = {"id": "u1", "username": "boss", "role": "admin"}
got = mixfeed.newest_mixes(U, 2)
check([m["nd_id"] for m in got] == ["m3", "m2"], f"the 2 newest mixes, newest first, no short clips or songs: {[m['nd_id'] for m in got]}")
check(got and got[0]["cover"] == "/api/ndcover/m3" and got[0]["duration"] == 4000, "as the player's items (cover, length)")

# the family's mix of the week: most minutes this week, at least 10, no names; a link that plays it
DB.executemany("INSERT INTO listen (user, song, secs, at) VALUES (?,?,?,?)", [
    ("u1", "m2", 1200, now - 86400), ("u2", "m2", 900, now - 2 * 86400), ("u1", "m3", 1500, now - 3600),
    ("u2", "m1", 9000, now - 10 * 86400),            # last month's: doesn't count
    ("u1", "s1", 5000, now - 60)])                   # a song, not a mix
users.PUBLIC["url"] = "https://music.example.org"
fam = notify.family_mix(U, now)
check(fam and fam["id"] == "m2" and fam["mins"] == 35 and fam["people"] == 2, f"this week's most played mix across the family: {fam}")
link = fam and urllib.parse.urlparse(fam["link"]); qs = link and urllib.parse.parse_qs(link.query)
check(link and link.netloc == "music.example.org" and qs.get("play") == ["nd:m2"] and qs.get("ti") == ["Newer Mix"], f"a link that plays it in Umculo: {fam and fam['link']}")
DB.execute("DELETE FROM listen"); DB.execute("INSERT INTO listen (user, song, secs, at) VALUES ('u1','m2',300,?)", (now - 60,))
check(notify.family_mix(U, now) is None, "a few minutes of one mix isn't news")
DB.executemany("INSERT INTO listen (user, song, secs, at) VALUES (?,?,?,?)", [("u1", "m3", 2400, now - 60)])
notify.PREFS.clear()
txt = notify.weekly_text("u1") if hasattr(notify, "weekly_text") else ""
check("mix of the week: Newest Mix (40 minutes played)" in txt and "play=nd%3Am3" in txt, f"the Sunday note has it: {txt!r}")
check("by 1 of you" not in txt, "one listener: no 'by 1 of you'")

# data saver: the song stream takes a cap from the page (&max=160)
import inspect
src = inspect.getsource(core.Handler.do_GET) if hasattr(core, "Handler") else open(core.__file__).read()
check('qs.get("max"' in src, "the song stream reads the page's cap")
print(f"{n - len(bad)}/{n} checks passed")
sys.exit(1 if bad else 0)
