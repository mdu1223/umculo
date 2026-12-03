"""4.5.1: the heart on the mini player while a mix plays asks whether the song playing in the mix is liked: a like by name,
or your library copy starred. Usage: python3 test/unit_like_mix_song.py"""
import os, sys, tempfile, threading, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, likes
likes.core = core
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)
STATE = {"likes": {core.song_key("Artist B", "Second Song"): {"artist": "Artist B", "title": "Second Song", "nd_id": "", "deezer_id": "12345"},
                   core.song_key("Unreleased", "Dub Edit"): {"artist": "Unreleased", "title": "Dub Edit", "nd_id": "", "deezer_id": ""}},
         "dislikes": {}}
core.foryou = types.SimpleNamespace(LOCK=threading.Lock(), S=lambda: STATE, save=lambda: None)
likes.fy = lambda: core.foryou
likes.me = lambda: {"id": "u1"}
INDEX = {core.song_key("Black Coffee", "Superman"): {"path": "/m/Black Coffee - Superman.flac"},
         core.song_key("Black Coffee", "Wish You Were Here"): {"path": "/m/Black Coffee - Wish You Were Here.flac"}}
core.index_get = lambda a, t: INDEX.get(core.song_key(a, t))
ROWS = {"/m/Black Coffee - Superman.flac": "s1", "/m/Black Coffee - Wish You Were Here.flac": "s2"}
class DB:
    def q(self, sql, args=(), one=False):
        r = {"id": ROWS[args[0]]} if args and args[0] in ROWS else None
        return r if one else ([r] if r else [])
core.server = types.SimpleNamespace(db=DB(), lib_sql=lambda u: "1=1")
likes.starred_ids = lambda u: ["s1"]
r = likes.handle_get("/api/liked", {"a": ["Artist B"], "t": ["Second Song"]})
check(r == {"id": "d12345", "liked": True}, f"liked by name (from a mix): {r}")
r = likes.handle_get("/api/liked", {"a": ["unreleased"], "t": ["DUB EDIT"]})
check(r["liked"] and r["id"].startswith("k"), f"a song known only by name, any capitals: {r}")
r = likes.handle_get("/api/liked", {"a": ["Black Coffee"], "t": ["Superman"]})
check(r == {"id": "ns1", "liked": True}, f"yours and starred: liked: {r}")
r = likes.handle_get("/api/liked", {"a": ["Black Coffee"], "t": ["Wish You Were Here"]})
check(r == {"id": "ns2", "liked": False}, f"yours, not starred: its id, not liked: {r}")
r = likes.handle_get("/api/liked", {"a": ["Nobody"], "t": ["Nothing"]})
check(r == {"id": "", "liked": False}, f"neither: not liked: {r}")
try:
    likes.handle_get("/api/liked", {"a": [""], "t": ["x"]}); check(False, "no artist accepted")
except ValueError:
    check(True, "")
print("OK" if not bad else f"{len(bad)} of {n} failed", f"({n} checks)")
sys.exit(1 if bad else 0)
