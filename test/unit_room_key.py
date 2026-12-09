"""4.6.2 (nightly issue #10): a shared room hands its key to every guest. Since 4.6.0 stream keys open /api/mixstream and
/api/mixhls, so the DJ's key let a guest start a download into the DJ's library (dl=1). A room's key now plays only.
Usage: python3 test/unit_room_key.py"""
import os, sys, tempfile, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, users, cast, party, hls
for m in (users, cast, party, hls):
    m.core = core
core.users, core.cast, core.party = users, cast, party
core.log = users.log = lambda *a: None
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

users.USERS.clear()
users.USERS["dj"] = {"id": "dj", "username": "boss", "role": "admin", "name": "Boss"}
users.LOCAL.user = users.USERS["dj"]
users.current = lambda: users.LOCAL.user
party.me = lambda: ("dj", "Boss")
room = party.create({"queue": [], "i": 0}) if hasattr(party, "create") else None
key = room["key"]

def as_key(k, path="/api/mixstream"):
    users.LOCAL.user = None; users.LOCAL.play_only = False
    users.LOCAL.user = cast.user_for_key(k, path)
    return users.LOCAL.user

check(as_key(key) is users.USERS["dj"], "the room's key plays the DJ's music (mixstream)")
check(as_key(key, "/api/ndstream/abc") is users.USERS["dj"], "the room's key plays the DJ's songs (ndstream)")
as_key(key)
check(not users.can("download"), "a guest with the room's key can't download, though the DJ is the admin")
started = []
core.mixget = types.SimpleNamespace(start=lambda page: started.append(page), get=lambda page: None)
core.links = types.SimpleNamespace(library_mix=lambda u, t: {})
core.video = types.SimpleNamespace(test_file=lambda: "x")
try:
    hls.mix_source({"u": ["https://www.youtube.com/watch?v=aaaaaaaaaaa"], "dl": ["1"], "can": ["m4a"]})
except Exception:
    pass
check(not started, f"/api/mixhls?dl=1 with the room's key starts no download ({started})")
full = cast.make_key("dj")
as_key(full)
check(users.can("download"), "the DJ's own key (their player, AirPlay) still downloads")
check(as_key(key[:-3] + "abc") is None, "a changed room key is refused")
forged = key.rsplit(".", 1)[0] + "." + key.rsplit(".", 1)[1][1:]          # drop the play-only mark
check(as_key(forged) is None, "removing the play-only mark from a room key doesn't make a full key")
users.LOCAL.play_only = False
print(f"{n - len(bad)}/{n} checks passed")
sys.exit(1 if bad else 0)
