import AVFoundation
import SwiftUI

/// Umculo for iPhone, version 0.1: the web app in a native shell. Sound keeps playing in the background and on the lock
/// screen (the audio background mode and a playback audio session), no Safari bars, edge swipe to go back, the sign-in is
/// kept. Later versions move the player and the main screens to native ones.
@main
struct UmculoApp: App {
    init() {
        try? AVAudioSession.sharedInstance().setCategory(.playback, mode: .default, policy: .longFormAudio)
    }

    var body: some Scene {
        WindowGroup { RootView() }
    }
}

struct RootView: View {
    @AppStorage("server") private var server = ""

    var body: some View {
        if let url = URL(string: server), !server.isEmpty {
            WebShell(url: url, onReset: { server = "" })
                .ignoresSafeArea()
                .background(Color("Background"))
        } else {
            ServerView(server: $server)
        }
    }
}

/// First start: where Umculo is (your address on the internet, or the home address).
struct ServerView: View {
    @Binding var server: String
    @State private var text = "https://music.sun-solutions.org"
    @State private var checking = false
    @State private var problem = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Spacer()
            Text("umculo").font(.system(size: 40, weight: .heavy)).foregroundColor(.accentColor)
            Text("Your Umculo's address").font(.headline)
            TextField("https://…", text: $text)
                .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                .padding(12).background(Color(.secondarySystemBackground)).cornerRadius(12)
            if !problem.isEmpty { Text(problem).font(.footnote).foregroundColor(.red) }
            Button(action: check) {
                HStack { Spacer(); Text(checking ? "Checking…" : "Continue").bold(); Spacer() }
                    .padding(14).background(Color.accentColor).foregroundColor(.white).cornerRadius(14)
            }.disabled(checking)
            Text("You sign in on the next screen, with your own name and password.").font(.footnote).foregroundColor(.secondary)
            Spacer(); Spacer()
        }.padding(24)
    }

    private func check() {
        var t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if !t.contains("://") { t = "https://" + t }
        guard let url = URL(string: t), let me = URL(string: "/api/me", relativeTo: url) else { problem = "That isn't an address"; return }
        checking = true; problem = ""
        URLSession.shared.dataTask(with: me) { data, resp, err in
            DispatchQueue.main.async {
                checking = false
                let ok = (resp as? HTTPURLResponse).map { [200, 401].contains($0.statusCode) } ?? false
                if ok, let d = data, String(data: d, encoding: .utf8)?.contains("\"") == true { server = url.absoluteString }
                else { problem = err?.localizedDescription ?? "No Umculo answered at that address" }
            }
        }.resume()
    }
}
