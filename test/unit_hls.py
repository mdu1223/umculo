"""4.6.0: Safari and iPhones get long mixes as HLS made from the file's own index (hls.py). Builds real files with ffmpeg:
the playlist must add up to the real length, its pieces must join up exactly (start of file + every piece = a file that
plays the whole length), files without an index get no playlist (the normal stream instead), each source sends its
pieces to the right address, and stream keys work on the mix addresses.
Usage: python3 test/unit_hls.py"""
import io, os, re, subprocess, sys, tempfile, threading, time, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, hls, mixget, links, mixfeed, cast
for m in (hls, mixget, links, mixfeed, cast):
    m.core = core
core.hls, core.mixget, core.links, core.mixfeed, core.cast = hls, mixget, links, mixfeed, cast
LOG = []
core.log = lambda *a: LOG.append(" ".join(map(str, a)))
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

def ff(out, *args, secs=95):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency=440:duration={secs}:sample_rate=44100",
                    "-c:a", "aac", "-b:a", "96k", *args, out], check=True)
def dur(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path], capture_output=True, text=True)
    return float(r.stdout.strip() or 0)

FRAG, PLAIN, MP3 = T + "/frag.m4a", T + "/plain.m4a", T + "/mix.mp3"
ff(FRAG, "-movflags", "+frag_keyframe+empty_moov+default_base_moof+dash+global_sidx", "-frag_duration", "10000000", "-f", "mp4")
ff(PLAIN, "-movflags", "+faststart")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=duration=5", "-c:a", "libmp3lame", MP3], check=True)
data = open(FRAG, "rb").read()

# 1. the playlist: real length, about 30 s pieces, ranges that join up exactly
text = hls.playlist(data[:hls.HEAD], "/seg")
check(text and text.startswith("#EXTM3U") and text.rstrip().endswith("#EXT-X-ENDLIST"), "a playlist for a fragmented M4A with an index")
durs = [float(x) for x in re.findall(r"#EXTINF:([\d.]+),", text or "")]
check(abs(sum(durs) - 95) < 0.5, f"its pieces add up to the real length ({sum(durs):.2f} s of 95)")
check(len(durs) == 4 and max(durs) <= 30.5, f"pieces of about 30 s, joined from the index's 10 s ones: {durs}")
init = re.search(r'BYTERANGE="(\d+)@0"', text); ranges = [tuple(map(int, x)) for x in re.findall(r"#EXT-X-BYTERANGE:(\d+)@(\d+)", text)]
pos = ranges[0][1]
for size, off in ranges:
    check(off == pos, f"pieces follow on without gaps ({off} vs {pos})"); pos = off + size
check(pos == len(data) or data[pos + 4:pos + 8] == b"mfra", f"the last piece ends at the end of the audio (only ffmpeg's own index after it: {data[pos + 4:pos + 8]})")
joined = data[:int(init.group(1))] + b"".join(data[off:off + size] for size, off in ranges)
open(T + "/joined.m4a", "wb").write(joined)
check(abs(dur(T + "/joined.m4a") - 95) < 0.5, f"start of the file + every piece = the whole mix ({dur(T + '/joined.m4a'):.2f} s)")
check(int(re.search(r"#EXT-X-TARGETDURATION:(\d+)", text).group(1)) >= max(durs), "the target duration covers the longest piece")
check(hls.playlist(open(PLAIN, "rb").read()[:hls.HEAD], "/seg") is None, "a plain MP4: no playlist")
check(hls.playlist(open(MP3, "rb").read(), "/seg") is None, "an MP3: no playlist")
check(hls.playlist(data[:200], "/seg") is None, "only the first bytes (the index not there yet): no playlist")

class H:
    command = "GET"
    def __init__(self): self.status, self.sent, self.wfile = None, {}, io.BytesIO(); self.headers = {}
    def send_response(self, s): self.status = s
    def send_header(self, k, v): self.sent[k] = v
    def end_headers(self): pass
    def send_json(self, d, code=200): self.status = code; self.wfile.write(str(d).encode())

# 2. a song in the library
ROW = {"suffix": "m4a", "path": FRAG, "bitrate": 96}
import server, subsonic
server.core = core; core.subsonic = subsonic
READY = set()
core.server = types.SimpleNamespace(get_song_row=lambda u, sid: ROW if sid == "abc123" else (_ for _ in ()).throw(LookupError()),
                                    web_params=server.web_params, plan=server.plan, network=lambda: NET[0],
                                    ready_copy=lambda u, sid, can: sid in READY)
