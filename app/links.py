"""Links, podcasts, subscriptions and the song finder.

Paste a link from SoundCloud, YouTube, Mixcloud, Audiomack, Hearthis, Bandcamp, PodOmatic,
Apple Podcasts or any podcast RSS feed. Umculo can then
  * download the track, mix or episode (mixes and episodes go to MIXES_DIR/<show>/),
  * find the songs inside a mix (the published tracklist plus audio recognition),
    and fetch those songs in good quality as a playlist,
  * subscribe to the show or channel and download each new episode as it comes out.
"""
import asyncio
import email.utils
import html
import itertools
import json
import os
import re
import subprocess
import threading
import time
import traceback
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
import concurrent.futures as cf

core = None            # the umculo module, set by init()
E = os.environ.get
CFG = {
    "itunes": E("ITUNES_API", "https://itunes.apple.com").rstrip("/"),
    "podomatic_feed": E("PODOMATIC_FEED", "https://{channel}.podomatic.com/rss2.xml"),
    "sub_hours": float(E("SUBSCRIPTION_CHECK_HOURS", "6")),
    "sub_max_new": int(E("SUBSCRIPTION_MAX_NEW", "3")),
    "finder_step": int(E("FINDER_STEP_SECONDS", "60")),
    "finder_pause": float(E("FINDER_PAUSE_SECONDS", "1.5")),
    "test_shazam": E("UMCULO_TEST_SHAZAM", ""),
    "auto_find": E("AUTO_FIND_SONGS", "1") == "1",
    "auto_get": E("AUTO_GET_SONGS", "1") == "1",             # get each song from your sources the moment it's heard
    "listeners": max(1, min(16, int(E("FINDER_LISTENERS", "4")))),   # lookups at once (Shazam sets the real pace)
}
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/130.0 Safari/537.36")
ITUNES_NS = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
CONTENT_NS = "{http://purl.org/rss/1.0/modules/content/}"

SUBS, FINDS = {}, {}
LOCK = threading.Lock()
FIND_POOL = cf.ThreadPoolExecutor(max_workers=3)      # up to three mixes listened to at once
FETCH_POOL = cf.ThreadPoolExecutor(max_workers=3)     # but downloads don't wait for someone else's listening
SHOWS = {}                                            # resolved links, short-lived cache for the UI


def log(*a):
    core.log(*a)


# --------------------------------------------------------------------------- helpers
def fetch(url, timeout=40):
    data, _h = core.http("GET", url, raw=True, timeout=timeout, headers={"User-Agent": UA}, retries=1)
    return data


def strip_html(text):
    text = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</div>", "\n", text or "")
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).replace("\r", "")


def secs(value):
    """'1:02:03', '62:03', '3723' -> seconds."""
    if value in (None, ""):
        return 0
    try:
        parts = [float(p) for p in str(value).strip().split(":")]
    except ValueError:
        return 0
    total = 0
    for p in parts:
        total = total * 60 + p
    return int(total)


def iso_date(value):
    if not value:
        return ""
    if re.match(r"^\d{8}$", str(value)):                      # yt-dlp upload_date
        v = str(value)
        return f"{v[:4]}-{v[4:6]}-{v[6:]}"
    try:
        return email.utils.parsedate_to_datetime(value).strftime("%Y-%m-%d")
    except Exception:  # noqa: BLE001
        m = re.match(r"(\d{4}-\d{2}-\d{2})", str(value))
        return m.group(1) if m else ""


def entry(**kw):
    e = {"id": "", "title": "", "uploader": "", "date": "", "duration": 0, "media": "", "page": "", "description": "",
         "cover": "", "quality": "", "tier": "unknown", "chapters": []}
    e.update({k: v for k, v in kw.items() if v is not None})
    e["id"] = str(e["id"] or e["media"] or e["page"] or e["title"])
    return e


# --------------------------------------------------------------------------- RSS feeds
def parse_feed(data, feed_url):
    root = ET.fromstring(data)
    ch = root.find("channel")
    if ch is None:
        raise ValueError("That address isn't a podcast feed")
    img = ch.find(ITUNES_NS + "image")
    cover = img.get("href") if img is not None else (ch.findtext("image/url") or "")
    show = {"kind": "show", "podcast": True, "title": (ch.findtext("title") or "Podcast").strip(),
            "author": (ch.findtext(ITUNES_NS + "author") or "").strip(), "cover": cover,
            "feed": feed_url, "url": feed_url, "description": strip_html(ch.findtext("description"))[:600],
            "entries": []}
    for it in ch.findall("item"):
        enc = it.find("enclosure")
        media = enc.get("url") if enc is not None else ""
        if not media:
            continue
        im = it.find(ITUNES_NS + "image")
        desc = it.findtext(CONTENT_NS + "encoded") or it.findtext("description") or it.findtext(ITUNES_NS + "summary") or ""
        ext = media.split("?")[0].rsplit(".", 1)[-1].lower()
        show["entries"].append(entry(
            id=(it.findtext("guid") or media).strip(), title=(it.findtext("title") or "").strip(),
            date=iso_date(it.findtext("pubDate")), duration=secs(it.findtext(ITUNES_NS + "duration")),
            media=media, page=(it.findtext("link") or "").strip(), description=strip_html(desc)[:8000],
            cover=im.get("href") if im is not None else cover,
            quality=f"{ext.upper()} (podcast)" if ext in core.AUDIO else "Podcast audio"))
    return show


def load_feed(feed_url):
    return parse_feed(fetch(feed_url), feed_url)


def discover_feed(page_url):
    """Find <link rel="alternate" type="application/rss+xml"> on a web page."""
    page = fetch(page_url).decode("utf-8", "replace")
    for m in re.finditer(r"<link[^>]+>", page, re.I):
        tag = m.group(0)
        if re.search(r"rss\+xml|atom\+xml", tag, re.I):
            h = re.search(r'href=["\']([^"\']+)', tag)
            if h:
                return urllib.parse.urljoin(page_url, html.unescape(h.group(1)))
    return ""


# --------------------------------------------------------------------------- per-site resolvers
def resolve_apple(url):
    sid = re.search(r"/id(\d+)", url)
    if not sid:
        raise ValueError("Couldn't read the show number from that Apple Podcasts link")
    ep = re.search(r"[?&]i=(\d+)", url)
    res = core.http("GET", f"{CFG['itunes']}/lookup?id={sid.group(1)}&entity=podcastEpisode&limit=200",
                    timeout=30) or {}
    items = res.get("results") or []
    if not items:
        raise ValueError("Apple doesn't list that podcast")
    info = items[0]
    eps = [r for r in items[1:] if r.get("wrapperType") == "podcastEpisode" or r.get("kind") == "podcast-episode"]
    show = None
    if info.get("feedUrl"):
        try:
            show = load_feed(info["feedUrl"])
        except Exception as e:  # noqa: BLE001
            log("apple feed failed, using Apple's episode list:", e)
    if not show:                                   # Apple-only show: build from the lookup itself
        show = {"kind": "show", "podcast": True, "title": info.get("collectionName", "Podcast"),
                "author": info.get("artistName", ""), "cover": info.get("artworkUrl600", ""), "feed": "",
                "url": url, "description": "", "entries": [entry(
                    id=r.get("episodeGuid") or r.get("trackId"), title=r.get("trackName", ""),
                    date=iso_date((r.get("releaseDate") or "")[:10]), duration=int((r.get("trackTimeMillis") or 0) / 1000),
                    media=r.get("episodeUrl", ""), page=r.get("trackViewUrl", ""),
                    description=strip_html(r.get("description") or ""), cover=r.get("artworkUrl600", ""),
                    quality="Podcast audio") for r in eps if r.get("episodeUrl")]}
    show["url"] = url
    show["cover"] = show.get("cover") or info.get("artworkUrl600", "")
    if ep:
        hit = next((r for r in eps if str(r.get("trackId")) == ep.group(1)), None)
        if hit:
            guid, name, media = hit.get("episodeGuid"), hit.get("trackName", ""), hit.get("episodeUrl", "")
            focus = next((e for e in show["entries"] if (guid and e["id"] == guid) or (media and e["media"] == media)
                          or core.norm(e["title"]) == core.norm(name)), None)
            if not focus and media:
                focus = entry(id=guid or media, title=name, media=media, date=iso_date((hit.get("releaseDate") or "")[:10]),
                              duration=int((hit.get("trackTimeMillis") or 0) / 1000),
                              description=strip_html(hit.get("description") or ""), cover=show["cover"],
                              quality="Podcast audio")
                show["entries"].insert(0, focus)
            show["focus"] = focus["id"] if focus else None
    return show


def resolve_podomatic(url):
    m = (re.match(r"https?://(?:www\.)?podomatic\.com/podcasts/([^/?#]+)(?:/episodes/([^/?#]+))?", url) or
         re.match(r"https?://([^./]+)\.podomatic\.com(?:/entry/([^/?#]+))?", url))
    if not m or m.group(1) in ("www", "feeds"):
        raise ValueError("Couldn't read the show name from that PodOmatic link")
    channel, ep = m.group(1), m.group(2)
    show = load_feed(CFG["podomatic_feed"].format(channel=channel))
    show["url"] = url
    if ep:
        focus = next((e for e in show["entries"] if ep in e["page"] or ep in e["id"] or ep in e["media"]), None)
        show["focus"] = focus["id"] if focus else None
    return show


def resolve_ytdlp(url):
    with core._ydl({"extract_flat": "in_playlist"}) as y:
        info = y.extract_info(url, download=False) or {}
    if info.get("_type") in ("playlist", "multi_video") or info.get("entries") is not None:
        ents = [e for e in (info.get("entries") or []) if e]
        return {"kind": "show", "podcast": False, "title": info.get("title") or info.get("uploader") or "Channel",
                "author": info.get("uploader") or info.get("channel") or "", "cover": thumb(info),
                "feed": "", "url": info.get("webpage_url") or url, "description": "",
                "entries": [entry(id=e.get("id") or e.get("url"), title=e.get("title") or "",
                                  uploader=e.get("uploader") or e.get("channel") or e.get("artist") or "",
                                  duration=int(e.get("duration") or 0), page=e.get("url") or e.get("webpage_url") or "",
                                  date=iso_date(e.get("upload_date")), cover=thumb(e) or thumb(info),
                                  quality="Best available") for e in ents[:200]]}
    _s, label, tier, fmt, _ext = core._best_audio(info)
    e = entry(id=info.get("id"), title=info.get("title") or "", duration=int(info.get("duration") or 0),
              page=info.get("webpage_url") or url, date=iso_date(info.get("upload_date")),
              description=(info.get("description") or "")[:8000], cover=thumb(info), quality=label, tier=tier,
              chapters=[{"t": int(c.get("start_time") or 0), "title": c.get("title") or ""}
                        for c in info.get("chapters") or []])
    e["format"] = fmt
    channel = info.get("uploader_url") or info.get("channel_url") or ""
    return {"kind": "single", "podcast": False, "title": info.get("title") or "", "cover": e["cover"],
            "author": info.get("uploader") or info.get("channel") or info.get("artist") or "",
            "feed": "", "url": e["page"], "channel_url": channel, "description": "", "entries": [e], "focus": e["id"]}


