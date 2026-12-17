"""4.9.0: mixes from YouTube's "Mix - ..." radio lists sat in a folder named after the list (25 files, 15 Dec), with the
list's name as their album artist. Tidy mixes now files each under its own video's channel (looked up once from the page
it came from, kept in mixchannels.json); a copy of a mix the channel's folder already has is set aside as before. Songs
it moves keep their likes, plays, listening history and playlist places (their id comes from the path).
Usage: python3 test/unit_mixtidy_radio.py"""
import contextlib, json, os, sqlite3, subprocess, sys, tempfile, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, mixtidy, musicdb
mixtidy.core = musicdb.core = core
LOG = []
core.log = lambda *a: LOG.append(" ".join(map(str, a)))
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

MIX = T + "/music/meta_podcasts"
core.CONFIG["mixes"] = MIX
RADIO = os.path.join(MIX, "Mix - !Sooks Live at Spring Fiesta 2026 Stay True Sounds")
SHOW = os.path.join(MIX, "Dark Horse SA")
os.makedirs(RADIO); os.makedirs(SHOW)
def mix(path, mins, title, artist, album):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=duration={mins}", "-c:a", "aac", "-b:a", "64k",
                    "-metadata", f"title={title}", "-metadata", f"artist={artist}", "-metadata", f"album={album}",
                    "-metadata", f"album_artist={album}", path], check=True)
A = os.path.join(RADIO, "Mix - Stay True Sounds - Sir LSG Deep House Mix SOMNYAMA SUNSETS 057.m4a")
B = os.path.join(RADIO, "Dwson - Cozy Deep House Mix - Sofa Sessions Episode 6.m4a")
C = os.path.join(RADIO, "Unknown Mix 1.m4a")
mix(A, 8, "Sir LSG Deep House Mix | SOMNYAMA SUNSETS 057", "Mix - !Sooks Live at Spring Fiesta 2026 | Stay True Sounds", "Mix - !Sooks Live")
mix(B, 6, "Cozy Deep House Mix - Sofa Sessions Episode 6", "Dwson", "Mix - !Sooks Live")
mix(C, 5, "Unknown Mix 1", "Someone", "Mix - !Sooks Live")
OLD = os.path.join(SHOW, "Dark Horse SA - Fatso 98 Deep House Mix SOMNYAMA SUNSETS 056.m4a")
mix(OLD, 7, "Fatso 98 Deep House Mix | SOMNYAMA SUNSETS 056", "Dark Horse SA", "Dark Horse SA")

PAGES = {A: "https://www.youtube.com/watch?v=TtjGriG7p8M", B: "https://www.youtube.com/watch?v=DWSON000001", C: "https://www.youtube.com/watch?v=GONEGONE001"}
core.video = types.SimpleNamespace(SRC={p: {"page": u} for p, u in PAGES.items()}, moved=lambda m: None)
core.links = types.SimpleNamespace(moved_files=lambda m: None)
CH = {"TtjGriG7p8M": "Dark Horse SA", "DWSON000001": "Dwson"}
asked = []
class Y:
    def extract_info(self, page, download=False):
        asked.append(page); vid = page.rsplit("=", 1)[-1]
        if vid not in CH:
            raise RuntimeError("Video unavailable")
        return {"channel": CH[vid]}
@contextlib.contextmanager
def ydl(opts=None):
    yield Y()
core._ydl = ydl
core.request_scan = lambda: None

# the library database: likes, plays, history and a playlist place on the song that will move
musicdb.DB = sqlite3.connect(T + "/config/library.db", check_same_thread=False)
musicdb.DB.row_factory = sqlite3.Row
musicdb.DB.executescript(musicdb.SCHEMA)
musicdb.DB.execute("INSERT INTO library (id, name, path, owner) VALUES (1, 'Music', ?, '')", (T + "/music",))
old_id = musicdb.h("song", 1, os.path.relpath(A, T + "/music"))
musicdb.DB.execute("INSERT INTO song (id, lib, path, rel) VALUES (?, 1, ?, ?)", (old_id, A, os.path.relpath(A, T + "/music")))
musicdb.DB.execute("INSERT INTO ann (user, item, kind, starred, plays) VALUES ('mdu', ?, 'song', 1797000000, 4)", (old_id,))
musicdb.DB.execute("INSERT INTO listen (user, song, title, secs, at) VALUES ('mdu', ?, 'Sir LSG', 600, 1797000000)", (old_id,))
musicdb.DB.execute("INSERT INTO plsong (pid, pos, song, path) VALUES ('p1', 0, ?, ?)", (old_id, A))
musicdb.DB.commit()

p = mixtidy.plan()
dest = {m["from"]: m["to"] for m in p["moves"]}
check(dest.get(A, "").startswith(SHOW + "/"), f"a radio list's mix goes to its channel's folder ({dest.get(A)})")
check(dest.get(B, "").startswith(os.path.join(MIX, "Dwson") + "/"), f"another channel's mix to that channel's folder ({dest.get(B)})")
check(C not in dest, "a mix whose channel can't be found stays where it is")
check(any(r["show"] == "Dark Horse SA" and r["file"] == dest.get(A) for r in p["retag"]), "its album becomes the channel")
check(json.load(open(T + "/config/mixchannels.json")).get(PAGES[A]) == "Dark Horse SA", "channels are kept")
n_asked = len(asked)
mixtidy.plan()
check(len(asked) == n_asked + 1, f"each page is looked up once (only the unknown one again: {len(asked) - n_asked})")

out = mixtidy.apply(p)
new = dest[A]
check(os.path.exists(new) and not os.path.exists(A), "moved")
import mutagen
check((mutagen.File(new, easy=True).tags.get("albumartist") or [""])[0] == "Dark Horse SA", "tagged with the channel")
new_id = musicdb.h("song", 1, os.path.relpath(new, T + "/music"))
r = musicdb.DB.execute("SELECT starred, plays FROM ann WHERE item=?", (new_id,)).fetchone()
check(r and r["starred"] and r["plays"] == 4, "its like and plays follow it")
check(musicdb.DB.execute("SELECT COUNT(*) FROM listen WHERE song=?", (new_id,)).fetchone()[0] == 1, "and its listening history")
check(musicdb.DB.execute("SELECT path FROM plsong WHERE song=?", (new_id,)).fetchone()["path"] == new, "and its playlist place")
check(os.path.exists(OLD), "the channel's own mixes are untouched")
check(os.path.isdir(RADIO) and os.path.exists(C), "the radio list's folder stays while a mix is left in it")

print(f"MIXTIDY RADIO {'OK' if not bad else 'PROBLEMS'} ({n - len(bad)}/{n})")
sys.exit(1 if bad else 0)
