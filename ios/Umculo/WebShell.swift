import AVFoundation
import SwiftUI
import WebKit

/// The web app, full screen. Cookies (the sign-in) live in the default, persistent website data store.
struct WebShell: UIViewRepresentable {
    let url: URL
    let onReset: () -> Void

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    /// The kept page with `window.__umcShell` set, the script right after its doctype (0.3.1). Before the doctype the
    /// page opened in quirks mode (`document.compatMode` "BackCompat"), laid out like an old browser.
    static func marked(_ page: String) -> String {
        let tag = "<script>window.__umcShell = true</script>"
        let look = page.startIndex..<page.index(page.startIndex, offsetBy: min(200, page.count))
        if let r = page.range(of: "<!doctype", options: .caseInsensitive, range: look),
           let end = page[r.upperBound...].firstIndex(of: ">") {
            let cut = page.index(after: end)
            return String(page[..<cut]) + tag + String(page[cut...])
        }
        return tag + page
    }

    func makeUIView(context: Context) -> WKWebView {
        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .default()
        cfg.allowsInlineMediaPlayback = true
        cfg.mediaTypesRequiringUserActionForPlayback = []        // the next song in the queue starts by itself
        cfg.allowsPictureInPictureMediaPlayback = true
        cfg.applicationNameForUserAgent = "Version/16.0 Mobile/15E148 Safari/604.1 UmculoApp/" + (Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "0")   // Safari-like: HLS on, and the page knows it's the app
        cfg.userContentController.add(context.coordinator, name: "umculo")
        // 0.2: the page's music plays in the app's native player
        cfg.userContentController.add(context.coordinator.native, name: "player")
        // 0.3: songs and mixes saved on this phone (OfflineStore)
        cfg.userContentController.add(OfflineStore.shared, name: "offline")
        if let js = Bundle.main.url(forResource: "native-player", withExtension: "js").flatMap({ try? String(contentsOf: $0) }) {
            cfg.userContentController.addUserScript(WKUserScript(source: js, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        }
        let web = WKWebView(frame: .zero, configuration: cfg)
        web.allowsBackForwardNavigationGestures = true
        web.navigationDelegate = context.coordinator
        web.uiDelegate = context.coordinator
        web.scrollView.contentInsetAdjustmentBehavior = .never   // the page handles the notch itself (viewport-fit=cover)
        web.isOpaque = false
        web.backgroundColor = UIColor(named: "Background")
        context.coordinator.web = web
        context.coordinator.native.web = web
        OfflineStore.shared.web = web
        web.load(URLRequest(url: url, timeoutInterval: 15))     // no answer in 15 s: the copy of the page on this phone
        return web
    }

    func updateUIView(_ web: WKWebView, context: Context) {}

    final class Coordinator: NSObject, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
        let parent: WebShell
        weak var web: WKWebView?
        let native = NativePlayer()                   // 0.2: plays the page's music; also resumes after a call
        init(_ p: WebShell) { parent = p }

        func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
            if (m.body as? [String: Any])?["type"] as? String == "server" { parent.onReset() }
        }

        // links to other sites (YouTube, Bandsintown…) open in Safari; Umculo's own pages stay in the app
        func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            if let u = a.request.url, let host = u.host, host != parent.url.host, a.navigationType == .linkActivated || a.targetFrame == nil {
                UIApplication.shared.open(u); decisionHandler(.cancel); return
            }
            decisionHandler(.allow)
        }

        func webView(_ w: WKWebView, createWebViewWith c: WKWebViewConfiguration, for a: WKNavigationAction, windowFeatures f: WKWindowFeatures) -> WKWebView? {
            if let u = a.request.url { UIApplication.shared.open(u) }
            return nil
        }

        // 0.4: iOS closed the page to free memory (it was left white until the app was closed by hand): open it again. The
        // music plays on meanwhile, and the page takes it over (NativePlayer.pageDied)
        func webViewWebContentProcessDidTerminate(_ w: WKWebView) {
            NSLog("UMCSHELL the page was closed by iOS: opening it again")
            native.pageDied()
            if w.url == nil { w.load(URLRequest(url: parent.url, timeoutInterval: 15)) } else { w.reload() }
        }

