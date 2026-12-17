import CoreText
import Security
import SwiftUI
import UIKit
import WebKit

@main
struct AadhiBrowserApp: App {
    init() {
        if let fontURL = Bundle.main.url(forResource: "Inter", withExtension: "ttf") {
            CTFontManagerRegisterFontsForURL(fontURL as CFURL, .process, nil)
        }
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--smoke-fixture") {
            assert(UIFont(name: "Inter-Regular", size: 17) != nil, "Bundled Inter did not load.")
        }
        #endif
    }

    var body: some Scene {
        WindowGroup { BrowserView().font(.custom("Inter-Regular", size: 17, relativeTo: .body)) }
    }
}

final class BrowserModel: NSObject, ObservableObject, WKNavigationDelegate {
    @Published var address = ""
    @Published private(set) var title = "New tab"
    @Published var status = "Search or enter an HTTPS address"
    let web: WKWebView
    private let childMode: Bool

    init(childMode: Bool = true, websiteDataStore: WKWebsiteDataStore? = nil) {
        self.childMode = childMode
        let configuration = WKWebViewConfiguration()
        if let websiteDataStore {
            configuration.websiteDataStore = websiteDataStore
        } else if childMode {
            configuration.websiteDataStore = .nonPersistent()
        }
        web = WKWebView(frame: .zero, configuration: configuration)
        super.init()
        web.navigationDelegate = self
    }

    fileprivate func isWebsite(_ url: URL) -> Bool {
        url.scheme?.lowercased() == "https" && !(url.host?.isEmpty ?? true) &&
            url.user == nil && url.password == nil
    }

    private func permits(_ url: URL) -> Bool {
        isWebsite(url) && (!childMode ||
            (url.host?.lowercased() == "aadhi.online" && (url.port == nil || url.port == 443)))
    }

    func navigate(_ value: String) {
        let input = value.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !input.isEmpty else {
            status = "Enter an address or search terms."
            return
        }
        let explicitAddress = input.contains("://")
        let looksLikeAddress = explicitAddress ||
            input.range(of: #"^[^\s]+[:./]"#, options: .regularExpression) != nil ||
            input.lowercased() == "localhost"
        let target: URL?
        if looksLikeAddress {
            target = input.contains(where: \.isWhitespace) ? nil :
                URL(string: explicitAddress ? input : "https://" + input)
        } else {
            var search = URLComponents()
            search.scheme = "https"
            search.host = "duckduckgo.com"
            search.path = "/"
            search.queryItems = [URLQueryItem(name: "q", value: input)]
            search.percentEncodedQuery = search.percentEncodedQuery?.replacingOccurrences(of: "+", with: "%2B")
            target = search.url
        }
        guard let url = target, isWebsite(url) else {
            status = "Enter a valid HTTPS address."
            return
        }
        guard permits(url) else { status = "Child Mode allows aadhi.online only."; return }
        status = "Loading…"
        web.load(URLRequest(url: url))
    }

    func webView(_ view: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { decisionHandler(.cancel); return }
        if url.absoluteString == "about:blank" {
            decisionHandler(.allow)
        } else if permits(url) {
            if action.targetFrame == nil {
                decisionHandler(.cancel)
                if action.navigationType == .linkActivated { view.load(action.request) }
            } else {
                decisionHandler(.allow)
            }
        } else {
            decisionHandler(.cancel)
        }
    }

    func webView(_ view: WKWebView, decidePolicyFor response: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        if childMode, let url = response.response.url, !permits(url), url.absoluteString != "about:blank" {
            decisionHandler(.cancel)
        } else {
            decisionHandler(.allow)
        }
    }

    func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) {
        if let url = view.url, isWebsite(url) { address = url.absoluteString }
        let pageTitle = view.title.flatMap { $0.isEmpty ? nil : $0 }
        title = pageTitle ?? view.url?.host ?? "New tab"
        status = pageTitle ?? "Page ready"
    }

    func webView(_ view: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                 withError error: Error) {
        status = "Could not load the page."
    }
}

private enum BrowserParentPIN {
    #if DEBUG && targetEnvironment(simulator)
    // UI automation runs an unsigned simulator app with a disposable PIN store.
    private static var fixturePIN: Data?
    private static var usesFixture: Bool {
        ProcessInfo.processInfo.arguments.contains("--smoke-parent-pin")
    }
    #endif

