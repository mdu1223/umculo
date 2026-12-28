"""Nightly 28 Dec: 4.10.1 keeps the songs of a folder that isn't there (a drive that's off). A family member removed with
their music has no folder either: their songs must leave the library. And a playlist in a folder that's away keeps its
place (name, sharing, date) like its songs.  Usage: python3 test/unit_person_gone.py"""
import os, shutil, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging", "FAMILY_DIR": T + "/family"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, users, musicdb as db
logs = []
core.log = users.log = lambda *a: logs.append(" ".join(map(str, a)))
core.CONFIG["family"] = T + "/family"
core.CONFIG["music"] = T + "/music"
core.playlists.roots = lambda *a: [T + "/music"]
core.playlists.owner_of = lambda p: "admin"
db.read_file = lambda path, root: (_ for _ in ()).throw(RuntimeError("not needed"))
db.core = users.core = core
db.init(core)
asked = []
db.request_scan = lambda: asked.append(1)          # the scan itself is run here, not behind the test's back
bad = []; n = 0


def check(ok, what):
    global n; n += 1
    if not ok:
        bad.append(what); print("FAIL", what)


def song(i, lib, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "wb").write(b"x")
    st = os.stat(path)
    db.x("INSERT INTO song (id, lib, path, title, artist, mtime, size, album_id, artist_id, albumartist_id, album, duration, albumartist) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
         (i, lib, path, i, "A", st.st_mtime, st.st_size, "al" + i, "ar" + i, "ar" + i, "", 60, "A"))


def paths():
    return {r["path"] for r in db.q("SELECT path FROM song")}


def lib_of(username):
    return db.q("SELECT * FROM library WHERE path=?", (T + "/family/" + username,), one=True)


users.HOUSE["mode"] = "separate"
users.USERS.clear()
users.USERS["a"] = {"id": "a", "username": "boss", "name": "Boss", "role": "admin"}
users.USERS["k1"] = {"id": "k1", "username": "kid", "name": "Kid", "role": "user"}
users.USERS["k2"] = {"id": "k2", "username": "teen", "name": "Teen", "role": "user"}
db.ensure_libraries()
mine, kids, teens = T + "/music/m.mp3", T + "/family/kid/Music/k.mp3", T + "/family/teen/Music/t.mp3"
song("m", 1, mine); song("k", lib_of("kid")["id"], kids); song("t", lib_of("teen")["id"], teens)
db.scan()
check(paths() == {mine, kids, teens}, f"three songs to begin with ({paths()} {db.SCAN['error']})")

users.remove_person("k1", delete_music=True)
check(asked, "removing someone has the library looked at again")
os.rename(T + "/family/teen", T + "/off")                      # and someone else's drive is off
db.scan()
check(kids not in paths(), "a removed person's deleted songs leave the library")
check(teens in paths(), "a person whose folder is away keeps their songs")
check(lib_of("kid") is None, "the removed person's folder isn't checked for ever")
os.rename(T + "/off", T + "/family/teen")

users.USERS["k3"] = {"id": "k3", "username": "teen2", "name": "Kept", "role": "user"}
db.ensure_libraries()
kept = T + "/family/teen2/Music/x.mp3"
song("x", lib_of("teen2")["id"], kept)
users.remove_person("k3", delete_music=False)
db.scan()
check(kept in paths(), "removed but their music kept: the songs stay")
users.USERS["k4"] = {"id": "k4", "username": "teen2", "name": "Back", "role": "user"}
db.ensure_libraries()
check(lib_of("teen2")["id"] in db.libraries_for(users.USERS["k4"]), "a new account with the same name sees its own folder")

pl = T + "/music/List.m3u8"
open(pl, "w").write("#EXTM3U\n" + mine + "\n")
db.scan()
db.x("UPDATE playlist SET public=1, comment='hello' WHERE path=?", (pl,))
os.rename(T + "/music", T + "/off")
db.scan()
check(mine in paths(), "the main folder away: its songs stay")
os.rename(T + "/off", T + "/music")
db.scan()
r = db.q("SELECT * FROM playlist WHERE path=?", (pl,), one=True)
check(r and r["public"] == 1 and r["comment"] == "hello", f"a playlist in a folder that was away is still shared ({r and dict(r)})")
os.remove(pl)
db.scan()
check(not db.q("SELECT * FROM playlist WHERE path=?", (pl,), one=True), "a playlist file that's really gone goes")
check(not db.SCAN["error"], db.SCAN["error"])
shutil.rmtree(T, ignore_errors=True)
print(f"{n - len(bad)}/{n} checks passed")
sys.exit(1 if bad else 0)
