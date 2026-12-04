"""4.5.6 (nightly review, 30 Nov): a kept mix is downloaded once. Its download waited for a free slot without being
marked as coming, so playing it meanwhile made the song finder start a second download (and the queued one ran later
too). And a download marked as coming was saved that way: after a restart the song finder waited for it forever.
Usage: python3 test/unit_kept_once.py"""
import json, os, sys, tempfile, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, links
links.core = core
core.log = links.log = lambda *a: None
core.users = types.SimpleNamespace(me_key=lambda: "admin")
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

queued = []                                    # the download pool is busy: the mix waits for a free slot
links.FETCH_POOL = types.SimpleNamespace(submit=lambda fn, *a: queued.append((fn, a)))
links.FIND_POOL = types.SimpleNamespace(submit=lambda fn, *a: None)
show = {"title": "Test Show", "kind": "youtube"}
e = {"id": "ep1", "title": "Episode 1", "page": "https://www.youtube.com/watch?v=KEPTKEPT001", "duration": 3600}
fid = links.start_find(show, e, keep=True)
f = links.FINDS[fid]
check(len(queued) == 1 and queued[0][0] is links.fetch_then_find, "the download is queued once")
check(f.get("fetching") is True, "while it waits for a slot it's marked as coming (playing it now starts no second download)")

# the check the song finder makes when it starts listening (run_find): a kept mix not downloaded yet, nothing coming
page = "https://www.youtube.com/watch?v=KEPTKEPT001"
would_fetch_again = bool(page and f.get("keep") and not f.get("local") and not f.get("fetching"))
check(not would_fetch_again, "listening to it now (you pressed play) would not start a second download")

# a restart while it was still downloading: the flag isn't carried over, so the song finder downloads it again itself
links.save_finds()
saved = json.load(open(os.path.join(core.CONFIG["config"], "finder.json")))
check(any(x.get("fetching") for x in saved), "(the flag was saved, as before)")
links.FINDS.clear()
core._load_json = lambda name, default: saved if name == "finder.json" else default
links.threading = types.SimpleNamespace(Thread=lambda **kw: types.SimpleNamespace(start=lambda: None), Lock=links.threading.Lock)
links.init(core)
g = links.FINDS[fid]
check(not g.get("fetching"), "after a restart no download is marked as coming (it waited forever)")

print(f"KEPT ONCE {'OK' if not bad else 'PROBLEMS'} ({n - len(bad)}/{n})")
sys.exit(1 if bad else 0)