NET = ["home"]
core.users = types.SimpleNamespace(current=lambda: {"id": "u1"}, can=lambda p, u=None: True)
h = H(); hls.serve(h, {"nd": ["abc123"], "can": ["mp3,m4a,aac,flac"], "k": ["KEY1"]})
body = h.wfile.getvalue().decode()
check(h.status == 200 and h.sent.get("Content-Type") == "application/vnd.apple.mpegurl", f"a library mix: a playlist ({h.status})")
check("/api/ndstream/abc123?can=mp3%2Cm4a%2Caac%2Cflac&k=KEY1" in body, "its pieces come from your copy, with the stream key")
h = H(); hls.serve(h, {"nd": ["abc123"], "can": ["mp3,opus"]})
check(h.status == 302 and h.sent["Location"].startswith("/api/ndstream/abc123"), "a browser that can't play M4A as it is: the normal stream")
# (nightly 12-07) the pieces are byte ranges of the file: when /api/ndstream would convert it, no playlist
ROW["suffix"] = "mp4"
h = H(); hls.serve(h, {"nd": ["abc123"], "can": ["mp3,m4a,aac,flac"]})
check(h.status == 302, f"an .mp4 the browser didn't list (sent converted): the normal stream, not a playlist ({h.status})")
ROW["suffix"] = "m4a"; subsonic.CFG["internet_kbps"], ROW["bitrate"], NET[0] = 128, 256, "internet"
h = H(); hls.serve(h, {"nd": ["abc123"], "can": ["mp3,m4a,aac,flac"]})
check(h.status == 302, f"over the internet with a cap below the file's bitrate (sent converted): the normal stream ({h.status})")
NET[0], ROW["bitrate"] = "home", 96
ROW["suffix"] = "mp3"; ROW["path"] = MP3
h = H(); hls.serve(h, {"nd": ["abc123"], "can": ["mp3,m4a,aac"]})
check(h.status == 302, "an MP3 mix: the normal stream")
ROW["suffix"], ROW["path"] = "m4a", FRAG

# 3. a mix downloading now (Download and play): from the download, through mixstream
PAGE = "https://www.youtube.com/watch?v=HLSHLSHLS01"
d = mixget.Download(PAGE); d.path, d.ext, d.ctype, d.total, d.have, d.done = FRAG, "m4a", "audio/mp4", len(data), len(data), True
with mixget.LOCK:
    mixget.DL[d.key] = d
mixfeed.check_url = lambda u: u
h = H(); hls.serve(h, {"u": [PAGE], "t": ["A Mix"], "can": ["mp3,m4a,aac"], "k": ["KEY2"]})
body = h.wfile.getvalue().decode()
check(h.status == 200 and "/api/mixstream?u=https%3A%2F%2Fwww.youtube.com" in body and "k=KEY2" in body,
      f"a mix downloading: a playlist whose pieces come through mixstream (the download) {h.status}")
check("dl=1" not in body, "the pieces don't start another download")
check(any("playlist from the download" in x for x in LOG), "the log says where it came from")
# while the start is still arriving: it waits for it
with mixget.LOCK:
    mixget.DL.clear()
d2 = mixget.Download(PAGE); d2.path, d2.ext, d2.ctype, d2.total, d2.have = T + "/growing.m4a", "m4a", "audio/mp4", len(data), 300
open(d2.path, "wb").write(data[:300])
with mixget.LOCK:
    mixget.DL[d2.key] = d2
def arrive():
    time.sleep(0.4); open(d2.path, "wb").write(data); d2.bump(have=len(data), done=True)
threading.Thread(target=arrive, daemon=True).start()
h = H(); hls.serve(h, {"u": [PAGE], "can": ["mp3,m4a,aac"]})
check(h.status == 200 and h.wfile.getvalue().startswith(b"#EXTM3U"), "while the start is still arriving: it waits for it, then the playlist")
with mixget.LOCK:
    mixget.DL.clear()
# just started: the site's link is still being worked out (no kind, no file yet). It waits for the download instead of
# asking the site for the start itself (live 9 Dec: that second request got a 403, and the first sound took 19.6 s)
d3 = mixget.Download(PAGE)
with mixget.LOCK:
    mixget.DL[d3.key] = d3
