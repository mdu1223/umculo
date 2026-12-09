"""4.1.2: an artist's radio is named after them, not after another artist whose song is filed under them; and a mix's
songs you got after it was found show as yours.
Usage: python3 test/unit_radio_owned.py"""
import os, sys, tempfile, time, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, links, chapters, radio, musicdb, cook
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

# ---- 1. radio: "Balloon (feat. Kwesta)" by Jimmy Nevis, album artist Kwesta, comes first in the library
def row(i, artist, albumartist, title):
    return {"id": i, "artist": artist, "albumartist": albumartist, "title": title, "genre": "Hip Hop", "year": 2016,
            "albumartist_id": albumartist, "artist_id": artist}
ROWS = [row("1", "Jimmy Nevis", "Kwesta", "Balloon (feat. Kwesta)"), row("2", "Kwesta", "Kwesta", "Spirit (feat. Wale)"),
        row("3", "Kwesta feat. Wale", "Kwesta", "Spirit")]
asked = []
fake = types.SimpleNamespace(
    norm=core.norm, musicdb=musicdb, users=types.SimpleNamespace(current=lambda: {}),
    cook=types.SimpleNamespace(fold=cook.fold, FAMILIES=cook.FAMILIES, lib_rows=lambda u: ROWS, artist_styles=lambda rows: {}, song_style=lambda r, by: ("Hip Hop", ""),
                               related_names=lambda a: (asked.append(a) or [], None)),
    server=types.SimpleNamespace(anns=lambda u, ids: {}, song=lambda r, a: r),
    libview=types.SimpleNamespace(song_view=lambda s: dict(s)), log=lambda *a: None)
radio.core = fake
radio.library_part = lambda fams, years, artists=None, n=60: list(ROWS)
radio.internet_part = lambda *a, **k: []
r = radio.build("Kwesta", 0)
check(r["name"] == "Kwesta radio", f"Kwesta's radio is named after Kwesta: {r['name']!r}")
check(asked == ["Kwesta"], f"artists like Kwesta are looked up, not like Jimmy Nevis: {asked}")
ROWS[:] = [row("1", "Jimmy Nevis", "Kwesta", "Balloon (feat. Kwesta)")]       # only filed under them: the album artist's name
asked.clear()
r = radio.build("kwesta", 0)
check(r["name"] == "Kwesta radio", f"only an album-artist match: named after the album artist: {r['name']!r}")
ROWS[:] = [row("4", "Jimmy Nevis", "Jimmy Nevis", "Balloon")]
asked.clear()
r = radio.build("Jimmy Nevis", 0)
check(r["name"] == "Jimmy Nevis radio", f"an artist's own radio still works: {r['name']!r}")

# ---- 2. a mix found before you had a song: the song shows as yours once you have it
links.core = core
core.links = links
chapters.core = core
saved = []
links.save_finds = lambda: saved.append(1)
searched = []
links.owned = lambda a, t, owner=None: (searched.append((a, t)) or ("FLAC" if t == "Superman" else ""))
f = {"id": "m1", "state": "done", "tracks": [
    {"t": 300, "artist": "Dustinho", "title": "Finally (KLUTCH Mix)", "owned": ""},
    {"t": 600, "artist": "Black Coffee", "title": "Superman", "owned": ""},
    {"t": 900, "artist": "DJ Propel", "title": "Abalele (Afro House Remix)", "owned": ""}], "owner": "admin"}
song = os.path.join(T, "music", "Dustinho - Finally (KLUTCH Mix).mp3")
open(song, "wb").write(b"x")
core.index_add({"artist": "Dustinho", "title": "Finally (KLUTCH Mix)"}, song, {"quality": "MP3 320"})
v = chapters.find_view(f)
own = {t["title"]: t["owned"] for t in v["tracks"]}
check(own["Finally (KLUTCH Mix)"] == "MP3 320", f"a song downloaded after the mix was found shows as yours: {own}")
check(own["Superman"] == "FLAC", f"a song already in the library is found by the library search: {own}")
check(not own["Abalele (Afro House Remix)"], f"a song you don't have stays not yours: {own}")
check(f["tracks"][0]["owned"] == "MP3 320" and saved, "the mark is kept with the mix")
searched.clear()
chapters.find_view(f)
check(not searched, f"the full library search isn't repeated on every look (the player asks every few seconds): {searched}")
f["owned_checked"] = time.time() - links.OWNED_RECHECK - 1
v = links.view_find(f, True)
check(searched == [("DJ Propel", "Abalele (Afro House Remix)")], f"after 10 minutes the songs still missing are searched again: {searched}")
g = {"id": "m2", "state": "listening", "tracks": [{"t": 1, "artist": "Dustinho", "title": "Finally (KLUTCH Mix)", "owned": ""}]}
links.refresh_owned(g)
check(not g["tracks"][0]["owned"], "a mix still being listened to is left to the song finder")

print("OK" if not bad else f"{len(bad)} of {n} failed", f"({n} checks)")
sys.exit(1 if bad else 0)
