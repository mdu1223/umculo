"""4.6.2 (iPhone test, 10 Dec): deleting a mix 2 minutes into "Download and play" with "Get the songs too" left its song
job searching for 5 more songs. Deleting a mix (from its window or the song finder list) now stops the songs it was still
getting; songs already got stay.
Usage: python3 test/unit_delete_gets.py"""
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
core.video = types.SimpleNamespace(sidecar=lambda p: p + ".video", SRC={})
links.stop_find = lambda fid: None
links.save_finds = lambda: None
SAVED = []
core.save_jobs = lambda: SAVED.append(1)
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

MIXES = core.CONFIG["mixes"] = core.CONFIG["music"] + "/mixes"; os.makedirs(MIXES, exist_ok=True)
users.USERS.clear(); users.USERS["a0"] = {"id": "a0", "username": "boss", "role": "admin"}
users.LOCAL.user = users.USERS["a0"]
def job(states):
    return {"id": "j" + str(len(core.JOBS)), "cancel": False, "tracks": [{"state": s} for s in states]}
mix = os.path.join(MIXES, "Vol53.m4a"); open(mix, "wb").write(b"x")
core.JOBS.clear()
j1 = job(["done", "searching", "searching", "downloading"]); core.JOBS[j1["id"]] = j1
links.FINDS.clear()
links.FINDS["f1"] = {"id": "f1", "owner": "admin", "title": "Vol.53", "file": mix, "local": mix, "made_file": True, "entry": {}, "get_job": j1["id"]}
links.delete_find("f1")
check(j1["cancel"] is True and SAVED, "deleting the mix from the song finder list stops the songs it was still getting")
check(j1["tracks"][0]["state"] == "done", "songs already got are left as they are")
# from the mix's window (by its library copy)
mix2 = os.path.join(MIXES, "Vol54.m4a"); open(mix2, "wb").write(b"x")
j2 = job(["searching", "pending"]); core.JOBS[j2["id"]] = j2
links.FINDS["f2"] = {"id": "f2", "owner": "admin", "title": "Vol.54", "file": mix2, "local": mix2, "entry": {}, "get_job": j2["id"]}
core.server = types.SimpleNamespace(lib_sql=lambda u: "1", db=types.SimpleNamespace(q=lambda sql, a=(), one=False: {"id": "nd2", "path": mix2}))
users.can = lambda perm, u=None: True
links.delete_library_mix({"nd_id": "nd2"})
check(j2["cancel"] is True, "deleting the mix from its window stops its songs too")
# a finished job isn't touched
j3 = job(["done", "not_found"]); core.JOBS[j3["id"]] = j3
mix3 = os.path.join(MIXES, "Vol55.m4a"); open(mix3, "wb").write(b"x")
links.FINDS["f3"] = {"id": "f3", "owner": "admin", "title": "Vol.55", "file": mix3, "local": mix3, "entry": {}, "get_job": j3["id"]}
links.delete_find("f3")
check(j3["cancel"] is False, "a job that's finished is left alone")
print(f"{n - len(bad)}/{n} checks passed")
sys.exit(1 if bad else 0)
