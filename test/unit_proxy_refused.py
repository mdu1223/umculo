"""Nightly review 4 Dec: YouTube refused a mix's stream link (403) twice in a row, and video.proxy let the error out as
a traceback (HTTP 500); the phone's player then skipped to another mix. Now a refused fresh link gets a plain 503 "try
again" answer, and the bad link is dropped so the next request asks for a new one.
Usage: python3 test/unit_proxy_refused.py"""
import http.server, os, socketserver, sys, tempfile, threading
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
os.environ.pop("UMCULO_TEST_VIDEO", None)
import umculo as core, video
video.core = core
bad = []
def check(ok, what):
    if not ok: bad.append(what); print("FAIL", what)

HITS = []
class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        HITS.append(self.path)
        self.send_response(403); self.end_headers()
class TS(socketserver.ThreadingMixIn, http.server.HTTPServer): daemon_threads = True
srv = TS(("127.0.0.1", 0), Site); threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"

LOOKUPS = []
def direct(page, fmt):
    LOOKUPS.append(page)
    url = f"{BASE}/link{len(LOOKUPS)}"
    with video.LOCK:
        video.URLS[(page, fmt)] = url
    return url, {}, "audio/mp4"
video.direct = direct

class H:
    headers = {}
    def __init__(self): self.sent = None
    def send_json(self, obj, code=200): self.sent = (code, obj)
    def send_response(self, code): self.sent = (code, None)
    def send_header(self, *a): pass
    def end_headers(self): pass

h = H()
try:
    video.proxy(h, "https://www.youtube.com/watch?v=x", "fmt")
except Exception as ex:  # noqa: BLE001
    check(False, f"a refused link raised {type(ex).__name__}: {ex} (a 500 for the player)")
check(h.sent and h.sent[0] == 503 and h.sent[1] and h.sent[1].get("busy"), f"a refused fresh link -> 503 busy, got {h.sent}")
check(len(LOOKUPS) == 2 and len(HITS) == 2, f"one fresh link tried after the first refusal ({LOOKUPS}, {HITS})")
check(("https://www.youtube.com/watch?v=x", "fmt") not in video.URLS, "the refused link isn't kept for the next request")
print("PROXY-REFUSED OK" if not bad else f"PROXY-REFUSED FAILED {bad}")
sys.exit(1 if bad else 0)
