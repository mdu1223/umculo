"""Download and play: a mix you keep is downloaded once, and plays from that download while it's still coming in.

Before 4.2.0 "Download and play" opened several connections to the same site at once: the player streamed the mix,
a second download kept it, the song finder read a third copy, and the video streamed alongside. YouTube answered
with bot checks and cut streams (a mix that went quiet after a minute or two while the video carried on).
Now there is one download per mix. The player is served from the file as it grows (seeking works; a spot that
hasn't arrived yet is waited for), the finished file goes into the library, and the video and the song finder
start only once the sound is safely here.

GET /api/mixget?u=<page>   -> {"active", "have", "total", "done", "error", "video_ready"}
"""
import hashlib
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.request

core = None
LOCK = threading.Lock()
DL = {}                       # mix key -> Download
CHUNK = 10 * 1024 * 1024      # asked for in 10 MB pieces, as yt-dlp does (one long request gets slowed down)
WAIT = 60                     # how long a request waits for a part of the mix that hasn't arrived yet
KEEP = 3 * 3600               # a finished download's working copy is kept this long after it was last read
BOT = re.compile(r"confirm you.re not a bot|Sign in to confirm|HTTP Error 429", re.I)
EXT = {"audio/mp4": "m4a", "audio/m4a": "m4a", "audio/mpeg": "mp3", "audio/webm": "webm", "audio/ogg": "ogg",
       "audio/opus": "opus", "audio/aac": "aac"}
AUDIO_ONLY = {"audio/mpeg", "audio/mp4", "audio/ogg"}   # what video.direct says for an mp3 / m4a / opus file: no picture


def log(*a):
    core.log("download and play:", *a)


def key(page):
    return core.links.mix_key(page)


class Download:
    def __init__(self, page):
        self.page, self.key = page, key(page)
        self.path, self.ctype, self.ext = "", "", ""
        self.total = self.have = 0
        self.done, self.error, self.video_ready, self.video_error = False, "", False, ""
        self.started = self.last_read = time.time()
        self.cond = threading.Condition()

    def view(self):
        return {"active": True, "have": self.have, "total": self.total, "done": self.done, "error": self.error,
                "video_ready": self.video_ready, "video_error": self.video_error,
                "progress": int(self.have * 100 / self.total) if self.total else 0}

    def progress_changed(self, last):
        return self.total and int(self.have * 100 / self.total) >= last + 5

    def bump(self, **kw):
        with self.cond:
            for k, v in kw.items():
                setattr(self, k, v)
            self.cond.notify_all()


def start(page):
    """The one download of this mix (started now, or the one already going). -> Download"""
    k = key(page)
    with LOCK:
        d = DL.get(k)
        if d and not d.error:
            return d
        d = DL[k] = Download(page)
    threading.Thread(target=_run, args=(d,), daemon=True, name="mixget").start()
    return d


def get(page):
    with LOCK:
        return DL.get(key(page))


def busy():
    """A mix is downloading: other requests to the same sites wait their turn (bot checks come from asking too much)."""
    with LOCK:
        return any(not d.done and not d.error for d in DL.values())


def _link(d, fresh=False):
    """The file's address on the site, asking again after a bot check (up to three tries, a little apart)."""
    if fresh:
        with core.video.LOCK:
            core.video.URLS.pop((d.page, core.mixfeed.AUDIO_FMT), None)
    for attempt in range(3):
        try:
            return core.video.direct(d.page, core.mixfeed.AUDIO_FMT)
        except Exception as ex:  # noqa: BLE001
            if not BOT.search(str(ex)) or attempt == 2:
                raise
            log("the site asked for a bot check; trying again in", 15 * (attempt + 1), "s")
            time.sleep(15 * (attempt + 1))
    raise RuntimeError("unreachable")


def _run(d):
    try:
        url, hdrs, ctype = _link(d)
        d.ctype = ctype or "audio/mp4"
        d.ext = EXT.get(d.ctype.split(";")[0].strip().lower(), "m4a")
        folder = os.path.join(core.CONFIG["staging"], "mixget")
        os.makedirs(folder, exist_ok=True)
        d.path = os.path.join(folder, hashlib.sha1(d.key.encode()).hexdigest()[:16] + "." + d.ext)
        with open(d.path, "wb") as out:
            pos, refreshed = 0, 0
            while not d.total or pos < d.total:
                end = pos + CHUNK - 1 if not d.total else min(pos + CHUNK, d.total) - 1
                rq = urllib.request.Request(url, headers={**hdrs, "Range": f"bytes={pos}-{end}"})
                try:
                    up = urllib.request.urlopen(rq, timeout=30)
                except urllib.error.HTTPError as e:
                    if e.code == 416 and d.total and pos >= d.total:
                        break
                    if e.code in (403, 404, 410) and refreshed < 3:      # the link expired: a fresh one, carry on
                        refreshed += 1
                        url, hdrs, _ct = _link(d, fresh=True)
                        continue
                    raise
                with up:
                    if not d.total:
                        cr = up.headers.get("Content-Range") or ""
                        tot = cr.rsplit("/", 1)[-1] if "/" in cr else ""
                        d.bump(total=int(tot) if tot.isdigit() else int(up.headers.get("Content-Length") or 0))
                        if up.status == 200 and not cr:          # the site ignored the range: this is the whole file
                            d.total = int(up.headers.get("Content-Length") or 0)
                    got = 0
                    while True:
                        chunk = up.read(65536)
                        if not chunk:
                            break
                        out.write(chunk)
                        out.flush()
                        pos += len(chunk)
                        got += len(chunk)
                        d.bump(have=pos)
                if not got:
                    raise RuntimeError("the site sent nothing")
                if not d.total:                                  # no length given: what came is all of it
                    d.bump(total=pos)
        d.bump(done=True)
        log(f"{d.page}: downloaded {d.total // 1048576} MB in {int(time.time() - d.started)} s")
        threading.Thread(target=_video_ready, args=(d,), daemon=True).start()
    except Exception as ex:  # noqa: BLE001
        log(f"{d.page}: failed:", ex)
        d.bump(error=("The site is busy (it asked for a bot check). Try again in a few minutes"
                      if BOT.search(str(ex)) else str(ex)[:200]))


