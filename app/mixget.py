"""Download and play: a mix you keep is downloaded once, and plays from that download while it's still coming in.

Before 4.2.0 "Download and play" opened several connections to the same site at once: the player streamed the mix,
a second download kept it, the song finder read a third copy, and the video streamed alongside. YouTube answered
with bot checks and cut streams (a mix that went quiet after a minute or two while the video carried on).
Now there is one download per mix. The player is served from the file as it grows (seeking works; a spot that
hasn't arrived yet is waited for), the finished file goes into the library, and the video and the song finder
start only once the sound is safely here.

GET /api/mixget?u=<page>   -> {"active", "have", "total", "done", "error", "video_ready", "video_progress"}
POST /api/mixget/video     {u}   try the video again (after it gave up)
POST /api/clientlog        {event, detail}   the web player tells the server what went wrong on the phone (stalls, errors)

4.4.0: the video is downloaded too, once the sound is here (picture only; with its sound when "Save the video" was asked
for, and then that same file is kept), and played from here: streaming it from the site stalled when YouTube started
asking for bot checks, and the saved copy wasn't used.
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
WANT_SAVE = set()             # mix keys whose video is to be kept (asked before or after the download started)
CHUNK = 10 * 1024 * 1024      # asked for in 10 MB pieces, as yt-dlp does (one long request gets slowed down)
WAIT = 60                     # how long a request waits for a part of the mix that hasn't arrived yet
KEEP = 3 * 3600               # a finished download's working copy is kept this long after it was last read
# only the site asking for a pause: a private or age-limited video says "Sign in" too, and never answers
PAUSE = re.compile(r"not a bot|HTTP Error 429|Too Many Requests", re.I)
BOT = re.compile(r"confirm you.re not a bot|Sign in to confirm|HTTP Error 429", re.I)
NET = re.compile(r"Failed to resolve|name resolution|Name or service not known|timed? ?out|Connection (reset|refused|aborted)|"
                 r"Network is unreachable|No route to host|Remote end closed|RemoteDisconnected|IncompleteRead|EOF occurred|"
                 r"urlopen error|Errno -[23]\b", re.I)   # 4.5.4: the internet dropped for a few minutes (4 Dec): try again too
NO_VIDEO = "No video for this mix"              # the one final answer (a sound-only site): the player hides the button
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
        self.video_path, self.video_progress, self.want_save, self.video_with_sound = "", 0, False, False
        self.video_wait, self.forgotten = "", False
        self.started = self.last_read = time.time()
        self.cond = threading.Condition()

    def view(self):
        return {"active": True, "have": self.have, "total": self.total, "done": self.done, "error": self.error,
                "video_ready": self.video_ready, "video_error": self.video_error, "video_progress": self.video_progress,
                "video_wait": self.video_wait,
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
        d.want_save = k in WANT_SAVE
    threading.Thread(target=_run, args=(d,), daemon=True, name="mixget").start()
    return d


def get(page):
    with LOCK:
        return DL.get(key(page))


def busy():
    """A mix (or its video) is downloading: other requests to the same sites wait their turn (bot checks come from asking
    too much)."""
    with LOCK:
        return any((not d.done and not d.error) or (d.done and not d.video_ready and not d.video_error) for d in DL.values())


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


def saved_video(page):
    """The video saved next to this mix's library copy, if there is one."""
    k = key(page)
    with core.links.LOCK:
        files = [f.get("file") for f in core.links.FINDS.values() if f.get("file") and core.links.mix_key((f.get("entry") or {}).get("page")) == k]
    for path in files:
        sv = core.video.sidecar(path)
        if os.path.exists(sv):
            return sv
    return ""


VIDEO_WAITS = [30, 60, 120, 240]   # after a bot check, try the video again this much later (about 7 minutes in all)


