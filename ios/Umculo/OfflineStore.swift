import Foundation
import UIKit
import WebKit

/// 0.3: songs, mixes and covers saved on this phone, kept by the app itself. The page's "Save to phone" sends each file's
/// address here ("offline" message handler); the app downloads it with the sign-in cookies into Application Support
/// (not backed up) and keeps an index by the address's path (/api/ndstream/<id>, /api/ndcover/<id>), the same key the
/// web version's service worker uses. The native player plays a saved path from the phone; covers on the lock screen too.
/// The app also keeps a copy of the page (shell.html), so with no connection it opens from the phone on "On this phone".
/// (A web view in an app gets no service worker, so the web version's way of doing this doesn't work in the app.)
final class OfflineStore: NSObject, WKScriptMessageHandler {
    static let shared = OfflineStore()
    weak var web: WKWebView?
    let dir: URL
    private let indexURL: URL
    private var index: [String: [String: String]] = [:]      // path -> ["file": name, "type": mime]
    private let q = DispatchQueue(label: "umculo.offline")
    private var busy = Set<String>()

    override init() {
        var base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("offline", isDirectory: true)
        try? FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
        var rv = URLResourceValues(); rv.isExcludedFromBackup = true; try? base.setResourceValues(rv)
        dir = base; indexURL = base.appendingPathComponent("index.json")
        super.init()
        if let d = try? Data(contentsOf: indexURL), let j = try? JSONSerialization.jsonObject(with: d) as? [String: [String: String]] { index = j }
    }

    // MARK: lookups (the player, the lock screen)
    func localFile(forPath p: String) -> URL? {
        q.sync {
            guard let f = index[p]?["file"] else { return nil }
            let u = dir.appendingPathComponent(f)
            return FileManager.default.fileExists(atPath: u.path) ? u : nil
        }
    }
    func localFile(for url: URL) -> URL? { localFile(forPath: url.path) }

    var shellURL: URL { dir.appendingPathComponent("shell.html") }
    var shellVersion: String { (try? String(contentsOf: dir.appendingPathComponent("shell.version"))) ?? "" }
    var hasShell: Bool { FileManager.default.fileExists(atPath: shellURL.path) }

