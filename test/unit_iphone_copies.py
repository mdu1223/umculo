"""4.6.2 (iPhone test, 10 Dec): an iPhone can't play Opus (most of the library), and FLAC is above the streaming quality,
so such songs were converted whole before their first sound (7-10 s, a long FLAC 14 s on the real iPhone). Copies are now made ahead, at the lowest priority: liked and
most played first, never while a mix downloads, and the cache clean-up keeps them. (4.8.1) Long Opus mixes too, after the
songs: newer iPhones were sent hour-long Opus mixes as they are and stopped after 2-4 minutes (14 Dec).
Usage: python3 test/unit_iphone_copies.py"""
import os, sys, tempfile, time, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, server
server.core = core
core.CONFIG["staging"] = T + "/staging"
core.subsonic = types.SimpleNamespace(CFG={"stream_quality": "320", "internet_kbps": 0})
core.log = lambda *a: None
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

def song(i, suffix, liked=0, played=0, dur=240):
    return {"id": f"s{i}", "mtime": 1000 + i, "suffix": suffix, "bitrate": 128, "duration": dur, "path": f"{T}/s{i}.{suffix}",
            "liked": liked, "played": played}
ROWS = [song(6, "opus", played=99, dur=3900), song(1, "opus", liked=1), song(2, "opus", played=9), song(3, "mp3", played=50),
        song(4, "flac"), song(5, "opus"), song(7, "m4a", played=5, dur=3600)]
asked = []
def q(sql, args=(), one=False):
    asked.append((sql, args))
    return sorted(ROWS, key=lambda r: r["duration"] <= args[0])     # long mixes first, then songs (as the SQL orders them, 4.8.3)
server.db = types.SimpleNamespace(q=q)
w = server.iphone_wanted()
check([r["id"] for r, *_ in w] == ["s6", "s1", "s2", "s4", "s5"], f"what /api/ndstream converts (Opus, and FLAC above the streaming quality), the long Opus mix first (not the M4A one), then songs: {[r['id'] for r, *_ in w]}")
check("ORDER BY song.duration > ? DESC, liked > 0 DESC, played DESC" in asked[0][0] and asked[0][1] == (server.LONG_LIVE,)
      and "WHERE song.duration" not in asked[0][0], "long mixes before songs (4.8.3), liked first, then most played; long mixes included (4.8.1)")
check([(k, f) for _r, k, f, _p in w] == [(160, "mp3"), (160, "mp3"), (160, "mp3"), (320, "mp3"), (160, "mp3")], f"as /api/ndstream would send them (MP3: Opus at its bitrate + 32, FLAC at 320): {[(k, f) for _r, k, f, _p in w]}")

made, nice = [], []
def fake_run(args, timeout=None, preexec_fn=None, **kw):
    made.append(args[-1]); nice.append(preexec_fn is not None)
    open(args[-1], "wb").write(b"mp3")
server.subprocess = types.SimpleNamespace(run=fake_run, DEVNULL=None)
BUSY = [True]
core.mixget = types.SimpleNamespace(busy=lambda: BUSY[0])
pause = server.iphone_round()
check(not made and pause < 600, f"nothing while a mix is downloading, and a look again soon ({pause} s)")
BUSY[0] = False
pause = server.iphone_round(limit=2)
check(len(made) == 2 and pause < 600, f"two a round with limit 2 ({len(made)}), then a look again soon")
check(all(nice), "made at the lowest priority")
pause = server.iphone_round()
check(len(made) == 5 and pause == 3600 and server.IPHONE["done"] is False, "the rest next round; then an hour")
server.iphone_round()
check(server.IPHONE["done"], "all made: nothing to do")
# the clean-up keeps them, even old and over the size limit; other converted copies still go
d = os.path.join(T, "staging", "transcode")
other = os.path.join(d, "zz.1.320.mp3"); open(other, "wb").write(b"x" * 10)
old = time.time() - 90 * 86400
for p in [other] + [w_[3] for w_ in w]:
    os.utime(p, (old, old))
server.prune_cache(max_mb=0)
check(all(os.path.exists(w_[3]) for w_ in w), "the clean-up keeps the iPhone copies")
check(not os.path.exists(other), "other old converted copies still go")
# (4.9.0) a limit: copies past IPHONE_COPIES_GB aren't kept for good (best first: the long mix, then liked, then played)
w = server.iphone_wanted()
for w_ in w:                                                   # sizes from the lengths (no copies made yet)
    if os.path.exists(w_[3]): os.remove(w_[3])
mix_bytes = 3900 * 160 * 125
check(len(server.within_cap(w, gb=1)) == 5, "everything fits in 1 GB")
check([r["id"] for r, *_ in server.within_cap(w, gb=(mix_bytes + 10) / 1e9)] == ["s6"], "a limit the size of the mix keeps only the mix")
check(server.within_cap(w, gb=0) == [], "a limit of 0 keeps none")
for w_ in w:
    open(w_[3], "wb").write(b"mp3")
server.IPHONE_GB = 0
server.iphone_round()
check(not server.IPHONE_KEEP, "with the limit reached nothing is kept for good")
server.prune_cache(max_mb=0)
check(not any(os.path.exists(w_[3]) for w_ in w), "so the ordinary clean-up can take them")
print(f"{n - len(bad)}/{n} checks passed")
sys.exit(1 if bad else 0)