def _video_ready(d):
    """The sound is here: now the video (the player turns it on by itself once its address is known)."""
    try:
        if not core.video.test_file():
            _u, _h, ctype = core.video.direct(d.page, core.video.vfmt(core.video.quality()))
            if ctype in AUDIO_ONLY:                  # a sound-only site (Hearthis, Mixcloud): its "best" is the sound again
                return d.bump(video_error="No video for this mix")
        d.bump(video_ready=True)
    except Exception as ex:  # noqa: BLE001
        d.bump(video_error="The video isn't available right now" if BOT.search(str(ex)) else "No video for this mix")


def wait_done(d, stop=None):
    """Block until the download is finished (or failed). -> the working copy's path, or "" if it failed."""
    with d.cond:
        while not d.done and not d.error and not (stop and stop()):
            d.cond.wait(2)
    return d.path if d.done else ""


def copy_for_library(d, folder):
    """A copy of the finished download to file into the library (the working copy stays for whoever is playing it)."""
    os.makedirs(folder, exist_ok=True)
    dst = os.path.join(folder, "mix." + d.ext)
    shutil.copyfile(d.path, dst)
    return dst


def quality(d):
    """-> (label, tier) for the finished download, from its size and length."""
    secs = core.audio_duration(d.path) or 0
    kbps = int(d.total * 8 / secs / 1000) if secs else 0
    codec = {"m4a": "AAC", "aac": "AAC", "mp3": "MP3", "webm": "OPUS", "opus": "OPUS", "ogg": "OGG"}.get(d.ext, d.ext.upper())
    _s, _label, tier = core.quality("mp3", int(kbps * {"OPUS": 1.6, "AAC": 1.25}.get(codec, 1)))
    return (f"{codec} {kbps}" if kbps else codec), tier


def serve(h, page):
    """Play this mix from its download, while it's still coming in. -> True when served (False: no download of it)."""
    d = get(page)
    if not d or (d.error and not d.have):
        return False
    with d.cond:                                     # the first bytes and the length (a few seconds at the start)
        t0 = time.time()
        while not d.total and not d.error and time.time() - t0 < WAIT:
            d.cond.wait(1)
    if not d.total:
        return False
    d.last_read = time.time()
    rng = h.headers.get("Range") or ""
    m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip())
    start_b, end_b = 0, d.total - 1
    if m and (m.group(1) or m.group(2)):
        if m.group(1):
            start_b = int(m.group(1))
            end_b = min(int(m.group(2)), d.total - 1) if m.group(2) else d.total - 1
        else:                                        # the last N bytes
            start_b = max(0, d.total - int(m.group(2)))
    if d.error and start_b >= d.have:
        return False                                 # the download stopped before this part: the site sends it (same file)
    if start_b >= d.total:
        h.send_response(416)
        h.send_header("Content-Range", f"bytes */{d.total}")
        h.send_header("Content-Length", "0")
        h.end_headers()
        return True
    h.send_response(206 if m else 200)
    h.send_header("Content-Type", d.ctype)
    h.send_header("Accept-Ranges", "bytes")
    h.send_header("Content-Length", str(end_b - start_b + 1))
    if m:
        h.send_header("Content-Range", f"bytes {start_b}-{end_b}/{d.total}")
    h.send_header("Cache-Control", "no-store")
    h.end_headers()
    pos = start_b
    with open(d.path, "rb") as fh:
        while pos <= end_b:
            with d.cond:                             # wait for that part to arrive
                waited = time.time()
                while d.have <= pos and not d.done and not d.error and time.time() - waited < WAIT:
                    d.cond.wait(1)
            if d.have <= pos:
                return True                          # it stopped coming: the player will ask again
            fh.seek(pos)
            data = fh.read(min(65536, end_b + 1 - pos, d.have - pos))
            if not data:
                return True
            try:
                h.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                return True
            pos += len(data)
            d.last_read = time.time()
    return True


def tidy():
    """Forget finished downloads nobody has played for a while, and their working copies."""
    now = time.time()
    with LOCK:
        old = [k for k, d in DL.items() if (d.done or d.error) and now - d.last_read > KEEP]
        gone = [DL.pop(k) for k in old]
    for d in gone:
        if d.path and os.path.exists(d.path):
            try:
                os.remove(d.path)
            except OSError:
                pass


def _tidier():
    while True:
        time.sleep(600)
        try:
            tidy()
        except Exception as ex:  # noqa: BLE001
            log("tidying:", ex)


def handle_get(path, qs):
    if path == "/api/mixget":
        d = get(core.mixfeed.check_url((qs.get("u") or [""])[0]))
        return d.view() if d else {"active": False}
    return None


def init(umculo):
    global core
    core = umculo
    folder = os.path.join(core.CONFIG["staging"], "mixget")
    shutil.rmtree(folder, ignore_errors=True)        # working copies from before a restart: nobody is playing them
    threading.Thread(target=_tidier, daemon=True, name="mixget-tidy").start()
