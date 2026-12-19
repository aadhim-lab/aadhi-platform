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
    @Published private(set) var progress = 0.0
    let web: WKWebView
    private let childMode: Bool
    private var progressObservation: NSKeyValueObservation?

    var secure: Bool { web.url.map(isWebsite) ?? false }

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
        web.allowsBackForwardNavigationGestures = true
        let refresh = UIRefreshControl()
        refresh.addTarget(self, action: #selector(pullToRefresh(_:)), for: .valueChanged)
        web.scrollView.refreshControl = refresh
        progressObservation = web.observe(\.estimatedProgress, options: [.new]) { [weak self] view, _ in
            DispatchQueue.main.async { self?.progress = view.isLoading ? view.estimatedProgress : 1 }
        }
    }

    @objc private func pullToRefresh(_ control: UIRefreshControl) {
        web.reload()
        control.endRefreshing()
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

    private func newTab() {
        guard tabs.count < 12 else { return }
        tabs.append(BrowserModel(childMode: childMode))
        selected = tabs.count - 1
    }

    private func closeTab() {
        tabs.remove(at: selected)
        if tabs.isEmpty { tabs.append(BrowserModel(childMode: childMode)) }
        selected = min(selected, tabs.count - 1)
    }

    var body: some View {
        VStack(spacing: 0) {
            OmniboxBar(browser: tabs[selected], askAI: { showAI = true })
                .id(ObjectIdentifier(tabs[selected]))
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    Button(childMode ? "Child Mode" : "Adult Mode") {
                        if !childMode {
                            confirmMode = true
                        } else if hasPin {
                            openPin(setup: false)
                        } else {
                            tabs[selected].status = "Set a parent PIN before switching to Adult Mode."
                        }
                    }
                    .buttonStyle(ChipStyle(tint: childMode ? .green : .orange))
                    if !hasPin {
                        Button("Set parent PIN") { openPin(setup: true) }.buttonStyle(ChipStyle(tint: .gray))
                    }
                    Button(action: openAssistant) { Label("Assistant", systemImage: "sparkles") }
                        .accessibilityLabel("AI Assistant")
                        .buttonStyle(ChipStyle(tint: BrowserTheme.brand))
                        .disabled(tabs.count >= 12)
                    Button("AI workspace") { tabs[selected].navigate("https://aadhi.online/") }
                        .buttonStyle(ChipStyle(tint: .gray))
                }
                .padding(.horizontal, 12)
                .padding(.bottom, 8)
            }
            .background(BrowserTheme.toolbar)
            StatusLine(browser: tabs[selected]).id(ObjectIdentifier(tabs[selected]))
            BrowserPage(web: tabs[selected].web).id(ObjectIdentifier(tabs[selected]))
            BottomBar(browser: tabs[selected], tabCount: tabs.count) {
                Menu {
                    ForEach(tabs.indices, id: \.self) { index in
                        Button {
                            selected = index
                        } label: {
                            TabMenuLabel(browser: tabs[index], index: index, selected: selected == index)
                        }
                        .accessibilityIdentifier("browser-tab-\(index + 1)")
                    }
                } label: {
                    Text("\(tabs.count)")
                        .font(.system(size: 12, weight: .bold))
                        .frame(width: 22, height: 22)
                        .overlay(RoundedRectangle(cornerRadius: 5).stroke(lineWidth: 1.8))
                        .frame(maxWidth: .infinity, minHeight: 44)
                }
                .accessibilityLabel("Tabs")
            } newTab: { newTab() } closeTab: { closeTab() } bookmarks: { showBookmarks = true }
        }
        .background(BrowserTheme.toolbar.ignoresSafeArea())
        .environment(\.colorScheme, .dark)
        .tint(BrowserTheme.accent)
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

enum BrowserTheme {
    static let frame = Color(red: 0.04, green: 0.06, blue: 0.12)
    static let toolbar = Color(red: 0.11, green: 0.13, blue: 0.25)
    static let omnibox = Color(red: 0.06, green: 0.08, blue: 0.16)
    static let brand = Color(red: 0.49, green: 0.42, blue: 1.0)
    static let accent = Color(red: 0.75, green: 0.70, blue: 1.0)
}

