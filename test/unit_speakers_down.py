"""4.3.0/4.3.1: the speakers list when Home Assistant can't be reached (off, restarting, a changed token) says so, instead of a
server error with a traceback (found by the nightly review, cast.py). Usage: python3 test/unit_speakers_down.py"""
import os, sys, tempfile, urllib.error
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, cast
cast.core = core
core.log = lambda *a: None
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)
cast.CFG.update(url="http://192.0.2.1:8123", token="x")
for name, ex in (("unreachable", urllib.error.URLError("No route to host")), ("timed out", TimeoutError("timed out")),
                 ("token refused", urllib.error.HTTPError("http://x", 401, "Unauthorized", {}, None)), ("garbled", ValueError("bad json"))):
    def boom(*a, **k): raise ex
    cast.ha = boom
    try:
        r = cast.speakers()
        want = "turned down Umculo's access token" if name == "token refused" else "can't be reached"
        check(r.get("ready") and r.get("speakers") == [] and want in (r.get("error") or ""), f"{name}: a plain message that says what's wrong: {r}")
    except Exception as e:  # noqa: BLE001
        check(False, f"{name}: still fails with {type(e).__name__}: {e}")
cast.ha = lambda m, p, b=None, timeout=10: [{"entity_id": "media_player.lounge", "state": "idle", "attributes": {"friendly_name": "Lounge"}}]
r = cast.speakers()
check([x["name"] for x in r["speakers"]] == ["Lounge"] and not r.get("error"), f"reachable: the speakers as before: {r}")
cast.CFG.update(url="", token="")
check(cast.speakers() == {"ready": False, "speakers": []}, "not set up: as before")
print("OK" if not bad else f"{len(bad)} of {n} failed", f"({n} checks)")
sys.exit(1 if bad else 0)
