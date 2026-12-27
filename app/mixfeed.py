"""Mixes for you: DJ mixes picked from what you download and play, so you never need YouTube to find them.

What it learns from (yours only): the shows you subscribe to and their back catalogue, the DJs and shows in
your mixes folder (weighted by how much you play them), and the styles in their titles (deep house, amapiano...).
Where it looks: YouTube (search and your shows' channels) and Hearthis.at (DJs' own uploads).
"Not interested" hides a mix; "less from this channel" hides the channel.

GET  /api/mixfeed                 -> {"shelves": [{"id", "title", "sub", "items": [mix]}], "building", "at"}
POST /api/mixfeed/refresh         -> build again now
POST /api/mixfeed/hide            {id, channel?}
POST /api/mixfeed/later           {mix} | {id, remove: true}       saved for later (no download)
GET  /api/mixdj?url=<channel>&name=  -> {"name", "url", "thumb", "items", "subscribed", "similar"}   a DJ's or show's page
POST /api/mixdj/subscribe         {url, video}
POST /api/mixfeed/get             {url, title?, subscribe, find, video}   -> {"find" | "request", "subscribed"}
GET  /api/mixsearch?q=           -> {"items": [mix]}  any DJ, show or style: long sets only, yours marked
GET  /api/mixstream?u=<page>      -> the mix's audio, streamed (seekable) while it downloads
GET  /api/mixvideo?u=<page>       -> its video, streamed

a mix: {"id", "url", "title", "channel", "channel_url", "duration", "views", "thumb", "source", "why"}
"""
import calendar
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request

core = None
LOCK = threading.Lock()
CACHE = {}                 # user id -> {"at", "shelves", "building"}
PREFS = {}                 # user id -> {"hidden": [ids], "muted": [channels]}
FRESH = 6 * 3600
MIN_LEN = 20 * 60
HOSTS = ("youtube.com", "youtu.be", "hearthis.at", "hearthis.app", "soundcloud.com", "mixcloud.com")
STYLES = ["amapiano", "deep house", "afro house", "soulful house", "afro tech", "3 step", "gqom", "kwaito", "bacardi",
          "jazz", "lounge", "tech house", "techno", "house", "r&b", "hip hop", "piano", "deep tech", "private school"]


def uid():
    u = core.users.current()
    return (u or {}).get("id", "open")


def prefs_path():
    return os.path.join(core.CONFIG["config"], "mixfeed.json")


def load():
    try:
        with open(prefs_path()) as fh:
            PREFS.update(json.load(fh))
    except (OSError, ValueError):
        pass


def save():
    def copy():
        with LOCK:
            return json.loads(json.dumps(PREFS))
    core._save_json("mixfeed.json", copy)


def norm(t):
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", (t or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


# --------------------------------------------------------------------------- what you like
def taste(u):
    """-> {"djs": [(name, weight)], "shows": [...], "styles": [...], "have": set of title keys, "subs": [...]}"""
    srv = core.server
    root = core.CONFIG["mixes"].rstrip("/") + "/"
    rows = srv.db.q(f"""SELECT song.title, song.album, song.artist, COALESCE(ann.plays, 0) AS plays FROM song
                        LEFT JOIN ann ON ann.item = song.id AND ann.user = ? AND ann.kind = 'song'
                        WHERE substr(song.path, 1, ?) = ? AND {srv.lib_sql(u)}""", (srv.uid(u), len(root), root))
    djs, shows, styles, have = {}, {}, {}, set()
    for r in rows:
        w = 1 + min(10, r["plays"] or 0)
        have.add(norm(r["title"]))
        for name, bag in ((r["album"], shows), (core.mixtidy.show_name(r["artist"] or ""), djs)):
            if name and name != core.mixtidy.LOOSE:
                bag[name] = bag.get(name, 0) + w
        text = f" {(r['title'] or '').lower()} {(r['album'] or '').lower()} "
        for st in STYLES:
            if f" {st} " in text or f" {st}," in text or f"{st} mix" in text:
                styles[st] = styles.get(st, 0) + w
                if st != "house":
                    break
    with core.links.LOCK:
        subs = [s for s in core.links.SUBS.values() if core.users.mine(s) and not s.get("podcast")]
        for f in core.links.FINDS.values():
            if core.users.mine(f):
                have.add(norm(f["title"]))
    for s in subs:
        shows[s["title"]] = shows.get(s["title"], 0) + 5
    top = lambda d, n: sorted(d.items(), key=lambda x: -x[1])[:n]
    return {"djs": top(djs, 4), "shows": top(shows, 4), "styles": top(styles, 3) or [("deep house", 1), ("afro house", 1)],
            "have": have, "subs": subs}