struct ChipStyle: ButtonStyle {
    let tint: Color
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.custom("Inter-Regular", size: 13, relativeTo: .footnote).weight(.medium))
            .foregroundStyle(.white)
            .padding(.horizontal, 14)
            .frame(height: 32)
            .background(Capsule().fill(tint.opacity(configuration.isPressed ? 0.35 : 0.18)))
            .overlay(Capsule().stroke(tint.opacity(0.8), lineWidth: 1))
    }
}

/// Chrome-style top bar: site security icon, address field, go and Ask AI.
struct OmniboxBar: View {
    @ObservedObject var browser: BrowserModel
    let askAI: () -> Void
    @FocusState private var editing: Bool

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 8) {
                HStack(spacing: 6) {
                    Image(systemName: browser.web.url == nil ? "magnifyingglass" : browser.secure ? "lock.fill" : "exclamationmark.triangle.fill")
                        .font(.system(size: 13, weight: .semibold))
                        .foregroundStyle(.secondary)
                    TextField("Website address", text: $browser.address, prompt: Text("Search or enter an address"))
                        .accessibilityLabel("Website address")
                        .focused($editing)
                        .keyboardType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .submitLabel(.go)
                        .onSubmit { browser.navigate(browser.address) }
                    Button { browser.navigate(browser.address); editing = false } label: {
                        Image(systemName: "arrow.right.circle.fill").font(.system(size: 20))
                    }
                    .accessibilityLabel("Go")
                    .accessibilityIdentifier("browser-go")
                }
                .padding(.leading, 14)
                .padding(.trailing, 6)
                .frame(height: 44)
                .background(Capsule().fill(BrowserTheme.omnibox))
                .overlay(Capsule().stroke(editing ? BrowserTheme.brand : .clear, lineWidth: 2))
                Button(action: askAI) {
                    Image(systemName: "sparkles").font(.system(size: 18, weight: .semibold))
                        .frame(width: 40, height: 40)
                        .background(Circle().fill(BrowserTheme.brand.opacity(0.22)))
                }
                .accessibilityLabel("Ask AI about this page")
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
            GeometryReader { proxy in
                Rectangle().fill(BrowserTheme.brand)
                    .frame(width: proxy.size.width * browser.progress)
                    .opacity(browser.progress > 0 && browser.progress < 1 ? 1 : 0)
                    .animation(.easeOut(duration: 0.2), value: browser.progress)
            }
            .frame(height: 2)
        }
        .background(BrowserTheme.toolbar)
    }
}

struct StatusLine: View {
    @ObservedObject var browser: BrowserModel
    var body: some View {
        Text(browser.status)
            .font(.custom("Inter-Regular", size: 12, relativeTo: .caption))
            .foregroundStyle(.secondary)
            .lineLimit(1)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 14)
            .padding(.vertical, 4)
            .background(BrowserTheme.frame)
            .accessibilityIdentifier("browser-status")
    }
}

/// Chrome for iOS style bottom toolbar.
struct BottomBar<Tabs: View>: View {
    @ObservedObject var browser: BrowserModel
    let tabCount: Int
    @ViewBuilder let tabs: () -> Tabs
    let newTab: () -> Void
    let closeTab: () -> Void
    let bookmarks: () -> Void

    private func item(_ symbol: String, _ label: String, enabled: Bool = true, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol).font(.system(size: 19, weight: .medium))
                .frame(maxWidth: .infinity, minHeight: 44)
        }
        .accessibilityLabel(label)
        .disabled(!enabled)
    }

    var body: some View {
        HStack(spacing: 0) {
            item("chevron.left", "Back", enabled: browser.web.canGoBack) { browser.web.goBack() }
            item("chevron.right", "Forward", enabled: browser.web.canGoForward) { browser.web.goForward() }
            item("plus", "New tab", enabled: tabCount < 12, action: newTab)
            tabs()
            item("book", "Bookmarks", action: bookmarks)
            item("xmark", "Close tab", action: closeTab)
        }
        .padding(.horizontal, 6)
        .padding(.top, 4)
        .background(BrowserTheme.toolbar)
        .overlay(alignment: .top) { Rectangle().fill(Color.white.opacity(0.08)).frame(height: 0.5) }
    }
}

struct BrowserPage: UIViewRepresentable {
    let web: WKWebView
    func makeUIView(context: Context) -> WKWebView { web }
    func updateUIView(_ uiView: WKWebView, context: Context) {}
}
