"""HLS for Safari and iPhones (4.6.0).

YouTube's M4A is a fragmented MP4. Safari shows it exactly twice as long (the header states the length, and so do the
fragments), so the second half of the seek bar was silence; and while it is still downloading Safari plays nothing
until it has every fragment (a 68 MB mix at 1.2 MB/s: a minute of silence). Tested on the Safari test Mac (5 Dec).

Apple's own streaming format fixes both without touching the file: a playlist made from the file's index (sidx) lists
the start of the file (ftyp + moov) as the init segment and then every piece with its exact length and byte range.
Safari plays the first piece at once, knows the real length, and seeks anywhere. Each piece is fetched from the same
file the playlist was made from (a library copy has the cover art written into it, so its byte positions differ from
YouTube's):
  - downloading now (Download and play): the download, through /api/mixstream (it is YouTube's file, byte for byte)
  - in your library: your copy, through /api/ndstream/<id>
  - straight from the site: the start of YouTube's file is read once; the pieces come through /api/mixstream
Anything that isn't a fragmented MP4 with an index (an MP3, a plain MP4) is simply redirected to its normal stream.

GET /api/mixhls?u=<mix page>&t=&can=&dl=&k=     a mix
GET /api/mixhls?nd=<song id>&can=&k=            a long song in the library
GET /api/mixvideohls?nd=<song id>&q=  or  ?u=<mix page>&q=     a mix's video (4.8.2)

(4.8.2) A mix's video streamed from YouTube is a fragmented MP4 too (its picture-only stream). Safari/iPhones played it
as a file: a black picture and hundreds of cancelled requests in two minutes (255 on 15 Dec, 1084 in ten minutes on
14 Dec), until the iPhone's media system reset and took the sound with it ("Cannot Complete Action", the mix skipped).
Its playlist is made the same way; a saved video (a plain MP4) still goes as it is.
"""
import os
import struct
import time
import urllib.parse
import urllib.request

core = None
HEAD = 2_000_000                 # the start of the file: ftyp, moov (with cover art) and the index
PIECE = 30.0                     # pieces of about 30 s (YouTube's index has one per ~10 s: fewer requests)
WAIT = 25


def playlist(head, seg_url, piece=PIECE):
    """The m3u8 text for a fragmented MP4 whose first bytes are `head`; None if it has no moov with mvex + sidx."""
    pos, moov, sidx = 0, None, None
    while pos + 8 <= len(head):
        size, typ = struct.unpack(">I4s", head[pos:pos + 8])
        hdr = 8
        if size == 1 and pos + 16 <= len(head):
            size, hdr = struct.unpack(">Q", head[pos + 8:pos + 16])[0], 16
        if size < hdr:
            return None
        if typ == b"moov":
            moov = (pos, size, hdr)
        elif typ == b"sidx":
            sidx = (pos, size, hdr)
            break
        elif typ in (b"moof", b"mdat"):
            return None
        pos += size
    if not moov or not sidx or sidx[0] + sidx[1] > len(head):
        return None
    body = head[moov[0] + moov[2]:moov[0] + moov[1]]
    kids, p = set(), 0
    while p + 8 <= len(body):
        sz, t = struct.unpack(">I4s", body[p:p + 8])
        if sz < 8:
            break
        kids.add(t)
        p += sz
    if b"mvex" not in kids:
        return None
    b = head[sidx[0] + sidx[2]:sidx[0] + sidx[1]]
    ver = b[0]
    timescale = struct.unpack(">I", b[8:12])[0]
    if ver == 0:
        first = struct.unpack(">I", b[16:20])[0]
        o = 20
    else:
        first = struct.unpack(">Q", b[20:28])[0]
        o = 28
    count = struct.unpack(">H", b[o + 2:o + 4])[0]
    o += 4
    if not timescale or not count or len(b) < o + 12 * count:
        return None
    off = sidx[0] + sidx[1] + first
    refs = []
    for _ in range(count):
        ref, dur, _sap = struct.unpack(">III", b[o:o + 12])
        o += 12
        if ref & 0x80000000:                      # an index of indexes: not what YouTube writes; leave it alone
            return None
        refs.append((off, ref & 0x7FFFFFFF, dur / timescale))
        off += ref & 0x7FFFFFFF
    segs, cur = [], None
    for start, size, dur in refs:                 # neighbouring pieces joined to about `piece` seconds
        if cur and cur[2] + dur <= piece + 0.5:
            cur = (cur[0], cur[1] + size, cur[2] + dur)
        else:
            if cur:
                segs.append(cur)
            cur = (start, size, dur)
    segs.append(cur)
    lines = ["#EXTM3U", "#EXT-X-VERSION:7", f"#EXT-X-TARGETDURATION:{int(max(d for _, _, d in segs)) + 1}",
             "#EXT-X-PLAYLIST-TYPE:VOD", "#EXT-X-INDEPENDENT-SEGMENTS", f'#EXT-X-MAP:URI="{seg_url}",BYTERANGE="{sidx[0]}@0"']
    for start, size, dur in segs:
        lines += [f"#EXTINF:{dur:.5f},", f"#EXT-X-BYTERANGE:{size}@{start}", seg_url]
    lines.append("#EXT-X-ENDLIST")
    return "\n".join(lines) + "\n"


