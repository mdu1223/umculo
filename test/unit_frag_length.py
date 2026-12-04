"""4.5.3: an iPhone showed every downloaded mix twice as long. YouTube's M4A is a fragmented MP4 whose header states the
whole length while its fragments add up to the whole length too; Apple's player adds the two. Umculo now sends these
files with the header's length fields blanked (same size, nothing moves), so the fragments alone give the length.
Builds real files with ffmpeg; every byte sent is checked against the file.
Usage: python3 test/unit_frag_length.py"""
import io, os, struct, subprocess, sys, tempfile, threading, time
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


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=12:sample_rate=44100",
                    "-c:a", "aac", "-b:a", "96k", *args], check=True)


def fields(data):
    """(this test's own reading) offset and size of the mvhd, tkhd and mdhd length fields."""
    out = {}
    for name, v0, v1 in ((b"mvhd", 16, 24), (b"tkhd", 20, 28), (b"mdhd", 16, 24)):
        i = data.index(name) + 4                      # the box's body
        out[name] = (i + (v1 if data[i] == 1 else v0), 8 if data[i] == 1 else 4)
    return out


def duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path], capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


# a YouTube-like file: fragmented, with a sidx, and the whole length written into its header as well
FRAG, PLAIN, TAGGED = T + "/frag.m4a", T + "/plain.m4a", T + "/tagged.m4a"
ff("-movflags", "+frag_keyframe+empty_moov+default_base_moof+dash+global_sidx", "-frag_duration", "1000000", FRAG)
data = bytearray(open(FRAG, "rb").read())
F = fields(bytes(data))
for name, (off, size) in F.items():
    data[off:off + size] = (12 * 44100).to_bytes(size, "big")      # like YouTube's: the whole length (in 44.1 kHz ticks)
open(FRAG, "wb").write(data)
ORIG = bytes(data)
ff("-movflags", "+faststart", PLAIN)
ff("-movflags", "+faststart", "-metadata", "title=mvex moof mvex", TAGGED)            # "mvex" in its tags only

# 1. which fields: exactly the three length fields, nothing for ordinary files
p = subsonic.frag_patches(FRAG)
check(sorted(o for o, _ in p) == sorted(o for o, _ in F.values()), f"the three header lengths found: {p} vs {F}")
check(all(r == bytes(len(r)) for _, r in p), "they are blanked to zero")
check(subsonic.frag_patches(PLAIN) == [], "an ordinary M4A is left alone")
check(subsonic.frag_patches(TAGGED) == [], "an ordinary M4A with 'mvex' in its tags is left alone")
check(subsonic.frag_patches(T + "/nothing.m4a") == [], "a missing file: nothing")

# 2. served (library copy, Subsonic): same size, only those bytes differ, and the length is still right
def expect(a, b):
    want = bytearray(ORIG)
    for off, r in p:
        want[off:off + len(r)] = r
    return bytes(want[a:b])
h = H(); subsonic.serve_file(h, FRAG); got = h.wfile.getvalue()
check(len(got) == len(ORIG) and got == expect(0, len(ORIG)), "the whole file: only the header lengths changed")
check(sum(1 for a, b in zip(got, ORIG) if a != b) <= sum(len(r) for _, r in p), "nothing else changed")
for rng, a, b in (("bytes=0-99", 0, 100), ("bytes=30-70", 30, 71), (f"bytes={F[b'tkhd'][0] + 1}-{F[b'tkhd'][0] + 2}", F[b"tkhd"][0] + 1, F[b"tkhd"][0] + 3),
                  ("bytes=1000-", 1000, len(ORIG)), ("bytes=-500", len(ORIG) - 500, len(ORIG))):
    h = H(rng); subsonic.serve_file(h, FRAG)
    check(h.wfile.getvalue() == expect(a, b), f"range {rng}: the right bytes")
open(T + "/sent.m4a", "wb").write(got)
check(abs(duration(T + "/sent.m4a") - 12) < 0.3, f"what's sent still plays 12 s long (ffprobe: {duration(T + '/sent.m4a'):.2f})")
check(open(FRAG, "rb").read() == ORIG, "the file on disk is unchanged")
h = H(); subsonic.serve_file(h, PLAIN)
check(h.wfile.getvalue() == open(PLAIN, "rb").read(), "an ordinary M4A is sent exactly as it is")

# 3. a mix still downloading (mixget): the header arrives first, the fixed bytes go out, the rest as it comes
d = mixget.Download("https://www.youtube.com/watch?v=FFFFFFFFFFF")
shutil_path = T + "/staging/dl.m4a"
open(shutil_path, "wb").write(ORIG[:40])                      # only 40 bytes so far: the header isn't all here
d.path, d.ctype, d.ext, d.total, d.have = shutil_path, "audio/mp4", "m4a", len(ORIG), 40
with mixget.LOCK:
    mixget.DL[d.key] = d
def arrive():
    time.sleep(0.3)
    open(shutil_path, "wb").write(ORIG)
    d.bump(have=len(ORIG), done=True)
threading.Thread(target=arrive, daemon=True).start()
h = H(); ok = mixget.serve(h, d.page)
check(ok and h.wfile.getvalue() == expect(0, len(ORIG)), "played while downloading: the header lengths blanked once it was all there")
h = H("bytes=0-200"); mixget.serve(h, d.page)
check(h.wfile.getvalue() == expect(0, 201), "a range of the finished download: blanked too")

print(f"FRAG LENGTH {'OK' if not bad else 'PROBLEMS'} ({n - len(bad)}/{n})")
sys.exit(1 if bad else 0)