def thumb(info):
    if info.get("thumbnail"):
        return info["thumbnail"]
    th = info.get("thumbnails") or []
    return (th[-1] or {}).get("url", "") if th else ""


def one_video(url):
    """A YouTube link to one video means that video, even when YouTube added a list to it (&list=RD... is its
    endless "Mix" radio, &list=PL... the playlist you were in). A whole playlist is pasted as its own
    playlist link (youtube.com/playlist?list=...)."""
    u = urllib.parse.urlparse(url)
    host = u.netloc.lower()
    if host.endswith("youtube.com") and u.path == "/watch":
        v = urllib.parse.parse_qs(u.query).get("v", [""])[0]
        if re.fullmatch(r"[\w-]{11}", v):
            return f"https://www.youtube.com/watch?v={v}"
    if host.endswith("youtu.be") and re.fullmatch(r"/[\w-]{11}", u.path):
        return f"https://www.youtube.com/watch?v={u.path[1:]}"
    return url


def resolve(url):
    url = (url or "").strip()
    if not re.match(r"^https?://", url):
        raise ValueError("Paste a full link starting with https://")
    url = one_video(url)
    host = urllib.parse.urlparse(url).netloc.lower()
    if host.endswith("podcasts.apple.com") or host.endswith("itunes.apple.com"):
        show = resolve_apple(url)
    elif host.endswith("podomatic.com"):
        show = resolve_podomatic(url)
    elif re.search(r"(\.xml|\.rss|/rss|/feed)(/|$|\?)", url, re.I) or host.startswith("feeds."):
        show = load_feed(url)
    else:
        try:
            show = resolve_ytdlp(url)
        except Exception as e:  # noqa: BLE001
            log("yt-dlp could not read link, looking for a feed:", e)
            feed = ""
            try:
                feed = discover_feed(url)
            except Exception:  # noqa: BLE001
                pass
            if not feed:
                raise ValueError("Umculo can't read that link. Try the show's page or its RSS feed.") from e
            show = load_feed(feed)
            show["url"] = url
    show["id"] = uuid.uuid4().hex[:12]
    show["subscribable"] = bool(show.get("feed") or show["kind"] == "show" or show.get("channel_url"))
    with LOCK:
        SHOWS[show["id"]] = {"at": time.time(), "show": show}
        for k in [k for k, v in SHOWS.items() if time.time() - v["at"] > 6 * 3600]:
            SHOWS.pop(k, None)
    with LOCK:
        sub = next((s for s in SUBS.values() if s["url"] in (show["url"], url) or (show.get("feed") and s.get("feed") == show["feed"])), None)
    show["subscribed"] = sub["id"] if sub else None
    return show


def get_show(show_id):
    with LOCK:
        hit = SHOWS.get(show_id)
    if not hit:
        raise ValueError("That link has expired; paste it again")
    return hit["show"]


def find_entry(show, entry_id):
    e = next((x for x in show["entries"] if x["id"] == entry_id), None)
    if not e:
        raise ValueError("Episode not found")
    return e


# --------------------------------------------------------------------------- downloading
def candidate_for(show, e, video=False):
    long = (e.get("duration") or 0) > core.CONFIG["mix_seconds"]
    folder = core.mixtidy.show_name(show["title"] if show.get("podcast") else (maker(show, e) or show["title"] or "Mixes"))
    return {"source": "link", "exact": True, "score": 0, "quality": e.get("quality") or "Best available",
            "tier": e.get("tier") or "unknown", "eta": "", "name": e["title"], "detail": maker(show, e) or show["title"],
            "duration": e.get("duration"), "podcast": bool(show.get("podcast")), "folder": folder,
            "filename": f"{e['date']} - {e['title']}" if (show.get("podcast") and e.get("date")) else "",
            "long": long, "video": bool(video), "page": e.get("page") or "", "sub_owner": show.get("sub_owner") or "",
            "ref": {"url": e.get("media") or e.get("page"), "direct": bool(e.get("media")), "format": e.get("format") or ""}}


def maker(show, e):
    """Who made this item of a playlist or channel: the channel, or the video's own channel when the list has no owner.
    YouTube's own "Mix - …" radio lists have none: a mix kept from one was filed under the list's name, as its artist and
    folder ("Mix - !Sooks Live at Spring Fiesta 2026 | Stay True Sounds" for every mix it brought in)."""
    # (a video by several channels is "Dark Horse SA and 2 more" there: the first one)
    return show.get("author") or re.sub(r"\s+and \d+ more$", "", ((e or {}).get("uploader") or "").strip())


def target_for(show, e):
    artist = show.get("author") or show["title"] if show.get("podcast") else (show.get("author") or "")
    title = e["title"]
    if not show.get("podcast") and " - " in title and not artist:
        artist, title = [x.strip() for x in title.split(" - ", 1)]
    return core.make_target(artist or maker(show, e) or show["title"], title, "", e.get("duration") or 0,
                            show["title"] if show.get("podcast") else "", e.get("cover") or show.get("cover") or "")


JUNK_TITLE = re.compile(r"[\(\[](?:official[^\)\]]*|lyrics?[^\)\]]*|audio|visuali[sz]er|hd|hq|4k|music video|"
                        r"video|clip officiel|free download|out now)[\)\]]", re.I)


def song_from_title(title, uploader=""):
    """'Kabza De Small - Track A (Official Video) [HD]' -> ('Kabza De Small', 'Track A')."""
    t = JUNK_TITLE.sub("", title or "")
    t = re.sub(r"\s*[|｜].*$", "", t)                  # "Song - Artist | Label Name"
    t = re.sub(r"\s+", " ", t).strip(" -–—")
    a, s = split_song(t)
    if not a:
        a = re.sub(r"\s*-\s*Topic$|VEVO$|\s+Official$", "", uploader or "", flags=re.I).strip()
    return a, s


def import_show(show, name=""):
    """Every item in a YouTube/SoundCloud playlist becomes a song to fetch in the best quality."""
    tracks = []
    for e in show["entries"]:
        a, t = song_from_title(e["title"], e.get("uploader") or show.get("author", ""))
        if t:
            tracks.append({"artist": a, "title": t, "duration": e.get("duration") or 0})
    if not tracks:
        raise ValueError("No songs found in that playlist")
    name = core.safe(name or show["title"])
    return core.new_job(name, "import", os.path.join(core.CONFIG["playlists"], name + ".m3u8"), tracks)


def get_all(show, video=False):
    return [get_entry(show, e, video) for e in show["entries"][:300]]


def get_entry(show, e, video=False):
    return core.start_request(target_for(show, e), candidate_for(show, e, video))


def dl_link(req):
    cand = req["candidate"]
    ref = cand["ref"]
    out = os.path.join(core.CONFIG["staging"], req["id"])
    os.makedirs(out, exist_ok=True)
    if ref.get("direct"):
        return download_file(req, ref["url"], out)
    shared = _shared_download(req, out)              # a mix from a web page: the one download the player also uses
    if shared:
        return shared
    with core._ydl() as y:
        info = y.extract_info(ref["url"], download=False)
    _s, label, tier, fmt, _ext = core._best_audio(info)
    cand.update(quality=label, tier=tier)
    ref["format"] = fmt
    if not req["target"].get("cover") and thumb(info):
        req["target"]["cover"] = thumb(info)
    return core.dl_ytdlp(req)


def _shared_download(req, out):
    """Download and play (4.2.0): a mix from a web page is downloaded once (mixget), whether it's playing or not, and
    filed from that. -> a copy to file, or "" (a song, a podcast file, a test, or the site refused: the usual download)."""
    cand, ref = req["candidate"], req["candidate"]["ref"]
    page = cand.get("page") or ref.get("url") or ""
    if not cand.get("long") or ref.get("direct") or not page.startswith("http") or core.video.test_file():
        return ""
    d = core.mixget.start(page)
    last = -1
    while True:
        core.mixget.wait_done(d, stop=lambda: req.get("cancel") or d.progress_changed(last))
        if d.done or d.error or req.get("cancel"):
            break
        last = d.view()["progress"]
        core.update(req, progress=min(last, 99), message=f"Downloading ({last}%)")
    if not d.done or req.get("cancel"):
        if d.error:
            log("download and play: the usual download instead:", d.error)
        return ""
    label, tier = core.mixget.quality(d)
    cand.update(quality=label, tier=tier)
    return core.mixget.copy_for_library(d, out)


def download_file(req, url, out):
    r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60)
    ctype = (r.headers.get("Content-Type") or "").split(";")[0]
    ext = urllib.parse.urlparse(r.geturl()).path.rsplit(".", 1)[-1].lower()
    if ext not in core.AUDIO:
        ext = {"audio/mpeg": "mp3", "audio/mp4": "m4a", "audio/x-m4a": "m4a", "audio/aac": "m4a",
               "audio/ogg": "ogg", "audio/flac": "flac", "audio/wav": "wav"}.get(ctype, "mp3")
    total = int(r.headers.get("Content-Length") or 0)
    path = os.path.join(out, f"episode.{ext}")
    done, last = 0, 0
    stop = req.get("stop")
    with open(path, "wb") as fh:
        while True:
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            fh.write(chunk)
            done += len(chunk)
            if stop and stop.is_set():
                raise core.Stopped()
            if time.time() - last > 2:
                last = time.time()
                pct = int(done * 100 / total) if total else 0
                core.update(req, progress=pct, message=f"Downloading ({pct}%)" if total else f"Downloading ({done // 1_000_000} MB)")
    r.close()
    if done < 10_000:
        raise RuntimeError("The episode file came back empty")
    return path


def after_filing(req, final):
    """Called by run_request once a link download is in the library."""
    tier, label = core.file_quality(final)
    req["candidate"].update(quality=label, tier=tier)
    c = req["candidate"]
    if c.get("page") and (c.get("long") or c.get("video") or core.within(final, core.CONFIG["mixes"])):
        core.video.record(final, c["page"], bool(c.get("video")))      # watch it later; saved now if asked
    if c.get("sub_owner"):                                              # a new mix from a show they follow
        core.notify_people.send(core.notify_people.owner_id(c["sub_owner"]), f"{c.get('name')}\nfrom {c.get('detail')}", "new_mix",
                                "New mix", core.notify_people.app_link())


# --------------------------------------------------------------------------- subscriptions
def save_subs():
    def copy():
        with LOCK:
            return json.loads(json.dumps(list(SUBS.values())))
    core._save_json("subscriptions.json", copy)


def subscribe(show, latest=False, owner=None, video=False):
    owner = owner or core.users.me_key()
    url = show.get("feed") or (show.get("channel_url") if show["kind"] == "single" else show["url"])
    with LOCK:
        for s in SUBS.values():
            if s["url"] == url and (s.get("owner") or "admin") == owner:
                if video and not s.get("video"):
                    s["video"] = True
                    save_subs()
                return s["id"]
    if show["kind"] == "single" and show.get("channel_url"):         # subscribed from one upload: follow the channel
        show = resolve_ytdlp(show["channel_url"])
        url = show["url"]
    sid = uuid.uuid4().hex[:12]
    ents = show["entries"]
    sub = {"id": sid, "title": show["title"], "author": show.get("author", ""), "cover": show.get("cover", ""),
           "url": url, "feed": show.get("feed", ""), "podcast": bool(show.get("podcast")),
           "seen": [e["id"] for e in ents[1:]] if latest else [e["id"] for e in ents],
           "created": time.time(), "last_check": time.time(), "last_new": None, "error": "", "fetched": 0, "owner": owner,
           "video": bool(video)}
    with LOCK:
        SUBS[sid] = sub
    save_subs()
    if latest and ents:
        run_sub(sub)
    return sid


