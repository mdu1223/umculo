"""4.2.0 Download and play: one download of a mix, played from while it's still coming in.
A real local web server stands in for the site: it sends the file slowly, in ranges, can expire the link once, and
can refuse with a bot check. Every byte the player gets is checked against the original.
Usage: python3 test/unit_mixget.py"""
import http.server, io, os, random, socketserver, sys, tempfile, threading, time, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, mixget, mixfeed, links
core.CONFIG["staging"] = T + "/staging"
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

random.seed(7)
DATA = bytes(random.getrandbits(8) for _ in range(3 * 1024 * 1024 + 12345))      # a 3 MB "mix"
SITE = {"slow": 0.0, "expire_once": False, "fail": False, "served": [], "ignore_range": False}

class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        SITE["served"].append((self.path, self.headers.get("Range")))
        if SITE["fail"]:
            self.send_response(500); self.end_headers(); return
        if SITE["expire_once"] and len(SITE["served"]) == 2:          # the second piece: the link expired
            SITE["expire_once"] = False
            self.send_response(403); self.end_headers(); return
        rng = self.headers.get("Range")
        a, b = 0, len(DATA) - 1
        if rng and not SITE["ignore_range"]:
            x, y = rng.split("=")[1].split("-")
            a, b = int(x), min(int(y) if y else len(DATA) - 1, len(DATA) - 1)
            self.send_response(206); self.send_header("Content-Range", f"bytes {a}-{b}/{len(DATA)}")
        else:
            self.send_response(200)
        self.send_header("Content-Length", str(b - a + 1)); self.send_header("Content-Type", "audio/mp4"); self.end_headers()
        pos = a
        while pos <= b:
            part = DATA[pos:min(b + 1, pos + 32768)]
            try:
                self.wfile.write(part)
            except (BrokenPipeError, ConnectionResetError):
                return
            pos += len(part)
            if SITE["slow"]:
                time.sleep(SITE["slow"])
class TS(socketserver.ThreadingMixIn, http.server.HTTPServer): daemon_threads = True
srv = TS(("127.0.0.1", 0), Site); threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}/mix.m4a"

# the parts of Umculo the download uses
LINKS = []
BOTS = {"n": 0}
VBOTS = {"n": 0}                                    # bot checks on the video only (the sound already got through)
VNET = {"n": 0}                                     # (4.5.4) the internet drops while the video is asked for
def direct(page, fmt):
    if fmt != mixfeed.AUDIO_FMT and VNET["n"] > 0:
        VNET["n"] -= 1
        raise RuntimeError("ERROR: [download] Got error: HTTPSConnection(host='rr3---sn-huo15-woc6.googlevideo.com', port=443): "
                           "Failed to resolve 'rr3---sn-huo15-woc6.googlevideo.com' ([Errno -3] Temporary failure in name resolution)")
    if fmt != mixfeed.AUDIO_FMT and VBOTS["n"] > 0:
        VBOTS["n"] -= 1
        raise RuntimeError("ERROR: [youtube] x: Sign in to confirm you\u2019re not a bot")
    if BOTS["n"] > 0:
        BOTS["n"] -= 1
        raise RuntimeError("ERROR: [youtube] x: Sign in to confirm you’re not a bot")
    if fmt == mixfeed.AUDIO_FMT:
        LINKS.append(page)                        # the sound's link (the video's is asked for after the sound is here)
    if fmt != mixfeed.AUDIO_FMT and page in NO_VIDEO:
        return URL + "?sound-only", {}, "audio/mpeg"   # a sound-only site: the video format falls back to the mp3
    return URL + f"?v={len(LINKS)}", {}, "video/mp4" if fmt != mixfeed.AUDIO_FMT else "audio/mp4"
