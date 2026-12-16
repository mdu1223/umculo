"""Nightly 2026-12-11 (live check): mixes kept from a subscription to one of YouTube's own "Mix - …" radio lists were
filed under the list's name: artist, album and folder "Mix - !Sooks Live at Spring Fiesta 2026 | Stay True Sounds" for
every mix it brought in. Such a list has no owner; each mix is filed under its own channel instead.
Usage: python3 test/unit_list_maker.py"""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core
L = core.links
L.core = core
import mixtidy; mixtidy.core = core
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)

radio = {"kind": "show", "podcast": False, "title": "Mix - !Sooks Live at Spring Fiesta 2026 | Stay True Sounds", "author": ""}
e = L.entry(id="TtjGriG7p8M", title="Sir LSG Deep House Mix | SOMNYAMA SUNSETS 057", uploader="Dark Horse SA", duration=3300)
t, c = L.target_for(radio, e), L.candidate_for(radio, e)
check(t["artist"] == "Dark Horse SA", f"a radio list's mix has its channel as the artist: {t['artist']!r}")
check("Mix - " not in c["folder"] and "Dark Horse" in c["folder"], f"and its channel's folder: {c['folder']!r}")
check(c["detail"] == "Dark Horse SA", f"and is shown as from its channel: {c['detail']!r}")

e2 = L.entry(id="x", title="Dwson - Cozy Deep House Mix", uploader="Some Channel", duration=3300)
check(L.target_for(radio, e2)["artist"] == "Dwson", "an 'Artist - Title' video title still gives the artist")

chan = {"kind": "show", "podcast": False, "title": "Weekend Shift Mix - Videos", "author": "Weekend Shift Mix"}
e3 = L.entry(id="y", title="Weekend Shift Mix # 213", uploader="Weekend Shift Mix", duration=3300)
check(L.target_for(chan, e3)["artist"] == "Weekend Shift Mix" and "Weekend Shift Mix" == L.candidate_for(chan, e3)["folder"],
      "a channel's list is filed under the channel, as before")
e4 = L.entry(id="z", title="Untitled set", duration=3300)
check(L.target_for(radio, e4)["artist"] == radio["title"], "no channel known: the list's name, as before")
e5 = L.entry(id="w", title="C-Blak Deep House Mix | SOMNYAMA SUNSETS 047", uploader="Dark Horse SA and 2 more", duration=3300)
check(L.target_for(radio, e5)["artist"] == "Dark Horse SA", "a video by several channels: the first")
pod = {"kind": "show", "podcast": True, "title": "Deep Podcast", "author": "Host"}
check(L.candidate_for(pod, L.entry(id="p", title="Ep 1", uploader="Other"))["folder"] == "Deep Podcast", "podcasts unchanged")
print(f"{n - len(bad)}/{n} checks passed")
sys.exit(1 if bad else 0)
