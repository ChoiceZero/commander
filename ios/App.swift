// The guest as an iPhone and iPad app: asks for a host's address, then shows its guest page full screen.
// Against Safari it adds: the whole screen, the host's certificate checked and remembered, and a QR scanner.
import CryptoKit
import SwiftUI
import Vision
import VisionKit
import WebKit

@main
struct CommanderApp: App {
    @StateObject private var session = Session()

    var body: some Scene {
        WindowGroup { Screen(session: session) }
    }
}

/// "192.168.1.5", "https://pc.local:9000", or the link in the host's QR code.
struct Address {
    let url: URL
    /// The preference that holds the fingerprint of the certificate trusted for this host.
    let pin: String
    /// What a scanned code says the fingerprint is.
    let expected: String?

    @MainActor
    init?(_ typed: String) {
        let text = typed.trimmingCharacters(in: .whitespaces)
        guard var parts = URLComponents(string: text.contains("://") ? text : "http://" + text),
              let name = parts.host?.lowercased(), !name.isEmpty,
              parts.scheme == "http" || parts.scheme == "https" else { return nil }
        let port = parts.port ?? 8080
        pin = "pin:\(name):\(port)"
        var code = URLComponents()
        code.query = parts.fragment
        expected = code.queryItems?.first { $0.name == "fp" }?.value?.uppercased()
        // Once a host was seen encrypted, never fall back to plain HTTP.
        if UserDefaults.standard.string(forKey: pin) != nil || expected != nil { parts.scheme = "https" }
        parts.host = name
        parts.port = port
        parts.path = "/"
        parts.queryItems = [URLQueryItem(name: "app", value: "ios"),
                            URLQueryItem(name: "name", value: UIDevice.current.name)]
        guard let address = parts.url else { return nil }
        url = address
    }
}

/// The certificate question. `answer` must be called exactly once, or WebKit stops the app.
struct Question {
    let fingerprint: String
    let changed: Bool
    let answer: (Bool) -> Void
}

@MainActor
final class Session: NSObject, ObservableObject, WKNavigationDelegate, WKScriptMessageHandler {
    @Published var web: WKWebView?
    @Published var live = false
    @Published var question: Question?
    @Published var problem: LocalizedStringKey?
    private var host: Address?

    func connect(_ typed: String) {
        problem = nil
        guard let host = Address(typed) else {
            problem = "type_address"
            return
        }
        self.host = host
        // Without what follows "#": that is a PIN, good for one use.
        UserDefaults.standard.set(typed.components(separatedBy: "/#")[0], forKey: "address")
        let settings = WKWebViewConfiguration()
        settings.allowsInlineMediaPlayback = true
        settings.mediaTypesRequiringUserActionForPlayback = []
        settings.userContentController.add(self, name: "commander")
        let web = WKWebView(frame: .zero, configuration: settings)
        web.navigationDelegate = self
        web.isOpaque = false
        web.backgroundColor = .black
        web.scrollView.contentInsetAdjustmentBehavior = .never
        web.scrollView.bounces = false
        web.load(URLRequest(url: host.url))
        self.web = web
        UIApplication.shared.isIdleTimerDisabled = true
    }

    func leave(_ why: LocalizedStringKey? = nil) {
        // The configuration keeps this object alive for as long as it is its message handler.
        web?.configuration.userContentController.removeScriptMessageHandler(forName: "commander")
        web?.load(URLRequest(url: URL(string: "about:blank")!))  // lets the page tell the host it is leaving
        web = nil
        live = false
        problem = why
        UIApplication.shared.isIdleTimerDisabled = false
    }

    /// The page says whether it shows the host's screen.
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        live = message.body as? Bool ?? false
    }

    /// The host signs its own certificate, so trust it on first use and remember it.
    func webView(_ webView: WKWebView, didReceive challenge: URLAuthenticationChallenge,
                 completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        guard let trust = challenge.protectionSpace.serverTrust, let host,
              challenge.protectionSpace.host.lowercased() == host.url.host,
              let chain = SecTrustCopyCertificateChain(trust) as? [SecCertificate], let certificate = chain.first else {
            completionHandler(.cancelAuthenticationChallenge, nil)
            return
        }
        let fingerprint = SHA256.hash(data: SecCertificateCopyData(certificate) as Data)
            .map { String(format: "%02X", $0) }.joined()
        let known = UserDefaults.standard.string(forKey: host.pin)
        let accept = { completionHandler(.useCredential, URLCredential(trust: trust)) }
        if fingerprint == known { return accept() }
        if let expected = host.expected {
            if fingerprint == expected {
                UserDefaults.standard.set(fingerprint, forKey: host.pin)
                return accept()
            }
            completionHandler(.cancelAuthenticationChallenge, nil)
            return leave("code_mismatch")
        }
        if question != nil {  // a second connection of the same page: the first one asks
            completionHandler(.cancelAuthenticationChallenge, nil)
            return
        }
        question = Question(fingerprint: fingerprint, changed: known != nil) { yes in
            self.question = nil
            if yes {
                UserDefaults.standard.set(fingerprint, forKey: host.pin)
                accept()
            } else {
                completionHandler(.cancelAuthenticationChallenge, nil)
                self.leave()
            }
        }
    }

    /// Only the host's own pages, whatever they link to.
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let target = action.request.url
        decisionHandler(target?.host?.lowercased() == host?.url.host || target?.scheme == "about" ? .allow : .cancel)
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        if webView == web && question == nil { leave("unreachable") }
    }

    /// iOS takes a page's process away when memory is short.
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        if webView == web { leave("page_stopped") }
    }
}