NO_VIDEO = set()
core.video = types.SimpleNamespace(LOCK=threading.Lock(), URLS={}, direct=direct, test_file=lambda: "", vfmt=lambda q: "v", quality=lambda qs=None: "")
core.mixfeed = mixfeed
mixfeed.core = core
core.links = links
links.core = core
core.log = lambda *a: None
mixget.core = core
mixget.CHUNK = 512 * 1024                            # pieces of 512 KB here, so the test sees several
mixget.time = types.SimpleNamespace(time=time.time, sleep=lambda s: time.sleep(min(s, 0.05)))

# the site's video download, stood in for (4.4.0: the video is downloaded after the sound)
import video as vmod
YDL = []
def fake_ydl(opts=None):
    opts = opts or {}
    class Y:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def extract_info(self, page, download=False, process=True):
            YDL.append({"page": page, "format": opts.get("format")})
            if BOTS["n"] > 0:
                BOTS["n"] -= 1
                raise RuntimeError("ERROR: [youtube] x: Sign in to confirm you\u2019re not a bot")
            for hk in opts.get("progress_hooks") or []:
                hk({"status": "downloading", "downloaded_bytes": 40, "total_bytes": 100})
            open(opts["outtmpl"].replace("%(ext)s", "mp4"), "wb").write(b"VIDEO-" + page.encode())
            return {}
    return Y()
core._ydl = fake_ydl
core.video.sidecar = lambda path: os.path.join(os.path.dirname(path), ".video", os.path.splitext(os.path.basename(path))[0] + ".mp4")
core.video.save_fmt = lambda q: "WITH-SOUND"
core.video.vfmt = lambda q: "PICTURE-ONLY"
core.video.quality = lambda qs=None: "1080"
core.links.FINDS = {}


class H:
    def __init__(self, rng=None):
        self.headers = {"Range": rng} if rng else {}
        self.status, self.sent, self.wfile = None, {}, io.BytesIO()
    def send_response(self, s): self.status = s
    def send_header(self, k, v): self.sent[k] = v
    def end_headers(self): pass

PAGE = "https://www.youtube.com/watch?v=AAAAAAAAAAA"

# 1. one download, played from as it comes in (the site is slow: about 2 s for the whole mix)
SITE["slow"] = 0.02
d = mixget.start(PAGE)
check(mixget.start(PAGE) is d, "asked twice: still one download")
check(mixget.busy(), "busy while it downloads (other requests to the site wait)")
h = H(); t0 = time.time(); ok = mixget.serve(h, PAGE)
check(ok and h.status == 200 and h.sent.get("Content-Length") == str(len(DATA)), f"the whole mix, with its length, while downloading: {h.status} {h.sent}")
check(h.wfile.getvalue() == DATA, f"every byte right ({len(h.wfile.getvalue())} of {len(DATA)})")
mixget.wait_done(d)
for _ in range(100):
    if d.video_ready or d.video_error: break
    time.sleep(0.05)
check(d.done and d.video_ready and not mixget.busy(), "finished (the sound, then its video), and the site is free again")
check(len(LINKS) == 1, f"the site was asked for the mix once: {len(LINKS)}")

# 2. a skip ahead to a part that hasn't arrived yet waits for it, then plays it
PAGE2 = "https://www.youtube.com/watch?v=BBBBBBBBBBB"
SITE["served"].clear()
d2 = mixget.start(PAGE2)
h = H("bytes=2500000-2600000"); mixget.serve(h, PAGE2)
check(h.status == 206 and h.sent.get("Content-Range") == f"bytes 2500000-2600000/{len(DATA)}", f"a range: {h.status} {h.sent}")
check(h.wfile.getvalue() == DATA[2500000:2600001], "a skip ahead waits for that part, then gets the right bytes")
h = H("bytes=-1000"); mixget.serve(h, PAGE2)
check(h.wfile.getvalue() == DATA[-1000:], "the last 1000 bytes (players ask for the end of the file)")
h = H("bytes=1000-"); mixget.serve(h, PAGE2)
check(h.status == 206 and h.wfile.getvalue() == DATA[1000:], "open-ended range")
h = H(f"bytes={len(DATA) + 5}-"); mixget.serve(h, PAGE2)
check(h.status == 416, "past the end: 416")
check(all(r and r.startswith("bytes=") for _p, r in SITE["served"]), "the site is asked in pieces (a long single request gets slowed down)")

