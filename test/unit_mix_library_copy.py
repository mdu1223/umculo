"""4.1.5/4.1.6: a mix that's in your library plays your copy, wherever it's started from (a card, "Pick up where you left
off", the history): /api/mixstream hands it over instead of streaming it from the site again. A skip within a stream
already playing from the site keeps going to the site (the two files are laid out differently).
Usage: python3 test/unit_mix_library_copy.py"""
import io, os, sys, tempfile, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, mixfeed
mixfeed.core = core
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

class H:
    def __init__(self, rng=None):
        self.headers = {"Range": rng} if rng else {}
        self.status, self.sent, self.wfile = None, {}, io.BytesIO()
    def send_response(self, s): self.status = s
    def send_header(self, k, v): self.sent[k] = v
    def end_headers(self): pass
proxied = []
core.video = types.SimpleNamespace(proxy=lambda h, page, fmt, ctype=None: proxied.append(page), vfmt=lambda q: "v", quality=lambda qs: "",
                                   test_file=lambda: "")
core.mixget = types.SimpleNamespace(serve=lambda h, page: False, start=lambda page: None, get=lambda page: None, note=lambda *a: None,
                                    saved_video=lambda page: "")   # no download of these mixes
LIB = {}
READY = {"v": True}
core.server = types.SimpleNamespace(ready_copy=lambda u, sid, can: READY["v"])
core.users = types.SimpleNamespace(current=lambda: {})
core.links = types.SimpleNamespace(library_mix=lambda url, title: LIB.get(url, {"nd_id": "", "file": False, "find": None}))
PAGE = "https://www.youtube.com/watch?v=AMZakUbu-uE"
qs = {"u": [PAGE], "can": ["mp3,opus"]}

h = H(); mixfeed.stream(h, qs)
check(h.status is None and proxied == [PAGE], f"not in your library: streamed from the site {h.status} {proxied}")
LIB[PAGE] = {"nd_id": "abc123", "file": True, "find": {"state": "listening"}}
proxied.clear(); h = H(); mixfeed.stream(h, qs)
check(h.status == 302 and h.sent.get("Location", "").startswith("/api/ndstream/abc123?") and "can=mp3%2Copus" in h.sent["Location"] and not proxied,
      f"in your library: your copy, in a format this browser plays {h.status} {h.sent} {proxied}")
h = H("bytes=0-"); mixfeed.stream(h, qs)
check(h.status == 302, "starting from the beginning with a Range header: your copy too")
proxied.clear(); h = H("bytes=1048576-"); mixfeed.stream(h, qs)
check(h.status is None and proxied == [PAGE], "a skip within a stream already playing from the site stays with the site")
# 4.1.7: your copy that a phone can't play as it is is converted first; until it's ready the mix keeps coming from the site
READY["v"] = False
proxied.clear(); h = H(); mixfeed.stream(h, qs)
check(h.status is None and proxied == [PAGE], "your copy isn't ready for this browser yet: still from the site, no waiting")
READY["v"] = True
proxied.clear(); h = H(); mixfeed.stream(h, {"u": [PAGE]})
check(h.status is None and proxied == [PAGE], "a page that doesn't say what it plays (an old copy of the page) isn't sent a file it may not play")
proxied.clear(); h = H(); mixfeed.stream(h, {**qs, "k": ["spk1"]})
check("k=spk1" in h.sent.get("Location", ""), f"a speaker's stream key is kept: {h.sent}")
proxied.clear(); h = H(); mixfeed.stream(h, qs, video=True)
check(h.status is None and proxied == [PAGE], "the video still comes from the site")

# 4.1.6: downloaded without the song finder: no record, found by the mix's title
TITLES = {"Iron Rodds Beats Mix": {"nd_id": "def456", "file": True, "find": None}}
core.links = types.SimpleNamespace(library_mix=lambda url, title: LIB.get(url) or TITLES.get(title) or {"nd_id": "", "file": False, "find": None})
OTHER = "https://hearthis.at/ironrodds/mix/"
proxied.clear(); h = H(); mixfeed.stream(h, {"u": [OTHER], "t": ["Iron Rodds Beats Mix"], "can": ["mp3"]})
check(h.status == 302 and "/api/ndstream/def456" in h.sent.get("Location", ""), f"a mix downloaded without the song finder plays your copy {h.status} {h.sent} {proxied}")

# 4.1.6: the Mixes page says a mix is yours as soon as it's in your library (the list itself is made hours before)
import time as _t
mixfeed.uid = lambda: "u1"
core.users = types.SimpleNamespace(current=lambda: {})
mixfeed.CACHE["u1"] = {"at": _t.time(), "building": False, "shelves": [{"title": "For you", "items": [
    {"id": "a", "title": "Iron Rodds Beats Mix", "channel": "Iron Rodds", "have": False},
    {"id": "b", "title": "Another Mix", "channel": "DJ", "have": False}]}]}
real_have = mixfeed.have_titles
mixfeed.have_titles = lambda u: {mixfeed.norm("Iron Rodds Beats Mix")}
items = mixfeed.feed()["shelves"][0]["items"]
check([x["have"] for x in items] == [True, False], f"downloaded since the list was made: yours: {items}")
# 4.3.0: a mix downloading right now carries its progress, for its card
class _D:
    done, error = False, ""
    def view(self): return {"progress": 40}
core.mixget = types.SimpleNamespace(serve=lambda h, page: False, start=lambda page: None, saved_video=lambda page: "", note=lambda *a: None,
                                    get=lambda url: _D() if url == "https://www.youtube.com/watch?v=bbbbbbbbbbb" else None)
mixfeed.CACHE["u1"]["shelves"][0]["items"][1]["url"] = "https://www.youtube.com/watch?v=bbbbbbbbbbb"
items = mixfeed.feed()["shelves"][0]["items"]
check(items[1].get("dl") == {"progress": 40, "done": False} and items[0].get("dl") is None, f"a downloading mix's card has its progress: {[x.get('dl') for x in items]}")
mixfeed.have_titles = real_have

# 4.1.6: the site asks for a bot check: a clear "busy" answer, not a server error
import video as vmod
vmod.core = core
class HJ(H):
    def send_json(self, data, status=200): self.status, self.json = status, data
def refuse(page, fmt):
    raise RuntimeError("ERROR: [youtube] abc: Sign in to confirm you\u2019re not a bot. This helps protect our community.")
real_direct = vmod.direct
vmod.direct = refuse
core.log = lambda *a: None
h = HJ(); vmod.proxy(h, PAGE, "bestaudio")
check(h.status == 503 and getattr(h, "json", {}).get("busy"), f"a bot check answers 503 busy: {h.status} {getattr(h, 'json', None)}")
vmod.direct = lambda page, fmt: (_ for _ in ()).throw(LookupError("Video unavailable"))
try:
    vmod.proxy(HJ(), PAGE, "bestaudio"); check(False, "other errors still raise")
except LookupError:
    check(True, "other errors still raise")
vmod.direct = real_direct

print("OK" if not bad else f"{len(bad)} of {n} failed", f"({n} checks)")
sys.exit(1 if bad else 0)
