"""4.5.6: about 10 library songs showed no cover (nightly review issue #6). They have no picture of their own, and the
catalogue lookup wanted the artist and title word for word, so "Floating ft KayDeep", "Where I've Been (feat. P-Tempo)
[Alternative Mix]" or the artist "66. Chronical Deep" found nothing. song_cover() matches the first artist and the title
without its version or featuring parts, prefers the same version, and keeps the picture in the cache (files untouched).
A stand-in catalogue answers here.
Usage: python3 test/unit_song_cover.py"""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, server, musicdb
server.db = musicdb
server.core = core
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

check(server.plain_title("Floating ft KayDeep") == "Floating", "ft without brackets")
check(server.plain_title("Where I’ve Been (feat. P-Tempo) [Alternative Mix]") == "Where I’ve Been", "featuring and version in brackets")
check(server.plain_title("Make Up Your Mind(SeasonDeep Remix)") == "Make Up Your Mind", "a version with no space before it")
check(server.main_artist("66. Chronical Deep") == "Chronical Deep", "a track number in front of the artist")
check(server.main_artist("Kelvin Momo x Nontonkozo Mkhize") == "Kelvin Momo", "the first of several artists (x)")
check(server.main_artist("Solo Thato, George Lesley & Russell Zuma") == "Solo Thato", "the first of several artists (, &)")

CAT = {
    "Kelvin Momo Siyabonga": [
        {"title": "Siyabonga (feat. Marvin)", "artist": {"name": "Kelvin Momo"}, "album": {"cover_xl": "http://cat/original.jpg"}},
        {"title": "Siyabonga (Vencer Cafe's Soulful Mix)", "artist": {"name": "Kelvin Momo"}, "album": {"cover_xl": "http://cat/remix.jpg"}},
        {"title": "Siyabonga Remix", "artist": {"name": "Someone Else"}, "album": {"cover_xl": "http://cat/other.jpg"}}],
    "Chronical Deep Bring Another Bass": [{"title": "Bring Another Bass", "artist": {"name": "Chronical Deep"}, "album": {"cover_big": "http://cat/bab.jpg"}}],
    "Daniel Freiberg Endless and Blind": [{"title": "Endless", "artist": {"name": "Daniel Freiberg"}, "album": {"cover_xl": "http://cat/wrong.jpg"}}],
}
asked, fetched = [], []
def dz_get(path, ttl=0):
    q = __import__("urllib.parse").parse.unquote(path.split("q=", 1)[1])
    asked.append(q)
    return {"data": CAT.get(q, [])}
def http(method, url, raw=False, timeout=0, retries=0, **kw):
    fetched.append(url)
    return b"JPEG:" + url.encode(), {}
core.dz_get, core.http = dz_get, http

got = server.song_cover("Kelvin Momo x Nontonkozo Mkhize", "Siyabonga (Vencer Cafe's Soulful Mix)")
check(got and got[0] == b"JPEG:http://cat/remix.jpg", f"the same version's cover first: {got}")
got = server.song_cover("66. Chronical Deep", "Bring Another Bass (Original Mix)")
check(got and got[0] == b"JPEG:http://cat/bab.jpg", f"junk track number and (Original Mix): found: {got}")
n_ask = len(asked)
again = server.song_cover("66. Chronical Deep", "Bring Another Bass (Original Mix)")
check(again == got and len(asked) == n_ask, "asked again: from the cache, not the catalogue")
check(server.song_cover("Daniel Freiberg, Kristen Mather de Andrade", "Endless and Blind") is None, "a different song is not taken (Endless != Endless and Blind)")
n_ask = len(asked)
check(server.song_cover("Daniel Freiberg, Kristen Mather de Andrade", "Endless and Blind") is None and len(asked) == n_ask, "not found: not asked again for a while")
check(server.song_cover("Unknown artist", "Track 1") is None and server.song_cover("", "x") is None, "no artist: nothing asked")
check(not os.listdir(core.CONFIG["music"]), "the music folder is untouched")

print(f"SONG COVER {'OK' if not bad else 'PROBLEMS'} ({n - len(bad)}/{n})")
sys.exit(1 if bad else 0)
