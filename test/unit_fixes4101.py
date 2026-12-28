"""4.10.1: what the review of 27 Dec 2026 found. Each check fails on 4.10.0.
Usage: python3 test/unit_fixes4101.py"""
import hashlib, json, os, sys, tempfile, threading, time, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging", "MIXES_DIR": T + "/mixes", "PLAYLIST_DIR": T + "/playlists"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core
core.CONFIG.update(mixes=T + "/mixes", playlists=T + "/playlists")
import alarms, gigs, links, mixfeed, musicdb, party, playlists, recipes, songvideo, subsonic, users, versions, video
for mod in (alarms, gigs, links, mixfeed, musicdb, party, playlists, recipes, songvideo, subsonic, users, versions, video):
    mod.core = core
core.log = links.log = users.log = lambda *a: LOGS.append(" ".join(map(str, a)))
LOGS, bad = [], []


def check(name, f):
    try:
        r = f()
    except Exception as ex:  # noqa: BLE001
        r = f"{type(ex).__name__}: {ex}"
    print("ok  " if r is True else "FAIL", name, "" if r is True else r)
    if r is not True:
        bad.append(name)


class Patch:
    """Put something else in a module for one check."""
    def __init__(self, *what):
        self.what = what

    def __enter__(self):
        self.old = [(o, n, getattr(o, n, None), hasattr(o, n)) for o, n, _v in self.what]
        for o, n, v in self.what:
            setattr(o, n, v)

    def __exit__(self, *_a):
        for o, n, v, had in self.old:
            setattr(o, n, v) if had else delattr(o, n)


def touch(p, text="x"):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as fh:
        fh.write(text)
    return p


# --- 1: deleting a mix stops the songs it was still getting
def delete_mix():
    mix = touch(core.CONFIG["mixes"] + "/Show/mix.mp3")
    links.FINDS["f1"] = {"id": "f1", "title": "Mix", "file": mix, "get_job": "j1", "entry": {}}
    core.JOBS["j1"] = {"id": "j1", "tracks": []}
    srv = types.SimpleNamespace(db=types.SimpleNamespace(q=lambda *a, **k: {"id": "s1", "path": mix}), lib_sql=lambda u: "1")
    with Patch((core, "server", srv), (core.users, "can", lambda *a: True), (core.users, "mine", lambda *a: True), (core.users, "current", lambda: users.OPEN),
               (core.users, "roots_for", lambda u: [core.CONFIG["mixes"]]), (core, "job_summary_running", lambda j: True), (core, "save_jobs", lambda: None),
               (core, "nd_scan", lambda: None), (core, "mixget", types.SimpleNamespace(forget=lambda p: None)),
               (core, "video", types.SimpleNamespace(SRC={}, sidecar=lambda p: p + ".mp4"))):
        links.delete_library_mix({"nd_id": "s1"})
    return core.JOBS["j1"].get("cancel") is True and "f1" not in links.FINDS


# --- 2: the preview counts what Delete deletes
def preview():
    f = touch(T + "/music/a.mp3")
    c = {"path": core.CONFIG["playlists"] + "/new.m3u8", "name": "new"}
    with Patch((playlists, "by_id", lambda i: c), (playlists, "jobs_for", lambda p: [{"id": "j2", "tracks": [{"file": f}, {"file": ""}]}]),
               (playlists, "used_elsewhere", lambda e, p: False)):
        r = playlists.delete_preview("x")
    return True if (r["songs"], r["only_here"]) == (1, 1) else r


