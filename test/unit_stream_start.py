"""4.9.0: an internet song took 18-21 s to start (17 Dec, live: 10 s to find and fetch it, 7.5 s to convert YouTube's Opus
copy whole to MP3 before the first byte). The quick copy is now YouTube's AAC (M4A), which every player plays as it is,
rewritten as a plain MP4 (YouTube's is fragmented: an iPhone shows those twice as long) and sent without converting.
Builds a real fragmented M4A with ffmpeg and runs fetch_youtube and _deliver on it.
Usage: python3 test/unit_stream_start.py"""
import contextlib, os, shutil, subprocess, sys, tempfile, time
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

FRAG = T + "/yt.m4a"
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=20:sample_rate=44100", "-c:a", "aac",
                "-b:a", "128k", "-movflags", "+frag_keyframe+empty_moov+default_base_moof+dash+global_sidx", "-frag_duration", "2000000",
                "-f", "mp4", FRAG], check=True)
check(b"moof" in open(FRAG, "rb").read(), "the test file is fragmented, like YouTube's")

asked = {}
class FakeYdl:
    def __init__(self, opts): self.opts = opts
    def download(self, urls):
        asked["format"] = self.opts.get("format")
        shutil.copy(FRAG, self.opts["outtmpl"].replace("%(ext)s", "m4a"))
@contextlib.contextmanager
def fake_ydl(opts):
    yield FakeYdl(opts)
core._ydl = fake_ydl
subsonic.find_stream = lambda m: "https://www.youtube.com/watch?v=TESTTESTTE1"

out = subsonic.fetch_youtube({"artist": "A", "title": "B"}, "12345")
check(asked["format"].startswith("bestaudio[ext=m4a]"), f"YouTube's AAC (M4A) is asked for first ({asked['format']})")
data = open(out, "rb").read()
check(out.endswith(".m4a") and b"moof" not in data, f"the copy kept is a plain MP4, not fragmented ({os.path.basename(out)})")
check(0 < data.find(b"moov") < data.find(b"mdat"), "its index comes first (it can start before the whole file is in)")
d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", out],
                         capture_output=True, text=True).stdout.strip() or 0)
check(abs(d - 20) < 0.3, f"the length is right ({d:.2f} s of 20)")

subsonic.CFG["stream_quality"] = "320"
t0 = time.time()
sent = subsonic._deliver("12345", out, 0, False)
check(sent == out, f"it's sent as it is, not converted to MP3 first ({os.path.basename(sent)})")
check(time.time() - t0 < 1, "at once")

# anything else still works as before: an Opus copy (no M4A on the site) is converted for players
OPUS = T + "/a.opus"
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=duration=3", "-c:a", "libopus", OPUS], check=True)
check(subsonic.plain_mp4(OPUS) == OPUS, "an Opus file is left alone")
sent = subsonic._deliver("67890", OPUS, 0, False)
check(sent.endswith(".mp3"), "and an Opus copy is still converted for the player")

print(f"STREAM START {'OK' if not bad else 'PROBLEMS'} ({n - len(bad)}/{n})")
sys.exit(1 if bad else 0)
