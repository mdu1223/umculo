"""4.5.5: a mix's M4A is sent exactly as it is. 4.5.3 blanked the length in the header of YouTube's fragmented M4A
(an iPhone showed those mixes twice as long); with a file whose edit list still gave the whole length, the iPhone
stopped the mix after about a minute and then couldn't start it again (4 Dec). Builds a real fragmented M4A (ffmpeg), with YouTube's whole length in its header, and checks every byte sent from the library and from a
download still coming in.
Usage: python3 test/unit_sent_as_is.py"""
import io, os, subprocess, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, mixget, subsonic, links
core.links, links.core, mixget.core, core.subsonic = links, core, core, subsonic
core.log = lambda *a: None
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)


class H:
    command = "GET"
    def __init__(self, rng=None):
        self.headers = {"Range": rng} if rng else {}
        self.status, self.sent, self.wfile = None, {}, io.BytesIO()
    def send_response(self, s): self.status = s
    def send_header(self, k, v): self.sent[k] = v
    def end_headers(self): pass


FRAG = T + "/frag.m4a"
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=12:sample_rate=44100", "-c:a", "aac",
                "-b:a", "96k", "-movflags", "+frag_keyframe+empty_moov+default_base_moof+dash+global_sidx", "-frag_duration", "1000000",
                FRAG], check=True)
data = bytearray(open(FRAG, "rb").read())
for name, v0, v1 in ((b"mvhd", 16, 24), (b"tkhd", 20, 28), (b"mdhd", 16, 24)):     # YouTube's: the whole length in the header too
    i = data.index(name) + 4
    off, size = i + (v1 if data[i] == 1 else v0), 8 if data[i] == 1 else 4
    data[off:off + size] = (12 * 44100).to_bytes(size, "big")
open(FRAG, "wb").write(data)
ORIG = bytes(data)
check(b"mvex" in ORIG[:2000] and b"sidx" in ORIG[:4000], "the test file is a fragmented M4A with an index, like YouTube's")

# from the library (and Subsonic apps): every byte as stored
h = H(); subsonic.serve_file(h, FRAG)
check(h.wfile.getvalue() == ORIG, "the library copy is sent exactly as it is")
for rng, a, b in (("bytes=0-1023", 0, 1024), ("bytes=40-120", 40, 121), ("bytes=-500", len(ORIG) - 500, len(ORIG))):
    h = H(rng); subsonic.serve_file(h, FRAG)
    check(h.wfile.getvalue() == ORIG[a:b], f"range {rng}: exactly as stored")

# from a download still coming in (Download and play)
d = mixget.Download("https://www.youtube.com/watch?v=SAMESAMESAM")
path = T + "/staging/dl.m4a"
open(path, "wb").write(ORIG[:40])
d.path, d.ctype, d.ext, d.total, d.have = path, "audio/mp4", "m4a", len(ORIG), 40
with mixget.LOCK:
    mixget.DL[d.key] = d
def arrive():
    time.sleep(0.3)
    open(path, "wb").write(ORIG)
    d.bump(have=len(ORIG), done=True)
threading.Thread(target=arrive, daemon=True).start()
h = H(); mixget.serve(h, d.page)
check(h.wfile.getvalue() == ORIG, "played while downloading: exactly as stored")
h = H("bytes=0-300"); mixget.serve(h, d.page)
check(h.wfile.getvalue() == ORIG[:301], "a range of the finished download: exactly as stored")

print(f"SENT AS IS {'OK' if not bad else 'PROBLEMS'} ({n - len(bad)}/{n})")
sys.exit(1 if bad else 0)
