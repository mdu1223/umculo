"""Song finder (nightly 2026-11-29): saving finder.json while running finds add bits must not fail.
Before, the list was written outside the lock, so a bit added mid-write gave "dictionary changed size during iteration".
Usage: python3 test/unit_finder_save.py"""
import json, os, sys, tempfile, threading
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, links
links.core = core
errors = []
core.log = links.log = lambda *a: errors.append(" ".join(map(str, a))) if "could not save" in " ".join(map(str, a)) else None
for i in range(20):
    links.FINDS[f"f{i}"] = {"id": f"f{i}", "title": f"Mix {i}", "bits": {}}
stop = threading.Event()

def listen(f):                          # what a running find does with each bit Shazam answers
    n = 0
    while not stop.is_set():                # a long mix has a few hundred bits: add and drop them so the size keeps changing
        with links.LOCK:
            bits = f.setdefault("bits", {})
            bits[str(n % 300)] = ["Artist", f"Song {n}"]
            if n % 7 == 0:
                bits.pop(str((n * 3) % 300), None)
        n += 1

workers = [threading.Thread(target=listen, args=(links.FINDS[f"f{i}"],)) for i in range(4)]
for w in workers:
    w.start()
for _ in range(40):
    links.save_finds()
stop.set()
for w in workers:
    w.join()
links.save_finds()
saved = json.load(open(os.path.join(core.CONFIG["config"], "finder.json")))
ok = not errors and len(saved) == 20 and len(saved[0]["bits"]) == len(links.FINDS["f0"]["bits"])
print("FINDER SAVE OK" if ok else f"FAIL: {errors[:3]} saved={len(saved)}")
sys.exit(0 if ok else 1)