struct Screen: View {
    @ObservedObject var session: Session

    var body: some View {
        Group {
            if let web = session.web {
                ZStack(alignment: .topLeading) {
                    Page(web: web).ignoresSafeArea()
                    if !session.live {
                        Button { session.leave() } label: { Image(systemName: "xmark").padding() }
                            .accessibilityLabel(Text("cancel"))
                    }
                }
                .statusBarHidden(session.live)
                .persistentSystemOverlays(session.live ? .hidden : .automatic)
                .defersSystemGestures(on: session.live ? .all : [])  // a swipe from the edge goes to the host first
            } else {
                Start(session: session)
            }
        }
        .alert(LocalizedStringKey(session.question?.changed == true ? "changed_title" : "trust_title"),
               isPresented: .constant(session.question != nil), presenting: session.question) { question in
            Button(LocalizedStringKey(question.changed ? "trust_new" : "trust"), role: question.changed ? .destructive : nil) {
                question.answer(true)
            }
            Button("cancel", role: .cancel) { question.answer(false) }
        } message: { question in
            Text(LocalizedStringKey(question.changed ? "changed_body" : "trust_body")) + Text(verbatim: "\n\n" + grouped(question.fingerprint))
        }
    }

    private func grouped(_ fingerprint: String) -> String {
        stride(from: 0, to: fingerprint.count, by: 4)
            .map { String(fingerprint.dropFirst($0).prefix(4)) }.joined(separator: " ")
    }
}

struct Page: UIViewRepresentable {
    let web: WKWebView

    func makeUIView(context: Context) -> WKWebView { web }
    func updateUIView(_ view: WKWebView, context: Context) {}
}

struct Start: View {
    @ObservedObject var session: Session
    @State private var address = UserDefaults.standard.string(forKey: "address") ?? ""
    @State private var scanning = false

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text(verbatim: "Commander").font(.largeTitle.bold())
            Text("address").font(.footnote).foregroundStyle(.secondary)
            TextField(text: $address) { Text(verbatim: "192.168.1.5") }
                .keyboardType(.URL)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .submitLabel(.go)
                .onSubmit { session.connect(address) }
                .padding()
                .overlay(RoundedRectangle(cornerRadius: 20).stroke(.secondary))
            Text(session.problem ?? "shown_in_host").font(.footnote)
                .foregroundStyle(session.problem == nil ? Color.secondary : Color.red)
            Button { session.connect(address) } label: { Text("connect").frame(maxWidth: .infinity) }
                .buttonStyle(.borderedProminent)
            if DataScannerViewController.isSupported {
                Button { scanning = true } label: { Text("scan_long").frame(maxWidth: .infinity) }
                    .buttonStyle(.bordered)
            }
        }
        .buttonBorderShape(.capsule)
        .controlSize(.large)
        .tint(Color(red: 0.106, green: 0.306, blue: 0.847))
        .frame(maxWidth: 430)
        .padding()
        .sheet(isPresented: $scanning) {
            Scanner { code in
                scanning = false
                if Address(code)?.url.fragment?.contains("pin=") == true { session.connect(code) } else { session.problem = "bad_code" }
            }
        }
    }
}

struct Scanner: UIViewControllerRepresentable {
    let found: (String) -> Void

    func makeUIViewController(context: Context) -> DataScannerViewController {
        let scanner = DataScannerViewController(recognizedDataTypes: [.barcode(symbologies: [.qr])])
        scanner.delegate = context.coordinator
        return scanner
    }

    func updateUIViewController(_ scanner: DataScannerViewController, context: Context) {
        try? scanner.startScanning()  // the first time, iOS asks for the camera
    }

    func makeCoordinator() -> Coordinator { Coordinator(found: found) }

    @MainActor
    final class Coordinator: NSObject, DataScannerViewControllerDelegate {
        private var found: ((String) -> Void)?

        init(found: @escaping (String) -> Void) { self.found = found }

        func dataScanner(_ scanner: DataScannerViewController, didAdd items: [RecognizedItem], allItems: [RecognizedItem]) {
            for case .barcode(let code) in items {
                if let text = code.payloadStringValue, let report = found {
                    found = nil  // once
                    scanner.stopScanning()
                    report(text)
                }
            }
        }
    }
}