def _video_once(d):
    """One go at the video (its format, then the download). -> True when it's here; raises on failure."""
    q = core.video.quality()
    _u, _h, ctype = core.video.direct(d.page, core.video.vfmt(q))
    if ctype in AUDIO_ONLY:                          # a sound-only site (Hearthis, Mixcloud): its "best" is the sound again
        d.bump(video_error=NO_VIDEO, video_wait="")
        return False
    with_sound = d.want_save                         # "Save the video": its sound too, so that same file is kept
    fmt = core.video.save_fmt(q) if with_sound else core.video.vfmt(q)
    stem = os.path.join(os.path.dirname(d.path), os.path.splitext(os.path.basename(d.path))[0] + "-video")

    def hook(x):
        tot = x.get("total_bytes") or x.get("total_bytes_estimate") or 0
        if x.get("status") == "downloading" and tot:
            d.bump(video_progress=max(d.video_progress, min(99, int((x.get("downloaded_bytes") or 0) * 100 / tot))), video_wait="")
    with core._ydl({"skip_download": False, "format": fmt, "merge_output_format": "mp4", "outtmpl": stem + ".%(ext)s",
                    "progress_hooks": [hook], "overwrites": True, "noplaylist": True}) as y:
        y.extract_info(d.page, download=True)
    folder = os.path.dirname(stem)
    got = next((os.path.join(folder, f) for f in os.listdir(folder)
                if f.startswith(os.path.basename(stem) + ".") and f.endswith(".mp4")), "")
    if not got:
        raise RuntimeError("the video didn't download as mp4")
    d.bump(video_path=got, video_progress=100, video_ready=True, video_with_sound=with_sound, video_wait="")
    log(f"{d.page}: the video is here ({os.path.getsize(got) // 1048576} MB, {int(time.time() - d.started)} s after starting)")
    return True


def _video_ready(d):
    """The sound is here: now the video, downloaded once (the player shows it from here and turns it on by itself).
    YouTube's bot checks come and go: after one it waits and tries again (4.4.1: the first refusal ended it)."""
    try:
        if core.video.test_file():
            d.bump(video_path=core.video.test_file(), video_progress=100, video_ready=True, video_with_sound=True)
            return
        sv = saved_video(d.page)                     # saved before: nothing to download
        if sv:
            d.bump(video_path=sv, video_progress=100, video_ready=True, video_with_sound=True)
            return
        for attempt in range(len(VIDEO_WAITS) + 1):
            try:
                _video_once(d)
                return
            except Exception as ex:  # noqa: BLE001
                busy, net = BOT.search(str(ex)), NET.search(str(ex))
                if not (busy or net) or attempt == len(VIDEO_WAITS) or d.forgotten:
                    raise
                w = VIDEO_WAITS[attempt]
                why = "YouTube is busy" if busy else "No internet connection"
                log(f"the video: {'YouTube asked for a bot check' if busy else 'the connection failed'}; trying again in {w} s:", str(ex)[:120])
                d.bump(video_progress=0, video_wait=f"{why}: trying again in {w // 60} min" if w >= 60 else f"{why}: trying again in {w} s")
                time.sleep(w)
                if adopt_saved(d):                   # saved with the mix meanwhile (the song finder keeps it too)
                    return
    except Exception as ex:  # noqa: BLE001
        log(f"{d.page}: no video:", str(ex)[:200])
        if adopt_saved(d):
            return
        msg = "No video right now: YouTube is busy" if BOT.search(str(ex)) else \
            "No video right now: no internet connection" if NET.search(str(ex)) else "Couldn't get the video"
        d.bump(video_wait="", video_error=msg)


def adopt_saved(d):
    """A video saved next to the mix's library copy (by the song finder or "Save the video") is the mix's video too:
    -> True when it's here now."""
    if d.video_ready:
        return True
    sv = saved_video(d.page)
    if not sv:
        return False
    d.bump(video_path=sv, video_progress=100, video_ready=True, video_with_sound=True, video_wait="", video_error="")
    log(f"{d.page}: the video saved with the mix is its video now")
    return True


def video_again(page):
    """'Try again' on the player's video button, after it gave up."""
    d = get(core.mixfeed.check_url(page))
    if not d or not d.done:
        raise LookupError("That mix isn't downloading here")
    if d.video_ready or (not d.video_error):
        return d.view()
    d.bump(video_error="", video_wait="", video_progress=0)
    threading.Thread(target=_video_ready, args=(d,), daemon=True).start()
    return d.view()


def want_saved(page):
    """'Save the video' was ticked for this mix: download it with its sound, so the same file can be kept.
    -> the Download (or None when there's no download of it)."""
    with LOCK:
        WANT_SAVE.add(key(page))
        d = DL.get(key(page))
        if d and not d.error:
            d.want_save = True
    return d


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


def who(h):
    ua = h.headers.get("User-Agent") or ""
    return "iPhone" if "iPhone" in ua else "iPad" if "iPad" in ua else "Android" if "Android" in ua else "computer" if "Mozilla" in ua else ua[:20] or "?"


def note(h, what, rng, sent, t0, end):
    """One line per mix sound request (what the phone asked for and how it went), to explain a silent player."""
    core.log(f"mix sound to {who(h)}: {what} {rng or 'whole'} -> {sent // 1024} KB in {time.time() - t0:.1f} s ({end})")