# 3. the link expires in the middle: a fresh one, and it carries on where it was
PAGE3 = "https://www.youtube.com/watch?v=CCCCCCCCCCC"
SITE["slow"], SITE["expire_once"] = 0.0, True
SITE["served"].clear(); LINKS.clear()
d3 = mixget.start(PAGE3); mixget.wait_done(d3)
check(d3.done and open(d3.path, "rb").read() == DATA, "an expired link mid-way: the file is still whole and right")
check(len(LINKS) == 2, f"asked for a fresh link once: {len(LINKS)}")

# 4. a bot check on the first try: asks again a little later
PAGE4 = "https://www.youtube.com/watch?v=DDDDDDDDDDD"
BOTS["n"] = 2
d4 = mixget.start(PAGE4); mixget.wait_done(d4)
check(d4.done and not d4.error, f"two bot checks, then it worked: {d4.error}")
for _ in range(400):                                 # its video is fetched in the background and uses the same pretend
    if d4.video_ready or d4.video_error: break       # bot checks: let it finish, or it takes some of the next step's
    time.sleep(0.05)
BOTS["n"] = 5
d5 = mixget.start("https://www.youtube.com/watch?v=EEEEEEEEEEE"); mixget.wait_done(d5)
check(d5.error.startswith("The site is busy"), f"refused every time: a plain message: {d5.error!r}")
check(not mixget.serve(H(), "https://www.youtube.com/watch?v=EEEEEEEEEEE"), "nothing to play from a download that failed at once (the player streams instead)")
d5b = mixget.start("https://www.youtube.com/watch?v=EEEEEEEEEEE")
check(d5b is not d5, "a failed download can be started again")
mixget.wait_done(d5b)

# 5. a site that ignores the range sends the whole file at once
PAGE6 = "https://www.youtube.com/watch?v=FFFFFFFFFFF"
SITE["ignore_range"] = True
d6 = mixget.start(PAGE6); mixget.wait_done(d6)
check(d6.done and open(d6.path, "rb").read() == DATA, "a site that ignores ranges: still whole and right")
SITE["ignore_range"] = False

# 6. the site fails
SITE["fail"] = True
d7 = mixget.start("https://www.youtube.com/watch?v=GGGGGGGGGGG"); mixget.wait_done(d7)
check(d7.error and not d7.done, f"the site fails: an error, not 'done': {d7.error!r}")
SITE["fail"] = False

# 6b. a download that stopped part-way: what it has still plays from it, the rest from the site (the same file)
d8 = mixget.Download("https://www.youtube.com/watch?v=PPPPPPPPPPP")
d8.path = d.path; d8.total = len(DATA); d8.have = 1000000; d8.error = "the site went away"; d8.ctype = "audio/mp4"
with mixget.LOCK:
    mixget.DL[d8.key] = d8
h = H("bytes=0-999"); ok = mixget.serve(h, d8.page)
check(ok and h.wfile.getvalue() == DATA[:1000], "stopped part-way: the part it has still plays from the download")
check(mixget.serve(H("bytes=2000000-"), d8.page) is False, "stopped part-way: a part it never got comes from the site instead")

# 7. into the library: a copy, so whoever is playing it carries on from the working copy
dst = mixget.copy_for_library(d, os.path.join(T, "staging", "req1"))
check(open(dst, "rb").read() == DATA and os.path.exists(d.path), "the library gets a copy; the working copy stays")
check(dst.endswith(".m4a"), f"kept as M4A (every phone plays it as it is): {dst}")