        #if DEBUG
        // tests only: UMCULO_TEST_JS (simctl launch with SIMCTL_CHILD_UMCULO_TEST_JS) runs in the page once it has loaded;
        // UMCULO_TEST_CALL=<seconds>: a pretend call then (the page paused as iOS does, then "interruption over, resume")
        private var ranTest = false
        func webView(_ w: WKWebView, didFinish n: WKNavigation!) {
            guard !ranTest else { return }
            ranTest = true
            let env = ProcessInfo.processInfo.environment
            if let js = env["UMCULO_TEST_JS"] { DispatchQueue.main.asyncAfter(deadline: .now() + 8) { w.evaluateJavaScript(js) } }
            if env["UMCULO_TEST_NP"] != nil { native.reportNowPlaying() }
            if let t = env["UMCULO_TEST_UNPLUG"].flatMap(Double.init) { DispatchQueue.main.asyncAfter(deadline: .now() + t) { self.native.unplugForTest() } }
            if let t = env["UMCULO_TEST_PAGEDIES"].flatMap(Double.init) { DispatchQueue.main.asyncAfter(deadline: .now() + t) { self.webViewWebContentProcessDidTerminate(w) } }
            if let t = env["UMCULO_TEST_CALL"].flatMap(Double.init) {
                DispatchQueue.main.asyncAfter(deadline: .now() + t) {
                    NotificationCenter.default.post(name: AVAudioSession.interruptionNotification, object: nil, userInfo: [
                        AVAudioSessionInterruptionTypeKey: AVAudioSession.InterruptionType.began.rawValue])   // a call comes in
                    self.native.pauseForTest()
                    DispatchQueue.main.asyncAfter(deadline: .now() + 6) {
                        NotificationCenter.default.post(name: AVAudioSession.interruptionNotification, object: nil, userInfo: [
                            AVAudioSessionInterruptionTypeKey: AVAudioSession.InterruptionType.ended.rawValue,
                            AVAudioSessionInterruptionOptionKey: AVAudioSession.InterruptionOptions.shouldResume.rawValue])
                    }
                }
            }
        }
        #endif

        func webView(_ w: WKWebView, didFailProvisionalNavigation n: WKNavigation!, withError e: Error) {
            // 0.3: no connection to the server: the copy of the page kept on this phone, as if from the server (the same
            // address, so the same saved lists and sign-in), which opens on "On this phone"
            let ne = e as NSError
            let offline = ne.domain == NSURLErrorDomain && [NSURLErrorNotConnectedToInternet, NSURLErrorTimedOut, NSURLErrorCannotFindHost,
                NSURLErrorCannotConnectToHost, NSURLErrorNetworkConnectionLost, NSURLErrorDNSLookupFailed, NSURLErrorDataNotAllowed,
                NSURLErrorInternationalRoamingOff, NSURLErrorSecureConnectionFailed].contains(ne.code)
            if offline, let page = try? String(contentsOf: OfflineStore.shared.shellURL) {
                NSLog("UMCOFFLINE no connection (%d): the page from this phone", ne.code)
                // 0.3.1: the marker goes after the page's doctype: anything before it put the page in quirks
                // (old-browser) mode, laid out differently (nightly review, issue #18)
                w.loadHTMLString(WebShell.marked(page), baseURL: parent.url)
                return
            }
            let html = "<meta name=viewport content='width=device-width'><body style='font:17px -apple-system;padding:40px 24px;text-align:center'>"
                + "<h2>Can't reach Umculo</h2><p>\(e.localizedDescription)</p><p><a href='\(parent.url.absoluteString)'>Try again</a></p>"
                + "<p><a href='#' onclick=\"webkit.messageHandlers.umculo.postMessage({type:'server'})\">Change the address</a></p></body>"
            w.loadHTMLString(html, baseURL: nil)
        }

        // the page's own questions (Delete…? and so on) as native alerts
        func webView(_ w: WKWebView, runJavaScriptAlertPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping () -> Void) {
            present(UIAlertController(title: nil, message: m, preferredStyle: .alert), actions: [("OK", .default, completionHandler)])
        }

        func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
            present(UIAlertController(title: nil, message: m, preferredStyle: .alert),
                    actions: [("Cancel", .cancel, { completionHandler(false) }), ("OK", .default, { completionHandler(true) })])
        }

        func webView(_ w: WKWebView, runJavaScriptTextInputPanelWithPrompt p: String, defaultText d: String?, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping (String?) -> Void) {
            let a = UIAlertController(title: nil, message: p, preferredStyle: .alert)
            a.addTextField { $0.text = d }
            present(a, actions: [("Cancel", .cancel, { completionHandler(nil) }), ("OK", .default, { completionHandler(a.textFields?.first?.text) })])
        }

        private func present(_ a: UIAlertController, actions: [(String, UIAlertAction.Style, () -> Void)]) {
            for (t, s, f) in actions { a.addAction(UIAlertAction(title: t, style: s) { _ in f() }) }
            let root = UIApplication.shared.connectedScenes.compactMap { ($0 as? UIWindowScene)?.keyWindow?.rootViewController }.first
            root?.present(a, animated: true)
        }
    }
}
