"""Song finder (nightly 2026-12-01): marking a mix's songs as yours (refresh_owned, 4.1.2) must change the find under the
finder's lock. save_finds copies the list under that lock; a change made without it can make the save fail and be skipped.
Usage: python3 test/unit_owned_lock.py"""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, links
links.core = core
bad = []


class Watched(dict):                    # notes every write made without the finder's lock
    def __setitem__(self, k, v):
        if not links.LOCK.locked():
            bad.append(k)
        super().__setitem__(k, v)


core.index_get = lambda a, t: {"quality": "MP3 320", "path": "/x"} if t == "Got Later" else None
links.owned = lambda a, t, owner=None: "FLAC" if t == "Found In Library" else ""
tracks = [Watched(artist="A", title="Got Later", owned=""), Watched(artist="B", title="Found In Library", owned=""),
          Watched(artist="C", title="Still Missing", owned="")]
f = Watched(id="abcabcabcabc", title="Mix", state="done", tracks=tracks)
links.FINDS[f["id"]] = f
links.refresh_owned(f)
ok = not bad and [t["owned"] for t in tracks] == ["MP3 320", "FLAC", ""] and f.get("owned_checked")
print("OWNED LOCK OK" if ok else f"FAIL: written without the lock: {bad}, owned={[t['owned'] for t in tracks]}")
sys.exit(0 if ok else 1)