# 8. the mix stream: Download and play starts it; afterwards the same address plays the download
PAGE8 = "https://www.youtube.com/watch?v=HHHHHHHHHHH"
core.users = types.SimpleNamespace(can=lambda p, u=None: True, current=lambda: {}, roots_for=lambda u: [T])
proxied = []
core.video.proxy = lambda h, page, fmt, ctype=None: proxied.append(page)
core.links.library_mix = lambda url, title: {"nd_id": "", "file": False, "find": None}
h = H(); mixfeed.stream(h, {"u": [PAGE8], "dl": ["1"], "can": ["mp3,aac"]})
check(h.wfile.getvalue() == DATA and not proxied, f"Download and play: played from the one download, never streamed from the site {proxied}")
h = H("bytes=100-199"); mixfeed.stream(h, {"u": [PAGE8], "can": ["mp3,aac"]})
check(h.wfile.getvalue() == DATA[100:200] and not proxied, "played again later (no dl=1): still from the download")
h = H(); mixfeed.stream(h, {"u": ["https://www.youtube.com/watch?v=ZZZZZZZZZZZ"], "can": ["mp3"]})
check(proxied == ["https://www.youtube.com/watch?v=ZZZZZZZZZZZ"], "a mix only played (not downloaded) streams from the site as before")
core.users.can = lambda p, u=None: False
proxied.clear(); h = H(); mixfeed.stream(h, {"u": ["https://www.youtube.com/watch?v=YYYYYYYYYYY"], "dl": ["1"], "can": ["mp3"]})
check(proxied and mixget.get("https://www.youtube.com/watch?v=YYYYYYYYYYY") is None, "someone without download permission can't start a download")

# 9. the status the player asks for, and the video once the sound is here
v = mixget.handle_get("/api/mixget", {"u": [PAGE]})
for _ in range(50):
    if v.get("video_ready"):
        break
    time.sleep(0.05); v = mixget.handle_get("/api/mixget", {"u": [PAGE]})
check(v["done"] and v["progress"] == 100 and v["video_ready"], f"status: done, 100%, the video ready: {v}")
check(mixget.handle_get("/api/mixget", {"u": ["https://www.youtube.com/watch?v=QQQQQQQQQQQ"]}) == {"active": False}, "no download of it: not active")

# 9b. a sound-only site (Hearthis): no "video ready", so the player doesn't stream the mp3 a second time as a picture
HT = "https://hearthis.at/someone/a-mix/"
NO_VIDEO.add(HT)
dh = mixget.start(HT)
mixget.wait_done(dh)
for _ in range(50):
    if dh.video_ready or dh.video_error:
        break
    time.sleep(0.05)
check(not dh.video_ready and dh.video_error == "No video for this mix", f"a sound-only mix has no video: {dh.view()}")

# 10. the song finder's side (links): it uses the same download, and files a copy
f = {"id": "f1", "entry": {"page": PAGE}, "state": "queued"}
req = {"id": "rq1", "candidate": {"ref": {"url": PAGE}}}
links.fset = lambda f, **kw: f.update(kw)
links.CFG["test_shazam"] = ""
path = links._from_download(f, req)
check(path and open(path, "rb").read() == DATA and req["candidate"].get("quality", "").startswith("AAC"), f"the library copy, labelled AAC: {path} {req['candidate']}")
check(len([x for x in mixget.DL.values() if x.page == PAGE]) == 1, "the song finder didn't start a second download")
f2 = {"id": "f2", "entry": {"page": "https://www.youtube.com/watch?v=EEEEEEEEEEE"}, "state": "queued"}
SITE["fail"] = True
with mixget.LOCK:
    mixget.DL.pop(mixget.key(f2["entry"]["page"]), None)
check(links._from_download(f2, {"id": "rq2", "candidate": {"ref": {}}}) == "", "the download fails: back to the usual download")
SITE["fail"] = False
check(links._from_download({"id": "f3", "entry": {"page": "file.mp3"}}, {"id": "rq3", "candidate": {"ref": {}}}) == "", "a podcast file: the usual download")

