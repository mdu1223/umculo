"""new_job: one playlist, one card (the older finished run goes), but a "Right versions" job (no playlist) whose song
Soulseek will try again later stays when another song is fixed: its later try still has to happen.
Usage: python3 test/unit_new_job.py"""
import os, sys, tempfile, time
os.environ.setdefault("PLAYLISTS_DIR", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import umculo as U
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)
U.BATCH = type("Pool", (), {"submit": lambda self, *a, **k: None})()
U.save_jobs = lambda: None
U.playlists.watching = lambda p: True
U.JOBS.clear()
a = U.new_job("Right versions", "upgrade", "", [{"artist": "A", "title": "One", "replace": True}])
U.JOBS[a]["tracks"][0].update(state="not_found", retry_at=time.time() + 3600)
b = U.new_job("Right versions", "upgrade", "", [{"artist": "B", "title": "Two", "replace": True}])
check(a in U.JOBS and b in U.JOBS, f"a fix that tries again later stays when another song is fixed {list(U.JOBS)}")
U.JOBS[a]["tracks"][0].update(state="done"); U.JOBS[a]["tracks"][0].pop("retry_at")
U.JOBS[b]["tracks"][0].update(state="done")
c = U.new_job("Right versions", "upgrade", "", [{"artist": "C", "title": "Three", "replace": True}])
check(list(U.JOBS) == [c], f"finished fixes still go {list(U.JOBS)}")
U.JOBS.clear()
pl = os.path.join(U.CONFIG["playlists"], "Test.m3u8")
d = U.new_job("Test", "import", pl, [{"artist": "A", "title": "One"}])
U.JOBS[d]["tracks"][0].update(state="not_found", retry_at=time.time() + 3600)
e = U.new_job("Test", "import", pl, [{"artist": "A", "title": "One"}])
check(list(U.JOBS) == [e], f"a playlist's older run goes as before (the new run has the same songs) {list(U.JOBS)}")
print(f"NEWJOB OK {n}" if not bad else f"NEWJOB FAILED {len(bad)}/{n}")
sys.exit(1 if bad else 0)