    private static var query: [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: "io.aadhi.browser.parent-controls",
         kSecAttrAccount as String: "local-parent-pin"]
    }

    static func read() -> (OSStatus, Data?) {
        #if DEBUG && targetEnvironment(simulator)
        if usesFixture {
            return (fixturePIN == nil ? errSecItemNotFound : errSecSuccess, fixturePIN)
        }
        #endif
        var request = query
        request[kSecReturnData as String] = true
        request[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: CFTypeRef?
        let status = SecItemCopyMatching(request as CFDictionary, &result)
        return (status, result as? Data)
    }

    static func save(_ pin: String) -> OSStatus {
        #if DEBUG && targetEnvironment(simulator)
        if usesFixture {
            guard fixturePIN == nil else { return errSecDuplicateItem }
            fixturePIN = Data(pin.utf8)
            return errSecSuccess
        }
        #endif
        var request = query
        request[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        request[kSecValueData as String] = Data(pin.utf8)
        return SecItemAdd(request as CFDictionary, nil)
    }
}

struct BrowserView: View {
    @State private var tabs = [BrowserModel()]
    @State private var selected = 0
    @State private var initializedFixture = false
    @State private var showBookmarks = false
    @State private var showAI = false
    @State private var childMode = true
    @State private var confirmMode = false
    @State private var showPin = false
    @State private var setupPin = false
    @State private var pin = ""
    @State private var pinError = ""
    @State private var retryAfter = Date.distantPast
    @State private var hasPin = BrowserParentPIN.read().0 != errSecItemNotFound

    private func switchMode() {
        childMode.toggle()
        selected = 0
        tabs = [BrowserModel(childMode: childMode)]
    }

    private func openAssistant() {
        guard tabs.count < 12 else { return }
        let store = tabs[selected].web.configuration.websiteDataStore
        let assistant = BrowserModel(childMode: childMode, websiteDataStore: store)
        assistant.address = "https://aadhi.online/app?open-assistant=1"
        tabs.append(assistant)
        selected = tabs.count - 1
        assistant.navigate(assistant.address)
    }

    private func openPin(setup: Bool) {
        setupPin = setup
        pin = ""
        pinError = ""
        showPin = true
    }

    private func submitPin() {
        guard pin.range(of: #"^[0-9]{6,12}$"#, options: .regularExpression) != nil else {
            pinError = "Use 6 to 12 digits."
            return
        }
        guard Date() >= retryAfter else { pinError = "Wait briefly before trying again."; return }
        if setupPin {
            guard BrowserParentPIN.save(pin) == errSecSuccess else {
                pinError = "Parent PIN could not be saved."
                return
            }
            hasPin = true
        } else {
            let (result, saved) = BrowserParentPIN.read()
            guard result == errSecSuccess else { pinError = "Parent PIN is unavailable."; return }
            guard saved == Data(pin.utf8) else {
                retryAfter = Date().addingTimeInterval(2)
                pinError = "Incorrect parent PIN."
                return
            }
            switchMode()
        }
        pin = ""
        showPin = false
    }
    @AppStorage("browserBookmarks") private var bookmarkData = Data()

    private var bookmarks: [URL] {
        (try? JSONDecoder().decode([URL].self, from: bookmarkData)) ?? []
    }

    private func saveBookmarks(_ urls: [URL]) {
        if let encoded = try? JSONEncoder().encode(urls) { bookmarkData = encoded }
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Menu("Tabs") {
                    ForEach(tabs.indices, id: \.self) { index in
                        Button {
                            selected = index
                        } label: {
                            TabMenuLabel(browser: tabs[index], index: index, selected: selected == index)
                        }
                        .accessibilityIdentifier("browser-tab-\(index + 1)")
                    }
                }
                Button {
                    showBookmarks = true
                } label: {
                    Image(systemName: "bookmark")
                }
                .accessibilityLabel("Bookmarks")
                Button(action: openAssistant) {
                    Image(systemName: "sparkles")
                }
                .accessibilityLabel("AI Assistant")
                .disabled(tabs.count >= 12)
                Button { showAI = true } label: { Image(systemName: "wand.and.stars") }
                    .accessibilityLabel("Ask AI about this page")
                Spacer()
                Button("New tab") {
                    tabs.append(BrowserModel(childMode: childMode))
                    selected = tabs.count - 1
                }.disabled(tabs.count >= 12)
                Button("Close tab") {
                    tabs.remove(at: selected)
                    if tabs.isEmpty { tabs.append(BrowserModel(childMode: childMode)) }
                    selected = min(selected, tabs.count - 1)
                }
            }
            .padding(12)
            .tint(Color(red: 0.67, green: 0.59, blue: 1.0))
            .background(Color(red: 0.07, green: 0.09, blue: 0.23))
            HStack {
                Button(childMode ? "Child Mode" : "Adult Mode") {
                    if !childMode {
                        confirmMode = true
                    } else if hasPin {
                        openPin(setup: false)
                    } else {
                        tabs[selected].status = "Set a parent PIN before switching to Adult Mode."
                    }
                }
                if !hasPin { Button("Set parent PIN") { openPin(setup: true) } }
            }
            .frame(maxWidth: .infinity)
            .padding(.vertical, 6)
            .background(Color(red: 0.07, green: 0.09, blue: 0.23))
            BrowserTabView(browser: tabs[selected]).id(ObjectIdentifier(tabs[selected]))
        }
        .confirmationDialog("Switch to Child Mode?",
                            isPresented: $confirmMode, titleVisibility: .visible) {
            Button("Switch") { switchMode() }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("Switching modes closes all tabs.")
        }
        .sheet(isPresented: $showPin, onDismiss: { pin = "" }) {
            NavigationStack {
                Form {
                    SecureField("Parent PIN", text: $pin).keyboardType(.numberPad)
                    if !pinError.isEmpty { Text(pinError).foregroundStyle(.red) }
                }
                .navigationTitle(setupPin ? "Set parent PIN" : "Unlock Adult Mode")
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button("Cancel") { showPin = false }
                    }
                    ToolbarItem(placement: .confirmationAction) {
                        Button(setupPin ? "Save PIN" : "Unlock", action: submitPin)
                            .accessibilityIdentifier("submit-parent-pin")
                    }
                }
            }
        }
        .sheet(isPresented: $showAI) { AadhiAISheet(web: tabs[selected].web) }
        .sheet(isPresented: $showBookmarks) {
            NavigationStack {
                List {
                    if let url = tabs[selected].web.url, tabs[selected].isWebsite(url), !bookmarks.contains(url) {
                        Button("Bookmark current page") { saveBookmarks(bookmarks + [url]) }
                    }
                    if bookmarks.isEmpty { Text("No saved pages.") }
                    ForEach(bookmarks, id: \.self) { url in
                        Button(url.absoluteString) {
                            tabs[selected].navigate(url.absoluteString)
                            showBookmarks = false
                        }
                    }
                    .onDelete { offsets in
                        var updated = bookmarks
                        updated.remove(atOffsets: offsets)
                        saveBookmarks(updated)
                    }
                }
                .navigationTitle("Bookmarks")
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button("Done") { showBookmarks = false }
                    }
                    ToolbarItem(placement: .primaryAction) { EditButton() }
                }
            }
        }
        .onAppear {
            #if DEBUG
            if !initializedFixture && ProcessInfo.processInfo.arguments.contains("--smoke-fixture") {
                initializedFixture = true
                tabs[0].web.loadHTMLString(
                    "<title>AADHI fixture</title><h1>Native browser fixture</h1>",
                    baseURL: URL(string: "https://aadhi.online/"))
            }
            #endif
        }
    }
}