PENDING = {}                   # url -> title, subscriptions being set up in the background


def subscribe_async(show, latest=False, video=False):
    """Subscribing can take a while (a whole channel has to be read): answer at once, work behind."""
    url = show.get("feed") or (show.get("channel_url") if show["kind"] == "single" else show["url"])
    owner = core.users.me_key()
    with LOCK:
        for s in SUBS.values():
            if s["url"] in (url, show.get("url")) and (s.get("owner") or "admin") == owner:
                if video and not s.get("video"):
                    s["video"] = True
                    threading.Thread(target=save_subs, daemon=True).start()
                return {"id": s["id"], "state": "done"}
        if (owner, url) in PENDING:
            return {"id": None, "state": "pending"}
        PENDING[(owner, url)] = show.get("author") or show["title"]
    url = (owner, url)

    def run():
        try:
            subscribe(show, latest, owner, video)
        except Exception as e:  # noqa: BLE001
            log("subscribe failed:", show["title"], e)
        finally:
            with LOCK:
                PENDING.pop(url, None)
    threading.Thread(target=run, daemon=True).start()
    return {"id": None, "state": "pending"}


def run_sub(sub):
    """Check a subscription in the background as the person who subscribed: their folder, their queue."""
    core.subsonic.as_person(core.users.person(sub.get("owner") or "admin"), check_sub, sub)


def check_sub(sub):
    try:
        show = load_feed(sub["feed"]) if sub.get("feed") else resolve_ytdlp(sub["url"])
        if not sub.get("feed"):
            show["kind"] = "show"
        new = [e for e in show["entries"] if e["id"] not in set(sub["seen"])]
        for e in new[:CFG["sub_max_new"]]:
            sh = {**show, "title": sub["title"], "podcast": sub["podcast"] or show.get("podcast"), "video": bool(sub.get("video")),
                  "sub_owner": sub.get("owner") or "admin"}
            long = (e.get("duration") or 0) > core.CONFIG["mix_seconds"] or sh["podcast"]
            if CFG["auto_find"] and long:
                start_find(sh, e, keep=True, auto=True, owner=sub.get("owner") or "admin")   # downloads it, lists its songs
            else:
                get_entry(sh, e, sh["video"])
            sub["fetched"] = sub.get("fetched", 0) + 1
            sub["last_new"] = time.time()
            log("subscription", sub["title"], "new:", e["title"])
        sub["seen"] = list(dict.fromkeys(sub["seen"] + [e["id"] for e in new]))[-2000:]
        sub["error"] = ""
    except Exception as e:  # noqa: BLE001
        sub["error"] = str(e)[:200]
        log("subscription check failed:", sub["title"], e)
    sub["last_check"] = time.time()
    save_subs()


def sub_loop():
    while True:
        time.sleep(300)
        with LOCK:
            due = [s for s in SUBS.values() if time.time() - s["last_check"] >= CFG["sub_hours"] * 3600]
        for s in due:
            core.subsonic.as_person(core.users.person(s.get("owner") or "admin"), check_sub, s).result()


# --------------------------------------------------------------------------- song finder
DASH = re.compile(r"\s+[-–—]\s+")
STAMP = re.compile(r"^\s*[\[(]?((?:\d{1,2}:)?\d{1,2}:\d{2})[\])]?\s*[-–—.:)|]?\s*")
NUM = re.compile(r"^\s*#?\d{1,3}\s*(?:\.+|\)|:)\s*|^\s*#?\d{1,3}\s+[-–—]\s+(?=.+\s[-–—]\s)|^\s*#?0\d\s+(?=\S)")
# "4.", "4..", "4)", "4:", "#4 - Artist - Title", "04 Artist" (not "3 Doors Down", "50 Cent", "112 - Cupid")
JUNK = re.compile(r"https?://|www\.|@|\bfollow|\bsubscribe|instagram|facebook|twitter|tiktok|\bbookings?\b|"
                  r"\bcontact\b|e-?mail|\bbadges?\b|\bperks?\b|\bmembers?(?:hip)?\b|\bjoin (?:this|my|the|our)\b|"
                  r"\blevel \d\b|\b(?:audio|video|early|exclusive) access\b|\blinks? to\b|\bdownload links?\b|patreon|"
                  r"buy me a coffee|\bdonat|\bmerch\b|copyright|disclaimer|fair use|\btip jar\b", re.I)


def split_song(text):
    text = re.sub(r"\s+", " ", text).strip(" -–—*•·")
    bare = NUM.sub("", text, count=1).strip(" -–—*•·.")
    if DASH.search(bare):                          # a track number in front ("4..Artist - Title"): drop it
        text = bare
    parts = DASH.split(text, maxsplit=1)
    if len(parts) == 2 and parts[0] and parts[1]:
        return parts[0].strip(), parts[1].strip()
    return "", text


def parse_tracklist(text, chapters=None):
    """Published tracklist from a description (and YouTube chapters) -> [{t, artist, title}]."""
    out = []
    for c in chapters or []:
        a, t = split_song(c["title"])
        if a and t:
            out.append({"t": c["t"], "artist": a, "title": t})
    if len(out) >= 2:
        return out
    out = []
    lines = strip_html(text).splitlines()
    nums = [int(m.group(1)) for m in (re.match(r"^\s*#?(\d{1,3})\s+\S", x) for x in lines) if m]
    numbered = len(nums) >= 3 and {1, 2, 3} <= set(nums)          # a numbered list: "1 Artist - Title" ...
    for line in lines:
        line = line.strip()
        if numbered:
            line = re.sub(r"^#?\d{1,3}\s+(?=\S)", "", line)
        if not line or len(line) > 140 or JUNK.search(line):
            continue
        t = None
        m = STAMP.match(line)
        if m:
            t = secs(m.group(1))
            line = line[m.end():]
        else:
            line = NUM.sub("", line, count=1)
        a, title = split_song(line)
        if a and title and len(a) < 80:
            out.append({"t": t, "artist": a, "title": title})
    return out if len(out) >= 2 else []


# How far a match may be sped up or pitched (Shazam reports it as the match's skew). DJs move songs 1-6% to match
# tempos; 0.01 threw away 10 of 18 right answers in a real mix. Wrong answers mostly carry a far bigger skew.
MAX_SKEW = 0.08


def recognizer():
    """-> function(wav_bytes, offset) -> (artist, title) or None"""
    if CFG["test_shazam"]:
        table = json.load(open(CFG["test_shazam"]))
        return lambda _b, off: next(((r[2], r[3]) for r in table if r[0] <= off < r[1]), None)
    try:
        from shazamio import Shazam
    except ImportError:
        return None
    loop = asyncio.new_event_loop()
    client = None
    try:                                             # no silent retries when Shazam says "too many": we pace ourselves
        from shazamio.client import HTTPClient
        from aiohttp_retry import ExponentialRetry
        client = HTTPClient(retry_options=ExponentialRetry(attempts=2, statuses={500, 502, 503, 504}))
        shz = loop.run_until_complete(_make_shazam(Shazam, http_client=client))
    except (ImportError, TypeError):
        client = None
        shz = loop.run_until_complete(_make_shazam(Shazam))

    def rec(wav, _off):
        try:
            res = loop.run_until_complete(asyncio.wait_for(shz.recognize(wav, max_skew=MAX_SKEW), 25))
        except Exception as ex:  # noqa: BLE001
            if "ratelimit" in type(ex).__name__.lower() or "429" in str(ex):
                raise Throttled() from ex
            raise
        tr = res.get("track") or {}
        if tr.get("title") and tr.get("subtitle"):
            return tr["subtitle"], tr["title"]
        return None

    def close():
        loop.run_until_complete(shz.close())
        if client is not None:
            loop.run_until_complete(client.close())
        loop.close()
    rec.close = close
    return rec


async def _make_shazam(cls, **kw):
    return cls(**kw)


def segment(path, offset, headers=None, tmpdir=None):
    """12 seconds of the mix as a small WAV file (a real file: Shazam's reader needs the WAV sizes filled in).
    path is a file, or the mix's stream address (only those 12 seconds are fetched)."""
    remote = path.startswith("http")
    tmp = os.path.join(tmpdir or core.CONFIG["staging"], f"seg-{uuid.uuid4().hex[:8]}-{offset}.wav") if remote else f"{path}.{offset}.wav"
    pre = []
    if remote:
        pre = ["-reconnect", "1", "-reconnect_streamed", "1", "-rw_timeout", "20000000"]
        if headers:
            pre += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in headers.items())]
    try:
        try:
            p = subprocess.run(["ffmpeg", "-v", "error", "-y", *pre, "-ss", str(offset), "-t", "12", "-i", path, "-ac", "1",
                                "-ar", "16000", tmp], capture_output=True, timeout=20 if remote else 60)
        except subprocess.TimeoutExpired:
            return b""
        if p.returncode != 0:
            return b""
        with open(tmp, "rb") as fh:
            data = fh.read()
        return data if len(data) > 4000 else b""       # a header and no sound: nothing to listen to
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def moved_files(moved):
    """Tidy mixes moved some files: point the song finder's results at their new place."""
    if not moved:
        return
    with LOCK:
        for f in FINDS.values():
            if f.get("file") in moved:
                f["file"] = moved[f["file"]]
    save_finds()


def save_finds():
    # Copy under LOCK: running finds keep changing their entries (bits heard, progress) while the file is written.
    try:
        with LOCK:
            data = json.loads(json.dumps(list(FINDS.values())[-100:]))
    except (RuntimeError, ValueError) as ex:   # changed by a thread that doesn't hold LOCK; the next save catches up
        log("could not save finder.json", ex)
        return
    core._save_json("finder.json", data)


def start_find(show, e, keep=False, auto=False, owner=None, get=None):
    owner = owner or core.users.me_key()
    with LOCK:                                     # the same episode only once (tapped twice, or a subscription)
        for f in FINDS.values():
            if f["state"] != "failed" and f["show"] == show["title"] and (f.get("owner") or "admin") == owner and \
                    ((f.get("entry") or {}).get("id") == e.get("id") or f["title"] == e["title"]):
                if keep and not f.get("keep"):
                    f["keep"] = True
                if get and not f.get("get"):              # asked again, this time to get the songs
                    f["get"] = True
                    if f.get("tracks"):
                        threading.Thread(target=want_songs, args=(f, list(f["tracks"])), daemon=True).start()
                return f["id"]
    fid = uuid.uuid4().hex[:12]
    f = {"id": fid, "title": e["title"], "show": show["title"], "video": bool(show.get("video")), "cover": e.get("cover") or show.get("cover", ""),
         "duration": e.get("duration") or 0, "state": "queued", "progress": 0, "message": "Waiting its turn",
         "tracks": [], "created": time.time(), "keep": keep, "auto": auto, "show_data": {k: show.get(k) for k in
         ("kind", "podcast", "title", "author", "cover", "feed", "url")}, "entry": e, "owner": owner,
         "get": (CFG["auto_get"] and not auto) if get is None else bool(get)}
    if keep:                                       # (4.5.6) its download is queued from now: playing it meanwhile mustn't
        f["fetching"] = True                       # start a second one (it waited for a free slot, then ran as well)
    with LOCK:
        FINDS[fid] = f
    save_finds()
    if keep:                                       # keeping it: download and file it now, listen when it's its turn
        FETCH_POOL.submit(fetch_then_find, f)
    else:
        FIND_POOL.submit(run_find, f)
    return fid


