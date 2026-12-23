"""4.6.2 (nightly issue #12): the first Mixes visit after an update took 34 s (the feed was only in memory), and while
the song finder held its lock the Mixes page waited for it. The last feed is kept on disk and shown at once after a
restart (a new one is built in the background), and the feed doesn't wait for the song finder.
Usage: python3 test/unit_mixfeed_cache.py"""
import os, sys, tempfile, threading, time, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, mixfeed
core.log = lambda *a: None
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

mixfeed.init(core)
U = {"id": "u1", "username": "boss", "role": "admin"}
core.users = types.SimpleNamespace(current=lambda: U, mine=lambda f: True, LOCAL=types.SimpleNamespace(user=None))
core.server = types.SimpleNamespace(db=types.SimpleNamespace(q=lambda *a, **k: []), lib_sql=lambda u: "1")
core.mixget = types.SimpleNamespace(get=lambda url: None)
core.links = types.SimpleNamespace(LOCK=threading.Lock(), FINDS={"f1": {"title": "Deep Sessions 042"}})
MIX = {"id": "m1", "url": "https://www.youtube.com/watch?v=aaaaaaaaaaa", "title": "Deep Sessions 042", "channel": "DJ", "duration": 3600}
BUILDS = []
def build(user_id, u):
    BUILDS.append(time.time()); time.sleep(0.3)
    return [{"title": "For you", "items": [dict(MIX)]}]
mixfeed.build = build
mixfeed.feed()
for _ in range(50):
    if mixfeed.CACHE["u1"]["shelves"] and not mixfeed.CACHE["u1"]["building"]:
        break
    time.sleep(0.1)
time.sleep(0.2)
check(os.path.exists(os.path.join(core.CONFIG["config"], "mixfeed_cache.json")), "the feed is kept on disk once built")
# a restart (an update): memory is empty, the slow build hasn't run yet
mixfeed.CACHE.clear(); BUILDS.clear()
def slow(user_id, u):
    BUILDS.append(time.time()); time.sleep(3)
    return [{"title": "For you", "items": [dict(MIX)]}]
mixfeed.build = slow
mixfeed.init(core)
t0 = time.time(); r = mixfeed.feed(); took = time.time() - t0
check(r["shelves"] and r["shelves"][0]["items"][0]["id"] == "m1", f"right after a restart the page gets the last feed at once ({r['shelves']})")
check(took < 1, f"without waiting for a new one ({took:.2f} s)")
check(BUILDS, "and a fresh feed is being built in the background")
# the song finder holds its lock (listening): the feed doesn't wait for it
core.links.LOCK.acquire()
got = []
th = threading.Thread(target=lambda: got.append(mixfeed.feed()), daemon=True); th.start(); th.join(2)
core.links.LOCK.release()
check(got, "the feed answers while the song finder holds its lock (within 2 s)")
th.join(2)
check(got and got[0]["shelves"][0]["items"][0]["have"], "a mix the song finder has still shows as yours")
# (4.9.0) after a restart a fresh feed is built for everyone who had one, before anyone opens Mixes
asked = []
_refresh = mixfeed.refresh
mixfeed.refresh = lambda user_id, u: asked.append((user_id, u.get("username")))
_users, _video = core.users, getattr(core, "video", None)
mixfeed.CACHE.clear()
mixfeed.CACHE.update({"u1": {"at": 0, "shelves": [{"title": "x"}], "building": False},
                      "gone": {"at": 0, "shelves": [{"title": "y"}], "building": False},
                      "u2": {"at": 0, "shelves": [], "building": False}})
core.users = types.SimpleNamespace(USERS={"mdu": {"id": "u1", "username": "mdu"}, "kid": {"id": "u2", "username": "kid"}},
                                   LOCAL=_users.LOCAL if hasattr(_users, "LOCAL") else threading.local(), current=lambda: None)
core.video = types.SimpleNamespace(test_file=lambda: "")
check(mixfeed.warm_after_start(wait=0) == ["u1"] and asked == [("u1", "mdu")],
      f"a fresh feed is started for the person who had one (not for someone gone, nor one with none): {asked}")
asked.clear(); core.video = types.SimpleNamespace(test_file=lambda: "x")
check(mixfeed.warm_after_start(wait=0) == [] and not asked, "not in tests")
check(mixfeed.WARM_AFTER >= 60, "it waits until start-up's own work is done")
# (4.9.2) kept fresh by itself after that: people who use Mixes, just before their feed goes stale
t = 1_000_000_000.0
mixfeed.CACHE.clear()
row = lambda age, seen, **k: {"at": t - age, "seen": t - seen, "shelves": [{"title": "x"}], "building": False, **k}
mixfeed.CACHE.update({"u1": row(mixfeed.FRESH - 600, 3600), "u2": row(mixfeed.FRESH - 300, 30 * 86400), "gone": row(mixfeed.FRESH, 60)})
check([k for k, _u in mixfeed.due(t)] == ["u1"], f"a feed about to go stale is due; not for someone who hasn't opened Mixes for a month, nor someone gone ({[k for k, _u in mixfeed.due(t)]})")
mixfeed.CACHE.update({"u1": row(3600, 60), "u2": row(mixfeed.FRESH, 60, building=True)})
check(mixfeed.due(t) == [], "a fresh one, or one being built, isn't")
check(mixfeed.EVERY < mixfeed.EARLY, "it looks often enough to be in time")
core.users, mixfeed.refresh = _users, _refresh
if _video is not None:
    core.video = _video
print(f"{n - len(bad)}/{n} checks passed")
sys.exit(1 if bad else 0)