# --------------------------------------------------------------------------- where to look
def fake(q):
    """Tests: pretend YouTube results from UMCULO_TEST_MIXES (a JSON list), the ones sharing a word with the search."""
    with open(os.environ["UMCULO_TEST_MIXES"]) as fh:
        items = json.load(fh)
    words = set(norm(q).split()) - {"mix", "live", "set", "south", "africa", str(time.gmtime().tm_year)}
    return [yt_item(e) for e in items if not words or words & set(norm(e["title"] + " " + e.get("channel", "")).split())]


def yt_search(q, n=14, newest=True):
    """YouTube's best matches, and (newest=True) its newest uploads for the same search, together."""
    if os.environ.get("UMCULO_TEST_MIXES"):
        return fake(q)

    def run(kind):
        # newest first: YouTube's own search page sorted by upload date (yt-dlp dropped "ytsearchdate" in 2026.11)
        where = (f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(q)}&sp=CAI%253D"
                 if kind == "newest" else f"ytsearch{n}:{q}")
        with core._ydl({"extract_flat": True, "playlistend": n}) as y:
            info = y.extract_info(where, download=False) or {}
        return [yt_item(e) for e in (info.get("entries") or [])[:n] if e and e.get("id")]
    if not newest:
        return run("best")
    import concurrent.futures as cf
    with cf.ThreadPoolExecutor(max_workers=2) as pool:
        best, new = pool.submit(run, "best"), pool.submit(run, "newest")
        out, seen = [], set()
        for fut in (new, best):
            try:
                for m in fut.result():
                    if m["id"] not in seen:
                        seen.add(m["id"])
                        out.append(m)
            except Exception as ex:  # noqa: BLE001
                core.log("mix search:", ex)
    return out


def yt_channel(url, n=30):
    if os.environ.get("UMCULO_TEST_MIXES"):
        return []
    page = url.rstrip("/") + ("/videos" if "youtube.com" in url and not url.rstrip("/").endswith("/videos") else "")
    with core._ydl({"extract_flat": "in_playlist", "playlistend": n}) as y:
        info = y.extract_info(page, download=False) or {}
    return [yt_item(e, info.get("uploader") or info.get("channel") or "", url) for e in info.get("entries") or [] if e and e.get("id")]


def ts_of(e):
    """When a mix came out, as a timestamp (0 when nobody said)."""
    for k in ("release_timestamp", "timestamp"):
        if e.get(k):
            return int(e[k])
    d = str(e.get("upload_date") or e.get("release_date") or "")
    if re.fullmatch(r"\d{8}", d):
        return calendar.timegm(time.strptime(d, "%Y%m%d"))
    d = str(e.get("created_at") or "")                 # Hearthis: "2026-11-01 10:00:00"
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)", d)
    if m:
        return calendar.timegm(time.strptime(m.group(0), "%Y-%m-%d"))
    return 0


