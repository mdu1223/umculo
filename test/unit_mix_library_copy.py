"""4.1.5: a mix that's in your library plays your copy, wherever it's started from (a card, "Pick up where you left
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
core.video = types.SimpleNamespace(proxy=lambda h, page, fmt, ctype=None: proxied.append(page), vfmt=lambda q: "v", quality=lambda qs: "")
LIB = {}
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
proxied.clear(); h = H(); mixfeed.stream(h, {**qs, "k": ["spk1"]})
check("k=spk1" in h.sent.get("Location", ""), f"a speaker's stream key is kept: {h.sent}")
proxied.clear(); h = H(); mixfeed.stream(h, qs, video=True)
check(h.status is None and proxied == [PAGE], "the video still comes from the site")

print("OK" if not bad else f"{len(bad)} of {n} failed", f"({n} checks)")
sys.exit(1 if bad else 0)
