"""4.6.2 (nightly issue #3): with separate libraries, a family member's mix showed your songs as theirs ("in your
library") and left them out of "Get the N missing". Only their own folder and what you share with them count now.
Usage: python3 test/unit_family_owned.py"""
import os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, users, links
users.core = links.core = core; core.users = users; core.links = links
core.log = users.log = links.log = lambda *a: None
links.save_finds = lambda: None
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

users.HOUSE["mode"] = "separate"
core.CONFIG["family"] = T + "/family"
users.USERS.clear()
users.USERS["j1"] = {"id": "j1", "username": "jess", "role": "user"}
users.USERS["a0"] = {"id": "a0", "username": "boss", "role": "admin"}
def mk(p):
    os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "wb").write(b"x"); return p
yours = mk(core.CONFIG["music"] + "/Artist A/Only Yours.mp3")
shared = mk(core.CONFIG["music"] + "/Artist B/Shared Song.mp3")
mk(T + "/family/jess/Shared/Artist B/Shared Song.mp3")                  # you share it with her (her Shared copy)
hers = mk(T + "/family/jess/Music/Artist C/Her Song.mp3")
IDX = {("artist a", "only yours"): yours, ("artist b", "shared song"): shared, ("artist c", "her song"): hers}
core.index_get = lambda a, t: (lambda p: {"path": p, "quality": "MP3 320"} if p else None)(IDX.get((a.lower(), t.lower())))
core.nd_search = lambda q: [{"artist": "Artist A", "title": "Only Yours", "suffix": "mp3", "bitrate": 320}]
users.nd_as = lambda u, ep, **k: {"searchResult3": {"song": []}}            # her own library: nothing of yours
def run(owner):
    return {"id": "x", "owner": owner, "state": "done", "owned_checked": 0, "tracks": [
        {"artist": "Artist A", "title": "Only Yours"}, {"artist": "Artist B", "title": "Shared Song"}, {"artist": "Artist C", "title": "Her Song"}]}
f = run("j1"); links.refresh_owned(f)
got = {t["title"]: bool(t.get("owned")) for t in f["tracks"]}
check(not got["Only Yours"], f"her mix: your song (not shared) isn't hers ({got})")
check(got["Shared Song"], "her mix: a song you share with her is hers to play")
check(got["Her Song"], "her mix: a song in her own folder is hers")
check(not links.owned("Artist A", "Only Yours", "j1"), "owned() for her: not your unshared song, from the index or your library search")
f = run("admin"); links.refresh_owned(f)
check(all(t.get("owned") for t in f["tracks"]), "your own mix: all three are yours, as before")
users.HOUSE["mode"] = "together"
f = run("j1"); links.refresh_owned(f)
check(all(t.get("owned") for t in f["tracks"]), "one collection for everyone: all count for her too, as before")
print(f"{n - len(bad)}/{n} checks passed")
sys.exit(1 if bad else 0)