def fetch_then_find(f):
    """Download the mix (once: the player plays that same download), then listen to it for its songs."""
    if stream_source(f):
        f["fetching"] = True
        if not core.video.test_file():
            core.mixget.start(stream_source(f))      # before the song finder looks, so it listens to this download
        fset(f, state="downloading", message="Downloading the mix · it plays as it comes in")
        FIND_POOL.submit(run_find, f)
    try:
        fetch_mix(f)
    except Exception as ex:  # noqa: BLE001
        if not f.get("cancel"):
            log("mix download failed:", traceback.format_exc())
            f["fetch_failed"] = str(ex)[:200]
            if f.get("state") not in ("listening", "done"):
                fset(f, state="failed", message=str(ex)[:200])
        return
    finally:
        f["fetching"] = False
    if not f.get("cancel") and not f.get("listening_started"):
        fset(f, state="queued", message="In your library: waiting to listen for the songs")
        FIND_POOL.submit(run_find, f)


def stream_source(f):
    """The mix's web page, when its audio can be read straight from the internet."""
    page = (f.get("entry") or {}).get("page") or ""
    if not page.startswith("http"):
        return ""
    return page if not CFG["test_shazam"] or os.environ.get("UMCULO_TEST_STREAMFIND") else ""


def _bg_fetch(f):
    try:
        fetch_mix(f)
    except Exception as ex:  # noqa: BLE001
        log("mix download failed:", ex)
        f["fetch_failed"] = str(ex)[:200]
    finally:
        f["fetching"] = False



def make_req(f):
    e, show = f["entry"], f["show_data"]
    who = core.users.person(f.get("owner") or "admin")
    return {"id": "f" + uuid.uuid4().hex[:11], "target": target_for(show, e), "candidate": candidate_for(show, e),
            "stop": threading.Event(), "user": None if not who or core.users.is_admin(who) else who["id"]}


def fetch_mix(f, req=None):
    """Download a mix you're keeping and put it in the library, so it plays from there."""
    e = f["entry"]
    own = req is None
    req = req or make_req(f)
    RUNNING_REQ[f["id"]] = req
    try:
        busy = lambda: f.get("state") in ("listening", "done")      # the listening has its own news to show
        if not busy():
            fset(f, state="downloading", message="Downloading the mix")
        path = _from_download(f, req) or dl_link(req)
        final = core.file_into_library(path, req)
        core.request_scan()
        f["file"] = final
        f["made_file"] = req.get("placed") == final    # (4.6.2) this run downloaded it: its owner may delete it
        if e.get("page"):
            core.video.record(final, e["page"], bool(f.get("video")))
        f["local"] = final                           # from here on it's the library's copy: never deleted
        if not busy():
            fset(f, message="In your library")
        else:
            save_finds()
        return final
    finally:
        if own:
            RUNNING_REQ.pop(f["id"], None)
            import shutil
            shutil.rmtree(os.path.join(core.CONFIG["staging"], req["id"]), ignore_errors=True)


def _from_download(f, req):
    """Download and play (4.2.0): the mix's one download, shared with the player. -> a copy to file, or "" (then the
    usual download is used: a podcast, a test, or the site refused)."""
    page = stream_source(f)
    if not page or core.video.test_file() or (req["candidate"].get("ref") or {}).get("direct"):
        return ""
    d = core.mixget.start(page)
    last = -1
    while True:
        core.mixget.wait_done(d, stop=lambda: f.get("cancel") or d.progress_changed(last))
        if d.done or d.error or f.get("cancel"):
            break
        last = d.view()["progress"]
        if f.get("state") not in ("listening", "done"):
            fset(f, state="downloading", progress=min(last, 99), message=f"Downloading the mix ({last}%) · it plays as it comes in")
    if not d.done or f.get("cancel"):
        if d.error:
            log("download and play: falling back to the usual download:", d.error)
        return ""
    label, tier = core.mixget.quality(d)
    req["candidate"].update(quality=label, tier=tier)
    return core.mixget.copy_for_library(d, os.path.join(core.CONFIG["staging"], req["id"]))


def page_tracklist(page):
    """The description and chapters of the page a mix came from (its tracklist is often there)."""
    if not page or not page.startswith("http"):
        return "", []
    try:
        with core._ydl({}) as y:
            info = y.extract_info(page, download=False) or {}
    except Exception as ex:  # noqa: BLE001
        log("couldn't read the mix's page:", ex)
        return "", []
    return info.get("description") or "", [{"t": int(c.get("start_time") or 0), "title": c.get("title") or ""}
                                           for c in info.get("chapters") or []]


def start_local_find(path, title, show, duration, cover="", page="", get=None, again=False):
    """The song finder on a mix that's already in your library: chapters for the player.
    again=True listens to it once more (the finder got better, or found little); the earlier result stays until the new
    one is done, then the two are merged."""
    owner = core.users.me_key()
    replaces = []
    with LOCK:
        mine_here = [f for f in FINDS.values() if f.get("file") == path and (f.get("owner") or "admin") == owner]
        busy = next((f for f in mine_here if f["state"] in ("queued", "downloading", "listening")), None)
        if again and busy:
            return busy["id"]                        # already listening to it
        if again:
            replaces = [f["id"] for f in mine_here]
            get = any(f.get("get") for f in mine_here) if get is None else get
            cover = cover or next((f.get("cover") for f in mine_here if f.get("cover")), "")
            page = page or next(((f.get("entry") or {}).get("page") for f in mine_here if (f.get("entry") or {}).get("page")), "")
        for f in ([] if again else FINDS.values()):
            if f.get("file") == path and f["state"] != "failed" and (f.get("owner") or "admin") == owner \
                    and not (f["state"] == "done" and not f.get("tracks")):      # found nothing last time: try again
                if get and not f.get("get"):
                    f["get"] = True
                    threading.Thread(target=want_songs, args=(f, list(f.get("tracks") or [])), daemon=True).start()
                return f["id"]
    fid = uuid.uuid4().hex[:12]
    e = {"id": "local-" + fid, "title": title, "duration": duration, "description": "", "chapters": [], "page": page or "",
         "page_pending": bool(page)}                 # its page's tracklist is read when the listening starts (no waiting here)
    f = {"id": fid, "title": title, "show": show, "cover": cover, "duration": duration, "state": "queued", "progress": 0,
         "message": "Waiting its turn", "tracks": [], "created": time.time(), "keep": False, "auto": False, "local": path,
         "file": path, "show_data": {"kind": "single", "podcast": False, "title": show, "author": show, "cover": cover,
                                     "feed": "", "url": ""}, "entry": e, "owner": owner,
         "get": CFG["auto_get"] if get is None else bool(get), "replaces": replaces}
    with LOCK:
        FINDS[fid] = f
    save_finds()
    FIND_POOL.submit(run_find, f)
    return fid


def find_for_file(path):
    """The song finder's result for this file (yours), newest first."""
    with LOCK:
        hits = [f for f in FINDS.values() if f.get("file") == path and core.users.mine(f)]
    return max(hits, key=lambda f: (f["state"] == "done", f["created"]), default=None)


def fset(f, **kw):
    with LOCK:
        f.update(kw)
    save_finds()


RUNNING_REQ = {}                    # find id -> its download, so Stop can reach it


class Stopped(Exception):
    pass


def stop_find(fid):
    """Stop a song finder run (queued, downloading or listening) and forget it."""
    with LOCK:
        f = FINDS.pop(fid, None)
    if f:
        f["cancel"] = True
        r = RUNNING_REQ.get(fid)
        if r:
            r["cancel"] = True
            if r.get("stop") is not None:
                r["stop"].set()
        log("song finder stopped:", f["title"])
    save_finds()
    return bool(f)


def find_again(f):
    """Listen to a mix once more (it's in your library): the earlier songs stay until the new run is done."""
    if not core.users.can("download") and not core.users.is_admin():
        raise PermissionError("The song finder needs download permission")
    path = f.get("file") or f.get("local")
    if not path or not os.path.exists(path):
        if can_again(f):                           # heard from the web before: listen from there again
            return again_from_page(f)
        raise ValueError("This mix isn't in your library any more; download it again first")
    return start_local_find(path, f["title"], f.get("show") or "", int(f.get("duration") or 0), f.get("cover") or "",
                            (f.get("entry") or {}).get("page") or "", f.get("get"), again=True)


def can_again(f):
    """Can the song finder listen to this mix once more: its copy in your library, or the web page it came from."""
    path = f.get("file") or f.get("local")
    return bool(path and os.path.exists(path)) or ((f.get("entry") or {}).get("page") or "").startswith("http")


def again_from_page(f):
    """Find the songs again in a mix that was heard straight from the web (it's not in your library)."""
    with LOCK:
        busy = next((x for x in FINDS.values() if f["id"] in (x.get("replaces") or [])
                     and x["state"] in ("queued", "downloading", "listening")), None)
        if busy:
            return busy["id"]                        # already listening to it
    e = dict(f.get("entry") or {})                   # its tracklist (read the first time) comes along
    fid = uuid.uuid4().hex[:12]
    n = {"id": fid, "title": f["title"], "show": f.get("show") or "", "video": bool(f.get("video")), "cover": f.get("cover") or "",
         "duration": f.get("duration") or 0, "state": "queued", "progress": 0, "message": "Waiting its turn", "tracks": [],
         "created": time.time(), "keep": False, "auto": False, "show_data": dict(f.get("show_data") or {"kind": "single",
         "podcast": False, "title": f.get("show") or "", "author": f.get("show") or "", "cover": f.get("cover") or "",
         "feed": "", "url": ""}), "entry": e, "owner": f.get("owner") or core.users.me_key(), "get": bool(f.get("get")),
         "replaces": [f["id"]]}
    with LOCK:
        FINDS[fid] = n
    save_finds()
    FIND_POOL.submit(run_find, n)
    return fid


def few(f):
    """Found suspiciously little: fewer than one song per 10 minutes of mix (or none)."""
    n = len(f.get("tracks") or [])
    return n == 0 or n < (f.get("duration") or 0) / 600


def again_few():
    """Find the songs again in every mix of yours that found few (most were listened to before the finder got better)."""
    with LOCK:
        todo = [f for f in FINDS.values() if core.users.mine(f) and f.get("state") == "done" and few(f) and can_again(f)]
    files, started = set(), 0
    for f in sorted(todo, key=lambda f: -f.get("created", 0)):
        p = f.get("file") or f.get("local") or (f.get("entry") or {}).get("page")
        if p in files:
            continue
        files.add(p)
        find_again(f)
        started += 1
    return {"started": started}


