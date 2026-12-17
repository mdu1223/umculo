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
subsonic.SENT_AT["777"] = time.time() - subsonic.KEEP_PLAYING_S - 1
check(subsonic.playing_copy("777") == "", "a play that started long ago doesn't hold on to an old file")

print(f"INTERNET STREAM {'OK' if not bad else 'PROBLEMS'} ({n - len(bad)}/{n})")
sys.exit(1 if bad else 0)