def yt_item(e, channel="", channel_url=""):
    vid = e["id"]
    return {"id": "yt:" + vid, "url": e.get("url") if str(e.get("url", "")).startswith("http") else f"https://www.youtube.com/watch?v={vid}",
            "title": e.get("title") or "", "channel": e.get("channel") or e.get("uploader") or channel,
            "channel_url": e.get("channel_url") or e.get("uploader_url") or channel_url,
            "duration": int(e.get("duration") or 0), "views": int(e.get("view_count") or 0),
            "thumb": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg", "source": "YouTube", "date": ts_of(e)}


def hearthis_search(q, n=20):
    url = f"{core.HEARTHIS_API}/search/?{urllib.parse.urlencode({'t': q, 'type': 'tracks', 'count': n})}"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Umculo/" + core.VERSION}),
                                timeout=20) as r:
        res = json.loads(r.read() or b"[]")
    out = []
    for e in res if isinstance(res, list) else []:
        user = e.get("user") or {}
        out.append({"id": f"ht:{e.get('id')}", "url": e.get("permalink_url") or "", "title": e.get("title") or "",
                    "channel": user.get("username") or "", "channel_url": user.get("permalink_url") or "",
                    "duration": int(e.get("duration") or 0), "views": int(e.get("playback_count") or 0),
                    "thumb": e.get("artwork_url_retina") or e.get("artwork_url") or "", "source": "Hearthis.at", "date": ts_of(e)})
    return out


def feed_name(t):
    """A YouTube channel feed is titled "DJ - Videos"; people call it "DJ"."""
    return re.sub(r"\s*[-\u2013|]\s*(Videos|Uploads|Home|Shorts|Live|Streams|Podcasts?)\s*$", "", t or "", flags=re.I).strip() or (t or "")


# --------------------------------------------------------------------------- the shelves
def build(user_id, u):
    t = taste(u)
    p = PREFS.get(user_id) or {}
    hidden, muted = set(p.get("hidden") or []), {c.lower() for c in p.get("muted") or []}
    seen, seen_t = set(), set()

    def keep(items, why, need_style=False, limit=12):
        out = []
        for m in items:
            k = norm(m["title"])
            if (m["id"] in seen or m["id"] in hidden or m["duration"] < MIN_LEN or not m["url"] or k in t["have"]
                    or (m["channel"] or "").lower() in muted):
                continue
            if any(k and (k in h or h in k) for h in t["have"] if len(h) > 12):
                continue
            if k and k in seen_t:                     # the same set re-uploaded by another channel
                continue
            seen.add(m["id"])
            seen_t.add(k)
            out.append({**m, "why": why})
            if len(out) >= limit * 2:                 # a few spare: the newest ones are kept once the dates are in
                break
        return out

    def safe(fn, *a):
        try:
            return fn(*a)
        except Exception as ex:  # noqa: BLE001
            core.log("mixes for you:", fn.__name__, a[:1], ex)
            return []

    shelves = []
    back = []
    for s in t["subs"][:4]:                          # older uploads of shows you follow that you don't have
        if s.get("url") and "youtube.com" in s["url"]:
            back += keep(safe(yt_channel, s["url"]), f"From {feed_name(s['title'])}", limit=6)
    if back:
        shelves.append({"id": "shows", "title": "More from your shows", "sub": "Mixes from channels you follow that you don't have yet", "items": back})
    names = []
    for name, _w in t["djs"][:2] + t["shows"][:3]:       # one shelf per DJ: "Noxious Deejay" and "Noxious Deejay Podcast" are one
        k = norm(name)
        if k and not any(k in o or o in k for o in map(norm, names)):
            names.append(name)
    for name in names[:3]:
        items = keep(safe(yt_search, f"{name} mix") + safe(hearthis_search, name), f"Because you play {name}")
        if len(items) >= 2:
            shelves.append({"id": "dj-" + norm(name).replace(" ", "-"), "title": f"Because you play {name}", "sub": "Their sets, and DJs like them", "items": items})
    year = time.gmtime().tm_year
    for st, _w in t["styles"][:2]:
        items = keep(safe(yt_search, f"{st} mix {year} south africa") + safe(hearthis_search, f"{st} mix"), st.title())
        if len(items) >= 3:
            shelves.append({"id": "style-" + st.replace(" ", "-"), "title": f"{st.title()} mixes", "sub": "New sets in the style you play most", "items": items})
    st = t["styles"][0][0]
    live = keep(safe(yt_search, f"{st} live set"), "Live set", limit=10)
    if len(live) >= 3:
        shelves.append({"id": "live", "title": "Live sets", "sub": f"Filmed {st} sets: great with video on", "items": live})
    ht = keep(safe(hearthis_search, f"{st} south africa"), "Free on Hearthis.at", limit=10)
    if len(ht) >= 3:
        shelves.append({"id": "hearthis", "title": "On Hearthis.at", "sub": "DJs' own uploads, free to download", "items": ht})
    fill_details([m for sh in shelves for m in sh["items"]])
    for sh in shelves:
        sh["items"] = newest_first(sh["items"])[:14]
    return [sh for sh in shelves if sh["items"]]