def library_mix(url, title):
    """Your library's copy of this mix (found by the song finder's record, else by its title) -> {nd_id, file, find}."""
    key = mix_key(url)
    want = core.mixfeed.norm(title) if title else ""
    with LOCK:
        finds = [f for f in FINDS.values() if core.users.mine(f) and key and mix_key((f.get("entry") or {}).get("page")) == key]
        if not finds and want:                       # a podcast episode: its page isn't the feed's address
            finds = [f for f in FINDS.values() if core.users.mine(f) and core.mixfeed.norm(f.get("title")) == want]
    busy = next((f for f in finds if f["state"] in ("queued", "downloading", "listening")), None)
    done = max((f for f in finds if f["state"] == "done"), key=lambda f: f.get("created", 0), default=None)
    f = busy or done or (max(finds, key=lambda f: f.get("created", 0)) if finds else None)
    path = next((x.get("file") for x in [busy, done] if x and x.get("file") and os.path.exists(x["file"])), "")
    srv, u = core.server, core.users.current()
    row = None
    if path:
        row = srv.db.q(f"SELECT id, path FROM song WHERE path=? AND {srv.lib_sql(u)}", (path,), one=True)
    elif want:
        for r in srv.db.q(f"SELECT id, path, title FROM song WHERE duration >= ? AND {srv.lib_sql(u)}", (core.CONFIG["mix_seconds"],)) or []:
            if core.mixfeed.norm(r["title"]) == want and core.within(r["path"], core.CONFIG["mixes"]):
                row = r
                break
    if row and not f:
        f = find_for_file(row["path"])
    return {"nd_id": row["id"] if row else "", "file": bool(row), "find": view_find(f) if f else None,
            "can_delete": bool(row) and core.users.can("delete")}


def mix_key(u):
    """A mix's address as one key: a YouTube video's id, or the address without its query."""
    u = u or ""
    m = re.search(r"(?:[?&]v=|youtu\.be/)([\w-]{11})", u)
    return m.group(1) if m else re.sub(r"[?#].*", "", u).rstrip("/").lower()


def cancel_gets(f):
    """(4.6.2) Deleting a mix stops the songs it was still getting ("Get the songs too"); songs already got stay. The iPhone
    test deleted a mix 2 minutes in and its job went on searching for 5 songs."""
    job = core.JOBS.get((f or {}).get("get_job") or "")
    if job and not job.get("cancel") and core.job_summary_running(job):
        job["cancel"] = True
        core.save_jobs()
        log(f"song finder: stopped getting the songs of {f.get('title')}")


def delete_library_mix(b):
    """Delete a mix from your library (and its video, and its song finder runs). Only files in the mixes folder."""
    if not core.users.can("delete"):
        raise PermissionError("Deleting needs delete permission")
    srv = core.server
    r = srv.db.q(f"SELECT id, path FROM song WHERE id=? AND {srv.lib_sql(core.users.current())}", (str(b.get("nd_id") or ""),), one=True)
    if not r:
        raise LookupError("That mix isn't in your library")
    path = r["path"]
    if not core.within(path, core.CONFIG["mixes"]):
        raise PermissionError("Only mixes can be deleted here")
    if not any(core.within(path, root) for root in core.users.roots_for(core.users.current())):
        raise PermissionError("Only your own music can be deleted")       # separate libraries: a shared mix isn't yours
    with LOCK:
        runs = [f for f in FINDS.values() if f.get("file") == path and core.users.mine(f)]
        pages = {(f.get("entry") or {}).get("page") for f in FINDS.values() if f.get("file") == path}
    pages.add((core.video.SRC.get(path) or {}).get("page"))
    for f in runs:
        stop_find(f["id"])
        cancel_gets(f)                               # (4.10.1) stop_find forgets the run: asked again, there was nothing to stop
    for page in pages - {None, ""}:
        core.mixget.forget(page)                     # and its download (Download and play)
    gone = 0
    for q in (path, core.video.sidecar(path)):
        if os.path.isfile(q):
            try:
                os.remove(q)
                gone += 1
            except OSError as ex:
                log("couldn't delete", q, ex)
    log(f"mix deleted: {os.path.basename(path)}")
    core.nd_scan()
    return {"ok": True, "deleted": gone}


def delete_find(fid):
    """Stop it, and remove the mix it downloaded (and its video). Only files in the mixes folder, in your own music
    (4.5.6: a family member's run on the admin's mix deleted the admin's mix), and no file another person's run uses."""
    f = FINDS.get(fid) or {}
    files = {p for p in (f.get("local"), f.get("file")) if p}
    roots = core.users.roots_for(core.users.current())
    with LOCK:                                   # (4.5.6) a file someone else's run uses isn't this run's to delete
        others = {p for g in FINDS.values() if g is not f and (g.get("owner") or "admin") != (f.get("owner") or "admin")
                  for p in (g.get("local"), g.get("file")) if p}
    stop_find(fid)
    cancel_gets(f)
    core.mixget.forget((f.get("entry") or {}).get("page"))     # its download too (Download and play)
    gone = 0
    # (4.6.2) a mix this run downloaded itself is its owner's to delete, though mixes are kept in the shared mixes folder
    # (a family member in a separate household couldn't delete their own). One already on the server stays protected.
    mine = f.get("made_file") and (f.get("owner") or "admin") == core.users.me_key()
    for p in files:
        if p in others or not (mine or any(core.within(p, r) for r in roots)):
            log(f"song finder run deleted, its mix kept (not yours): {os.path.basename(p)}")
            continue
        for q in (p, core.video.sidecar(p)):
            if q and os.path.isfile(q) and core.within(q, core.CONFIG["mixes"]):
                try:
                    os.remove(q)
                    gone += 1
                except OSError as ex:
                    log("couldn't delete", q, ex)
    if gone:
        log(f"mix deleted: {f.get('title')} ({core.plural(gone, 'file')})")
        core.nd_scan()                                # the library forgets it
    return {"ok": True, "deleted": gone}


GET_LOCK = threading.Lock()


def want_songs(f, songs):
    """Songs heard in (or listed for) a mix that you don't have: into the mix's playlist and off to your sources now."""
    who = core.users.person(f.get("owner") or "admin")
    before = getattr(core.users.LOCAL, "user", None)
    core.users.LOCAL.user = who
    try:
        new = []
        with GET_LOCK:
            asked = f.setdefault("asked", [])
            for t in songs:
                a, title = clean_artist(t.get("artist", "")), t.get("title", "")
                if not a or not title:
                    continue
                keys = {core.song_key(a, title), "t:" + title_key(title)}
                if keys & set(asked):
                    continue
                asked.extend(keys)
                new.append({"artist": a, "title": title, "duration": 0})
        new = [t for t in new if not owned(t["artist"], t["title"], f.get("owner"))]
        if not new:
            return
        with GET_LOCK:
            job = core.JOBS.get(f.get("get_job") or "")
            if job:
                core.add_tracks(job, new)
            else:
                name = core.safe(f["title"])
                jid = core.new_job(name, "import", os.path.join(core.CONFIG["playlists"], name + ".m3u8"), new)
                f["get_job"] = jid
                j = core.JOBS.get(jid)
                if j:                                      # you're listening to this mix now: these go first, and fast
                    j.update(priority=20, fast=True)
        log(f"song finder: getting {core.plural(len(new), 'song')} from {f['title']}")
        save_finds()
    except Exception as ex:  # noqa: BLE001
        log("song finder: couldn't start getting the songs:", ex)
    finally:
        core.users.LOCAL.user = before


def unnumber(job):
    """Songs queued before 3.3.1 from a numbered tracklist ("1 Daev Martian"): drop the numbers, try again now."""
    ts = job.get("tracks") or []
    nums = [t for t in ts if re.match(r"^\d{1,3}\s+\S", t.get("artist", ""))]
    if len(nums) < 3:
        return 0
    for t in nums:
        t["artist"] = re.sub(r"^\d{1,3}\s+", "", t["artist"])
        if t.get("state") in ("not_found", "failed"):
            t.update(state="pending", message="Trying again", silent_retry=False, retry_at=0)
            core.BATCH.submit(core.process_track, job, t)
    core.save_jobs()
    return len(nums)


def name_fallback(f, tracks):
    """Songs the tracklist asked for under the DJ's naming ("!Sooks X Dwson - BTH") that your sources didn't find:
    ask again under the recognised name ("Sooks & Dwson - Before The Hunt"). Songs heard twice that weren't asked for
    while listening (not on the tracklist) go now too."""
    got = get_states(f)
    want = []
    for t in tracks:
        if t.get("from") == "both" and t.get("listed_as"):
            la, lt = t["listed_as"].split(" - ", 1)
            if got.get(core.song_key(clean_artist(la), lt)) in ("not_found", "failed", "missing"):
                want.append(t)
        elif t.get("from") == "heard" and (t.get("hits") or 0) >= 2:
            want.append(t)
    if want:
        want_songs(f, want)


def get_states(f):
    """song key -> where getting it has got to (searching, downloading, done, missing)."""
    job = core.JOBS.get(f.get("get_job") or "")
    if not job:
        return {}
    out = {}
    for t in list(job["tracks"]):
        st = t.get("state", "")
        out[core.song_key(t["artist"], t["title"])] = "done" if st in ("done", "ok", "kept", "have") or t.get("new_file") else st
        out["t:" + title_key(t["title"])] = out[core.song_key(t["artist"], t["title"])]
    return out


def first_pass(dur, step):
    """One bit every 3 minutes across the whole mix: about 20 for an hour, which Shazam answers at once."""
    return list(range(min(30, max(dur - 12, 0)), max(dur - 12, 1), max(step * 3, 120)))


def same(x, y):
    return bool(x and y and core.song_key(*x) == core.song_key(*y))


def refine(res, step, dur, rnd):
    """Where to listen next. Round 1: one bit a minute across the mix, except where the bits on both sides are the
    same song (it plays right through). Round 2: halfway between neighbours that aren't the same song (a change of
    song, or a bit Shazam didn't catch: a blend, a DJ effect, a voice over the top).
    Measured on a real hour-long mix against a bit every 30 s: this finds 31 of 34 songs in 78 bits; one bit a minute
    found 27, and the first pass with only the in-betweens 20."""
    end = max(dur - 12, 1)
    if rnd == 1:
        out = []
        for g in range(min(30, end), end, step):
            if g in res:
                continue
            lo = max((o for o in res if o < g), default=None)
            hi = min((o for o in res if o > g), default=None)
            if lo is not None and hi is not None and hi - lo <= 4 * step and same(res[lo], res[hi]):
                continue
            out.append(g)
        return out
    if rnd == 2:
        half, offs, out = step // 2, sorted(res), []
        for a, b in zip(offs, offs[1:]):
            if b - a >= step and (a + half) not in res and not same(res[a], res[b]):
                out.append(a + half)
        if offs and res[offs[-1]] is None and offs[-1] + half < end:
            out.append(offs[-1] + half)
        return out
    return []


class Throttled(Exception):
    pass