asked_site = []
_remote = hls._remote_head
hls._remote_head = lambda page: asked_site.append(page) or (_ for _ in ()).throw(RuntimeError("HTTP Error 403: Forbidden"))
_lib = links.library_mix
links.library_mix = lambda url, title: {}
def linked():
    time.sleep(0.5)
    d3.path, d3.ctype, d3.ext = T + "/linked.m4a", "audio/mp4", "m4a"
    open(d3.path, "wb").write(data); d3.bump(total=len(data), have=len(data))
threading.Thread(target=linked, daemon=True).start()
h = H(); hls.serve(h, {"u": [PAGE], "can": ["mp3,m4a,aac"]})
check(h.status == 200 and h.wfile.getvalue().startswith(b"#EXTM3U") and not asked_site,
      f"a download whose link is still being worked out: it waits for it, the site isn't asked ({h.status}, {asked_site})")
hls._remote_head, links.library_mix = _remote, _lib
with mixget.LOCK:
    mixget.DL.clear()

# 4. not downloading: your library copy; in tests (no site), otherwise the normal stream
links.library_mix = lambda url, title: {"nd_id": "abc123"}
h = H(); hls.serve(h, {"u": [PAGE], "can": ["mp3,m4a,aac"]})
check(h.status == 200 and "/api/ndstream/abc123" in h.wfile.getvalue().decode(), "a mix in your library: the playlist from your copy")
core.video = types.SimpleNamespace(test_file=lambda: "x")
# (nightly 12-07) your copy can't be a playlist (an Opus mix) but its converted copy is ready: that, not the site
ROW["suffix"], READY = "opus", {"abc123"}
h = H(); hls.serve(h, {"u": [PAGE], "can": ["mp3,m4a,aac,flac"], "k": ["K"]})
check(h.status == 302 and h.sent.get("Location", "").startswith("/api/ndstream/abc123?") and "k=K" in h.sent["Location"],
      f"an Opus library mix with its converted copy ready: your copy ({h.sent.get('Location')})")
ROW["suffix"], READY = "m4a", set()
links.library_mix = lambda url, title: {}
h = H(); hls.serve(h, {"u": [PAGE], "t": ["A Mix"], "can": ["mp3,m4a"], "dl": ["1"], "k": ["K"]})
check(h.status == 302 and h.sent["Location"].startswith("/api/mixstream?u=") and "dl=1" in h.sent["Location"] and "k=K" in h.sent["Location"],
      f"nothing to make a playlist from: the normal stream, with everything it was asked with ({h.sent.get('Location')})")

# 4b. (4.8.1) newer iPhones say they play Opus; hour-long Opus mixes sent as they are stopped after 2-4 minutes (14 Dec).
# /api/mixhls is only asked by Safari / iPhones: Opus and Ogg are left out of what it passes on, so the MP3 copy goes.
ROW["suffix"], ROW["path"] = "opus", T + "/mix.opus"
h = H(); hls.serve(h, {"nd": ["abc123"], "can": ["mp3,m4a,aac,flac,opus"], "k": ["K"]})
loc = h.sent.get("Location", "")
check(h.status == 302 and loc.startswith("/api/ndstream/abc123?") and "opus" not in loc and "can=mp3%2Cm4a%2Caac%2Cflac" in loc,
      f"an Opus library mix on an iPhone that says it plays Opus: the converted copy, not the Opus file ({loc})")
ASKED = []
core.server.ready_copy = lambda u, sid, can: ASKED.append(can) or True
links.library_mix = lambda url, title: {"nd_id": "abc123"}
h = H(); hls.serve(h, {"u": [PAGE], "can": ["mp3,m4a,aac,opus,ogg"], "k": ["K"]})
loc = h.sent.get("Location", "")
check(h.status == 302 and ASKED and all("opus" not in c and "ogg" not in c for c in ASKED) and "opus" not in loc,
      f"an Opus mix page in your library: its converted copy is asked for and sent ({ASKED}, {loc})")
check(hls.apple_can("mp3,m4a,aac,flac,opus,ogg,wav") == "mp3,m4a,aac,flac,wav" and hls.apple_can("") == "", "only Opus and Ogg are left out")
ROW["suffix"], ROW["path"] = "m4a", FRAG
links.library_mix = lambda url, title: {}

