"""4.1.4: a song's video is a real video. The label's art track (the song's audio over its cover, "Provided to YouTube
by …") on the artist's channel isn't one, and a video called "Official Video" is tried before other uploads.
YouTube is stood in for: search results and video pages are made up here.
Usage: python3 test/unit_song_video_pick.py"""
import contextlib, os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, songvideo, video
songvideo.core = core
core.video = video
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

RESULTS, PAGES, LOOKED = [], {}, []
class FakeYdl:
    def __init__(self, opts): self.opts = opts
    def extract_info(self, q, download=False, process=True):
        if q.startswith("ytsearch"):
            return {"entries": [dict(e) for e in RESULTS]}
        LOOKED.append(q)
        vid = q.rsplit("=", 1)[-1]
        if vid not in PAGES:
            raise RuntimeError("Sign in to confirm you're not a bot")
        return dict(PAGES[vid])
core._ydl = lambda opts=None: contextlib.nullcontext(FakeYdl(opts or {}))

def e(vid, title, channel, dur=256):
    return {"id": vid, "title": title, "channel": channel, "duration": dur}
UMG = "Provided to YouTube by Universal Music Group\n\nLoveeeeeee Song · Rihanna · Future"
song = {"artist": "Rihanna feat. Future", "title": "Loveeeeeee Song (feat. Future)", "duration": 256, "path": T + "/music/a.flac"}

# 1. the example: the art track on Rihanna's channel, and a fan's "Official Video Remix" on someone else's
RESULTS[:] = [e("SybwPySl-fs", "Loveeeeeee Song", "Rihanna"),
              e("dUfok6_9kZQ", "Rihanna ft  Future   Loveeeeeee Song Official Video Remix TnT Productions", "Anthony Burwell")]
PAGES.clear(); PAGES["SybwPySl-fs"] = {"title": "Loveeeeeee Song", "channel": "Rihanna", "description": UMG}
c = songvideo.candidates(song)
check(c == [], f"the art track and a fan's remix aren't the song's video: {c}")

# 2. art track first in the search, the official video further down: the official video is chosen
RESULTS[:] = [e("art1", "Loveeeeeee Song", "Rihanna"), e("off1", "Rihanna - Loveeeeeee Song (Official Video) ft. Future", "RihannaVEVO")]
PAGES.clear(); PAGES["art1"] = {"title": "Loveeeeeee Song", "channel": "Rihanna", "description": UMG}
c = songvideo.candidates(song)
check([x["page"][-4:] for x in c] == ["off1"], f"only the official video: {c}")

# 3. a real video on the artist's channel without "official" in its title comes after an "Official Video"
RESULTS[:] = [e("plain", "Rihanna - Loveeeeeee Song ft. Future", "Rihanna"), e("off2", "Rihanna - Loveeeeeee Song (Official Music Video)", "Rihanna")]
PAGES.clear(); PAGES["plain"] = {"title": "Rihanna - Loveeeeeee Song ft. Future", "channel": "Rihanna", "description": "Music video by Rihanna"}
c = songvideo.candidates(song)
check([x["page"][-4:] for x in c] == ["off2", "lain"], f'"Official Music Video" first, the other real video second: {c}')

# 4. a "- Topic" channel is an art track even without a description
RESULTS[:] = [e("topic", "Loveeeeeee Song", "Rihanna - Topic")]
PAGES.clear(); PAGES["topic"] = {"title": "Loveeeeeee Song", "channel": "Rihanna - Topic", "description": ""}
check(songvideo.candidates(song) == [], "a Topic channel's upload isn't a video")

# 5. the page can't be looked at (YouTube asks if we're a bot): no video rather than maybe audio over a cover
RESULTS[:] = [e("unknown", "Loveeeeeee Song", "Rihanna"), e("off4", "Rihanna - Loveeeeeee Song (Official Video)", "Rihanna")]
PAGES.clear()
c = songvideo.candidates(song)
check([x["page"][-4:] for x in c] == ["off4"], f"a candidate that couldn't be checked is left out: {c}")

# 5b. ... and when nothing else is usable, that's "couldn't tell", not "no video": find() keeps what it had
RESULTS[:] = [e("unknown", "Loveeeeeee Song", "Rihanna")]
try:
    songvideo.candidates(song); check(False, "nothing checkable should raise, not return no candidates")
except RuntimeError:
    pass
old = {"song": True, "ok": True, "page": "https://www.youtube.com/watch?v=unknown", "vtitle": "Loveeeeeee Song",
       "vchannel": "Rihanna", "matcher": 3, "at": time.time(), "offset": 1.0}
video.SRC.clear(); video.SRC[song["path"]] = dict(old)
video.save_src = lambda: None
core.log = lambda *a, **k: None
songvideo.find(song)
check(video.SRC[song["path"]] == old, f"a video found before isn't dropped while YouTube refuses: {video.SRC[song['path']]}")

# 6. an official video is used without an extra page lookup
RESULTS[:] = [e("off3", "Rihanna - Loveeeeeee Song (Official Video)", "Rihanna")]
PAGES.clear(); LOOKED.clear()
c = songvideo.candidates(song)
check(len(c) == 1 and not LOOKED, f"an official video needs no extra lookup: {c} {LOOKED}")

# 7. videos found before: one whose title doesn't say official is checked again once; official ones stay
looks = []
songvideo.look = lambda row: looks.append(row["path"])
now = time.time()
video.SRC.clear()
video.SRC[T + "/a.flac"] = {"song": True, "ok": True, "page": "https://www.youtube.com/watch?v=SybwPySl-fs", "vtitle": "Loveeeeeee Song",
                            "vchannel": "Rihanna", "matcher": 3, "at": now}
video.SRC[T + "/b.flac"] = {"song": True, "ok": True, "page": "https://www.youtube.com/watch?v=x", "vtitle": "Rihanna - Work (Official Video)",
                            "vchannel": "RihannaVEVO", "matcher": 3, "at": now}
video.SRC[T + "/c.flac"] = {"song": True, "ok": True, "page": "https://www.youtube.com/watch?v=y", "vtitle": "Rihanna - Needed Me",
                            "vchannel": "Rihanna", "matcher": 4, "at": now}
for f in ("a", "b", "c"):
    songvideo.state({"path": T + f"/{f}.flac", "artist": "Rihanna", "title": "x", "duration": 200})
check(looks == [T + "/a.flac"], f"only the old art-track-like answer is looked up again: {looks}")

print("OK" if not bad else f"{len(bad)} of {n} failed", f"({n} checks)")
sys.exit(1 if bad else 0)
