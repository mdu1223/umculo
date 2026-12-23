"""4.9.1: on an iPhone on mobile data, an internet song stopped half way and skipped, and the next one hung (17 Dec).
- The web player's internet songs had no internet limit (library songs did): a song upgraded to a 1 Mbps FLAC was sent
  as it is over LTE, stalled and failed. Over the internet they now get at most INTERNET_KBPS (320), as library songs.
- The upgrade replaced the file while the song played: its later range requests got another file's bytes. A play keeps
  the file it started with (`playing_copy`); the old copy stays a while after an upgrade (`retire`).
Usage: python3 test/unit_internet_stream.py"""
import os, shutil, subprocess, sys, tempfile, time, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, subsonic
subsonic.core = core
core.CONFIG["staging"] = T + "/staging"
core.log = lambda *a: None
subsonic.log = lambda *a: None
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

subsonic.CFG.update(stream_quality="best", internet_kbps=320)
d = subsonic.cache_dir()
M4A, FLAC = os.path.join(d, "src.777.m4a"), T + "/better.flac"
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=duration=8", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", M4A], check=True)
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=duration=8", "-c:a", "flac", FLAC], check=True)
subsonic.meta = lambda did: {"artist": "A", "title": "B"}
subsonic.local_copy = lambda m: None

# 1. the internet limit
core.server = types.SimpleNamespace(network=lambda: "internet")
check(core.internet_cap() == 320, "over the internet the web player's internet songs get the internet limit")
core.server = types.SimpleNamespace(network=lambda: "home")
check(core.internet_cap() == 0, "at home, the file as it is")
first = subsonic.deliver("777", 0)
check(first == M4A, f"the quick AAC copy plays as it is ({os.path.basename(first)})")

# 2. a better copy comes in while it plays
up = os.path.join(d, "src.777.flac"); shutil.copy(FLAC, up)
was = subsonic.retire("777", M4A)
check(subsonic.src_path("777") == up, "the FLAC is the source from now on")
check(os.path.exists(was) and subsonic.playing_copy("777") == was, f"the song playing keeps getting the file it started with ({os.path.basename(subsonic.playing_copy('777') or '-')})")
big = subsonic.deliver("888" if False else "777", 0)
check(big == up, "a new play at home gets the FLAC")
capped = subsonic.deliver("777", 320)
check(capped.endswith(".mp3"), f"a new play over the internet gets an MP3 at the limit, not the FLAC ({os.path.basename(capped)})")
r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=bit_rate", "-of", "csv=p=0", capped], capture_output=True, text=True)
check(int(r.stdout.strip() or 0) <= 330000, f"at 320 kbps ({r.stdout.strip()})")
check(subsonic.playing_copy("777", 0) == up and subsonic.playing_copy("777", 320) == capped,
      "a computer at home and a phone on mobile data playing the same song each keep their own file (nightly 12-18)")
subsonic.PLAYING[("777", 0)] = (up, time.time() - subsonic.KEEP_PLAYING_S - 1)
check(subsonic.playing_copy("777") == "", "a play that started long ago doesn't hold on to an old file")

# 3. (nightly 12-18) the quick copy was converted (an Opus copy: no M4A on the site, or cached before 4.9.0): the upgrade
# makes its MP3 under the same name, and must not rewrite the one a phone is in the middle of
subsonic.PLAYING.clear()
OPUS = os.path.join(d, "src.555.opus")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=330:duration=8", "-c:a", "libopus", OPUS], check=True)
mp3 = subsonic.deliver("555", 320)
check(mp3.endswith(".mp3"), "an Opus copy goes out as an MP3 at the limit")
before = open(mp3, "rb").read()
up5 = os.path.join(d, "src.555.flac"); shutil.copy(FLAC, up5)
subsonic.retire("555", OPUS)
time.sleep(1.1)                                       # the new source is newer than the old MP3
subsonic._deliver("555", up5, 320, False)             # what upgrade_later does next
keep = subsonic.playing_copy("555", 320)
check(keep and keep != mp3 and open(keep, "rb").read() == before,
      f"the phone's later ranges come from the MP3 it started with, unchanged ({os.path.basename(keep or '-')})")
check(os.path.exists(mp3) and open(mp3, "rb").read() != before, "a new play gets the MP3 made from the better copy")
check(subsonic.SENT["555"][0] == keep, "the quality label follows the file set aside")
check(not [f for f in os.listdir(d) if ".part." in f], "no half-made MP3 is left behind")

# 4. (nightly 12-18) an MP3 being made isn't taken as ready by a second request
import threading
subsonic.PLAYING.clear()
SLOW = os.path.join(d, "src.444.opus")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=duration=240", "-c:a", "libopus", SLOW], check=True)
res = {}
th = threading.Thread(target=lambda: res.setdefault("a", subsonic._deliver("444", SLOW, 320, False)))
th.start()
out444 = os.path.join(d, "v320.444.mp3")
for _ in range(200):
    if [f for f in os.listdir(d) if f.startswith("v320.444.") and ".part." in f]:
        break
    time.sleep(0.01)
check(not os.path.exists(out444), "while it's being made, the MP3 isn't there under its own name")
th.join()
full = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", out444],
                            capture_output=True, text=True).stdout.strip() or 0)
check(abs(full - 240) < 1, f"and when it is, it's whole ({full:.1f} s of 240)")

# 5. (4.9.2, #22) asked from the start again in the middle of a play: the file it started with, not the newer one; and a
# request past the end is told so
class H:
    command = "GET"
    def __init__(self, rng): self.headers = {"Range": rng} if rng else {}; self.code = 0; self.out = {}; self.wfile = self; self.sent = 0
    def send_response(self, c): self.code = c
    def send_header(self, k, v): self.out[k] = v
    def end_headers(self): pass
    def write(self, b): self.sent += len(b)
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "umculo.py")).read()
part = src[src.index('if u.path.startswith("/api/stream/"):'):][:1600]
check('rng.startswith("bytes=") and subsonic.playing_copy(did, cap)' in part and 'not rng.startswith("bytes=0-")' not in part,
      "a request from 0 within a play keeps the file it started with")
size = os.path.getsize(M4A if os.path.exists(M4A) else was)
f = M4A if os.path.exists(M4A) else was
h = H(f"bytes={size + 10}-"); subsonic.serve_file(h, f)
check(h.code == 416 and h.out.get("Content-Range") == f"bytes */{size}" and h.sent == 0, f"past the end: 416 ({h.code} {h.out})")
h = H(f"bytes={size - 5}-"); subsonic.serve_file(h, f)
check(h.code == 206 and h.sent == 5, "the last bytes still come")
h = H(""); subsonic.serve_file(h, f)
check(h.code == 200 and h.sent == size, "and the whole file without a range")

print(f"INTERNET STREAM {'OK' if not bad else 'PROBLEMS'} ({n - len(bad)}/{n})")
sys.exit(1 if bad else 0)