def serve(h, page):
    """Play this mix from its download, while it's still coming in. -> True when served (False: no download of it)."""
    t_in = time.time()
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
    pos, end = start_b, "all sent"
    try:
        with open(d.path, "rb") as fh:
            while pos <= end_b:
                with d.cond:                         # wait for that part to arrive
                    waited = time.time()
                    while d.have <= pos and not d.done and not d.error and time.time() - waited < WAIT:
                        d.cond.wait(1)
                if d.have <= pos:
                    end = "the download stopped coming"
                    return True                      # it stopped coming: the player will ask again
                fh.seek(pos)
                data = fh.read(min(65536, end_b + 1 - pos, d.have - pos))
                if not data:
                    end = "nothing to read"
                    return True
                try:
                    h.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    end = "the player hung up"
                    return True
                pos += len(data)
                d.last_read = time.time()
        return True
    finally:
        note(h, "from the download" + ("" if d.done else f" ({d.view()['progress']}% downloaded)"), rng, pos - start_b, t_in, end)


def tidy():
    """Forget finished downloads nobody has played for a while, and their working copies."""
    now = time.time()
    with LOCK:
        old = [k for k, d in DL.items() if (d.done or d.error) and now - d.last_read > KEEP]
        gone = [DL.pop(k) for k in old]
    folder = os.path.join(core.CONFIG["staging"], "mixget")
    for d in gone:
        for path in (d.path, d.video_path):          # only the working copies here (never a video saved with a mix)
            if path and os.path.dirname(path) == folder and os.path.exists(path):
                try:
                    os.remove(path)
                except OSError:
                    pass


def _tidier():
    while True:
        time.sleep(600)
        try:
            tidy()
        except Exception as ex:  # noqa: BLE001
            log("tidying:", ex)


def forget(page):
    """The mix was deleted: its download goes too (else it played on from here, and downloading it again "finished" in
    2 s from the old copy: nightly review 3 Dec)."""
    if not page:
        return
    with LOCK:
        d = DL.pop(key(page), None)
        WANT_SAVE.discard(key(page))
    if d:
        d.forgotten = True                           # a video still trying again stops
    folder = os.path.join(core.CONFIG["staging"], "mixget")
    for path in ((d.path, d.video_path) if d else ()):
        if path and os.path.dirname(path) == folder and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass


CLIENTLOG = {"t": 0.0, "n": 0, "rt": 0.0, "reports": 0}


def clientlog(b):
    """What the web player saw on a phone (a stall, an error): one line in the log, at most 30 a minute."""
    now = time.time()
    if now - CLIENTLOG["t"] > 60:
        CLIENTLOG.update(t=now, n=0)
    clean = lambda s, n: re.sub(r"[^\w .,:;/%()+#=?&'\"-]", "", str(s or ""))[:n]
    dev = clean(b.get("device"), 40)
    if b.get("event") == "report":               # (4.5.6) "Report a problem": the note, the player now, its last events
        if now - CLIENTLOG["rt"] > 60:
            CLIENTLOG.update(rt=now, reports=0)
        CLIENTLOG["reports"] += 1
        if CLIENTLOG["reports"] > 5:                 # at most 5 a minute
            return {"ok": True}
        core.log(f"player ({dev}): PROBLEM REPORTED: {clean(b.get('detail'), 300) or '(no note)'}")
        core.log(f"  now: {clean(b.get('state'), 300)}")
        lines = b.get("lines") if isinstance(b.get("lines"), list) else []
        for line in lines[-40:]:
            core.log(f"  | {clean(line, 200)}")
        return {"ok": True}
    CLIENTLOG["n"] += 1
    if CLIENTLOG["n"] <= 30:
        core.log(f"player ({dev}): {clean(b.get('event'), 30)} {clean(b.get('detail'), 300)}")
    return {"ok": True}


def handle_post(path, b):
    if path == "/api/clientlog":
        return clientlog(b or {})
    if path == "/api/mixget/video":
        return video_again((b or {}).get("u") or "")
    return None


def handle_get(path, qs):
    if path == "/api/mixget":
        d = get(core.mixfeed.check_url((qs.get("u") or [""])[0]))
        if d and d.done and d.video_error and d.video_error != NO_VIDEO:
            adopt_saved(d)                           # it gave up, but the video was saved with the mix since
        return d.view() if d else {"active": False}
    return None


def init(umculo):
    global core
    core = umculo
    folder = os.path.join(core.CONFIG["staging"], "mixget")
    shutil.rmtree(folder, ignore_errors=True)        # working copies from before a restart: nobody is playing them
    threading.Thread(target=_tidier, daemon=True, name="mixget-tidy").start()
