"""4.1.7: a mix in your library starts at once on a phone. An iPhone can't play an Opus file as it is, so it's converted;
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

print("OK" if not bad else f"{len(bad)} of {n} failed", f"({n} checks)")
sys.exit(1 if bad else 0)
