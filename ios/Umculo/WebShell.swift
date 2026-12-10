import AVFoundation
import SwiftUI
import WebKit

/// The web app, full screen. Cookies (the sign-in) live in the default, persistent website data store.
struct WebShell: UIViewRepresentable {
    let url: URL
    let onReset: () -> Void

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    func makeUIView(context: Context) -> WKWebView {
        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .default()
        cfg.allowsInlineMediaPlayback = true
        cfg.mediaTypesRequiringUserActionForPlayback = []        // the next song in the queue starts by itself
        cfg.allowsPictureInPictureMediaPlayback = true
        cfg.applicationNameForUserAgent = "Version/16.0 Mobile/15E148 Safari/604.1 UmculoApp/0.1"   // Safari-like: HLS on, and the page knows it's the app
        cfg.userContentController.add(context.coordinator, name: "umculo")
        let web = WKWebView(frame: .zero, configuration: cfg)
        web.allowsBackForwardNavigationGestures = true
        web.navigationDelegate = context.coordinator
        web.uiDelegate = context.coordinator
        web.scrollView.contentInsetAdjustmentBehavior = .never   // the page handles the notch itself (viewport-fit=cover)
        web.isOpaque = false
        web.backgroundColor = UIColor(named: "Background")
        context.coordinator.web = web
        web.load(URLRequest(url: url))
        return web
    }

    func updateUIView(_ web: WKWebView, context: Context) {}

    final class Coordinator: NSObject, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
        let parent: WebShell
        weak var web: WKWebView?
        init(_ p: WebShell) {
            parent = p
            super.init()
            // (0.1.1) a call or another app's sound pauses the music; iOS tells an app when that's over and whether to carry on
            // (yes after a call, not after the headphones came out). A web page never hears it, so Safari stayed paused.
            NotificationCenter.default.addObserver(self, selector: #selector(interrupted(_:)),
                                                   name: AVAudioSession.interruptionNotification, object: nil)
        }

        @objc func interrupted(_ n: Notification) {
            guard let info = n.userInfo, let raw = info[AVAudioSessionInterruptionTypeKey] as? UInt,
                  AVAudioSession.InterruptionType(rawValue: raw) == .ended else { return }
            let opts = AVAudioSession.InterruptionOptions(rawValue: info[AVAudioSessionInterruptionOptionKey] as? UInt ?? 0)
            guard opts.contains(.shouldResume) else { return }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) { [weak self] in
                try? AVAudioSession.sharedInstance().setActive(true)
                // only a pause the browser made (not one you made): the page's umcResume() knows which
                self?.web?.evaluateJavaScript("window.umcResume ? umcResume('call ended') : false")
            }
        }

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

        #if DEBUG
        // tests only: UMCULO_TEST_JS (simctl launch with SIMCTL_CHILD_UMCULO_TEST_JS) runs in the page once it has loaded;
        // UMCULO_TEST_CALL=<seconds>: a pretend call then (the page paused as iOS does, then "interruption over, resume")
        private var ranTest = false
        func webView(_ w: WKWebView, didFinish n: WKNavigation!) {
            guard !ranTest else { return }
            ranTest = true
            let env = ProcessInfo.processInfo.environment
            if let js = env["UMCULO_TEST_JS"] { DispatchQueue.main.asyncAfter(deadline: .now() + 8) { w.evaluateJavaScript(js) } }
            if let t = env["UMCULO_TEST_CALL"].flatMap(Double.init) {
                DispatchQueue.main.asyncAfter(deadline: .now() + t) {
                    w.evaluateJavaScript("document.querySelector('#player').pause()")   // as iOS pauses it for a call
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