# 10b. the download queue (Download and play with "Find the songs" off, subscriptions): the same one download
ups = []
core.update = lambda req, **kw: ups.append(kw)
PAGE9 = "https://www.youtube.com/watch?v=JJJJJJJJJJJ"
SITE["slow"] = 0.005
rq = {"id": "rq9", "candidate": {"long": True, "page": PAGE9, "ref": {"url": PAGE9, "direct": False}}}
out9 = os.path.join(T, "staging", "rq9"); os.makedirs(out9, exist_ok=True)
p9 = links._shared_download(rq, out9)
check(p9 and open(p9, "rb").read() == DATA and rq["candidate"]["quality"].startswith("AAC"), f"a mix from the download queue uses the one download: {p9}")
check(any("Downloading (" in (u.get("message") or "") for u in ups), f"its progress shows in the downloads list: {ups[:2]}")
check(len([x for x in mixget.DL.values() if x.page == PAGE9]) == 1, "and only one download of it")
SITE["slow"] = 0.0
check(links._shared_download({"id": "s", "candidate": {"long": False, "page": PAGE9, "ref": {"url": PAGE9}}}, out9) == "", "a song (not a long mix): its usual download")
check(links._shared_download({"id": "s", "candidate": {"long": True, "page": "", "ref": {"url": "https://x/ep.mp3", "direct": True}}}, out9) == "", "a podcast file: its usual download")

# 11. finished working copies nobody played for hours are tidied away
d.last_read = time.time() - mixget.KEEP - 1
mixget.tidy()
check(mixget.get(PAGE) is None and not os.path.exists(d.path), "tidied after 3 hours unplayed")

# 12. (4.4.0) the video: downloaded after the sound, its progress shown, played from here, saved without a second download
PV = "https://www.youtube.com/watch?v=VVVVVVVVVVV"
dv = mixget.start(PV); mixget.wait_done(dv)
for _ in range(100):
    if dv.video_ready or dv.video_error: break
    time.sleep(0.05)
check(dv.video_ready and dv.video_path and open(dv.video_path, "rb").read() == b"VIDEO-" + PV.encode(), f"the video is downloaded after the sound: {dv.video_path} {dv.video_error}")
check(YDL and YDL[-1]["format"] == "PICTURE-ONLY", f"picture only when it isn't being saved (the sound comes from the audio player): {YDL[-1:]}")
check(dv.view()["video_progress"] == 100 and not dv.video_with_sound, "100% when it's here")
PV2 = "https://www.youtube.com/watch?v=WWWWWWWWWWW"
mixget.want_saved(PV2)                               # "Save the video" ticked before the download even started
dv2 = mixget.start(PV2); mixget.wait_done(dv2)
for _ in range(100):
    if dv2.video_ready or dv2.video_error: break
    time.sleep(0.05)
check(dv2.video_ready and dv2.video_with_sound and YDL[-1]["format"] == "WITH-SOUND", f"to be saved: downloaded with its sound, so it can be kept: {YDL[-1:]}")
BOTS["n"] = 1
PV3 = "https://www.youtube.com/watch?v=XXXXXXXXXXX"
dv3 = mixget.start(PV3); mixget.wait_done(dv3)
for _ in range(200):
    if dv3.video_ready or dv3.video_error: break
    time.sleep(0.05)
check(dv3.video_ready, f"a bot check on the video: asked again a little later: {dv3.video_error}")
# a video already saved with the mix: used as it is, nothing downloaded
PV4 = "https://www.youtube.com/watch?v=YYYYYYYYYYY"
libmix = os.path.join(T, "music", "mixes", "Saved Mix.m4a"); os.makedirs(os.path.dirname(core.video.sidecar(libmix)), exist_ok=True)
open(libmix, "wb").write(b"a"); open(core.video.sidecar(libmix), "wb").write(b"SAVED-VIDEO")
core.links.FINDS = {"f9": {"file": libmix, "entry": {"page": PV4}}}
n_ydl = len(YDL)
dv4 = mixget.start(PV4); mixget.wait_done(dv4)
for _ in range(100):
    if dv4.video_ready or dv4.video_error: break
    time.sleep(0.05)
