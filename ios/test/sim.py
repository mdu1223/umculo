#!/usr/bin/env python3
"""Runs the app in an iPhone simulator against a small server that misbehaves on purpose, and checks what the page is told.
Usage: python3 ios/test/sim.py <Umculo.app> <simulator udid>      (after ios/build.sh; used by .github/workflows/app.yml)"""
import json, math, os, struct, subprocess, sys, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
APP, SIM = sys.argv[1], sys.argv[2]
BID, PORT, PROBE = "home.umculo.app", 8099, 8098
SECS, RATE = 70, 16000
WAV = b"RIFF" + struct.pack("<I", 36 + SECS * RATE * 2) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, RATE, RATE * 2, 2, 16) \
    + b"data" + struct.pack("<I", SECS * RATE * 2) + b"".join(struct.pack("<h", int(6000 * math.sin(i * 0.17))) for i in range(SECS * RATE))
S = {"name": "", "down_until": 0.0, "cut": False, "flaky": 0, "pages": 0, "cut_at": 8}
SEEN = []                                      # (when, event, time, paused, extra)
PAGE = """<!doctype html><html><head><meta name=viewport content="width=device-width"></head><body><h2>test %(name)s</h2><audio id="player"></audio><script>
const NAME = "%(name)s", P = "http://localhost:%(probe)d/p?", p = document.getElementById("player");
const say = (e, x) => fetch(P + new URLSearchParams({n: NAME, e, t: p.currentTime, paused: p.paused, d: p.duration, x: x || ""}), {mode: "no-cors"}).catch(() => {});
let held = false;
window.plog = (a, b) => { say("note", a + ": " + b);
  if (NAME === "held" && !held) { held = true; p.pause(); setTimeout(() => { say("again"); p.play(); }, 45000); } };   // paused while it's being mended
let last = 0, off = {}, k = 0;
for (const e of ["loadedmetadata", "play", "playing", "waiting", "pause", "ended", "error"]) p.addEventListener(e, () => say(e, e === "error" && p.error ? p.error.message : ""));
p.addEventListener("timeupdate", () => { if (Date.now() - last > 900) { last = Date.now(); say("time"); } });
window.__umcOffReply = (id, ok, n) => off[id] && off[id]({ok, n});
const ask = (cmd, x) => new Promise(r => { off[++k] = r; webkit.messageHandlers.offline.postMessage({cmd, id: k, ...x}); });
say("page", document.compatMode + " shell=" + !!window.__umcShell + " app=" + ((navigator.userAgent.match(/UmculoApp\\/(\\S+)/) || [])[1] || ""));
const go = u => { p.src = u; p.play(); };
if (window.__umcShell) go("/api/ndstream/keep");
else if (NAME === "drop") go("/drop.wav");
else if (NAME === "early" || NAME === "held") go("/drop.wav");
else if (NAME === "none") go("/none.wav");
else if (NAME === "paused") { go("/drop.wav"); setTimeout(() => p.pause(), 6000); setTimeout(() => p.play(), 32000); }
else if (NAME === "dies") { if (localStorage.q) { p.src = "/song.wav"; p.addEventListener("loadedmetadata", () => { p.currentTime = 1; }, {once: true}); } else { localStorage.q = 1; go("/song.wav"); } }
else if (NAME === "save") { localStorage.removeItem("q"); ask("save", {path: "/api/ndstream/keep", url: "/api/ndstream/keep"}).then(r => { say("saved", r.ok + " " + r.n); return ask("shell", {version: "v" + Date.now()}); }).then(() => say("shell")); }
else go("/song.wav");
</script></body></html>"""


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/p":
            q = {k: v[0] for k, v in urllib.parse.parse_qs(self.path.split("?", 1)[1], keep_blank_values=True).items()}
            t = float(q["t"]) if q["t"] not in ("NaN", "Infinity") else 0
            if S["name"] == q["n"] and q["n"] in ("drop", "paused", "held") and not S["cut"] and t > S["cut_at"]:   # the song is under way: now
                S.update(cut=True, down_until=time.time() + {"drop": 45, "held": 70}.get(q["n"], 15))   # (15 s Apple's player mends itself)
            SEEN.append((time.time(), q["n"], q["e"], t, q["paused"] == "true", q.get("x", "")))
            return self.answer(b"ok", "text/plain")
        if path == "/":
            S["pages"] += 1
            return self.answer((PAGE % {"name": S["name"], "probe": PROBE}).encode(), "text/html")
        if path == "/drop.wav" and time.time() < S["down_until"]:
            print("    server: 503"); return self.answer(b"later", "text/plain", 503)
        if path == "/api/ndstream/keep" and S["flaky"] > 0:         # the first tries break off half way
            S["flaky"] -= 1
            self.send_response(200); self.send_header("Content-Type", "audio/wav"); self.send_header("Content-Length", str(len(WAV))); self.end_headers()
            self.wfile.write(WAV[:len(WAV) // 3]); self.wfile.flush(); self.close_connection = True
            self.connection.close(); return None
        if path in ("/song.wav", "/drop.wav", "/api/ndstream/keep"):
            return self.audio()
        return self.answer(b"no", "text/plain", 404)

    def answer(self, body, ctype, code=200):
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*"); self.end_headers(); self.wfile.write(body)

    def audio(self):
        a, b = 0, len(WAV) - 1
        r = self.headers.get("Range")
        if r:
            x, y = r.split("=")[1].split("-"); a = int(x or 0); b = min(int(y), b) if y else b
        self.send_response(206 if r else 200)
        if r: self.send_header("Content-Range", f"bytes {a}-{b}/{len(WAV)}")
        self.send_header("Accept-Ranges", "bytes"); self.send_header("Content-Type", "audio/wav"); self.send_header("Content-Length", str(b - a + 1)); self.end_headers()
        slow = S["name"] in ("drop", "early", "paused", "held")            # these at the pace of a phone's connection
        t0, sent, bps = time.time(), 0, RATE * 2
        try:
            while a + sent <= b:
                if time.time() < S["down_until"]:                   # the connection breaks
                    print(f"    server: broke off {self.path} at {(a + sent) / bps:.0f} s of sound"); self.close_connection = True
                    self.connection.shutdown(2); return
                n = min(b - a - sent + 1, bps // 5 if slow else 1 << 20)
                if slow and sent + n > 6 * bps + (time.time() - t0) * 1.3 * bps:
                    time.sleep(0.1); continue
                self.wfile.write(WAV[a + sent:a + sent + n]); self.wfile.flush(); sent += n
                if S["name"] == "early" and not S["cut"] and sent > bps:
                    S.update(cut=True, down_until=time.time() + 4)
        except OSError:
            self.close_connection = True


def sh(*a, env=None, ok=True):
    r = subprocess.run(["xcrun", "simctl", *a], capture_output=True, text=True, env={**os.environ, **(env or {})})
    if ok and r.returncode: print("simctl", a, r.stderr[-300:])
    return r.stdout


def run(name, secs, env=None, server=True, until=None, **state):
    global SRV
    S.update({"name": name, "down_until": 0.0, "cut": False, "flaky": 0, "pages": 0, "cut_at": 8, **state})
    SEEN.clear()
    for go in range(4):                                       # a slow machine: the app sometimes doesn't come up; ask again
        sh("terminate", SIM, BID, ok=False); time.sleep(4)
        S.update(cut=False, down_until=0.0, pages=0, **state)
        SEEN.clear()
        sh("launch", SIM, BID, "-server", f"http://localhost:{PORT}", env={f"SIMCTL_CHILD_{k}": v for k, v in (env or {}).items()})
        t0 = time.time()
        while time.time() - t0 < 75 and not any(e[1] == name and e[2] == "page" for e in SEEN):
            time.sleep(0.5)
        if any(e[1] == name and e[2] == "page" for e in SEEN):
            break
        print(f"    ({name}: the app didn't open its page in 75 s; starting it again)")
    t0 = time.time()
    while time.time() - t0 < secs and not (until and until()):
        time.sleep(0.5)
    ev = [e for e in SEEN if e[1] == name]                    # (a last word from the page before doesn't count)
    print(f"--- {name}: " + " ".join(f"{e}@{t:.0f}{'p' if p else ''}{'(' + x + ')' if x else ''}" for _w, _n, e, t, p, x in ev if e != "time")[:900])
    print("    time told: " + " ".join(f"{t:.0f}" for _w, _n, e, t, _p, _x in ev if e == "time")[:400])
    return ev


bad = []
def check(ok, what):
    print("ok  " if ok else "FAIL", what)
    if not ok: bad.append(what)


def times(ev): return [t for _w, _n, e, t, _p, _x in ev if e == "time"]
def names(ev): return [e for _w, _n, e, _t, _p, _x in ev]


threading.Thread(target=ThreadingHTTPServer(("", PROBE), H).serve_forever, daemon=True).start()
SRV = ThreadingHTTPServer(("", PORT), H); SRV.daemon_threads = True
threading.Thread(target=SRV.serve_forever, daemon=True).start()
sh("uninstall", SIM, BID, ok=False); sh("install", SIM, APP)

run("play", 200, until=lambda: "playing" in names(SEEN))                # the first start on a fresh simulator takes a minute
ev = run("play", 90, until=lambda: max(times(SEEN) or [0]) > 5)
check("playing" in names(ev) and max(times(ev) or [0]) > 5, "a song plays")
check(any("app=" in x and "app= " not in x and "CSS1Compat" in x for *_r, x in ev), "the page knows it's the app")

ev = run("drop", 240, until=lambda: max(times(SEEN) or [0]) > 36)
tt = times(ev)
check(tt and S["cut"] and max(tt) > 36, f"the connection breaks while a song plays and the song carries on past it by itself (got to {max(tt or [0]):.0f} s)")
check("error" not in names(ev), "the page isn't told it failed (it would skip to the next song)")
check(all(b > a - 3 for a, b in zip(tt, tt[1:])), "and it carries on where it was, not from the start")

ev = run("early", 90, until=lambda: max(times(SEEN) or [0]) > 5)
check("error" not in names(ev) and max(times(ev) or [0]) > 5, f"broken in the song's first moment: it still starts ({max(times(ev) or [0]):.0f} s)")

ev = run("paused", 150, cut_at=4, until=lambda: max(times(SEEN) or [0]) > 30)
check(S["cut"] and "error" not in names(ev) and max(times(ev) or [0]) > 30, f"broken off while paused: play carries on ({max(times(ev) or [0]):.0f} s)")

# (nightly 12-24) you pause while it's being mended and the next try fails too: the page was told "error", skipped to the
# next song and played it, though you had paused
ev = run("held", 240, until=lambda: "again" in names(SEEN) and max(times(SEEN) or [0]) > 30)
nn = names(ev)
check("again" in nn and "error" not in nn, "paused while the connection is being mended: the page isn't told it failed (it would skip and play the next song)")
quiet = nn[nn.index("pause"):nn.index("again")] if "pause" in nn and "again" in nn else ["?"]
check(not {"play", "playing", "?"} & set(quiet), "it stays paused")
tt = times(ev)
check(max(tt or [0]) > 30 and all(b > a - 3 for a, b in zip(tt, tt[1:])), f"and pressing play carries on where it was ({max(tt or [0]):.0f} s)")

ev = run("none", 40, until=lambda: "error" in names(SEEN))
check("error" in names(ev), "a song that isn't there: the page is told, so it can go on")

ev = run("unplug", 45, {"UMCULO_TEST_UNPLUG": "9"}, until=lambda: "pause" in names(SEEN))
time.sleep(3); ev = [e for e in SEEN if e[1] == "unplug"]
check("pause" in names(ev) and ev[-1][4], "headphones pulled out: the page shows it's paused")

ev = run("dies", 60, {"UMCULO_TEST_PAGEDIES": "14"}, until=lambda: S["pages"] > 1 and len([1 for e in SEEN if e[2] == "time"]) > 22)
w2 = [w for w, _n, e, *_r in ev if e == "page"]
after = [t for w, _n, e, t, _p, _x in ev if e == "time" and len(w2) > 1 and w > w2[1]]
before = [t for w, _n, e, t, _p, _x in ev if e == "time" and len(w2) > 1 and w < w2[1]]
check(len(w2) > 1 and after and before and after[0] >= before[-1] - 1 and after[-1] > after[0] + 3, f"iOS closes the page: it opens again and the music never stopped ({before[-1:]} -> {after[:1]} .. {after[-1:]})")

ev = run("save", 90, until=lambda: "shell" in names(SEEN), flaky=2)
check(any(e == "saved" and x == f"true {len(WAV)}" for _w, _n, e, _t, _p, x in ev), "saving to the phone carries on after the connection breaks twice, and the file is whole")
time.sleep(4)
SRV.shutdown(); SRV.server_close()                                   # no server at all now
ev = run("save", 90, until=lambda: max(times(SEEN) or [0]) > 5)
check(any("shell=true" in x and "CSS1Compat" in x for *_r, x in ev), "no connection: the page opens from the phone, laid out as normal (not quirks mode, #18)")
check(max(times(ev) or [0]) > 5, "and the saved song plays from the phone")
log = subprocess.run(["xcrun", "simctl", "spawn", SIM, "log", "show", "--last", "15m", "--style", "compact", "--predicate",
                      'eventMessage CONTAINS "UMCNATIVE mend"'], capture_output=True, text=True).stdout
print("\n".join(x[-170:] for x in log.splitlines() if "mending" in x and "predicate" not in x))
print(f"IOS APP {'OK' if not bad else 'PROBLEMS: ' + '; '.join(bad)}")
sys.exit(1 if bad else 0)
