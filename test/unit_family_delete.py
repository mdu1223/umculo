"""4.6.2 (nightly issue #8): a family member in a separate household can delete a mix their own run downloaded (mixes
are kept in the shared mixes folder, outside their own folder), but still not the admin's mix their run only pointed at.
Usage: python3 test/unit_family_delete.py"""
import os, sys, tempfile, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, users, links
users.core = links.core = core; core.users = users; core.links = links
core.log = users.log = links.log = lambda *a: None
core.nd_scan = lambda: None
core.mixget = types.SimpleNamespace(forget=lambda page: None)
core.video = types.SimpleNamespace(sidecar=lambda p: p + ".video")
links.stop_find = lambda fid: None
links.save_finds = lambda: None
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

MIXES = core.CONFIG["mixes"] = T + "/mixes"; os.makedirs(MIXES, exist_ok=True)
users.folder = lambda u: T + "/family/" + u["id"]
users.HOUSE["mode"] = "separate"
users.USERS.clear()
users.USERS["j1"] = {"id": "j1", "username": "jess", "role": "user", "perms": {"delete": True, "download": "yes"}}
users.LOCAL.user = users.USERS["j1"]
def mk(name):
    p = os.path.join(MIXES, name); open(p, "wb").write(b"x"); return p
hers, yours = mk("Her Mix.m4a"), mk("Your Mix.m4a")
# her run downloaded its own copy (file_into_library placed it)
links.FINDS.clear()
links.FINDS["a"] = {"id": "a", "owner": "j1", "title": "Her Mix", "file": hers, "local": hers, "made_file": True, "entry": {}}
# her run on a mix that was already on the server (the admin's): only pointed at it
links.FINDS["b"] = {"id": "b", "owner": "j1", "title": "Your Mix", "file": yours, "local": yours, "made_file": False, "entry": {}}
r = links.delete_find("a")
check(not os.path.exists(hers) and r.get("deleted") == 1, f"she can delete the mix her own run downloaded ({r})")
r = links.delete_find("b")
check(os.path.exists(yours), f"she still can't delete the admin's mix her run only pointed at ({r})")
# someone else's run uses her file too: kept
again = mk("Her Mix.m4a")
links.FINDS["c"] = {"id": "c", "owner": "j1", "file": again, "local": again, "made_file": True, "entry": {}}
links.FINDS["d"] = {"id": "d", "owner": "admin", "file": again, "local": again, "entry": {}}
links.delete_find("c")
check(os.path.exists(again), "a file another person's run uses is kept")
# fetch_mix records whether the run placed the file
req = {"id": "fx", "target": {}, "candidate": {}, "stop": None, "user": "j1"}
core.file_into_library = lambda path, rq: (rq.__setitem__("placed", MIXES + "/New.m4a"), MIXES + "/New.m4a")[1]
core.request_scan = lambda: None
links._from_download = lambda f, rq: "/tmp/x"
links.fset = lambda f, **k: f.update(k)
f = {"id": "e", "owner": "j1", "entry": {}}
links.fetch_mix(f, req)
check(f.get("made_file") is True, "a run that downloaded and placed the file is marked as its maker")
core.file_into_library = lambda path, rq: MIXES + "/Old.m4a"           # "this episode is already on the server"
f = {"id": "g", "owner": "j1", "entry": {}}
links.fetch_mix(f, dict(req))
check(not f.get("made_file"), "a run handed a file already on the server isn't its maker")
print(f"{n - len(bad)}/{n} checks passed")
sys.exit(1 if bad else 0)
