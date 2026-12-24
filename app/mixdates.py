"""(4.10.0) When a mix came out, and which mixes you haven't played.

The date a mix was put online comes from what Umculo already knows: the song finder's entry, the Mixes page's details, or a
full date in the file's tags. For the rest it's looked up from the page the mix was downloaded from, a few at a time in the
background, and remembered (mixdates.json). Unknown: the page shows when the mix was added instead.
"""
import datetime
import json
import os
import re
import threading
import time

core = None
DATES = {}                       # page (or file, without one) -> {"d": "2026-12-20" or "", "at": when it was looked up}
LOCK = threading.Lock()
AGAIN = 7 * 86400                # a page that gave no date is asked again after a week
ROUND = 12                       # lookups in one round, one at a time
GAP = 20                         # seconds between them: many at once makes YouTube ask for bot checks
FIRST, EVERY = 600, 3600


def path():
    return os.path.join(core.CONFIG["config"], "mixdates.json")


def root():
    return core.CONFIG["mixes"].rstrip("/") + "/"


def iso(v):
    """A date in any of the forms we hold (2026-12-20, 20261220, a timestamp) -> "2026-12-20", or ""."""
    s = str(v or "").strip()
    m = re.match(r"^(\d{4})-?(\d\d)-?(\d\d)(?!\d)", s)
    try:
        if m:
            return datetime.date(*map(int, m.groups())).isoformat()
        t = float(s)
        if t > 100_000_000:
            return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).date().isoformat()
    except (ValueError, OverflowError, OSError):
        pass
    return ""


def page_of(p):
    return str((core.video.SRC.get(p) or {}).get("page") or "") if getattr(core, "video", None) else ""


def found():
    """What the song finder knows: file -> date."""
    try:
        finds = list(core.links.FINDS.values())
    except (AttributeError, RuntimeError):
        return {}
    return {f["file"]: d for f in finds if f.get("file") for d in [iso((f.get("entry") or {}).get("date"))] if d}


def known(p, year=0, finds=None):
    """-> the date this mix came out, from what's known already ("" when it isn't)."""
    page = page_of(p)
    got = (DATES.get(page or p) or {}).get("d") or (finds if finds is not None else found()).get(p) or ""
    if not got:
        m = re.search(r"(?:[?&]v=|youtu\.be/)([\w-]{11})", page)
        got = iso((core.mixfeed.DETAILS.get("yt:" + m.group(1)) or {}).get("date")) if m else ""
    if not got and len(str(year or "")) == 8:
        got = iso(year)
    if got and not (DATES.get(page or p) or {}).get("d"):
        with LOCK:                                  # the song finder keeps its last 100 only: remember it here
            DATES[page or p] = {"d": got, "at": time.time()}
    return got


def rows(user):
    srv = core.server
    return srv.db.q(f"""SELECT song.id, song.path, song.year, song.created, song.album_id FROM song
                        WHERE substr(song.path, 1, ?) = ? AND {srv.lib_sql(user, 'song.lib')}""", (len(root()), root())) or []


def view(user):
    """-> song id -> {"out", "added", "played", "album"} for every mix this person can see."""
    rs, f = rows(user), found()
    ann = core.server.anns(user, [r["id"] for r in rs])
    return {r["id"]: {"out": known(r["path"], r["year"], f), "added": iso(r["created"]), "album": r["album_id"],
                      "played": bool(ann.get(r["id"]) and (ann[r["id"]]["plays"] or ann[r["id"]]["played"]))} for r in rs}


def unplayed(user):
    """-> album (show) id -> how many of its mixes this person hasn't played."""
    out = {}
    for v in view(user).values():
        out[v["album"]] = out.get(v["album"], 0) + (0 if v["played"] else 1)
    return out


def mark(user, album_id):
    """Mark all: these mixes count as played, without adding plays to your listening history."""
    n = 0
    for sid, v in view(user).items():
        if v["album"] == album_id and not v["played"]:
            core.server.touch_ann(user, sid, "song", played=time.time())
            n += 1
    return n


# --------------------------------------------------------------------------- looking up the rest
def save():
    with LOCK:
        data = dict(DATES)
    core._save_json("mixdates.json", data)


def lookup(page):
    with core._ydl({"skip_download": True}) as y:
        i = y.extract_info(page, download=False, process=False) or {}
    return iso(core.mixfeed.ts_of(i))


def fill(limit=ROUND, gap=GAP):
    """One round of lookups. -> how many dates it found."""
    f, n, asked = found(), 0, 0
    for r in core.server.db.q("SELECT path, year FROM song WHERE substr(path, 1, ?) = ? ORDER BY created DESC", (len(root()), root())) or []:
        if known(r["path"], r["year"], f):
            continue
        page = page_of(r["path"])
        if not page.startswith("http") or time.time() - (DATES.get(page) or {}).get("at", 0) < AGAIN:
            continue
        if asked >= limit or core.mixget.busy():       # a mix is downloading: it goes first
            break
        if asked:
            time.sleep(gap)
        asked += 1
        try:
            d = lookup(page)
        except Exception as ex:  # noqa: BLE001
            core.log("mix dates: no date for", page, str(ex)[:100])
            if re.search(r"not a bot|429|sign in", str(ex), re.I):
                break                                  # the site wants a pause: next round
            d = ""
        with LOCK:
            DATES[page] = {"d": d, "at": time.time()}
        n += bool(d)
    save()
    return n


def run():
    time.sleep(FIRST)
    while True:
        try:
            if core.builtin() and not core.video.test_file():      # tests: no outside lookups behind their back
                fill()
        except Exception as ex:  # noqa: BLE001
            core.log("mix dates failed:", ex)
        time.sleep(EVERY)


def init(umculo):
    global core
    core = umculo
    try:
        with open(path()) as fh:
            DATES.update({k: v for k, v in json.load(fh).items() if isinstance(v, dict)})
    except (OSError, ValueError):
        pass
    threading.Thread(target=run, daemon=True).start()
