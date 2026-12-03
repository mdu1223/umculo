"""4.1.7/4.4.0: a mix in your library starts at once on a phone. An iPhone can't play an Opus file as it is, so it's converted;
a 55-minute mix takes a minute or two, which the player didn't wait for. ready_copy() says whether the copy can be sent
at once, and starts converting it in the background (once) when it can't. Long mixes get longer to convert.
Usage: python3 test/unit_ready_copy.py"""
import os, sys, tempfile, threading, time, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, server
server.core = core
core.CONFIG["staging"] = T + "/staging"
core.subsonic = types.SimpleNamespace(CFG={"stream_quality": "128", "internet_kbps": 0})
server.network = lambda: "home"
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

MIX = {"id": "1550d7141f2a18ec", "mtime": 1796186431, "suffix": "opus", "bitrate": 96, "duration": 3273, "path": T + "/mix.opus",
       "artist": "Dark Horse SA", "title": "Reck R 1060 Sounds Mix"}
server.get_song_row = lambda u, sid: MIX
runs, gate = [], threading.Event()
def fake_run(args, timeout=None, **kw):
    runs.append(timeout); gate.wait(5)
    open(args[-1], "wb").write(b"mp3")
server.subprocess = types.SimpleNamespace(run=fake_run, DEVNULL=None)

check(server.ready_copy({}, MIX["id"], "mp3,aac,opus") is True, "a browser that plays Opus gets the file as it is, at once")
first = server.ready_copy({}, MIX["id"], "mp3,aac,flac")
again = server.ready_copy({}, MIX["id"], "mp3,aac,flac")
time.sleep(0.3)
check(first is False and again is False, "an iPhone: not ready yet, and nobody waits for it")
check(len(runs) == 1, f"converted once, in the background, even when asked twice: {len(runs)} runs")
check(runs and runs[0] >= 3273 // 6, f"a 55-minute mix gets long enough to convert: {runs[:1]} s")
gate.set()
for _ in range(50):
    if not server.PREPARING:
        break
    time.sleep(0.1)
check(server.ready_copy({}, MIX["id"], "mp3,aac,flac") is True, "once converted: ready at once")
check(os.path.exists(os.path.join(T, "staging", "transcode", "1550d7141f2a18ec.1796186431.128.mp3")), "kept where the player's stream looks for it")

# 4.4.0: a long mix that has to be converted plays at once, converted as it goes (the live check: a 92-minute mix took
# 163 s to start because it was converted whole first); the whole converted copy is made in the background
import io
BIG = {**MIX, "id": "2cd493b3e042d7d2", "mtime": 1796231111, "duration": 5520, "suffix": "opus"}
server.get_song_row = lambda u, sid: BIG
open(BIG["path"], "wb").write(b"x")
prepared = []
server.prepare = lambda r, kbps, fmt="mp3": (prepared.append((r["id"], time.time())), time.sleep(1.5))[0]
class Proc:
    def __init__(self, *a, **k): self.stdout = io.BytesIO(b"MP3" * 30000)
    def wait(self, timeout=None): return 0
    def kill(self): pass
    def poll(self): return 0
server.subprocess = types.SimpleNamespace(Popen=Proc, PIPE=-1, DEVNULL=None, run=fake_run)
class H:
    command = "GET"
    def __init__(self): self.headers, self.sent, self.wfile, self.status, self.close_connection = {}, {}, io.BytesIO(), None, False
    def send_response(self, s): self.status = s
    def send_header(self, k, v): self.sent[k] = v
    def end_headers(self): pass
server.note_stream = lambda rec: None
core.subsonic.serve_file = lambda h, path, ctype=None: h.wfile.write(b"FILE")
h = H(); t0 = time.time()
server.stream(h, {"username": "mdu"}, {"id": [BIG["id"]], "can": ["mp3,m4a,aac,flac"], "prepare": ["1"], "format": ["mp3"], "maxBitRate": ["128"]})
took = time.time() - t0
check(h.wfile.getvalue().startswith(b"MP3") and took < 1.0, f"a 92-minute mix starts at once, converted as it plays ({took:.2f} s)")
time.sleep(0.2)
check([x[0] for x in prepared] == [BIG["id"]], f"and the whole converted copy is made in the background, once: {prepared}")
SONG = {**BIG, "id": "song00000001", "duration": 200}
server.get_song_row = lambda u, sid: SONG
prepared.clear(); h = H()
server.prepare = lambda r, kbps, fmt="mp3": (prepared.append(r["id"]), open(os.path.join(T, "staging", "transcode", f"{r['id']}.{int(r['mtime'])}.128.mp3"), "wb").write(b"x"))[1] and os.path.join(T, "staging", "transcode", f"{r['id']}.{int(r['mtime'])}.128.mp3")
server.stream(h, {"username": "mdu"}, {"id": [SONG["id"]], "can": ["mp3,m4a,aac,flac"], "prepare": ["1"], "format": ["mp3"], "maxBitRate": ["128"]})
check(prepared == ["song00000001"] and h.wfile.getvalue() == b"FILE", "a song is still converted whole first (a second or two), so it can be skipped through")

# nightly review 3 Dec: M4A is AAC: a browser that lists only "aac" plays it as it is (no converting)
m4a = {"suffix": "m4a", "bitrate": 128}
check(server.plan(m4a, "mp3", 128, {"mp3", "aac", "flac"})[0] is False, "M4A to a browser listing aac: sent as it is")
check(server.plan(m4a, "mp3", 128, {"mp3", "flac"})[0] is True, "M4A to a browser that plays neither: converted")

print("OK" if not bad else f"{len(bad)} of {n} failed", f"({n} checks)")
sys.exit(1 if bad else 0)
