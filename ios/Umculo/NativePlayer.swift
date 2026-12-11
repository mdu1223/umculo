import AVFoundation
import MediaPlayer
import UIKit
import WebKit

/// Umculo for iPhone 0.2: the page's music plays in Apple's player (AVPlayer), not in the web view.
///
/// native-player.js stands in for the page's <audio id="player">: the page sets src, calls play()/pause(), sets
/// currentTime, and its lock-screen calls (navigator.mediaSession) come here. This class plays, and sends the page the
/// media events it expects ("loadedmetadata", "playing", "timeupdate", "ended"…) with the current time and length.
/// What that brings: background play and the lock screen are Apple's (next/previous jump between the songs of a mix,
/// with artwork), calls end with the music carrying on, HLS mixes are native, and no WebKit end-of-song quirks.
final class NativePlayer: NSObject, WKScriptMessageHandler {
    weak var web: WKWebView?
    private let player = AVPlayer()
    private var item: AVPlayerItem?
    private var timeObs: Any?
    private var itemObs: [NSKeyValueObservation] = []
    private var controlObs: NSKeyValueObservation?
    private var cookies: [HTTPCookie] = []
    private var actions = Set<String>()
    private var info: [String: Any] = [:]
    private var artURL = ""
    private var wantPlay = false            // the page asked to play (we go on playing when the item is ready)
    private var interruptedWhilePlaying = false
    private var lastLogged = ""
    // iOS 16: the now-playing session publishes the player's own state (playing / paused, time) to the lock screen;
    // iOS otherwise infers it from the sound output, and kept saying "paused" (simulator)
    private lazy var session: MPNowPlayingSession = {
        // published by us, not automatically: automatic publishing ignored our song details (an empty lock screen on the
        // phone, 10 Dec) and greyed out next/previous
        let s = MPNowPlayingSession(players: [player]); s.automaticallyPublishesNowPlayingInfo = false; return s }()