class Pacer:
    """Shazam limits each server (a burst of about 20, then a few a minute). Every song finder waits its turn here,
    instead of the library's silent minute-long retries."""

    def __init__(self):
        self.lock, self.until, self.strikes = threading.Lock(), 0.0, 0

    def wait(self, f=None):
        while True:
            with self.lock:
                w = self.until - time.time()
            if w <= 0 or (f and f.get("cancel")):
                return
            time.sleep(min(w, 2))

    def limited(self):
        """Turned away: wait longer each time (10 s, 20 s, 40 s, 80 s, then 2 min). Asking every 20 s while Shazam
        holds a longer pause on the server only kept that pause going (1-2 bits a minute after hours of four mixes)."""
        with self.lock:
            self.strikes += 1
            self.until = max(self.until, time.time() + min(120, 5 * 2 ** min(self.strikes, 5)))

    def ok(self):
        with self.lock:
            self.strikes = 0


PACER = Pacer()


class Gate:
    """One line to Shazam for every song finder: at most SLOTS lookups at once, the best waiting one next:
    the mix you're playing, then every mix's first pass (one bit every few minutes), then the rest.
    Before 3.9.10 each mix's listeners queued on their own: when Shazam's pause ended they all asked at once,
    were all turned away, and the pause grew; with several mixes at once almost nothing got through."""
    SLOTS = 1                                        # two at once were turned away together

    def __init__(self):
        self.cv, self.busy, self.waiting, self.seq = threading.Condition(), 0, [], itertools.count()

    @staticmethod
    def rank(w):
        return (0 if watched(w["f"]) else 1, w["round"](), w["seq"])     # the earliest pass of any mix first

    def acquire(self, f, rnd=lambda: 0):
        w = {"f": f, "round": rnd, "seq": next(self.seq)}
        with self.cv:
            self.waiting.append(w)
            try:
                while not f.get("cancel"):
                    gap = PACER.until - time.time()
                    if gap <= 0 and self.busy < self.SLOTS and min(self.waiting, key=self.rank) is w:
                        self.busy += 1
                        return True
                    self.cv.wait(timeout=min(max(gap, 0.2), 2) if gap > 0 else 2)
                return False
            finally:
                self.waiting.remove(w)
                self.cv.notify_all()

    def release(self):
        with self.cv:
            self.busy -= 1
            self.cv.notify_all()


GATE = Gate()


def watched(f):
    """Someone is playing this mix now (the player asks about it every few seconds)."""
    return time.time() - f.get("watched", 0) < 30


def watch(f):
    """The player is on this mix: its songs come first. Waiting its turn behind other mixes, it starts now."""
    f["watched"] = time.time()
    with LOCK:
        start = f.get("state") == "queued" and not f.get("listening_started") and not f.get("cancel")
        if start:
            f["listening_started"] = True
    if start:
        log("song finder: you're playing", f.get("title"), "- listening to it first")
        threading.Thread(target=run_find, args=(f, True), daemon=True).start()