def _read(path, n=HEAD):
    with open(path, "rb") as fh:
        return fh.read(n)


def _remote_head(page):
    url, hdrs, _ctype = core.video.direct(page, core.mixfeed.AUDIO_FMT)
    rq = urllib.request.Request(url, headers={**(hdrs or {}), "Range": f"bytes=0-{HEAD - 1}"})
    with urllib.request.urlopen(rq, timeout=20) as r:
        return r.read(HEAD)


def _q(**kw):
    return urllib.parse.urlencode({k: v for k, v in kw.items() if v})


def mix_source(qs):
    """-> (the first bytes, the address its pieces come from, where) for a mix; (None, None, why) when there's none."""
    page = core.mixfeed.check_url((qs.get("u") or [""])[0])
    title, can, key = (qs.get("t") or [""])[0][:300], (qs.get("can") or [""])[0], (qs.get("k") or [""])[0]
    if (qs.get("dl") or [""])[0] == "1" and core.users.can("download"):
        core.mixget.start(page)                   # Download and play: the one download starts here, as with mixstream
    d = core.mixget.get(page)
    if d and not d.error:
        # the start of the download (a few seconds). Its kind (ext) is only known once the site's link is worked out:
        # wait for that too, or this would ask the site for the start itself (a second request, refused at times).
        with d.cond:
            t0 = time.time()
            while (not d.done and not d.error and time.time() - t0 < WAIT
                   and (not d.ext or (d.ext in ("m4a", "mp4") and (not d.total or d.have < min(d.total, HEAD))))):
                d.cond.wait(1)
        if d.ext in ("m4a", "mp4") and not d.error and d.have and os.path.exists(d.path):
            return _read(d.path, min(d.have, HEAD)), "/api/mixstream?" + _q(u=page, t=title, can=can, k=key), "download"
    lib = core.links.library_mix(page, title)
    if lib.get("nd_id"):
        head, url, where = nd_source(lib["nd_id"], can, key)
        if head:
            return head, url, where
        if can and _ready(lib["nd_id"], can):
            # your copy, ready to play (converted for this browser, e.g. an Opus mix on an iPhone): that, not the site
            return None, f"/api/ndstream/{lib['nd_id']}?" + _q(can=can, k=key), "your library copy"
    if core.video.test_file():
        return None, None, "tests: no site"
    try:
        return _remote_head(page), "/api/mixstream?" + _q(u=page, t=title, can=can, k=key), "site"
    except Exception as ex:  # noqa: BLE001
        return None, None, f"site: {str(ex)[:80]}"


def _ready(sid, can):
    try:
        return core.server.ready_copy(core.users.current(), sid, can)
    except Exception:  # noqa: BLE001
        return False


def nd_source(sid, can, key):
    """-> (first bytes, piece address, where) for a library song, only when the browser plays it as it is."""
    try:
        r = core.server.get_song_row(core.users.current(), sid)
    except Exception:  # noqa: BLE001
        return None, None, "not in your library"
    if (r["suffix"] or "").lower() not in ("m4a", "mp4", "m4b") or ("m4a" not in can.split(",") and "aac" not in can.split(",")):
        return None, None, "not an M4A this browser plays as it is"
    # the pieces are byte ranges of this file: only when /api/ndstream sends it as it is (not converted for the
    # streaming quality, the internet cap, or a suffix the browser didn't list such as .mp4 / .m4b)
    fmt, want = core.server.web_params(core.subsonic.CFG["stream_quality"])
    if core.server.plan(r, fmt, want, set(filter(None, can.lower().split(","))), core.server.network())[0]:
        return None, None, "your copy is converted when it is sent"
    if not os.path.isfile(r["path"]):
        return None, None, "file missing"
    return _read(r["path"]), f"/api/ndstream/{sid}?" + _q(can=can, k=key), "library"