DETAILS = {}             # mix id -> {channel, channel_url, views, date}: looked up once, remembered
MAX_AGE_DAYS = int(os.environ.get("MIX_MAX_AGE_DAYS", "540"))   # older mixes only when there aren't enough new ones


def fill_details(items, limit=150):
    """Search results often come without a release date (and sometimes without the channel and plays):
    look those up in parallel, and remember them."""
    want = []
    for m in items:
        d = DETAILS.get(m["id"])
        if d:
            for k, v in d.items():
                if v and not m.get(k):
                    m[k] = v
        if not m.get("date") or not m.get("channel"):
            if m["source"] == "YouTube" and not d and m not in want:
                want.append(m)
    if not want or os.environ.get("UMCULO_TEST_MIXES"):
        return

    def one(m):
        if core.mixget.busy():                        # a mix is downloading: it goes first (these wait for the next build)
            return
        try:
            with core._ydl({}) as y:
                i = y.extract_info(m["url"], download=False, process=False) or {}
            d = {"channel": i.get("channel") or i.get("uploader") or "", "channel_url": i.get("channel_url") or i.get("uploader_url") or "",
                 "views": int(i.get("view_count") or 0), "date": ts_of(i)}
            DETAILS[m["id"]] = d
            for k, v in d.items():
                if v and not m.get(k):
                    m[k] = v
        except Exception as ex:  # noqa: BLE001
            core.log("mixes: no details for", m["url"], ex)
    import concurrent.futures as cf
    with cf.ThreadPoolExecutor(max_workers=2) as pool:   # gently: many at once makes YouTube ask for bot checks
        list(pool.map(one, want[:limit]))
    for m in items:                                   # the same mix can be on two shelves
        d = DETAILS.get(m["id"])
        if d:
            for k, v in d.items():
                if v and not m.get(k):
                    m[k] = v
    save_details()


def save_details():
    with LOCK:
        keep = dict(list(DETAILS.items())[-3000:])
    core._save_json("mix_details.json", keep)


def newest_first(items, min_keep=4):
    """Newest first; mixes older than MIX_MAX_AGE_DAYS go when there are enough newer ones."""
    items.sort(key=lambda m: -(m.get("date") or 0))
    cut = time.time() - MAX_AGE_DAYS * 86400
    recent = [m for m in items if not m.get("date") or m["date"] >= cut]
    return recent if len(recent) >= min_keep else items


def refresh(user_id, u):
    with LOCK:
        c = CACHE.setdefault(user_id, {"at": 0, "shelves": [], "building": False})
        if c["building"]:
            return
        c["building"] = True

    def go():
        core.users.LOCAL.user = u                    # this thread runs as the person: their library, their subscriptions
        try:
            shelves = build(user_id, u)
            with LOCK:
                CACHE[user_id].update(shelves=shelves, at=time.time())
                keep = {k: {"at": v["at"], "shelves": v["shelves"], "seen": v.get("seen", 0)} for k, v in CACHE.items() if v.get("shelves")}
            core._save_json("mixfeed_cache.json", keep)     # (4.6.2) shown at once after a restart or an update
        except Exception as ex:  # noqa: BLE001
            core.log("mixes for you failed:", ex)
        finally:
            core.users.LOCAL.user = None
            with LOCK:
                CACHE[user_id]["building"] = False
    threading.Thread(target=go, daemon=True).start()


def dl_state(m):
    """A mix being downloaded right now (Download and play): how far it has got, for its card."""
    d = core.mixget.get(m["url"]) if m.get("url") else None
    return {"progress": d.view()["progress"], "done": d.done} if d and not d.error and not d.done else None