# --- 3: two quick approvals: once
def approve_twice():
    n = []
    class Slow(dict):                                # the second tap comes between looking and deciding
        def __getitem__(self, k):
            v = dict.__getitem__(self, k)
            if k == "state" and v == "waiting":
                time.sleep(0.05)
            return v
    users.USERS["u"] = {"id": "u", "role": "listener"}
    users.APPROVALS["a"] = Slow(id="a", user="u", name="Kid", what="A song", state="waiting", path="/api/get", body={"target": 1, "candidate": 2})
    with Patch((core, "start_request", lambda *a: n.append(1)), (users, "save", lambda: None)):
        def go():
            try:
                users.decide("a", True, None)
            except LookupError:
                pass
        ts = [threading.Thread(target=go) for _ in range(2)]
        [t.start() for t in ts]; [t.join() for t in ts]
    return True if len(n) == 1 else f"asked {len(n)} times"


# --- 4: the newest state is what ends up in the file
def newest(mod, name, store, key, value):
    """One save waits at the disk, a change comes, the second save goes: the file must have the change."""
    def run():
        real, first, gate = core._save_json, threading.Event(), threading.Event()
        def slow(n, data, *a, **k):
            if not first.is_set():
                first.set(); gate.wait(5)            # its copy (if taken already) gets old here
            return real(n, data, *a, **k)
        with Patch((core, "_save_json", slow)):
            t = threading.Thread(target=mod.save); t.start(); first.wait(5)
            store[key] = value
            mod.save(); gate.set(); t.join(5)
        with open(os.path.join(core.CONFIG["config"], name)) as fh:
            return True if json.dumps(value) in json.dumps(json.load(fh)) else "the change is missing"
    return run


def together(mod, name, store):
    """Many saves at once: the file is always whole."""
    def run():
        p, stop, errs = os.path.join(core.CONFIG["config"], name), threading.Event(), []
        store["fill"] = {str(i): "x" * 40 for i in range(4000)}
        def writer(k):
            while not stop.is_set():
                try:
                    store["n"] = "y" * (k * 20000)
                    mod.save()
                except Exception as ex:  # noqa: BLE001
                    errs.append(f"save: {type(ex).__name__}")
        mod.save()
        ts = [threading.Thread(target=writer, args=(k,)) for k in range(1, 5)]
        [t.start() for t in ts]
        end = time.time() + 2.5
        while time.time() < end and not errs:
            try:
                with open(p) as fh:
                    json.load(fh)
            except ValueError as ex:
                errs.append(f"read: {ex}")
        stop.set(); [t.join() for t in ts]
        store.pop("fill", None); store.pop("n", None)
        return True if not errs else errs[0]
    return run


# --- 5: a folder that isn't there keeps its songs
def away():
    gone = {}
    with Patch((musicdb, "ensure_libraries", lambda: [{"id": 1, "path": T + "/music"}, {"id": 2, "path": T + "/usb"}]),
               (musicdb, "q", lambda sql, *a, **k: [{"path": T + "/usb/song.mp3", "mtime": 1, "size": 1}, {"path": T + "/music/old.mp3", "mtime": 1, "size": 1}]),
               (musicdb, "x", lambda sql, chunk=(): gone.setdefault("p", []).extend(chunk)), (musicdb, "walk", lambda r: []),
               (musicdb, "write_songs", lambda b: None), (musicdb, "rebuild", lambda: None), (musicdb, "sync_playlists", lambda *a: None), (musicdb, "mixes_playlist", lambda: None)):
        musicdb.scan()
    return True if gone.get("p") == [T + "/music/old.mp3"] else gone


# --- 6: an unanswered search doesn't end the wrong-versions check
def no_answer():
    def down(*_a):
        raise OSError("timed out")
    sv = types.SimpleNamespace(main_artist=lambda a: a, core_title=lambda t, a: t)
    with Patch((core, "deezer_search", down), (core, "songvideo", sv)):
        return versions.check("/x.mp3", "A", "B")[0] == "none"


