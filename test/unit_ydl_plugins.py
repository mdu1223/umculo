"""4.1.3: jobs that start together (after a restart) don't load yt-dlp's plugins at the same time. That printed
"Error while importing module 'yt_dlp_plugins…'", "cannot import name 'BgUtilPTPBase'" and "already registered".
Runs in a fresh Python, as a restart does. Needs yt-dlp and bgutil-ytdlp-pot-provider (both are in the image).
Usage: python3 test/unit_ydl_plugins.py"""
import os, subprocess, sys, tempfile
try:
    import yt_dlp_plugins.extractor.getpot_bgutil  # noqa: F401
except ImportError:
    print("SKIPPED: bgutil-ytdlp-pot-provider isn't installed"); sys.exit(0)
APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
T = tempfile.mkdtemp()
code = f"""
import os, sys, threading
for k in ("CONFIG_DIR", "MUSIC_DIR", "STAGING_DIR"):
    os.environ[k] = {T!r} + "/" + k; os.makedirs(os.environ[k], exist_ok=True)
sys.path.insert(0, {APP!r})
import umculo as core
go = threading.Barrier(12)
def job():
    go.wait(); core._ydl()
ts = [threading.Thread(target=job) for _ in range(12)]
[t.start() for t in ts]; [t.join() for t in ts]
from yt_dlp.extractor.youtube.pot._registry import _pot_providers
print("PROVIDERS", sorted(_pot_providers.value))
"""
bad = []
for run in range(3):
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    out = r.stdout + r.stderr
    errs = sum(out.count(w) for w in ("Error while importing", "already registered", "cannot import name"))
    if errs or r.returncode:
        bad.append(f"run {run + 1}: {errs} plugin errors when 12 jobs start together (exit {r.returncode})")
        print("FAIL", bad[-1]); print(out[-600:])
    elif "BgUtil" not in out:
        bad.append(f"run {run + 1}: the token provider wasn't loaded: {out[-300:]}"); print("FAIL", bad[-1])
print("OK (3 runs)" if not bad else f"{len(bad)} of 3 runs failed")
sys.exit(1 if bad else 0)