def newest_mixes(u, n=3):
    """(4.7.0) -> the n newest mixes in this person's library, as the player's items (nd_id, title, artist, …)."""
    srv = core.server
    root = core.CONFIG["mixes"].rstrip("/") + "/"
    rows = srv.db.q(f"""SELECT id, title, artist, album, album_id, duration, created FROM song
                        WHERE substr(path, 1, ?) = ? AND duration > 600 AND {srv.lib_sql(u)}
                        ORDER BY created DESC LIMIT ?""", (len(root), root, n)) or []
    return [{"nd_id": r["id"], "title": r["title"], "artist": r["artist"], "album": r["album"], "album_id": r["album_id"],
             "duration": r["duration"], "cover": f"/api/ndcover/{r['id']}", "added": r["created"]} for r in rows]


def have_titles(u):
    """The mixes in your library and the ones the song finder has, as title keys (a quick look, every time)."""
    srv = core.server
    root = core.CONFIG["mixes"].rstrip("/") + "/"
    rows = srv.db.q(f"SELECT title FROM song WHERE substr(path, 1, ?) = ? AND {srv.lib_sql(u)}", (len(root), root)) or []
    have = {norm(r["title"]) for r in rows}
    # (4.6.2) a snapshot, not the song finder's lock: while a mix is being heard the lock can be held for seconds,
    # and the Mixes page waited on it (34 s once, so "Pick up where you left off" was missing)
    for _ in range(3):
        try:
            finds = list(core.links.FINDS.values())
            break
        except RuntimeError:                         # changed while copied: try again
            finds = []
    have |= {norm(f.get("title") or "") for f in finds if core.users.mine(f)}
    return have


def feed():
    i, u = uid(), core.users.current()
    c = CACHE.get(i)
    if not c or time.time() - c["at"] > FRESH:
        refresh(i, u)
        c = CACHE[i]
    c["seen"] = time.time()
    p = PREFS.get(i) or {}
    hidden, muted = set(p.get("hidden") or []), {x.lower() for x in p.get("muted") or []}
    have = have_titles(u)                            # downloaded since the list was made: yours now
    shelves = [{**s, "items": [{**m, "have": m.get("have") or norm(m["title"]) in have, "dl": dl_state(m)} for m in s["items"]
                               if m["id"] not in hidden and (m["channel"] or "").lower() not in muted]}
               for s in c["shelves"]]
    return {"shelves": [s for s in shelves if s["items"]], "building": c["building"], "at": c["at"],
            "later": list(reversed(p.get("later") or []))[:60]}


MIX_KEYS = ("id", "url", "title", "channel", "channel_url", "duration", "views", "thumb", "source")


def later(b):
    i = uid()
    with LOCK:
        p = PREFS.setdefault(i, {"hidden": [], "muted": []})
        lst = [m for m in p.get("later") or [] if m.get("id") != (b.get("id") or (b.get("mix") or {}).get("id"))]
        if not b.get("remove"):
            m = {k: (b.get("mix") or {}).get(k) for k in MIX_KEYS}
            check_url(m.get("url"))
            if not m.get("id"):
                raise ValueError("Which mix?")
            m["title"] = str(m.get("title") or "")[:300]
            lst.append(m)
        p["later"] = lst[-200:]
    save()
    return {"ok": True, "later": list(reversed(p["later"]))}


def subscribed_to(url):
    with core.links.LOCK:
        return any(core.users.mine(s) and url and (s.get("url") or "").rstrip("/") in (url.rstrip("/"), url.rstrip("/") + "/videos")
                   for s in core.links.SUBS.values())


