"""Nightly 25 Dec 2026: two mixes filed at once, a mix's play counted however it was started, an album with a mix and a
song in it, and whole dates as the year in Jellyfin apps. Usage: python3 test/unit_nightly1225.py"""
import json, os, sys, tempfile, threading, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, video, listening, libview, jellyfin, server
core.log = lambda *a: None
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

# 24 Dec: three subscription mixes finished within seconds: "No such file: mixsources.json.tmp", and one was marked failed
video.core = core; video.SRC.clear()
video.SRC.update({f"/old/{i}": {"page": "https://x.example/" + "p" * 80, "at": 1} for i in range(1500)})
errs, go = [], threading.Barrier(8)
def file_one(i):
    go.wait()
    for j in range(12):
        try: video.record(f"/m/{i}-{j}.m4a", f"https://x.example/{i}-{j}")
        except Exception as ex: errs.append(repr(ex))
ts = [threading.Thread(target=file_one, args=(i,)) for i in range(8)]
[t.start() for t in ts]; [t.join() for t in ts]
check(not errs, f"mixes filed at the same moment: {errs[:1]}")
check(len(json.load(open(video.src_file()))) == 1596, "every mix's page is kept")

listening.core = core
core.builtin = lambda: True
plays = []
core.server = types.SimpleNamespace(scrobble=lambda u, i, t, s: plays.append(i), year=server.year)
core.links = types.SimpleNamespace(library_mix=lambda u, t: {"nd_id": "mine" if u == "https://x.example/have" else ""})
listening.me = lambda: None
check(listening.listen({"kind": "mix", "url": "https://x.example/have", "title": "A", "played": 600, "duration": 3600}) == {"counted": True}
      and plays == ["mine"], f"a mix played from its page counts for your copy: {plays}")
check(listening.listen({"kind": "mix", "url": "https://x.example/not", "played": 600, "duration": 3600}) == {"counted": False} and len(plays) == 1,
      "a mix you don't have counts nowhere")
listening.listen({"kind": "mix", "url": "https://x.example/have", "played": 5, "duration": 3600})
check(len(plays) == 1, "a skip isn't a play")

libview.core = core
core.CONFIG["mixes"] = core.CONFIG["music"] + "/mixes"
S = [{"id": "s", "title": "Song", "track": 1, "path": "Umculo/s.m4a"}, {"id": "m", "title": "Mix", "track": 2, "path": "mixes/m.m4a"}]
libview.nd = lambda *a, **k: {"album": {"id": "al", "name": "Both", "song": S}}
libview.locate = lambda rel: os.path.join(core.CONFIG["music"], rel)
libview.me = lambda: None
libview.allowed = lambda p: True
core.users = types.SimpleNamespace(shared_with=lambda *a: [])
core.mixdates = types.SimpleNamespace(view=lambda u: {"m": {"out": "2026-12-20", "added": "2026-12-21", "played": False, "album": "al"}})
a = libview.album("al")
check(a["unplayed"] == 1 and not a.get("show") and [t["id"] for t in a["tracks"]] == ["s", "m"] and a["tracks"][1]["out"] == "2026-12-20"
      and "played" not in a["tracks"][0], f"an album with a song and a mix: the mix is marked, the order stays: {a}")

jellyfin.srv = lambda: types.SimpleNamespace(year=server.year, genres=lambda g: [])
jellyfin.server_id = lambda: "x"; jellyfin.user_data = lambda *a: {}
row = {"id": "al", "name": "Show", "artist": "DJ", "artist_id": "dj", "songs": 1, "duration": 9, "year": 20261011, "genre": "", "created": 1.0}
d = jellyfin.album_dto(row, None)
check(d["ProductionYear"] == 2026 and d["PremiereDate"].startswith("2026-01-01T"), f"Jellyfin apps get a year, not 20261011-01-01: {d['PremiereDate']}")
print(f"NIGHTLY 25 DEC {'OK' if not bad else 'PROBLEMS'} ({n - len(bad)}/{n})")
sys.exit(1 if bad else 0)