check(dv4.video_path == core.video.sidecar(libmix) and len(YDL) == n_ydl, f"a video saved with the mix is used, not downloaded again: {dv4.video_path}")
# the player's video comes from here, not streamed from the site
served = []
core.subsonic = types.SimpleNamespace(serve_file=lambda h, path, ctype=None: served.append((path, ctype)))
proxied.clear()
mixfeed.stream(H(), {"u": [PV]}, video=True)
check(served and served[-1] == (dv.video_path, "video/mp4") and not proxied, f"the video plays from the download: {served[-1:]} {proxied}")
mixfeed.stream(H(), {"u": [PV4]}, video=True)
check(served[-1][0] == core.video.sidecar(libmix), "a saved video plays from the server")
mixfeed.stream(H(), {"u": ["https://www.youtube.com/watch?v=ZZZZZZZZZZ1"]}, video=True)
check(proxied == ["https://www.youtube.com/watch?v=ZZZZZZZZZZ1"], "a mix only played: its video streams from the site, as before")
# saving the video: the download's copy (it has its sound), not a second download
vmod.core = core
vmod.test_file = lambda: ""
core.mixget = mixget
save_to = os.path.join(T, "music", "mixes", "Second Mix.m4a"); open(save_to, "wb").write(b"a")
vmod.SAVING[save_to] = {"state": "saving", "message": "", "progress": 0}
n_ydl = len(YDL)
vmod.run_save(save_to, PV2)
check(open(vmod.sidecar(save_to), "rb").read() == b"VIDEO-" + PV2.encode() and len(YDL) == n_ydl and vmod.SAVING[save_to]["state"] == "saved",
      f"saving the video uses the download (no second download): {vmod.SAVING[save_to]}")
check(not mixget.busy(), "nothing left downloading")

# 12a. (4.4.1) YouTube's bot checks on the video come and go: it waits and tries again (the first refusal ended it)
mixget.VIDEO_WAITS = [0.2, 0.2, 0.2]
waits_seen = []
real_bump = mixget.Download.bump
def spy_bump(self, **kw):
    if kw.get("video_wait"): waits_seen.append(kw["video_wait"])
    return real_bump(self, **kw)
mixget.Download.bump = spy_bump
VBOTS["n"] = 2                                        # the format check is refused twice, then it works
PB = "https://www.youtube.com/watch?v=BOTBOTBOT01"
db = mixget.start(PB); mixget.wait_done(db)
for _ in range(200):
    if db.video_ready or db.video_error: break
    time.sleep(0.05)
check(db.video_ready and len(waits_seen) >= 2 and "YouTube is busy: trying again" in waits_seen[0], f"refused twice, then the video came: {db.view()} {waits_seen}")
check(db.view()["video_wait"] == "", "the 'trying again' note is cleared once it's here")
VBOTS["n"] = 99                                       # refused every time: gives up with a plain message
PB2 = "https://www.youtube.com/watch?v=BOTBOTBOT02"
db2 = mixget.start(PB2); mixget.wait_done(db2)
for _ in range(300):
    if db2.video_ready or db2.video_error: break
    time.sleep(0.05)
check(db2.video_error == "No video right now: YouTube is busy" and not db2.video_ready, f"refused every time: says so: {db2.video_error!r}")
VBOTS["n"] = 0                                        # 'Try again' once YouTube lets it
v = mixget.handle_post("/api/mixget/video", {"u": PB2})
for _ in range(200):
    if db2.video_ready: break
    time.sleep(0.05)
check(db2.video_ready and not db2.video_error, f"'Try again' brought the video: {db2.view()}")
VBOTS["n"] = 99
PB3 = "https://www.youtube.com/watch?v=BOTBOTBOT03"
mixget.VIDEO_WAITS = [1.0, 1.0, 1.0]
db3 = mixget.start(PB3); mixget.wait_done(db3); time.sleep(0.3)
n_before = len(YDL) + LINKS.count(PB3)
mixget.forget(PB3); time.sleep(1.5)
check(db3.forgotten and not db3.video_ready, "a deleted mix's video stops trying")
VBOTS["n"] = 0