struct TabMenuLabel: View {
    @ObservedObject var browser: BrowserModel
    let index: Int
    let selected: Bool

    var body: some View {
        let label = "\(index + 1) · \(browser.title)"
        if selected {
            Label(label, systemImage: "checkmark")
        } else {
            Text(label)
        }
    }
}

struct BrowserTabView: View {
    @ObservedObject var browser: BrowserModel
    var body: some View {
        VStack(spacing: 0) {
            VStack(alignment: .leading, spacing: 8) {
                Text("AADHI Browser").font(.custom("Inter-Regular", size: 17, relativeTo: .headline).weight(.semibold))
                HStack {
                    TextField("Website address", text: $browser.address, prompt: Text("Search or enter an address"))
                        .accessibilityLabel("Website address")
                        .textFieldStyle(.roundedBorder)
                        .keyboardType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .submitLabel(.go)
                        .onSubmit { browser.navigate(browser.address) }
                    Button("Go") { browser.navigate(browser.address) }
                        .accessibilityIdentifier("browser-go")
                }
                HStack {
                    Button { browser.web.goBack() } label: { Image(systemName: "chevron.left") }
                        .accessibilityLabel("Back")
                    Button { browser.web.goForward() } label: { Image(systemName: "chevron.right") }
                        .accessibilityLabel("Forward")
                    Button { browser.web.reload() } label: { Image(systemName: "arrow.clockwise") }
                        .accessibilityLabel("Reload")
                    Spacer()
                    Button("AI workspace") { browser.navigate("https://aadhi.online/") }
                }
                Text(browser.status).font(.custom("Inter-Regular", size: 12, relativeTo: .caption)).lineLimit(1).accessibilityIdentifier("browser-status")
            }
            .padding(12)
            .background(LinearGradient(colors: [Color(red: 0.10, green: 0.13, blue: 0.31), Color(red: 0.23, green: 0.15, blue: 0.39)], startPoint: .topLeading, endPoint: .bottomTrailing))
            .environment(\.colorScheme, .dark)
            BrowserPage(web: browser.web)
        }
    }
}

struct BrowserPage: UIViewRepresentable {
    let web: WKWebView
    func makeUIView(context: Context) -> WKWebView { web }
    func updateUIView(_ uiView: WKWebView, context: Context) {}
}
