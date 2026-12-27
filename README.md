# Umculo

**Your whole music collection in one place, served from your own computer.**

*Umculo* (isiZulu for "music") is a self-hosted music server and web player. It plays and organises the music you own, works with the Subsonic apps you already use on your phone, and brings in the music you've bought or have the right to download from the sources you choose, in the quality you want.

![Umculo on a phone: search, library and the player](docs/screenshots.png)

> **Only download music you own or have the right to.** Umculo is a tool to bring *your* collection together into one all-in-one place. It doesn't come with any music, and it isn't for getting music you haven't paid for. You're responsible for what you download and how you use any source you connect.

## What it does

- **A music server for your apps.** Built-in Subsonic / OpenSubsonic API, so Subsonic apps like Arpeggi and Amperfy work with it. (A Jellyfin-style API is there too, still experimental.)
- **A web player** laid out like YouTube, for phones and computers. On a big screen: a top bar with the search box, a menu on the left (full or slim), chips to filter Home, For You and Mixes, a watch page for what's playing (the video or cover large, the mix's songs and up next beside it) and a player bar with seek and volume. On a phone: a search button, tabs along the bottom and a full-screen watch page with the video along the top. It behaves like YouTube too: a mix card plays it (⋮ for its menu: details and download, play next, add to queue…), albums have the same menu, Back and Forward move between pages and the watch page (Android's back button closes the player), leaving the watch page keeps a video playing in a mini player in the corner, YouTube's keyboard shortcuts work (k, j, l, 0–9, i, t, f, c, Shift+N/P; ? lists them), and the account menu has an Appearance menu (device, dark or light theme). Songs without a cover of their own get the catalogue's, even when their tags spell the title differently. If something goes wrong while playing, *Report a problem* in the account menu sends a note with what the player just did to the server's log. It has search, library (artists, playlists and DJ mixes), synced lyrics, shuffle and repeat, an editable queue that survives a reload, a sleep timer, keyboard shortcuts, lock-screen controls, a yearly "your listening" recap, light and dark mode.
- **Cook.** Start a mix from any song and it stays in that song's style. *Cook locally* uses your own music; *Just cook* finds songs you don't know yet. With *keep cooking* on, the music never just stops at the end of the queue, and it keeps to the style of what you were playing (a playlist called "Kwaito Classics" keeps cooking kwaito).
- **Likes that matter.** A heart on every song, including songs heard in a mix: liked songs become favourites in your music apps, shape For You and come up more in Cook. Like a song you don't have and Umculo gets it; it joins Liked songs when it arrives. *Not for me* keeps a song out of every mix and suggestion.
- **Made for you.** Smart mixes built from your own library: Liked songs, On repeat, Fresh in, Rediscover, Never played, and one per style you own.
- **Long DJ mixes and episodes** pick up where you left off, and can play faster.
- **Quality you can see.** Every song shows its format (FLAC, MP3 320…), and a quality profile decides what's good enough. Umculo can replace low-quality copies with better ones.
- **Your own playlists.** *Add to playlist…* in any song's menu (search, the player, a mix's song list) adds it to one of your playlists or a new one made on the spot. Songs you don't have are fetched from your sources and join the playlist when they arrive. They're ordinary playlist files, so your music apps show them too.
- **Playlists that stay in sync.** Paste a Spotify or Apple Music playlist link and Umculo builds it from your library and your sources, then keeps it up to date.
- **For You.** Weekly mix, "because you play…", rediscover old favourites, follow artists and get their new releases.
- **DJ mixes and podcasts.** Subscribe to shows, and Umculo can recognise the songs in a mix.
- **What's playing in the mix.** The song finder lists every song in a DJ mix with its time; the player shows the song playing now and jumps to any of them. On the lock screen, AirPods and in the car the song playing in the mix shows, and next / previous jump between the mix's songs; the sleep timer can stop at the end of the song playing in the mix. A heart on the mini player (and on the player's "now in this mix" line) likes the song playing in the mix. On an iPhone and in Safari, long mixes stream the way Apple's players like (HLS): the right length, sound within a second while a mix is still downloading, and every point of the seek bar plays; a mix's video too, so it shows and the sound doesn't stop when it starts. Works on mixes already in your library too, and on a mix however it was started (its card, the history, "Pick up where you left off"). A song you get later, from anywhere, shows as *in your library* in every mix it's in. When the mix has a tracklist in its description, the songs heard and the songs listed are one list in the tracklist's order (a song only listed is placed about where it plays), and a song heard once that isn't on the tracklist is left out as misheard. Mixes that found few songs can be searched again (one at a time, or all of them from the song finder list), even ones that were heard straight from the web, and any mix in your library can be deleted from its window.
- **Radio.** Type an artist, a style, a mood or an era ("Kwaito from the 90s", "chill sunday", "Kabza De Small") and it plays forever: your songs first, new ones mixed in.
- **Quick to start.** A song you play from the internet starts in about 10 seconds: the site's AAC copy is played as it is, with no converting first (a better copy is found in the background for next time). Over the internet it's sent at your internet streaming limit (320 kbps), like your own songs, and a song keeps playing from the same copy even when a better one arrives.
- **Quick to start on iPhones.** iPhones can't play Opus, and FLAC is above the streaming quality, so those songs are converted for the web player. Umculo makes those copies ahead of time in the background (lowest priority, your long mixes first, then your liked and most played songs; up to 20 GB, `IPHONE_COPIES_GB`), so a song starts at once instead of after 7–15 seconds, and an Opus mix plays to the end with the right length (newer iPhones say they play Opus, but hour-long Opus mixes stopped after a few minutes; they get the converted copy).
- **Even volume.** Umculo measures how loud every song is (EBU R128, once, in the background; songs coming up next first). The web player turns loud songs down to the same level on computers and Android, and music apps like Arpeggi get it as ReplayGain when a file has none of its own. Your files aren't changed. (iPhones don't let a web page change the volume, so the iPhone web app plays songs as they are.)
- **Gapless and crossfade.** The next song is ready before this one ends; crossfade is a setting (an album or mix always flows straight on).
- **Karaoke and visualiser.** Full-screen synced lyrics that fill as they're sung, or a visualiser that moves with the music.
- **Listen together.** Start a room and share the code: everyone hears the same song at the same moment on their own phone, and anyone can add songs. Guests play the DJ's music but can't download into the DJ's library.
- **On this phone.** Save a playlist, album, smart mix or DJ mix to your phone and it plays with no internet (the web app works offline; in the iPhone app, from 0.3, the app keeps the files itself and opens on *On this phone* when there's no connection). *Keep my newest mixes on this phone* (your account page) saves your newest 1–3 mixes by themselves, for no signal or load-shedding; older ones make way.
- **What's new in a show.** A show's mixes are listed newest first with the day each came out. A dot marks the ones you haven't played, and the show's card says how many there are.
- **A shaky connection.** The iPhone app (from 0.4) picks a song up where it was when the connection drops, or when it comes back after a tunnel or a dead spot, instead of skipping it.
- **Data saver.** A switch per phone for mobile data: songs at 160 kbps, videos only when you turn them on, nothing loaded ahead.
- **Share a moment.** From the player's menu: a link to the song, or to this moment in a mix (with the song playing there), for WhatsApp. The link opens Umculo at that spot; for a YouTube mix the YouTube link at that time is added for anyone else.
- **Car mode.** Big buttons for the dashboard (play, the next or previous song, also inside a mix, and like), with the screen kept on.
- **Play on speakers and TVs.** AirPlay and Chromecast from the player, and any speaker Home Assistant knows (Sonos, Google, Alexa, smart TVs): Umculo plays the queue there song after song. Set `HA_URL`/`HA_TOKEN`, or connect it in the app.
- **Messages on WhatsApp or ntfy.** New mixes from shows you follow, a Sunday note about your week (with the family's mix of the week and a link to play it), downloads ready: each person chooses (WhatsApp through [WAHA](https://waha.devlike.pro)).
- **Gigs near you.** Upcoming shows by artists you follow or play a lot, near your city or within a distance, in For You and as a message (from Bandsintown).
- **Alarms and automations.** Wake up to a playlist, smart mix, show or radio on a Home Assistant speaker, getting louder. A hook address lets Home Assistant automations start music ("when I get home").
- **Songs from your mixes.** Every song in your mixes' tracklists that you don't have, in one list: get them all from your sources into a playlist (optional buy links: Settings → Where to look).
- **The inbox.** Drop music you bought (files or zips) into `Music/_inbox` and Umculo files it with tags and covers. Works well with [bandcampsync](https://github.com/meeb/bandcampsync) pointed at the inbox.
- **Mixes for you.** DJ mixes picked from the shows, DJs and styles you download and play (YouTube and Hearthis.at), and a mix search, so you never need YouTube to find sets. Tap to play straight away; Download and play fetches the mix once and plays it from that download while it's still coming in (a whole hour-long mix usually takes well under a minute), so nothing is streamed twice and nothing cuts out. A mix's card shows its download as it goes, then "Yours". Once the sound is here the video is downloaded too (the Video button fills up as it comes) and comes on by itself, played from the server rather than streamed; with *Save the video* that same file is kept, and the song finder lists the songs as they're heard. From then on the mix always plays your copy, wherever you start it (a card, "Pick up where you left off", the history). A mix the site is slow to send says so instead of loading for ever. After a restart or an update the Mixes page is rebuilt in the background, so it's fresh the first time you open it. Mixes from a YouTube "Mix - …" radio list are filed under the channel each video comes from, and moving a mix keeps its likes and plays. A page left open on a phone loads a new version of Umculo by itself when nothing is playing. On a computer it looks like a streaming app: a big featured mix, rows you can page through, a page for every DJ or show (their sets, "fans also like", subscribe), Save for later, a right-click menu, and "Pick up where you left off". The seek bar marks every song in the mix; hover to see it, click to jump. Pick the video quality (480p to best) from the player. Songs can show their official music video too (switch it on per device under your account: it uses data). The video plays with your library's sound, lined up by comparing the two soundtracks; a video that's a different edit from your copy isn't shown. A playlist's videos can be saved to the server with one tap.
- **Watch the mix.** Turn on *Video* while a DJ mix plays and the set's video plays along, in step with the audio. Tick *Also save the video* when you download a mix or subscribe to a show to keep the video too (up to 720p, next to the mix in a hidden `.video` folder). When YouTube is busy or the internet drops, the video keeps trying for a few minutes and then offers *Try again*; a video saved with the mix meanwhile comes on by itself. Songs play with their official music video in the same way: one called *Official Video* comes first, and lyric videos, fan uploads and the label's audio-over-the-cover uploads are never used.
- **Signed in to YouTube.** When YouTube asks the server "are you a bot?", sign Umculo in: Settings → Connectors → YouTube walks you through exporting a cookies file from a computer browser once. Umculo shows which account it's signed in as, keeps the cookies on the server only, and tells you when the sign-in stops working.
- **Wrong versions.** Library care compares each song with the catalogue's recording and lists copies that are a different version (a live take, a cover, a remix, a re-recording), with one tap to get the right one. The right recording is taken in the best quality there is (a better copy is looked for later), a family member's song stays in their folder, and a song that couldn't be got comes back on the list saying why. New downloads are checked the same way before they're kept.
- **Tidy-up tools.** One folder per artist, duplicates removed, cover art and lyrics added.
- **Family accounts.** Everyone gets their own library, playlists and history. You choose what each person can do, and they can ask you for songs.
- **Safe to put online.** 2-step sign-in, app passwords for music apps, "only devices I approve", sign-in lockout, security headers. See [SECURITY.md](SECURITY.md). A sign-in lasts 60 days from the last day you used Umculo. Every sign-in from the internet is kept in a log on the server (failed passwords, pauses, new devices, sign-ins, with the address): the admin sees it on the account page as *Sign-in activity*, and a pause or a new device also comes as a WhatsApp message. Names a stranger types are shown in that message as plain letters only (no links), and endless guessing can't push earlier entries out of the log.
- **Moving in is easy.** Bring stars, plays and playlists over from Navidrome, Plex or Jellyfin; your music files stay where they are.
- **Nightly backups** and **phone notifications** through ntfy.

## Quick start

You need Docker. Then:

```bash
mkdir umculo && cd umculo
curl -O https://raw.githubusercontent.com/mdu1223/umculo/main/docker-compose.yml
# edit docker-compose.yml: point /path/to/your/media at the folder that holds your Music folder
docker compose up -d
```

Open `http://<your-computer>:8095`, create your admin account, and Umculo scans your music. In your phone app, add a Subsonic server with the same address, your username, and an app password (Your account → Devices).

To update: `docker compose pull && docker compose up -d`.

### Building it yourself

```bash
git clone https://github.com/mdu1223/umculo.git && cd umculo
docker build -t umculo .
```

## Download sources (optional)

Umculo plays and organises your own music with no extra setup. To bring in music you have the right to, connect any of these in `docker-compose.yml`, then choose the order under **Settings → Where to look**:

| Source | What you need |
|---|---|
| Soulseek | a running [slskd](https://github.com/slskd/slskd): `SLSKD_URL`, `SLSKD_KEY`, `SLSKD_DOWNLOADS` |
| Usenet | Prowlarr + SABnzbd: `PROWLARR_URL`, `PROWLARR_KEY`, `SABNZBD_URL`, `SABNZBD_KEY` |
| Hearthis.at | nothing; built in. Only songs the uploader offers as a free download (many South African house producers and DJs) |
| YouTube / SoundCloud | nothing; built in through yt-dlp (SoundCloud gives the uploader's original file when they allow downloads) |

## Settings

Most settings live in the app (**Settings**). These are set in `docker-compose.yml`:

| Variable | Default | What it's for |
|---|---|---|
| `PORT` | `8095` | Port inside the container |
| `MUSIC_DIR` | `/data/Music` | Your music |
| `LIBRARY_DIR` | `/data/Music/Umculo` | Where new music goes |
| `PLAYLISTS_DIR` | `/data/Music/_playlists` | Playlist files (`.m3u8`) |
| `FAMILY_DIR` | `/data/Family` | Family members' own folders |
| `MIXES_DIR` | `/data/Music/meta_podcasts` | DJ mixes and podcast episodes |
| `CONFIG_DIR` | `/config` | Accounts, settings, database |
| `BACKUP_DIR` | `/backup` | Nightly backups (`BACKUP_HOUR`, `BACKUP_KEEP`) |
| `PUBLIC_URL` | | Your public address, for artist pictures in apps |
| `QUALITY_PROFILE` | `best` | `best`, `320`, `256` or `128` |
| `STREAM_QUALITY` | `320` | Quality when streaming songs you don't have yet |
| `INTERNET_KBPS` | `320` | Highest bitrate sent to devices outside your home (`0` = no limit) |
| `SOURCES` | `soulseek,usenet,hearthis,soundcloud,youtube` | Where to look when you search |
| `BATCH_SOURCES` | same | Where to look for playlists and upgrades |
| `NTFY_URL` | | Phone notifications |
| `LISTENBRAINZ_USER` | | Better recommendations from your ListenBrainz history |
| `HOST_PATHS` | `/mnt/Storage/Media=/data` | Host-to-container folder mapping, for reading old playlists that use host paths |
| `INBOX_DIR` | `/data/Music/_inbox` | Drop bought songs or zips here to have them filed |
| `VIDEO_QUALITY` | `1080` | Mix videos, for watching and saving: `480`, `720`, `1080`, `1440` or `best` (also in Settings) |
| `COOK_MIN_SECONDS` | `45` | Shortest song a Cook will include (skips intros and skits) |
| `HA_URL`, `HA_TOKEN`, `HA_MEDIA_BASE` | | Home Assistant, for playing on speakers (or set it up in the app); `HA_MEDIA_BASE` is the address speakers use to reach Umculo, e.g. `http://192.168.0.2:8095` |
| `WAHA_URL`, `WAHA_KEY`, `WAHA_SESSION` | | WhatsApp messages through WAHA (or set it up in the app) |
| `FINDER_LISTENERS` | `4` | At most this many song-finder lookups at once (Shazam limits each server to a burst of about 20, then a few a minute; Umculo paces itself) |
| `AUTO_GET_SONGS` | `1` | Get each song the song finder hears (and you don't have) from your sources straight away |
| `MIX_MAX_AGE_DAYS` | `540` | Mixes for you: older sets only show when there aren't enough newer ones |
| `UMCULO_TEST_VERSIONS` | | `off` skips the right-version check on downloads (the tests use it) |
| `SLSKD_USERNAME`, `SLSKD_PASSWORD` | | slskd's web login, so Umculo can restart it (or enter it in Settings > Connectors > Soulseek) |
| `SLSK_OFF_AFTER` | `120` | Seconds slskd may be off Soulseek before Umculo asks it to reconnect |
| `GIGS_APP_ID` | | Your Bandsintown app ID, for gigs near you (Bandsintown no longer answers without one) |
| `TZ` | `Africa/Johannesburg` | Time zone for the weekly note (alarms keep the time zone of the phone that set them) |
| `SUPPORT_GITHUB`, `SUPPORT_KOFI` | project links | Donation links in Settings (blank to hide) |

## Putting it on the internet

Use a VPN (Tailscale/WireGuard) or a tunnel (for example Cloudflare Tunnel). Never forward port 8095 on your router. Then switch on 2-step sign-in, app passwords and "only devices you approve". Details in [SECURITY.md](SECURITY.md).

## Running the tests

The tests use made-up sample music and pretend versions of every outside service:

```bash
pip install mutagen segno shazamio py-opensonic && sudo apt install ffmpeg
bash test/run_api_tests.sh
```

## Support Umculo

Umculo is free and made in South Africa. If it's become your music app, you can support it on [Ko-fi](https://ko-fi.com/mdz10111). Thank you!

## Licence

[GPL-3.0](LICENSE). You can use, change and share Umculo freely; if you share a changed version, share its code under the same licence.