    override init() {
        super.init()
        player.automaticallyWaitsToMinimizeStalling = true
        timeObs = player.addPeriodicTimeObserver(forInterval: CMTime(seconds: 0.25, preferredTimescale: 600), queue: .main) { [weak self] _ in
            self?.send(["timeupdate"])
        }
        controlObs = player.observe(\.timeControlStatus, options: [.new]) { [weak self] p, _ in
            DispatchQueue.main.async {
                guard let self = self else { return }
                switch p.timeControlStatus {
                case .playing: self.send(["play", "playing"])
                case .waitingToPlayAtSpecifiedRate: self.send(["waiting"])
                case .paused: break                        // "pause" is sent where it's known why (asked, ended, interrupted)
                @unknown default: break
                }
                self.updateInfo()
            }
        }
        let nc = NotificationCenter.default
        nc.addObserver(self, selector: #selector(ended(_:)), name: .AVPlayerItemDidPlayToEndTime, object: nil)
        nc.addObserver(self, selector: #selector(failedEnd(_:)), name: .AVPlayerItemFailedToPlayToEndTime, object: nil)
        nc.addObserver(self, selector: #selector(interrupted(_:)), name: AVAudioSession.interruptionNotification, object: nil)
        DispatchQueue.main.async { UIApplication.shared.beginReceivingRemoteControlEvents() }
        setUpRemote()
    }

    // MARK: the page -> here
    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
        guard let b = m.body as? [String: Any], let cmd = b["cmd"] as? String else { return }
        if cmd != "seek" { NSLog("UMCNATIVE cmd %@ %@", cmd, String(describing: b).prefix(160) as CVarArg) }
        switch cmd {
        case "load": load(b["url"] as? String ?? "")
        case "play": wantPlay = true; try? AVAudioSession.sharedInstance().setActive(true); player.play(); updateInfo(); session.becomeActiveIfPossible { _ in }
        case "pause": wantPlay = false; player.pause(); send(["pause"])
        case "seek": seek(b["t"] as? Double ?? 0)
        case "rate": let r = Float(b["rate"] as? Double ?? 1); if player.rate != 0 { player.rate = r }; player.defaultRate = r
        case "meta": meta(b)
        case "actions": actions = Set(b["list"] as? [String] ?? []); setUpRemote()
        default: break
        }
    }

    private func load(_ raw: String) {
        guard let base = web?.url, let url = URL(string: raw, relativeTo: base)?.absoluteURL else { return }
        wantPlay = false
        itemObs.removeAll()
        player.replaceCurrentItem(with: nil)          // the old song stops now, not when the new one has its cookies
        let store = WKWebsiteDataStore.default().httpCookieStore
        store.getAllCookies { [weak self] all in
            guard let self = self else { return }
            self.cookies = all.filter { url.host?.hasSuffix($0.domain.trimmingCharacters(in: CharacterSet(charactersIn: "."))) ?? false }
            // 0.3: saved on this phone: played from here, with or without a connection
            let local = OfflineStore.shared.localFile(for: url)
            if local != nil { NSLog("UMCNATIVE playing from this phone %@", url.path) }
            let asset = local.map { AVURLAsset(url: $0) } ?? AVURLAsset(url: url, options: [AVURLAssetHTTPCookiesKey: self.cookies])
            let it = AVPlayerItem(asset: asset)
            it.preferredForwardBufferDuration = 30
            self.item = it
            self.itemObs = [it.observe(\.status, options: [.new]) { [weak self] i, _ in
                DispatchQueue.main.async {
                    guard let self = self, i === self.item else { return }
                    if i.status == .readyToPlay { self.send(["durationchange", "loadedmetadata", "loadeddata", "canplay", "canplaythrough"]); self.updateInfo() }
                    if i.status == .failed { self.send(["error"], error: i.error?.localizedDescription ?? "couldn't play") }
                }
            }]
            self.player.replaceCurrentItem(with: it)
            self.send(["emptied", "loadstart"])
        }
    }

    private func seek(_ t: Double) {
        send(["seeking"], time: t)
        let target = CMTime(seconds: max(0, t), preferredTimescale: 600)
        player.seek(to: target, toleranceBefore: CMTime(seconds: 0.2, preferredTimescale: 600), toleranceAfter: CMTime(seconds: 0.2, preferredTimescale: 600)) { [weak self] _ in
            DispatchQueue.main.async { self?.send(["seeked", "timeupdate"]); self?.updateInfo() }
        }
    }

    @objc private func ended(_ n: Notification) {
        guard (n.object as? AVPlayerItem) === item else { return }
        wantPlay = false
        send(["timeupdate", "pause", "ended"], ended: true)
    }

    @objc private func failedEnd(_ n: Notification) {
        guard (n.object as? AVPlayerItem) === item else { return }
        send(["error"], error: (n.userInfo?[AVPlayerItemFailedToPlayToEndTimeErrorKey] as? Error)?.localizedDescription ?? "stopped")
    }

    // a call: iOS pauses us; when it's over and iOS says to carry on, the music carries on (not after headphones came out)
    @objc private func interrupted(_ n: Notification) {
        guard let info = n.userInfo, let raw = info[AVAudioSessionInterruptionTypeKey] as? UInt,
              let type = AVAudioSession.InterruptionType(rawValue: raw) else { return }
        DispatchQueue.main.async { [self] in
            if type == .began {
                interruptedWhilePlaying = wantPlay
                send(["pause"], byBrowser: true)
                return
            }
            let opts = AVAudioSession.InterruptionOptions(rawValue: info[AVAudioSessionInterruptionOptionKey] as? UInt ?? 0)
            if opts.contains(.shouldResume) && interruptedWhilePlaying {
                interruptedWhilePlaying = false
                try? AVAudioSession.sharedInstance().setActive(true)
                wantPlay = true
                player.play()
                web?.evaluateJavaScript("window.__umcNote && __umcNote('resumed after a call')")
            }
        }
    }

    #if DEBUG
    func pauseForTest() { player.pause() }          // what iOS does when a call comes in
    private var npTimer: Timer?
    func reportNowPlaying() {                        // tests: what the lock screen holds, every 3 s, to the test helper
        npTimer = Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { [weak self] _ in
            let i = self?.session.nowPlayingInfoCenter.nowPlayingInfo
            let s = "np=\(i == nil ? "nil" : "set")&title=\((i?[MPMediaItemPropertyTitle] as? String ?? "").prefix(30))&art=\(i?[MPMediaItemPropertyArtwork] != nil)&mine=\(self?.info[MPMediaItemPropertyTitle] as? String ?? "")&cmds=\(self?.actions.sorted().joined(separator: ",") ?? "")&rate=\(self?.player.rate ?? -1)"
            let q = s.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? ""
            self?.web?.evaluateJavaScript("fetch('/__probe?\(q)').catch(()=>{})")
        }
    }
    #endif

    // MARK: here -> the page: its player's state, and the events
    private func send(_ events: [String], time: Double? = nil, ended: Bool = false, error: String? = nil, byBrowser: Bool = false) {
        var t = time ?? player.currentTime().seconds
        if !t.isFinite { t = 0 }
        var d = item?.duration.seconds ?? .nan
        if let it = item, it.duration.isIndefinite { d = .infinity }
        let ready = item?.status == .readyToPlay ? (player.timeControlStatus == .waitingToPlayAtSpecifiedRate ? 2 : 4) : 0
        let paused = !(player.timeControlStatus != .paused || (wantPlay && !ended))
        var s: [String: Any] = ["t": t, "d": d.isFinite ? d : (d.isInfinite ? -1 : -2), "paused": paused, "ended": ended,
                                "ready": ready, "events": events, "byBrowser": byBrowser]
        if let e = error { s["error"] = e }
        guard let json = try? JSONSerialization.data(withJSONObject: s), let str = String(data: json, encoding: .utf8) else { return }
        web?.evaluateJavaScript("window.__umcState && __umcState(\(str))")
    }

    // MARK: the lock screen
    private func meta(_ b: [String: Any]) {
        info[MPMediaItemPropertyTitle] = b["title"] as? String ?? ""
        info[MPMediaItemPropertyArtist] = b["artist"] as? String ?? ""
        info[MPMediaItemPropertyAlbumTitle] = b["album"] as? String ?? ""
        updateInfo()
        let art = b["art"] as? String ?? ""
        if art.isEmpty { artURL = ""; info.removeValue(forKey: MPMediaItemPropertyArtwork); updateInfo(); return }  // no picture: not the last song's
        guard art != artURL, let base = web?.url, let url = URL(string: art, relativeTo: base)?.absoluteURL, !art.isEmpty else { return }
        artURL = art
        if let f = OfflineStore.shared.localFile(for: url), let img = UIImage(contentsOfFile: f.path) {   // 0.3: a saved cover
            info[MPMediaItemPropertyArtwork] = MPMediaItemArtwork(boundsSize: img.size) { _ in img }; updateInfo(); return
        }
        WKWebsiteDataStore.default().httpCookieStore.getAllCookies { [weak self] all in   // the sign-in (the picture needs it)
          var rq = URLRequest(url: url)
          rq.allHTTPHeaderFields = HTTPCookie.requestHeaderFields(with: all.filter { url.host?.hasSuffix($0.domain.trimmingCharacters(in: CharacterSet(charactersIn: "."))) ?? false })
          URLSession.shared.dataTask(with: rq) { [weak self] data, _, _ in
            guard let self = self, let data = data, let img = UIImage(data: data) else { return }
            DispatchQueue.main.async {
                guard self.artURL == art else { return }
                self.info[MPMediaItemPropertyArtwork] = MPMediaItemArtwork(boundsSize: img.size) { _ in img }
                self.updateInfo()
            }
          }.resume()
        }
    }

    /// WebKit tells iOS the app can't be the "now playing" app whenever no web audio plays, and in the app no web audio
    /// ever plays now (ours is native), so the lock screen showed nothing. Say otherwise while we play (MediaRemote).
    private static let canBeNowPlaying: ((Bool) -> Void)? = {
        guard let h = dlopen("/System/Library/PrivateFrameworks/MediaRemote.framework/MediaRemote", RTLD_NOW),
              let f = dlsym(h, "MRMediaRemoteSetCanBeNowPlayingApplication") else { return nil }
        typealias Fn = @convention(c) (Bool) -> Void
        let fn = unsafeBitCast(f, to: Fn.self)
        return { fn($0) }
    }()

    private func updateInfo() {
        if wantPlay || player.timeControlStatus != .paused { NativePlayer.canBeNowPlaying?(true) }
        var i = info
        let d = item?.duration.seconds ?? 0
        if d.isFinite && d > 0 { i[MPMediaItemPropertyPlaybackDuration] = d }
        let t = player.currentTime().seconds
        i[MPNowPlayingInfoPropertyElapsedPlaybackTime] = t.isFinite ? t : 0
        i[MPNowPlayingInfoPropertyPlaybackRate] = player.timeControlStatus == .playing ? Double(player.rate) : 0.0
        i[MPNowPlayingInfoPropertyMediaType] = MPNowPlayingInfoMediaType.audio.rawValue
        session.nowPlayingInfoCenter.nowPlayingInfo = i
        if !session.isActive && wantPlay { session.becomeActiveIfPossible { _ in } }
        if i[MPMediaItemPropertyTitle] != nil && lastLogged != (i[MPMediaItemPropertyTitle] as? String ?? "") {
            lastLogged = i[MPMediaItemPropertyTitle] as? String ?? ""
            NSLog("UMCNATIVE nowplaying %@ art=%d rate=%f session=%@", lastLogged, i[MPMediaItemPropertyArtwork] != nil ? 1 : 0, player.rate, AVAudioSession.sharedInstance().category.rawValue)
        }
    }

    private func setUpRemote() {
        let rc = session.remoteCommandCenter
        let pairs: [(MPRemoteCommand, String)] = [(rc.playCommand, "play"), (rc.pauseCommand, "pause"),
                                                  (rc.nextTrackCommand, "nexttrack"), (rc.previousTrackCommand, "previoustrack")]
        for (cmd, name) in pairs {
            cmd.removeTarget(nil)
            cmd.isEnabled = true                           // always: the page falls back to the next/previous song
            cmd.addTarget { [weak self] _ in self?.action(name); return .success }
        }
        rc.togglePlayPauseCommand.removeTarget(nil)
        rc.togglePlayPauseCommand.addTarget { [weak self] _ in
            guard let self = self else { return .commandFailed }
            self.action(self.player.timeControlStatus == .paused ? "play" : "pause"); return .success
        }
        rc.changePlaybackPositionCommand.removeTarget(nil)
        rc.changePlaybackPositionCommand.isEnabled = true
        rc.changePlaybackPositionCommand.addTarget { [weak self] e in
            guard let e = e as? MPChangePlaybackPositionCommandEvent else { return .commandFailed }
            self?.action("seekto", ["seekTime": e.positionTime]); return .success
        }
        // next/previous song instead of 15-second skips: on a mix they jump between its songs
        rc.skipForwardCommand.isEnabled = false
        rc.skipBackwardCommand.isEnabled = false
    }

    /// a lock-screen button: the page's own handler for it (what Safari would call), so its logic decides
    private func action(_ name: String, _ detail: [String: Any] = [:]) {
        let d = (try? JSONSerialization.data(withJSONObject: detail)).flatMap { String(data: $0, encoding: .utf8) } ?? "{}"
        web?.evaluateJavaScript("window.__umcAction && __umcAction('\(name)', \(d))")
    }
}