    // MARK: the page -> here
    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
        guard let b = m.body as? [String: Any], let cmd = b["cmd"] as? String else { return }
        let id = b["id"] as? Int ?? 0, path = b["path"] as? String ?? ""
        switch cmd {
        case "save": save(path: path, url: b["url"] as? String ?? "") { [weak self] ok, n in self?.reply(id, ok, n) }
        case "drop": drop(path); reply(id, true, 0)
        case "has": reply(id, localFile(forPath: path) != nil, 0)
        case "usage": reply(id, true, usage())
        case "shell": keepShell(version: b["version"] as? String ?? ""); reply(id, true, 0)
        default: reply(id, false, 0)
        }
    }

    private func reply(_ id: Int, _ ok: Bool, _ n: Int64) {
        DispatchQueue.main.async { self.web?.evaluateJavaScript("window.__umcOffReply && __umcOffReply(\(id), \(ok), \(n))") }
    }

    private func absolute(_ raw: String) -> URL? {
        guard let base = web?.url, base.scheme?.hasPrefix("http") == true else { return URL(string: raw) }
        return URL(string: raw, relativeTo: base)?.absoluteURL
    }

    /// The sign-in cookies for a request to the server (the files need them).
    private func withCookies(_ url: URL, _ done: @escaping (URLRequest) -> Void) {
        DispatchQueue.main.async {
            WKWebsiteDataStore.default().httpCookieStore.getAllCookies { all in
                var rq = URLRequest(url: url)
                rq.allHTTPHeaderFields = HTTPCookie.requestHeaderFields(with: all.filter { url.host?.hasSuffix($0.domain.trimmingCharacters(in: CharacterSet(charactersIn: "."))) ?? false })
                done(rq)
            }
        }
    }

    private static func ext(_ mime: String?, _ url: URL) -> String {
        switch (mime ?? "").lowercased() {
        case "audio/mpeg", "audio/mp3": return "mp3"
        case "audio/mp4", "audio/x-m4a", "audio/m4a", "video/mp4": return "m4a"
        case "audio/aac", "audio/aacp": return "aac"
        case "audio/flac", "audio/x-flac": return "flac"
        case "audio/wav", "audio/x-wav", "audio/wave": return "wav"
        case "image/jpeg", "image/jpg": return "jpg"
        case "image/png": return "png"
        case "image/webp": return "webp"
        default: return url.pathExtension.isEmpty ? "bin" : url.pathExtension
        }
    }

    func save(path: String, url raw: String, done: @escaping (Bool, Int64) -> Void) {
        if let f = localFile(forPath: path) { return done(true, Self.size(f)) }
        guard !path.isEmpty, let url = absolute(raw) else { return done(false, 0) }
        let fresh: Bool = q.sync { busy.insert(path).inserted }
        if !fresh { return done(false, 0) }
        // 0.4: iOS gives the app a little longer when you leave it, so the file being saved can finish
        var bg = UIBackgroundTaskIdentifier.invalid
        let endBg = { DispatchQueue.main.async { if bg != .invalid { UIApplication.shared.endBackgroundTask(bg); bg = .invalid } } }
        DispatchQueue.main.async { bg = UIApplication.shared.beginBackgroundTask(withName: "Saving to this phone") { endBg() } }
        fetch(path, url, left: 3) { [weak self] ok, n in
            self?.q.sync { _ = self?.busy.remove(path) }
            endBg()
            done(ok, n)
        }
    }

    /// Download one file; a dropped connection is tried again (0.4), carrying on where it stopped when the server allows it.
    private func fetch(_ path: String, _ url: URL, left: Int, resume: Data? = nil, done: @escaping (Bool, Int64) -> Void) {
        withCookies(url) { [weak self] rq in
            let finished: (URL?, URLResponse?, Error?) -> Void = { tmp, resp, err in
                guard let self = self else { return done(false, 0) }
                let http = resp as? HTTPURLResponse
                guard let tmp = tmp, let h = http, (200...299).contains(h.statusCode) else {
                    let e = err as NSError?
                    NSLog("UMCOFFLINE save failed %@ %@ (tries left %d)", path, String(describing: err ?? http?.statusCode as Any), left)
                    let busyServer = http.map { [429, 502, 503, 504].contains($0.statusCode) } ?? false
                    guard left > 0, NativePlayer.isConnection(err) || busyServer else { return done(false, 0) }
                    let part = e?.userInfo[NSURLSessionDownloadTaskResumeData] as? Data
                    DispatchQueue.global().asyncAfter(deadline: .now() + (left == 3 ? 2 : left == 2 ? 6 : 15)) {
                        self.fetch(path, url, left: left - 1, resume: part, done: done)
                    }
                    return
                }
                let name = path.replacingOccurrences(of: "[^A-Za-z0-9_-]", with: "_", options: .regularExpression) + "." + Self.ext(h.mimeType, url)
                let dest = self.dir.appendingPathComponent(name)
                try? FileManager.default.removeItem(at: dest)
                do { try FileManager.default.moveItem(at: tmp, to: dest) } catch { return done(false, 0) }
                self.q.sync { self.index[path] = ["file": name, "type": h.mimeType ?? ""]; self.writeIndex() }
                NSLog("UMCOFFLINE saved %@ (%lld bytes)", path, Self.size(dest))
                done(true, Self.size(dest))
            }
            if let r = resume { URLSession.shared.downloadTask(withResumeData: r, completionHandler: finished).resume() }
            else { URLSession.shared.downloadTask(with: rq, completionHandler: finished).resume() }
        }
    }

    func drop(_ path: String) {
        q.sync {
            if let f = index[path]?["file"] { try? FileManager.default.removeItem(at: dir.appendingPathComponent(f)) }
            index.removeValue(forKey: path); writeIndex()
        }
    }

    private func writeIndex() {                          // (on q)
        if let d = try? JSONSerialization.data(withJSONObject: index) { try? d.write(to: indexURL, options: .atomic) }
    }

    private static func size(_ u: URL) -> Int64 { (try? FileManager.default.attributesOfItem(atPath: u.path)[.size] as? Int64) ?? 0 }
    func usage() -> Int64 {
        let files = (try? FileManager.default.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil)) ?? []
        return files.reduce(0) { $0 + Self.size($1) }
    }

    /// A copy of the page, fetched again whenever the server's version changes, so the app opens without a connection.
    func keepShell(version: String) {
        guard !version.isEmpty, version != shellVersion, let url = absolute("/") else { return }
        withCookies(url) { [weak self] rq in
            URLSession.shared.dataTask(with: rq) { data, resp, _ in
                guard let self = self, let data = data, (resp as? HTTPURLResponse)?.statusCode == 200,
                      String(data: data.prefix(2000), encoding: .utf8)?.contains("<html") == true else { return }
                try? data.write(to: self.shellURL, options: .atomic)
                try? version.write(to: self.dir.appendingPathComponent("shell.version"), atomically: true, encoding: .utf8)
                NSLog("UMCOFFLINE kept the page for offline (%@)", version)
            }.resume()
        }
    }
}