def dj_page(qs):
    url = (qs.get("url") or [""])[0].strip()
    name = (qs.get("name") or [""])[0].strip()[:120]
    if not (url or name):
        raise ValueError("Which DJ or show?")
    t = taste(core.users.current())
    items = []
    if url:
        check_url(url)
        try:
            items = yt_channel(url, 60) if "youtube.com" in url else []
        except Exception as ex:  # noqa: BLE001
            core.log("DJ page:", ex)
    if len(items) < 6 and name:
        try:
            items += [m for m in yt_search(f"{name} mix", 20) if (m["channel"] or "").lower() == name.lower() or name.lower() in m["title"].lower()]
        except Exception as ex:  # noqa: BLE001
            core.log("DJ page search:", ex)
        try:
            items += [m for m in hearthis_search(name, 20) if name.lower() in (m["channel"] + " " + m["title"]).lower()]
        except Exception:  # noqa: BLE001
            pass
    seen, out = set(), []
    for m in items:
        if m["id"] in seen or m["duration"] < MIN_LEN:
            continue
        seen.add(m["id"])
        out.append({**m, "have": norm(m["title"]) in t["have"]})
    fill_details(out, 60)
    out = newest_first(out, min_keep=8)
    name = name or (out[0]["channel"] if out else "")
    similar = []
    for s in (CACHE.get(uid()) or {}).get("shelves") or []:
        for m in s["items"]:
            if m["channel"] and m["channel"].lower() != name.lower() and m["channel"] not in [x["name"] for x in similar]:
                similar.append({"name": m["channel"], "url": m.get("channel_url") or "", "thumb": m["thumb"]})
    return {"name": name, "url": url, "thumb": out[0]["thumb"] if out else "", "items": out,
            "subscribed": subscribed_to(url), "count": len(out), "similar": similar[:10]}


def dj_subscribe(b):
    if not core.users.can("download"):
        raise PermissionError("Subscribing needs download permission")
    url = check_url(b.get("url"))
    show = core.links.resolve(url)
    return core.links.subscribe_async(show, False, bool(b.get("video")))


def search(q):
    q = (q or "").strip()[:120]
    if not q:
        raise ValueError("Search for a DJ, a show or a style")
    t = taste(core.users.current())
    found, seen = [], set()
    yt = []
    try:
        yt = yt_search(q if re.search(r"\b(mix|set|session|podcast|episode)\b", q, re.I) else q + " mix", 25)
    except Exception as ex:  # noqa: BLE001
        core.log("mix search (YouTube):", ex)
    ht = []
    try:
        ht = hearthis_search(q, 20)
    except Exception as ex:  # noqa: BLE001
        core.log("mix search (Hearthis):", ex)
    for m in yt + ht:
        if m["id"] in seen or m["duration"] < MIN_LEN or not m["url"]:
            continue
        seen.add(m["id"])
        found.append({**m, "have": norm(m["title"]) in t["have"]})
    found = [m for m in found if not (m["source"] != "YouTube" and m["views"] < 50)]
    fill_details(found, 50)
    return {"items": newest_first(found, min_keep=12)[:40]}


def hide(b):
    i = uid()
    with LOCK:
        p = PREFS.setdefault(i, {"hidden": [], "muted": []})
        if b.get("id"):
            p.setdefault("hidden", []).append(str(b["id"])[:80])
            p["hidden"] = p["hidden"][-2000:]
        if b.get("channel"):
            p.setdefault("muted", []).append(str(b["channel"])[:120])
    save()
    return {"ok": True}


# --------------------------------------------------------------------------- get it
def check_url(url):
    url = (url or "").strip()
    host = urllib.parse.urlparse(url).netloc.lower()
    test = os.environ.get("UMCULO_TEST_MIXES") and host.startswith("localhost")
    if not re.match(r"^https?://", url) or not (test or any(host == h or host.endswith("." + h) for h in HOSTS)):
        raise ValueError("Mixes from YouTube, Hearthis.at, SoundCloud or Mixcloud")
    return url


def get(b):
    if not core.users.can("download"):
        raise PermissionError("Downloading needs download permission")
    show = core.links.resolve(check_url(b.get("url")))
    e = next((x for x in show["entries"] if x["id"] == show.get("focus")), None) or show["entries"][0]
    video = bool(b.get("video"))
    if video:
        core.mixget.want_saved(check_url(b.get("url")))   # the video is downloaded with its sound, and that file is kept
    out = {"show": show["id"], "subscribed": bool(show.get("subscribed"))}
    if b.get("find", True):                         # into the library first, then the song finder listens to it
        out["find"] = core.links.start_find({**show, "video": video}, e, keep=True, get=b.get("get"))
    else:
        out["request"] = core.links.get_entry(show, e, video)
    if b.get("subscribe") and show.get("subscribable") and not show.get("subscribed"):
        if show.get("channel_url"):
            channel = core.links.resolve(show["channel_url"])
            core.links.subscribe_async(channel, False, video)
        else:
            core.links.subscribe_async(show, False, video)
        out["subscribed"] = True
    return out