def run_find(f, started=False):
    e, show = f["entry"], f["show_data"]
    if f.get("cancel"):
        return
    with LOCK:
        if f.get("listening_started") and not started:
            return                                   # already going (started first, as the mix you're playing)
        f["listening_started"] = True
    req = make_req(f)
    RUNNING_REQ[f["id"]] = req
    path = ""
    rec = None
    try:
        if e.pop("page_pending", False):
            e["description"], e["chapters"] = page_tracklist(e.get("page"))
        listed = parse_tracklist(e.get("description", ""), e.get("chapters"))
        fset(f, state="downloading", message="Getting the mix ready to listen to",
             tracks=[{**t, "from": "tracklist", "hits": 0} for t in listed])
        src, hdrs, page = "", None, stream_source(f)
        if page and f.get("keep") and not f.get("local") and not f.get("fetching"):   # back after a restart: download alongside
            f["fetching"] = True
            FETCH_POOL.submit(_bg_fetch, f)
        if f.get("local"):
            src = f["local"]
        elif page and core.mixget.get(page) and not core.mixget.get(page).error:
            pass                                     # it's being downloaded (Download and play): listen to that, no second stream
        elif page:
            try:                                     # straight from the internet: only the bits listened to are fetched
                src, hdrs, _ct = core.video.direct(page, core.mixfeed.AUDIO_FMT) if not os.environ.get("UMCULO_TEST_STREAMFIND") \
                    else (page, None, "")
            except Exception as ex:  # noqa: BLE001
                log("song finder: couldn't read the stream, downloading instead:", ex)
        if not src:
            if f.get("keep") and not f.get("fetching"):     # keeping it (a find from before a restart): into the library first
                fetch_mix(f, req)
            while f.get("fetching") and not f.get("local") and not f.get("cancel"):
                time.sleep(2)
            path = f["local"] if f.get("local") else dl_link(req)     # a mix in the library: just listen to it
            src = path
        dur = (core.audio_duration(src) if not src.startswith("http") else 0) or e.get("duration") or 0
        heard, rec_error = [], ""
        rec0 = recognizer()
        if rec0 and dur:
            if hasattr(rec0, "close"):
                rec0.close()
            step = max(CFG["finder_step"], 15)
            res, local = {}, threading.local()
            made, lock = [], threading.Lock()
            state = {"n": 0, "fails": 0, "empty": 0, "secs": 0.0, "stop": False, "limited": 0, "round": 0}
            tmpdir = os.path.join(core.CONFIG["staging"], req["id"])
            os.makedirs(tmpdir, exist_ok=True)
            first = first_pass(dur, step)
            cap = int(dur // max(step // 2, 1)) + 4      # never more than a bit every half step
            saved = f.get("bits") if f.get("bits_of") == [src if not src.startswith("http") else e.get("page") or src, dur] else None
            if saved:                                    # restarted (an update): carry on, don't ask Shazam again
                for k, v in saved.items():
                    res[int(k)] = tuple(v) if v else None
                    if v:
                        heard.append({"t": int(k), "artist": v[0], "title": v[1]})
                heard.sort(key=lambda x: x["t"])
                state["n"], state["round"] = len(res), int(f.get("bits_round") or 0)
                log(f"song finder: {f['title']}: carrying on from {len(res)} bits listened to before the restart")
            else:
                f["bits"] = {}
            f["bits_of"] = [src if not src.startswith("http") else e.get("page") or src, dur]

            def say(hit_now=False):
                n, waiting = state["n"], PACER.until > time.time()
                pc = int(n * 70 / max(len(first), 1)) if state["round"] == 0 else min(97, 70 + state["round"] * 10)
                fset(f, state="listening", progress=min(pc, 97),
                     message=f"Listening: {n} bits of the mix so far · {len(heard)} heard"
                     + (" · Shazam asked us to slow down for a moment" if waiting else
                        " · the mix you're playing goes first" if not watched(f) and any(w["f"] is not f and watched(w["f"])
                                                                                        for w in list(GATE.waiting)) else ""),
                     **({"tracks": merge_tracks(listed, list(heard))} if hit_now else {}))

            def one(off):
                if f.get("cancel") or state["stop"]:
                    return
                if not getattr(local, "rec", None):
                    local.rec = recognizer()
                    with lock:
                        made.append(local.rec)
                t0 = time.time()
                use = f["local"] if f.get("local") and os.path.exists(f["local"]) else src
                wav = segment(use, off, hdrs if use.startswith("http") else None, tmpdir)
                if not wav and use.startswith("http"):     # the stream wouldn't give this bit: use the download instead
                    while f.get("fetching") and not f.get("local") and not f.get("cancel"):
                        time.sleep(2)
                    if f.get("local"):
                        wav = segment(f["local"], off)
                hit = None
                if wav:
                    errs = 0
                    for _attempt in range(60):           # Shazam allows a burst, then a few a minute: wait our turn
                        if f.get("cancel"):
                            return
                        if not GATE.acquire(f, lambda: state["round"]):
                            return
                        try:
                            try:
                                hit = local.rec(wav, off)
                            finally:
                                GATE.release()
                            PACER.ok()
                            with lock:
                                state["fails"] = 0
                            break
                        except Throttled:
                            PACER.limited()
                            with lock:
                                state["limited"] += 1
                            say()
                        except Exception as ex:  # noqa: BLE001
                            errs += 1
                            if errs < 3 and not f.get("cancel"):       # a timeout or a dropped connection: try that bit again
                                time.sleep(3)
                                continue
                            log("recognition failed at", off, ":", ex)
                            with lock:
                                state["fails"] += 1
                                if state["fails"] >= 8:
                                    state["stop"] = f"Audio recognition stopped working ({type(ex).__name__}); showing what was found"
                            break
                with lock:
                    res[off] = (hit[0], hit[1]) if hit else None
                    if wav:                              # kept, so a restart carries on from here
                        with LOCK:
                            f.setdefault("bits", {})[str(off)] = [hit[0], hit[1]] if hit else None
                    state["n"] += 1
                    state["secs"] += time.time() - t0
                    if hit:
                        heard.append({"t": off, "artist": hit[0], "title": hit[1]})
                        heard.sort(key=lambda x: x["t"])
                    elif wav:
                        state["empty"] += 1
                    say(bool(hit))
                if hit and f.get("get"):                   # off to your sources straight away, unless...
                    song = {"t": off, "artist": hit[0], "title": hit[1]}
                    if any(same_song(song, x) for x in listed):
                        pass                             # ...the tracklist asked for it already (see name_fallback)
                    elif len(listed) >= 4 and sum(1 for h in list(heard) if same_song(h, song)
                                                  or core.song_key(h["artist"], h["title"]) == core.song_key(*hit)) < 2:
                        pass                             # ...it's not on a published tracklist: wait to hear it twice
                    else:
                        want_songs(f, [song])

            if listed and f.get("get"):
                want_songs(f, listed)
            say()
            try:
                songs = lambda: {core.song_key(*v) for v in list(res.values()) if v}
                batch = [o for o in first if o not in res] if state["round"] == 0 else \
                    [o for o in refine(res, step, dur, state["round"]) if o not in res]
                with cf.ThreadPoolExecutor(max_workers=max(1, min(CFG["listeners"], 4))) as pool:
                    while batch and not f.get("cancel") and not state["stop"] and len(res) < cap:
                        before = songs()
                        list(pool.map(one, batch[:cap - len(res)]))
                        if state["round"] >= 1 and not (songs() - before) and not f.get("cancel"):
                            log(f"song finder: {f['title']}: a whole pass found no new song, done listening")
                            break                        # nothing new any more: the rest would only hear them again
                        state["round"] += 1
                        f["bits_round"] = state["round"]
                        batch = [o for o in refine(res, step, dur, state["round"]) if o not in res]
            finally:
                for r in made:
                    try:
                        r.close()
                    except Exception:  # noqa: BLE001
                        pass
            rec_error = state["stop"] or ""
            log(f"song finder: {f['title']}: {len(heard)} heard in {state['n']} bits ({state['empty']} not recognised, "
                f"{len(first)} in the first pass), {state['secs'] / max(state['n'], 1):.1f} s a bit, "
                f"Shazam asked us to wait {state['limited']} times")
            if state["n"] >= 10 and not heard and not rec_error:
                rec_error = "Shazam didn't recognise any of this mix (often unreleased edits or very long blends)"
        rec = None
        if f.get("cancel"):
            raise Stopped()
        tracks = merge_tracks(listed, heard, f.get("duration") or 0)
        for k in ("bits", "bits_of", "bits_round"):        # listened to the end: what was asked isn't needed any more
            f.pop(k, None)
        if f.get("get"):
            name_fallback(f, tracks)
        replaced = [o for o in (FINDS.get(x) for x in f.get("replaces") or []) if o]
        if replaced:                                 # finding again: keep what the earlier run found that this one didn't hear
            for o in replaced:
                for t in o.get("tracks") or []:
                    t = {**t, "artist": clean_artist(t.get("artist", ""))}
                    if t.get("from") == "heard" and (t.get("hits") or 0) < 2 and listed:
                        continue                     # heard once, not on the tracklist: most likely misheard
                    if not any(core.song_key(x["artist"], x["title"]) == core.song_key(t["artist"], t.get("title", ""))
                               or same_song(x, t) for x in tracks):
                        tracks.append({**t, "from": t.get("from") or "earlier"})
            tracks = tidy(tracks, f.get("duration") or 0)
        fset(f, message="Checking your library")
        for t in tracks:
            t["owned"] = owned(t["artist"], t["title"], f.get("owner"))
        if f.get("local"):
            path = ""                                # never delete the library's copy
        how = ("audio recognition" if heard else "") + (" and " if heard and listed else "") + ("the published tracklist" if listed else "")
        msg = (f"Found {core.plural(len(tracks), 'song')}" + (f" using {how}" if how else "") if tracks else
               ("No songs recognised" if recognition_available() else "No tracklist published, and audio recognition isn't installed"))
        fset(f, state="done", progress=100, tracks=tracks, message=rec_error or msg)
        if replaced:
            with LOCK:
                for o in replaced:
                    FINDS.pop(o["id"], None)
                if f.get("get_job") is None and any(o.get("get_job") for o in replaced):
                    f["get_job"] = next(o["get_job"] for o in replaced if o.get("get_job"))
            save_finds()
        if f.get("auto") and f.get("file"):                  # a subscription's new mix, in and listened to
            core.notify_people.send(core.notify_people.owner_id(f.get("owner")), f"{f['title']}\nfrom {f['show']}"
                                    + (f" · {core.plural(len(tracks), 'song')} found" if tracks else ""), "new_mix", "New mix",
                                    core.notify_people.app_link())
        core.notify(f"Song finder: {core.plural(len(tracks), 'song')} in {f['title']}")
    except Exception as ex:  # noqa: BLE001
        if f.get("cancel"):
            return
        log("song finder failed:", traceback.format_exc())
        fset(f, state="failed", message=str(ex)[:200])
    finally:
        RUNNING_REQ.pop(f["id"], None)
        if rec is not None and hasattr(rec, "close"):
            try:
                rec.close()
            except Exception:  # noqa: BLE001
                pass
        if path and not f.get("local"):
            try:
                os.remove(path)
            except OSError:
                pass
        import shutil
        shutil.rmtree(os.path.join(core.CONFIG["staging"], req["id"]), ignore_errors=True)


def title_key(title):
    """Same title words and remix words, whoever is credited ('DeepSon' vs 'Kat La Kat')."""
    t = core.make_target("", title)
    return f"{' '.join(t['core_tokens'])}|{' '.join(sorted(t['version_tokens']))}"


FEAT_RE = re.compile(r"\s*[(\[]?\b(?:feat\.?|ft\.?|featuring)\s+[^)\]]*[)\]]?", re.I)
VERSION_WORDS = {"revision", "remix", "mix", "edit", "dub", "rework", "version", "vip", "refix", "reprise", "extended", "radio",
                 "original", "instrumental", "vocal", "club", "print", "remaster", "remastered", "re", "touch", "main", "full"}
ARTIST_FILLER = {"and", "x", "feat", "ft", "featuring", "the", "dj", "vs", "with", "presents", "pres"}


def _plain(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def _artist_words(artist, title=""):
    feats = " ".join(m.group(0) for m in FEAT_RE.finditer(title or ""))      # "ft WAPO Jije" in the title counts too
    return {w for w in re.findall(r"[a-z0-9]+", _plain(f"{artist} {feats}")) if len(w) >= 3 and w not in ARTIST_FILLER}


def _title_core(title):
    """The song's own name (no features, no brackets, nothing after ' - '): its words, and the version words apart."""
    t = FEAT_RE.sub(" ", title or "")
    extra = " ".join(re.findall(r"[(\[]([^)\]]*)[)\]]", t))
    t = re.sub(r"[(\[][^)\]]*[)\]]", " ", t)
    if " - " in t:
        t, more = t.split(" - ", 1)
        extra += " " + more
    return [w for w in re.findall(r"[a-z0-9]+", _plain(t))], [w for w in re.findall(r"[a-z0-9]+", _plain(extra))]


def same_song(a, b):
    """The same song under two namings: the DJ's tracklist ("!Sooks X Dwson - BTH", "Memories Revision ft WAPO Jije")
    and the recognised one ("Sooks & Dwson - Before The Hunt", "RoneeDeep & WAPO Jije - Memories")."""
    aa, ab = _artist_words(a.get("artist"), a.get("title")), _artist_words(b.get("artist"), b.get("title"))
    if aa and ab and not (aa & ab) and not any(x in y or y in x for x in aa for y in ab if min(len(x), len(y)) >= 5):
        return False                                 # nobody in common
    (ca, xa), (cb, xb) = _title_core(a.get("title")), _title_core(b.get("title"))
    if not ca or not cb:
        return False
    va, vb = {w for w in xa if w not in VERSION_WORDS}, {w for w in xb if w not in VERSION_WORDS}
    if va and vb and not (va & vb):                  # two different remixes
        return False
    if ca == cb:
        return True
    for short, long_, raw in ((ca, cb, a.get("title") or ""), (cb, ca, b.get("title") or "")):
        word = re.sub(r"[^A-Za-z]", "", FEAT_RE.sub("", raw).split("(")[0])
        if len(short) == 1 and 2 <= len(word) <= 5 and word.isupper() and word.lower() == "".join(w[0] for w in long_):
            return True                              # "BTH" = "Before The Hunt"
        if set(short) < set(long_) and (len(short) >= 2 or len(short[0]) >= 4) and \
                all(w in VERSION_WORDS for w in set(long_) - set(short)):
            return True                              # "Memories Revision" = "Memories"
    return False


def merge_tracks(listed, heard, duration=0):
    out = []
    for t in heard:
        same = next((o for o in out if core.song_key(o["artist"], o["title"]) == core.song_key(t["artist"], t["title"])
                     or same_song(o, t) or (title_key(o["title"]) == title_key(t["title"]) and len(title_key(t["title"])) > 6)), None)
        if same:
            same["hits"] += 1
            continue
        out.append({"t": t["t"], "artist": t["artist"], "title": t["title"], "from": "heard", "hits": 1})
    for n, t in enumerate(listed):
        tgt = core.make_target(t["artist"], t["title"])
        same = next((o for o in out if o["from"] == "heard" and (core.match(f"{o['artist']} {o['title']}", tgt)[0] or same_song(o, t)
                     or (title_key(o["title"]) == title_key(t["title"]) and len(title_key(t["title"])) > 6))), None)
        if same:                                     # heard and listed: the recognised name (the catalogue's) finds it best
            same.update(**{"from": "both", "n": n})
            if core.song_key(t["artist"], t["title"]) != core.song_key(same["artist"], same["title"]):
                same["listed_as"] = f"{t['artist']} - {t['title']}"
            continue
        if any(o["from"] == "tracklist" and same_song(o, t) for o in out):
            continue                                 # listed twice
        out.append({"t": t["t"], "artist": t["artist"], "title": t["title"], "from": "tracklist", "hits": 0, "n": n})
    return tidy(out, duration)


def tidy(tracks, duration=0):
    """A mix's songs, cleaned up: a tracklist line that's a song already heard (under another naming) goes;
    with a published tracklist, a song heard only once that isn't on it was most likely misheard (goes);
    a tracklist song with no time is put where it falls between the songs around it."""
    out = [dict(t) for t in tracks]
    for L in [t for t in out if t.get("from") == "tracklist"]:
        H = next((h for h in out if h.get("from") in ("heard", "both") and h is not L and same_song(h, L)), None)
        if H:
            if H["from"] == "heard":
                H["from"] = "both"
                H.setdefault("n", L.get("n"))
            if core.song_key(L["artist"], L["title"]) != core.song_key(H["artist"], H["title"]):
                H.setdefault("listed_as", f"{L['artist']} - {L['title']}")
            if not H.get("owned") and L.get("owned"):
                H["owned"] = L["owned"]
            out.remove(L)
    listed = [t for t in out if t.get("from") in ("tracklist", "both")]
    if len(listed) >= 4:
        out = [t for t in out if not (t.get("from") == "heard" and (t.get("hits") or 0) < 2)]
    anchors = sorted(((t["n"], t["t"]) for t in out if t.get("n") is not None and t.get("t") is not None))
    loose = sorted((t for t in out if t.get("t") is None and t.get("n") is not None), key=lambda t: t["n"])
    for t in loose:
        before = [a for a in anchors if a[0] < t["n"]]
        after = [a for a in anchors if a[0] > t["n"]]
        n0, t0 = before[-1] if before else (-1, 0)
        n1, t1 = after[0] if after else (max([x["n"] for x in loose] + [t["n"]]) + 1, duration or None)
        if t1 is None or t1 <= t0:
            continue
        t["about"] = int(t0 + (t1 - t0) * (t["n"] - n0) / (n1 - n0))
    out.sort(key=lambda x: (x.get("t") is None and x.get("about") is None,
                            x["t"] if x.get("t") is not None else (x.get("about") or 0)))
    for i, t in enumerate(out):
        t["i"] = i
    return out


def apart(owner):
    """(4.6.2) The person behind a run, when they have a library of their own (a separate household); else None."""
    u = core.users.person(owner or "admin")
    return u if u and core.users.HOUSE.get("mode") == "separate" and not core.users.is_admin(u) else None


def sees(u, path):
    """(4.6.2) A file counts as theirs: in their own folder, or one of yours you share with them (their Shared copy)."""
    if not u:
        return True
    return core.within(path, core.users.folder(u)) or os.path.exists(core.users.shared_copy(u, path))


def owned(artist, title, owner=None):
    """How good your copy of this song is, or "" when you don't have it. For a person with a library of their own,
    only their music and what's shared with them counts (4.6.2: your songs showed as theirs)."""
    u = apart(owner)
    hit = core.index_get(artist, title)
    if hit and sees(u, hit["path"]):
        return hit["quality"]
    tgt = core.make_target(artist, title)
    if u:
        r = core.users.nd_as(u, "search3", query=f"{artist} {title}", songCount=10, artistCount=0, albumCount=0) or {}
        rows = [{"artist": x.get("artist", ""), "title": x.get("title", ""), "suffix": x.get("suffix", ""), "bitrate": x.get("bitRate") or 0}
                for x in ((r.get("searchResult3") or {}).get("song") or [])]
    else:
        rows = core.nd_search(f"{artist} {title}")[:10]
    for s in rows:
        if core.match(f"{s.get('artist', '')} {s.get('title', '')}", tgt)[1]:
            return core.quality(s.get("suffix"), s.get("bitrate"))[1]
    return ""


OWNED_RECHECK = 600


def refresh_owned(f):
    """A mix's songs you got after it was found (from another mix, a search, a playlist) show as yours.
    The quick look in the download index runs every time; a full library search at most every 10 minutes a mix."""
    if f.get("state") != "done":
        return
    full = time.time() - (f.get("owned_checked") or 0) > OWNED_RECHECK
    found = []
    for t in list(f.get("tracks") or []):         # look up outside the lock (a library search can take a while)
        if t.get("owned") or not t.get("title"):
            continue
        a = clean_artist(t.get("artist", ""))
        hit = core.index_get(a, t["title"])
        if hit and not sees(apart(f.get("owner")), hit["path"]):
            hit = None
        q = (hit["quality"] or "yes") if hit else (owned(a, t["title"], f.get("owner")) if full else "")
        if q:
            found.append((t, q))
    with LOCK:                                    # write under the lock: save_finds copies the list under it
        for t, q in found:
            t["owned"] = q
        if full:
            f["owned_checked"] = time.time()
    if found:
        save_finds()


def clean_artist(a):
    """'4..LebtoniQ' (found before 2.9.5) -> 'LebtoniQ'."""
    a = a or ""
    c = NUM.sub("", a, count=1).strip(" -.") if NUM.match(a) else a
    return c or a


def get_found(fid, indexes, name=""):
    f = FINDS.get(fid)
    if not f:
        raise ValueError("Unknown mix")
    want = [t for t in f["tracks"] if t["i"] in set(indexes)]
    if not want:
        raise ValueError("Choose at least one song")
    tracks = [{"artist": clean_artist(t["artist"]), "title": t["title"], "duration": 0} for t in want]
    name = core.safe(name or f["title"])
    return core.new_job(name, "import", os.path.join(core.CONFIG["playlists"], name + ".m3u8"), tracks)


# --------------------------------------------------------------------------- web routes
def view_sub(s):
    return {k: s.get(k) for k in ("id", "title", "author", "cover", "url", "podcast", "last_check", "last_new",
                                  "error", "fetched", "created", "video")}


def view_find(f, full=False):
    keys = ("id", "title", "show", "cover", "duration", "state", "progress", "message", "created", "file")
    out = {k: f.get(k) for k in keys}
    out["page"] = (f.get("entry") or {}).get("page") or ""          # which mix this is (the mix window shows its progress)
    out["count"] = len(f.get("tracks") or [])
    out["file"] = bool(f.get("file"))                # don't hand out where it's kept, only whether it's there
    out["can_again"] = f.get("state") == "done" and can_again(f)
    if full:
        refresh_owned(f)
        got = get_states(f) if f.get("get_job") else {}
        out["tracks"] = [{**t, "getting": got.get(core.song_key(clean_artist(t["artist"]), t["title"])) or got.get("t:" + title_key(t["title"])) or ""}
                         if got else t for t in f.get("tracks") or []]
        out["get"] = bool(f.get("get"))
    return out


def handle_get(path, qs):
    if path == "/api/mixlib":
        r = library_mix((qs.get("u") or [""])[0], (qs.get("t") or [""])[0])
        can = (qs.get("can") or [""])[0]
        if can and r.get("nd_id"):                   # can this browser be sent your copy at once? (starts converting if not)
            r["ready"] = core.server.ready_copy(core.users.current(), r["nd_id"], can)
        return r
    if path == "/api/mixes":
        with LOCK:
            subs = sorted((s for s in SUBS.values() if core.users.mine(s)), key=lambda s: s["title"].lower())
            finds = sorted((f for f in FINDS.values() if core.users.mine(f)), key=lambda f: f["created"], reverse=True)
            me = core.users.me_key()
            pending = [t for (o, _u), t in PENDING.items() if o == me]
        return {"subscriptions": [view_sub(s) for s in subs], "finds": [view_find(f) for f in finds[:30]],
                "recognition": recognition_available(), "pending": pending}
    m = re.match(r"^/api/finds/([0-9a-f]+)$", path)
    if m:
        f = FINDS.get(m.group(1))
        if not core.users.mine(f):
            raise LookupError("unknown mix")
        return view_find(f, True)
    return None


def handle_post(path, b):
    if path == "/api/link":
        return resolve(b.get("url", ""))
    if path == "/api/link/get":
        show = get_show(b.get("show", ""))
        return {"id": get_entry(show, find_entry(show, b.get("entry", "")), bool(b.get("video")))}
    if path == "/api/link/find":
        show = get_show(b.get("show", ""))
        if b.get("video"):
            show = {**show, "video": True}
        return {"id": start_find(show, find_entry(show, b.get("entry", "")), bool(b.get("keep")))}
    if path == "/api/link/import":
        return {"job": import_show(get_show(b.get("show", "")), b.get("name", ""))}
    if path == "/api/link/getall":
        return {"ids": get_all(get_show(b.get("show", "")), bool(b.get("video")))}
    if path == "/api/link/subscribe":
        return subscribe_async(get_show(b.get("show", "")), bool(b.get("latest")), bool(b.get("video")))
    m = re.match(r"^/api/subscriptions/([0-9a-f]+)/(check|remove|video)$", path)
    if m:
        s = SUBS.get(m.group(1))
        if not core.users.mine(s):
            raise LookupError("unknown subscription")
        if m.group(2) == "video":                     # new mixes come with their video too (or stop)
            s["video"] = bool(b.get("on"))
            save_subs()
            return {"ok": True, "video": s["video"]}
        if m.group(2) == "check":
            run_sub(s)
        else:
            with LOCK:
                SUBS.pop(s["id"], None)
            save_subs()
        return {"ok": True}
    if path == "/api/finds/again-few":
        return again_few()
    if path == "/api/mixlib/delete":
        return delete_library_mix(b)
    m = re.match(r"^/api/finds/([0-9a-f]+)/(get|remove|delete|again)$", path)
    if m:
        if not core.users.mine(FINDS.get(m.group(1))):
            raise LookupError("unknown mix")
        if m.group(2) == "get":
            return {"job": get_found(m.group(1), b.get("tracks") or [], b.get("name", ""))}
        if m.group(2) == "delete":
            if not core.users.can("delete"):
                raise PermissionError("Deleting needs delete permission")
            return delete_find(m.group(1))
        if m.group(2) == "again":
            return {"find": find_again(FINDS[m.group(1)])}
        stop_find(m.group(1))
        return {"ok": True}
    return None


_REC = {"ok": None}


def recognition_available():
    if _REC["ok"] is None:
        try:
            import shazamio  # noqa: F401
            _REC["ok"] = True
        except ImportError:
            _REC["ok"] = bool(CFG["test_shazam"])
    return _REC["ok"]


def settings_view():
    return {"sub_hours": CFG["sub_hours"], "finder_step": CFG["finder_step"], "auto_find": CFG["auto_find"],
            "auto_get": CFG["auto_get"], "finder_listeners": CFG["listeners"]}


def apply_setting(k, v):
    if k == "sub_hours":
        CFG["sub_hours"] = max(1.0, float(v))
        return True
    if k == "auto_find":
        CFG["auto_find"] = bool(v)
        return True
    if k == "auto_get":
        CFG["auto_get"] = bool(v)
        return True
    if k == "finder_listeners":
        CFG["listeners"] = max(1, min(16, int(v)))
        return True
    if k == "finder_step":
        CFG["finder_step"] = max(20, int(v))
        return True
    return False


def init(umculo):
    global core
    core = umculo
    for s in core._load_json("subscriptions.json", []):
        SUBS[s["id"]] = s
    for f in core._load_json("finder.json", []):
        if f["state"] not in ("done", "failed"):
            f["state"], f["message"] = "queued", "Resumed after restart"
            f.pop("listening_started", None)         # it starts over (first, if you're playing it)
        f.pop("fetching", None)                      # (4.5.6) no download survives a restart: saved as true, it waited forever
        FINDS[f["id"]] = f
    threading.Thread(target=sub_loop, daemon=True).start()


def after_jobs():
    """Called once the download queue is loaded: pick up unfinished song finders, and repair old songs."""
    for f in list(FINDS.values()):
        if f["state"] == "queued" and f.get("message") == "Resumed after restart":
            FIND_POOL.submit(run_find, f)
    threading.Thread(target=_repair, daemon=True).start()


def order_by_tracklist(f):
    """Found before 3.9.5: where each song sits in the tracklist (read again from the description kept with the mix)."""
    ts = f.get("tracks") or []
    if not any(t.get("t") is None and t.get("n") is None for t in ts):
        return
    e = f.get("entry") or {}
    listed = parse_tracklist(e.get("description", ""), e.get("chapters"))
    for t in ts:
        if t.get("n") is not None or t.get("from") not in ("tracklist", "both"):
            continue
        names = [t] + ([{"artist": t["listed_as"].split(" - ", 1)[0], "title": t["listed_as"].split(" - ", 1)[-1]}] if t.get("listed_as") else [])
        n = next((i for i, x in enumerate(listed) for y in names
                  if core.song_key(clean_artist(x["artist"]), x["title"]) == core.song_key(clean_artist(y["artist"]), y["title"])
                  or same_song(x, y)), None)
        if n is not None:
            t["n"] = n


def _repair():
    """Fix songs queued from numbered tracklists before 3.3.1; tidy songs found before 3.9.5 (doubles, misheard)."""
    tidied = 0
    for f in list(FINDS.values()):
        if f.get("state") == "done" and f.get("tidy", 0) < 2:
            try:
                before = len(f.get("tracks") or [])
                order_by_tracklist(f)
                f["tracks"] = tidy(f.get("tracks") or [], f.get("duration") or 0)
                f["tidy"] = 2
                if before != len(f["tracks"]):
                    tidied += 1
                    f["message"] = re.sub(r"^Found [\d,]+ songs?", f"Found {core.plural(len(f['tracks']), 'song')}", f.get("message") or "")
            except Exception as ex:  # noqa: BLE001
                log("song finder tidy:", f.get("title"), ex)
    if tidied:
        save_finds()
        log(f"song finder: tidied the songs of {core.plural(tidied, 'mix')}")
    for f in list(FINDS.values()):
        ts = f.get("tracks") or []
        if sum(1 for t in ts if re.match(r"^\d{1,3}\s+\S", t.get("artist", ""))) >= 3:
            for t in ts:
                t["artist"] = re.sub(r"^\d{1,3}\s+", "", t.get("artist", ""))
            save_finds()
        job = core.JOBS.get(f.get("get_job") or "")
        if job:
            try:
                job["fast"] = True
                for t in job["tracks"]:              # put off only because Soulseek was quiet: go now (3.3.1)
                    if t.get("state") == "not_found" and t.get("silent_retry") and not re.match(r"^\d{1,3}\s+\S", t.get("artist", "")):
                        t.update(state="pending", message="Trying again", silent_retry=False, retry_at=0)
                        core.BATCH.submit(core.process_track, job, t)
                n = unnumber(job)
                if n:
                    log(f"song finder: took the list numbers off {core.plural(n, 'song')} in {f['title']}; trying them again")
            except Exception as ex:  # noqa: BLE001
                log("song finder repair:", ex)
