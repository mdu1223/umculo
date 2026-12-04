"""4.5.6: "Report a problem" on the phone: the server's log gets the note, what the player is doing, and its last 40
events (cleaned, at most 5 reports a minute); the player's other lines still go in as before (30 a minute).
Usage: python3 test/unit_clientlog.py"""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core, mixget
mixget.core = core
LOG = []
core.log = lambda *a: LOG.append(" ".join(map(str, a)))
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

lines = [f"10:00:{i:02d} start mix (download) \"Mix {i}\"" for i in range(45)] + ["10:01:00 length the player says 2:00:00, the mix is 1:00:00<script>"]
mixget.handle_post("/api/clientlog", {"device": "iPhone 4.5.6", "event": "report", "detail": "It stopped after a minute",
                                      "state": 'mix (download) "Episode 255" at 1:02 of 2:00:00 (its length 1:00:00), paused', "lines": lines})
check(any("PROBLEM REPORTED: It stopped after a minute" in x and "iPhone 4.5.6" in x for x in LOG), f"the note is in the log: {LOG[:1]}")
check(any(x.startswith("  now: ") and "Episode 255" in x for x in LOG), "what the player is doing is in the log")
got = [x for x in LOG if x.startswith("  | ")]
check(len(got) == 40, f"the last 40 events are in the log ({len(got)})")
check(got[-1].endswith("1:00:00script"), f"cleaned (no < >): {got[-1]!r}")
check("Mix 5 " not in " ".join(got) and "Mix 6\"" in " ".join(got), "the oldest ones beyond 40 are left out")
LOG.clear()
for i in range(7):
    mixget.handle_post("/api/clientlog", {"device": "iPhone", "event": "report", "detail": f"report {i}", "lines": "not a list"})
check(sum("PROBLEM REPORTED" in x for x in LOG) == 4, f"at most 5 reports a minute ({sum('PROBLEM REPORTED' in x for x in LOG)} more after the first)")
LOG.clear()
mixget.handle_post("/api/clientlog", {"device": "iPhone 4.5.6", "event": "ended early", "detail": 'mix "X" at 1:02 of 1:00:00'})
check(LOG == ['player (iPhone 4.5.6): ended early mix "X" at 1:02 of 1:00:00'], f"other lines as before: {LOG}")

print(f"CLIENTLOG {'OK' if not bad else 'PROBLEMS'} ({n - len(bad)}/{n})")
sys.exit(1 if bad else 0)