APPLE_NO = {"opus", "ogg"}


def apple_can(can):
    """(4.8.1) What a Safari / iPhone player plays as it is, for a mix. Only they ask /api/mixhls. Newer iPhones say they
    play Opus, and short songs do, but hour-long Opus mixes sent as they are showed the wrong length (1:11:48 for 1:05:04)
    and stopped after 2-4 minutes with "Cannot Complete Action" (14 Dec, three mixes in the iPhone app). They get the
    MP3 copy instead (made ahead, with a length, seekable)."""
    return ",".join(x for x in (can or "").split(",") if x and x.strip().lower() not in APPLE_NO)


def serve(h, qs):
    """/api/mixhls: the playlist, or a redirect to the normal stream when there's nothing to make one from."""
    qs = {**qs, "can": [apple_can((qs.get("can") or [""])[0])]}
    nd = (qs.get("nd") or [""])[0]
    can, key = (qs.get("can") or [""])[0], (qs.get("k") or [""])[0]
    try:
        if nd:
            head, url, where = nd_source(nd, can, key)
            normal = f"/api/ndstream/{nd}?" + _q(can=can, k=key)
        else:
            head, url, where = mix_source(qs)
            normal = "/api/mixstream?" + _q(u=(qs.get("u") or [""])[0], t=(qs.get("t") or [""])[0], can=can,
                                             dl=(qs.get("dl") or [""])[0], k=key)
    except ValueError as ex:
        return h.send_json({"error": str(ex)}, 400) or True
    text = playlist(head, url) if head else None
    if not head and url:                          # a better place than the normal stream (your converted copy)
        normal = url
    if not text:
        core.log(f"hls: no playlist ({where}), the normal stream instead")
        h.send_response(302)
        h.send_header("Location", normal)
        h.send_header("Cache-Control", "no-store")
        h.send_header("Content-Length", "0")
        h.end_headers()
        return True
    data = text.encode()
    h.send_response(200)
    h.send_header("Content-Type", "application/vnd.apple.mpegurl")
    h.send_header("Content-Length", str(len(data)))
    h.send_header("Cache-Control", "no-store")
    h.end_headers()
    h.wfile.write(data)
    core.log(f"hls: playlist from the {where} ({text.count('#EXTINF')} pieces)")
    return True


def init(umculo):
    global core
    core = umculo


def serve_video(h, qs):
    """/api/mixvideohls: a mix's video as a playlist (Safari and iPhones), or a redirect to the normal video address when
    it can't be made into one (a plain MP4, such as a saved video)."""
    nd, u, q = ((qs.get(k) or [""])[0] for k in ("nd", "u", "q"))
    q = q if q in core.video.QUALITIES else ""
    try:
        if nd:
            where = core.video.locate(nd, q or None)
            normal = f"/api/video/{urllib.parse.quote(nd)}" + ("?" + _q(q=q) if q else "")
        else:
            page = core.mixfeed.check_url(u)
            where = core.mixfeed.video_locate(page, {"q": [q]})
            normal = "/api/mixvideo?" + _q(u=page, q=q)
    except (LookupError, ValueError) as ex:
        return h.send_json({"error": str(ex)}, 404) or True
    try:
        text = playlist(core.video.head(where, HEAD), normal)
    except Exception as ex:  # noqa: BLE001
        core.log(f"hls: no video playlist ({str(ex)[:80]}), the normal video instead")
        text = None
    if not text:
        h.send_response(302)
        h.send_header("Location", normal)
        h.send_header("Cache-Control", "no-store")
        h.send_header("Content-Length", "0")
        h.end_headers()
        return True
    core.log(f"hls: video playlist from the {'file' if where[0] == 'file' else 'site'} ({text.count('#EXTINF')} pieces)")
    data = text.encode()
    h.send_response(200)
    h.send_header("Content-Type", "application/vnd.apple.mpegurl")
    h.send_header("Content-Length", str(len(data)))
    h.send_header("Cache-Control", "no-store")
    h.end_headers()
    h.wfile.write(data)
    return True