# --------------------------------------------------------------------------- stream it now
AUDIO_FMT = "bestaudio[ext=m4a]/bestaudio[acodec^=mp4a]/bestaudio[ext=mp3]/bestaudio/best"


def stream(h, qs, video=False):
    page = check_url((qs.get("u") or [""])[0])
    if not video and not core.video.test_file():
        # Download and play (4.2.0): one download of the mix, and the player is served from it as it comes in
        if (qs.get("dl") or [""])[0] == "1" and core.users.can("download"):
            core.mixget.start(page)
        if core.mixget.serve(h, page):
            return True
    rng = h.headers.get("Range") or ""
    if not video and rng in ("", "bytes=0-"):        # starting it (not a skip within a stream already playing from the site)
        lib = core.links.library_mix(page, (qs.get("t") or [""])[0][:300])
        can = (qs.get("can") or [""])[0]
        # it's in your library: play your copy, not the internet's, once it can start at once (a mix an iPhone can't
        # play as it is gets converted first: until then it keeps coming from the site)
        if lib.get("nd_id") and can and core.server.ready_copy(core.users.current(), lib["nd_id"], can):
            core.mixget.note(h, "your library copy (redirected)", rng, 0, time.time(), "handed over")
            q = {"can": can}
            if qs.get("k"):
                q["k"] = qs["k"][0]
            h.send_response(302)
            h.send_header("Location", f"/api/ndstream/{lib['nd_id']}?{urllib.parse.urlencode(q)}")
            h.send_header("Cache-Control", "no-store")
            h.send_header("Content-Length", "0")
            h.end_headers()
            return True
    if not video:
        core.mixget.note(h, "streamed from the site", rng, 0, time.time(), "proxying")
    if video:
        where = video_locate(page, qs)
        if where[0] == "file":                       # downloaded with the sound, or saved with the mix: from here
            return core.subsonic.serve_file(h, where[1], "video/mp4") or True
        core.video.proxy(h, page, where[2], "video/mp4")
        return True
    core.video.proxy(h, page, AUDIO_FMT, None)
    return True


def video_locate(page, qs=None):
    """-> ("file", path) or ("site", page, format): where a mix page's video comes from (4.8.2: its HLS playlist too)."""
    if core.video.test_file():
        return "file", core.video.test_file()
    d = core.mixget.get(page)
    local = d.video_path if d and d.video_ready and d.video_path and os.path.exists(d.video_path) else core.mixget.saved_video(page)
    if local:
        if d:
            d.last_read = time.time()
        return "file", local
    return "site", page, core.video.vfmt(core.video.quality(qs))


def _warm(page):
    try:
        if not os.environ.get("UMCULO_TEST_MIXES"):
            core.video.direct(page, AUDIO_FMT)
    except Exception as ex:  # noqa: BLE001
        core.log("mix warm-up:", ex)


def handle_get(h, path, qs):
    """Called from do_GET with the handler (two of these stream). -> True when handled."""
    if path == "/api/mixfeed":
        return h.send_json(feed()) or True
    if path == "/api/mixlib/newest":                # (4.7.0) the newest mixes in your library: kept on a phone by itself
        try:
            n = max(1, min(10, int((qs.get("n") or ["3"])[0])))
        except ValueError:
            n = 3
        return h.send_json({"mixes": newest_mixes(core.users.current(), n)}) or True
    if path == "/api/mixsearch":
        try:
            return h.send_json(search((qs.get("q") or [""])[0])) or True
        except ValueError as ex:
            return h.send_json({"error": str(ex)}, 400) or True
    if path == "/api/mixstream":
        return stream(h, qs)
    if path == "/api/mixhls":                      # Safari and iPhones: the mix as HLS (4.6.0, hls.py)
        return core.hls.serve(h, qs)
    if path == "/api/mixvideohls":                 # Safari and iPhones: a mix's video as HLS (4.8.2, hls.py)
        return core.hls.serve_video(h, qs)
    if path == "/api/mixdj":
        try:
            return h.send_json(dj_page(qs)) or True
        except ValueError as ex:
            return h.send_json({"error": str(ex)}, 400) or True
    if path == "/api/mixwarm":                     # get a mix's stream address ready before Play is pressed
        page = check_url((qs.get("u") or [""])[0])
        threading.Thread(target=lambda: _warm(page), daemon=True).start()
        return h.send_json({"ok": True}) or True
    if path == "/api/mixvideo":
        return stream(h, qs, True)
    return None