# --- 7: a double tap adds a song once; asking for it again later still works
def double_tap():
    r = {"queue": [{"nd_id": "1", "title": "Now"}], "i": 0, "added": [], "ver": 0}
    with Patch((party, "clean_item", lambda x: dict(x)), (party, "me", lambda: ("u", "Kid"))):
        s = {"item": {"nd_id": "2", "title": "Song"}, "next": True}
        party.add(r, s); party.add(r, s)
        once = len(r["queue"]) == 2
        party.add(r, {"item": {"nd_id": "3", "title": "Other"}})
        r["added"][-1]["at"] = r["added"][0]["at"] = time.time() - 60
        party.add(r, s)
    return True if once and len(r["queue"]) == 4 else [x["title"] for x in r["queue"]]


# --- 8: a failed channel look-up is tried again later, not at every question
def channel():
    n = []
    with Patch((songvideo, "meta", lambda p: n.append(p) or {}), (songvideo, "POOL", types.SimpleNamespace(submit=lambda f: f())),
               (songvideo, "remember", lambda *a, **k: None)):
        songvideo.fill("/a", "http://x"); songvideo.fill("/a", "http://x")
        if len(n) != 1:
            return f"asked {len(n)} times at once"
        with Patch((songvideo, "time", types.SimpleNamespace(time=lambda: time.time() + 7 * 3600))):
            songvideo.fill("/a", "http://x")
    return True if len(n) == 2 else "never asked again"


# --- 9: a play that starts while its file is set aside keeps a file that exists
def set_aside():
    old = touch(os.path.join(subsonic.cache_dir(), "src.77.m4a"))
    def slow(did, src, *_a):
        subsonic.retire(77, old)                     # the better copy comes in right now
        return src
    with Patch((subsonic, "meta", lambda d: {}), (subsonic, "local_copy", lambda m: ""), (subsonic, "fetch_stream", lambda d: old), (subsonic, "_deliver", slow)):
        out = subsonic.deliver(77)
    return True if os.path.exists(out) and subsonic.playing_copy(77) == out else out


# --- 10: a file that's being made isn't cleaned away
def being_made():
    a, b = (touch(os.path.join(subsonic.cache_dir(), n), "x" * 5000) for n in ("v320.9.123.part.mp3", "v320.8.mp3"))
    old = touch(os.path.join(subsonic.cache_dir(), "v320.7.55.part.mp3")); os.utime(old, (1, 1))
    with Patch((subsonic, "CFG", {**subsonic.CFG, "cache_mb": 0, "cache_days": 0})):
        subsonic.trim_cache()
    return os.path.exists(a) and not os.path.exists(b) and not os.path.exists(old)


# --- 11: looking at the gigs page doesn't stop the messages
def gig_note():
    told = []
    with Patch((gigs, "gigs_for", lambda u: []), (gigs, "tell", lambda u, g: told.append(u))):
        gigs.check("u", message=False)
        due = time.time() - gigs.STATE.get("told", {}).get("u", 0) > 86400 if "told" in gigs.loop.__code__.co_consts else False
        gigs.check("u")
        after = time.time() - gigs.STATE.get("told", {}).get("u", 0) > 86400
    return True if due and not after and told == ["u"] else (due, after, told)


# --- 12: a video added at the moment the last one ends is still saved
def late_video():
    saved = []
    class Queue(list):
        """The next video is added just after the worker saw an empty queue."""
        armed = True
        def __bool__(self):
            if not len(self) and Queue.armed:
                Queue.armed = False
                threading.Thread(target=add, args=("/v2",), daemon=True).start()
            return len(self) > 0
    def add(p):
        with video.LOCK:
            video.ALL["queue"].append({"path": p, "title": p, "duration": 1, "artist": "", "song": False})
            if not video.ALL["running"]:
                video.ALL.update(done=0, failed=0, none=0, errors=[], running=True)
                threading.Thread(target=video.run_all, daemon=True).start()
    real = core.log
    def slow_log(*a):
        real(*a)
    class All(dict):
        def __setitem__(self, k, v):
            if k == "running" and v is False:
                time.sleep(0.15)
            dict.__setitem__(self, k, v)
    with Patch((video, "ALL", All(queue=Queue(), running=False, current="", done=0, failed=0, none=0, errors=[])), (video, "sidecar", lambda p: p + ".none"),
               (video.os.path, "exists", lambda p: not str(p).endswith(".none")), (video, "page_for", lambda j: saved.append(j["path"]) or "")):
        add("/v1")
        end = time.time() + 3
        while time.time() < end and len(saved) < 2:
            time.sleep(0.02)
        time.sleep(0.3)
    return True if saved == ["/v1", "/v2"] else saved