# 4c. (4.8.2) a mix's video: YouTube's picture is a fragmented MP4. Safari/iPhones played it as a file: black, hundreds of
# cancelled requests, then the iPhone's media system reset and the mix's sound stopped (15 Dec). Now a playlist.
import video
VFRAG, VPLAIN = T + "/vfrag.mp4", T + "/vplain.mp4"
for out, mov in ((VFRAG, ["-movflags", "+frag_keyframe+empty_moov+default_base_moof+dash+global_sidx", "-frag_duration", "10000000"]),
                 (VPLAIN, ["-movflags", "+faststart"])):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=10:duration=95", "-an",
                    "-c:v", "libx264", "-g", "50", *mov, "-f", "mp4", out], check=True)
WHERE = {"vid1": ("file", VFRAG), "vid2": ("file", VPLAIN)}
def _locate(nd, q=None):
    if nd not in WHERE:
        raise LookupError("No video for this song")
    return WHERE[nd]
core.video = types.SimpleNamespace(QUALITIES=video.QUALITIES, locate=_locate, head=video.head, test_file=lambda: "x")
h = H(); hls.serve_video(h, {"nd": ["vid1"], "q": ["720"]})
body = h.wfile.getvalue().decode()
vd = [float(x) for x in re.findall(r"#EXTINF:([\d.]+),", body)]
check(h.status == 200 and h.sent.get("Content-Type") == "application/vnd.apple.mpegurl" and abs(sum(vd) - 95) < 0.6,
      f"a mix's fragmented video: a playlist of the real length ({h.status}, {sum(vd):.2f} s)")
check('URI="/api/video/vid1?q=720"' in body and "/api/video/vid1?q=720\n" in body, "its pieces come from the normal video address, at the quality asked")
h = H(); hls.serve_video(h, {"nd": ["vid2"]})
check(h.status == 302 and h.sent.get("Location") == "/api/video/vid2", f"a plain MP4 (a saved video): as it is ({h.status} {h.sent.get('Location')})")
h = H(); hls.serve_video(h, {"nd": ["nope"]})
check(h.status == 404, f"no video: 404 ({h.status})")
h = H(); hls.serve_video(h, {"nd": ["vid1"], "q": ["9999"]})
check(h.status == 200 and "q=9999" not in h.wfile.getvalue().decode(), "an unknown quality isn't passed on")
_vl = mixfeed.video_locate
mixfeed.video_locate = lambda page, qs=None: ("file", VFRAG)
h = H(); hls.serve_video(h, {"u": [PAGE], "q": ["1080"]})
body = h.wfile.getvalue().decode()
check(h.status == 200 and "/api/mixvideo?u=https%3A%2F%2Fwww.youtube.com" in body and "q=1080" in body,
      f"a mix page's video: pieces through /api/mixvideo ({h.status})")
mixfeed.video_locate = _vl
def _head_fails(where, n):
    raise RuntimeError("HTTP Error 403: Forbidden")
core.video.head = _head_fails
h = H(); hls.serve_video(h, {"nd": ["vid1"]})
check(h.status == 302 and h.sent.get("Location") == "/api/video/vid1", "the site refusing the start: the normal video (it says why)")
# where a mix page's video comes from: saved / downloaded first, then the site
core.video = types.SimpleNamespace(test_file=lambda: "", vfmt=video.vfmt, quality=lambda qs=None: "720")
_mg = core.mixget
core.mixget = types.SimpleNamespace(get=lambda page: None, saved_video=lambda page: VPLAIN)
check(mixfeed.video_locate(PAGE) == ("file", VPLAIN), "a saved video: from the file")
core.mixget = types.SimpleNamespace(get=lambda page: None, saved_video=lambda page: "")
check(mixfeed.video_locate(PAGE)[:2] == ("site", PAGE), "none saved: from the site")
core.mixget = _mg
page_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "static", "index.html")).read()
check("vidEl.src = HLS ? `/api/mixvideohls?" in page_src, "the player asks Safari / iPhones' videos as HLS")

# 5. stream keys work on the mix addresses (Safari fetches the pieces itself)
check(cast.KEY_PATHS.match("/api/mixhls") and cast.KEY_PATHS.match("/api/mixstream") and cast.KEY_PATHS.match("/api/ndstream/x"),
      "stream keys are accepted for /api/mixhls and /api/mixstream")
check(not cast.KEY_PATHS.match("/api/mixhlsx") and not cast.KEY_PATHS.match("/api/mixes"), "and nowhere else new")

print(f"HLS {'OK' if not bad else 'PROBLEMS'} ({n - len(bad)}/{n})")
sys.exit(1 if bad else 0)