def handle_post(path, b):
    if path == "/api/mixfeed/refresh":
        refresh(uid(), core.users.current())
        return {"ok": True}
    if path == "/api/mixfeed/hide":
        return hide(b)
    if path == "/api/mixfeed/later":
        return later(b)
    if path == "/api/mixdj/subscribe":
        return dj_subscribe(b)
    if path == "/api/mixfeed/get":
        return get(b)
    return None


def init(umculo):
    global core
    core = umculo
    DETAILS.update(core._load_json("mix_details.json", {}) or {})
    load()
    # (4.6.2) last feed from before the restart: the page has its rows at once (it took 34 s after an update) and
    # a fresh one is built in the background as before (its "at" is old, so the first visit asks for one)
    for k, v in (core._load_json("mixfeed_cache.json", {}) or {}).items():
        if isinstance(v, dict) and isinstance(v.get("shelves"), list):
            CACHE[k] = {"at": min(float(v.get("at") or 0), time.time() - FRESH - 1), "shelves": v["shelves"], "building": False,
                        "seen": float(v.get("seen") or 0)}
    threading.Thread(target=warm_after_start, daemon=True).start()
    threading.Thread(target=keep_warm, daemon=True).start()


WARM_AFTER = 120


def warm_after_start(wait=None):
    """(4.9.0) A fresh feed for everyone who had one, built in the background after a restart or an update, so the first
    visit to Mixes has it (the nightly check's first computer visit took 36-42 s, with the saved feed and "Updating").
    -> the ids it started."""
    time.sleep(WARM_AFTER if wait is None else wait)
    if getattr(core, "video", None) and core.video.test_file():
        return []                                    # tests: no outside lookups behind their back
    started = []
    with LOCK:
        ids = [k for k, v in CACHE.items() if v.get("shelves")]
    people = {u.get("id"): u for u in list(core.users.USERS.values()) if isinstance(u, dict)}
    for user_id in ids:
        u = people.get(user_id)
        if u:
            refresh(user_id, u)
            started.append(user_id)
    return started


EVERY = 20 * 60                 # how often keep_warm looks
EARLY = 40 * 60                 # built again this long before it stops counting as fresh
IN_USE = 4 * 86400              # only for people who opened Mixes in the last days


def due(t=None):
    """-> [(id, person)] whose feed goes stale soon and who use Mixes, the stalest first."""
    t = t or time.time()
    people = {u.get("id"): u for u in list(core.users.USERS.values()) if isinstance(u, dict)}
    people.setdefault("open", getattr(core.users, "OPEN", None))         # a setup without accounts
    with LOCK:
        rows = [(v["at"], k) for k, v in CACHE.items() if v.get("shelves") and not v.get("building")
                and t - v["at"] > FRESH - EARLY and t - v.get("seen", 0) < IN_USE]
    return [(k, people[k]) for _at, k in sorted(rows) if people.get(k)]


def keep_warm():
    """(4.9.2) warm_after_start only helped for the first 6 hours after a restart: later the first computer visit still
    waited 34-45 s with the saved feed and "Updating" (#22). One feed at a time, so it never crowds the server."""
    while True:
        time.sleep(EVERY)
        try:
            if getattr(core, "video", None) and core.video.test_file():
                continue                             # tests: no outside lookups behind their back
            for user_id, u in due()[:1]:
                refresh(user_id, u)
        except Exception as ex:  # noqa: BLE001
            core.log("keeping Mixes fresh failed:", ex)