# 12b. (4.5.4) the internet dropped for a few minutes as the video started (4 Dec): it waited and tried again (it gave up at
# once, and the video button vanished)
mixget.VIDEO_WAITS = [0.2, 0.2, 0.2]
waits_seen.clear(); VNET["n"] = 2
PN = "https://www.youtube.com/watch?v=NETNETNET01"
dn = mixget.start(PN); mixget.wait_done(dn)
for _ in range(200):
    if dn.video_ready or dn.video_error: break
    time.sleep(0.05)
check(dn.video_ready and any("No internet connection: trying again" in w for w in waits_seen), f"no internet twice, then the video came: {dn.view()} {waits_seen}")
VNET["n"] = 99                                        # down the whole time: says so, and can be tried again
PN2 = "https://www.youtube.com/watch?v=NETNETNET02"
dn2 = mixget.start(PN2); mixget.wait_done(dn2)
for _ in range(300):
    if dn2.video_ready or dn2.video_error: break
    time.sleep(0.05)
check(dn2.video_error == "No video right now: no internet connection", f"no internet every time: says so (not 'No video for this mix'): {dn2.video_error!r}")
# meanwhile the song finder saved the video with the mix: the player's next look finds it there
lib2 = os.path.join(T, "music", "mixes", "Net Mix.m4a"); open(lib2, "wb").write(b"a")
core.links.FINDS = {"fn": {"file": lib2, "entry": {"page": PN2}}}
open(core.video.sidecar(lib2), "wb").write(b"SAVED-LATER")
v = mixget.handle_get("/api/mixget", {"u": [PN2]})
check(v["video_ready"] and not v["video_error"] and dn2.video_path == core.video.sidecar(lib2),
      f"gave up, then the video was saved with the mix: it's the mix's video now: {v}")
VNET["n"] = 0
core.links.FINDS = {}
mixget.VIDEO_WAITS = [30, 60, 120, 240]
mixget.Download.bump = real_bump

# 12b. a deleted mix: its download goes too (nightly review 3 Dec: it played on from the download for 3 hours, and
#      downloading it again "finished" in 2 s from the old copy)
PD = "https://www.youtube.com/watch?v=DELDELDELDE"
dd = mixget.start(PD); mixget.wait_done(dd)
for _ in range(100):
    if dd.video_ready or dd.video_error: break
    time.sleep(0.05)
files = [x for x in (dd.path, dd.video_path) if x]
forgot = []
real_forget = mixget.forget
core.mixget.forget = lambda page: (forgot.append(page), real_forget(page))
links.stop_find = lambda fid: None
core.within = lambda path, root: True
core.nd_scan = lambda: None
links.FINDS["fdel"] = {"id": "fdel", "title": "Deleted mix", "entry": {"page": PD}, "file": "", "local": ""}
links.delete_find("fdel")
check(forgot == [PD] and mixget.get(PD) is None and not any(os.path.exists(x) for x in files), f"deleting the mix's run deletes its download too: {forgot}")
d_again = mixget.start(PD)
check(d_again is not dd, "downloading it again really downloads it again")
mixget.wait_done(d_again)
core.mixget.forget = real_forget

# 13. what the phone's player saw, in the log: at most 30 lines a minute, nothing odd let through
logged = []
core.log = lambda *a: logged.append(" ".join(map(str, a)))
mixget.CLIENTLOG.update(t=0, n=0)
for i in range(40):
    mixget.clientlog({"device": "iPhone 4.4.0", "event": "stall", "detail": f"mix (download) at {i} s <script>"})
check(len(logged) == 30 and "<script>" not in logged[0] and "player (iPhone 4.4.0): stall" in logged[0], f"30 a minute, cleaned: {len(logged)} {logged[:1]}")

print("OK" if not bad else f"{len(bad)} of {n} failed", f"({n} checks)")
sys.exit(1 if bad else 0)