# --- 13: daily use keeps people signed in
def stay():
    tok, h = "tok123", hashlib.sha256(b"tok123").hexdigest()
    users.USERS["d"] = {"id": "d", "username": "d", "role": "listener", "last_seen": time.time()}
    req = types.SimpleNamespace(headers={"Cookie": "umc_s=" + tok})
    day, saves = 86400, []
    with Patch((users, "save_sessions", lambda: saves.append(1)), (core.security, "session_ok", lambda u, s: True)):
        users.SESSIONS[h] = {"user": "d", "at": time.time() - 59 * day, "dev": ""}
        ok = users.resolve(req) is not None and users.renew() == tok and time.time() - users.SESSIONS[h]["at"] < 5
        again = users.resolve(req) is not None and users.renew() == ""          # the same day: no new cookie, nothing written
        users.SESSIONS[h]["at"] = time.time() - 61 * day
        out = users.resolve(req) is None and users.renew() == ""                # 60 days unused: signed out
        users.SESSIONS[h]["at"] = time.time() - 2 * day
        users.resolve(req); users.SESSIONS.pop(h)
        left = users.renew() == "" and h not in users.SESSIONS                  # signed out in this request: stays signed out
    return True if ok and again and out and left and len(saves) == 1 else (ok, again, out, left, saves)


check("deleting a mix stops its songs", delete_mix)
check("delete preview counts the job's songs", preview)
check("two quick approvals run once", approve_twice)
import artists, notify, share, ytsignin
for m in (artists, notify, share, ytsignin):
    m.core = core
check("recipes: newest state saved", newest(recipes, "recipes.json", recipes.RECIPES, "r9", {"name": "Late change"}))
check("followed artists: newest state saved", newest(artists, "artists.json", artists.FOLLOWS, "a9", {"name": "Late artist"}))
check("access keys: newest state saved", newest(types.SimpleNamespace(save=share.save_tokens), "tokens.json", share.TOKENS, "t9", {"name": "Late key"}))
check("followed playlists: newest state saved", newest(types.SimpleNamespace(save=share.save_follows), "follows.json", share.FOLLOWS, "f9", {"name": "Late list"}))
check("subscriptions: newest state saved", newest(types.SimpleNamespace(save=links.save_subs), "subscriptions.json", links.SUBS, "s9", {"name": "Late show"}))
check("sign-ins: newest state saved", newest(types.SimpleNamespace(save=users.save_sessions), "sessions.json", users.SESSIONS, "x9", {"user": "late", "at": 1}))
check("youtube sign-in: newest state saved", newest(ytsignin, "ytsignin.json", ytsignin.STATE, "message", "Late message"))
check("messages settings: file always whole", together(notify, "notify.json", notify.PREFS))
check("alarms: file always whole", together(alarms, "alarms.json", alarms.DATA))
check("mixfeed: file always whole", together(mixfeed, "mixfeed.json", mixfeed.PREFS))
check("a missing folder keeps its songs", away)
check("wrong versions: no answer isn't a crash", no_answer)
check("party: a double tap adds once", double_tap)
check("music video channel: tried again later", channel)
check("a play keeps a file that exists", set_aside)
check("a file being made isn't cleaned away", being_made)
check("gig messages for daily visitors", gig_note)
check("a video added at the last moment", late_video)
check("daily use keeps people signed in", stay)
print("FIXES 4.10.1 OK" if not bad else f"FAIL: {bad}")
sys.exit(0 if not bad else 1)
