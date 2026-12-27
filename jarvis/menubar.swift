// Jarvis in the menu bar: starts the server if needed and keeps the usual page open in
// a window that may be hidden, so Jarvis listens without a browser. Built by menubar.py.
import AppKit
import AVFoundation
import WebKit

struct Settings: Decodable {
    let command: [String]
    let folder: String
    let path: String
    let url: String
    let key: String
    let log: String
}

final class App: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
    let settings: Settings
    let home: URL
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
    let status = NSMenuItem(title: "Starting", action: nil, keyEquivalent: "")
    let listen = NSMenuItem(title: "Start Listening", action: #selector(toggleListening), keyEquivalent: "")
    var window: NSWindow!
    var web: WKWebView!
    var server: Process?
    var quitting = false
    var hidden = true
    let stop = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)

    init(_ settings: Settings) {
        self.settings = settings
        home = URL(string: settings.url)!
    }

    func applicationDidFinishLaunching(_: Notification) {
        signal(SIGTERM, SIG_IGN)  // quit properly instead, so that the server ends too
        stop.setEventHandler { NSApp.terminate(nil) }
        stop.resume()

        let menu = NSMenu()
        status.isEnabled = false
        menu.autoenablesItems = false
        menu.addItem(status)
        menu.addItem(.separator())
        menu.addItem(NSMenuItem(title: "Open Jarvis", action: #selector(open), keyEquivalent: "o"))
        menu.addItem(listen)
        menu.addItem(NSMenuItem(title: "Stop Talking", action: #selector(hush), keyEquivalent: "."))
        menu.addItem(.separator())
        menu.addItem(NSMenuItem(title: "Quit Jarvis", action: #selector(quit), keyEquivalent: "q"))
        for i in menu.items where i.action != nil { i.target = self }
        item.menu = menu
        show(state: "offline", label: "Starting")

        // A window without a main menu has no Copy, Paste or Close shortcuts.
        let main = NSMenu(), edit = NSMenuItem(), editMenu = NSMenu(title: "Edit")
        for (title, action, key) in [("Cut", "cut:", "x"), ("Copy", "copy:", "c"), ("Paste", "paste:", "v"),
                                     ("Select All", "selectAll:", "a"), ("Close", "performClose:", "w")] {
            editMenu.addItem(NSMenuItem(title: title, action: Selector((action)), keyEquivalent: key))
        }
        edit.submenu = editMenu
        main.addItem(edit)
        NSApp.mainMenu = main

        let config = WKWebViewConfiguration()
        config.mediaTypesRequiringUserActionForPlayback = []
        config.preferences.inactiveSchedulingPolicy = .none  // keep listening while the window is hidden
        config.userContentController.add(self, name: "jarvis")
        web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = self
        web.uiDelegate = self
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1080, height: 760),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "J.A.R.V.I.S."
        window.isReleasedWhenClosed = false
        window.contentView = web
        window.delegate = self
        window.center()
        hide()
        connect(starting: true)
    }

    /// WebKit hands out the microphone only to a page in a window that is on screen. So the
    /// "closed" window stays there, entirely transparent and out of reach of the mouse.
    func hide() {
        hidden = true
        window.alphaValue = 0
        window.ignoresMouseEvents = true
        window.collectionBehavior = [.canJoinAllSpaces, .stationary, .ignoresCycle]
        window.orderBack(nil)
    }

    func reveal() {
        hidden = false
        window.collectionBehavior = [.moveToActiveSpace]
        window.ignoresMouseEvents = false
        window.alphaValue = 1
    }

    func windowShouldClose(_: NSWindow) -> Bool {
        NSApp.hide(nil)  // gives the keyboard back to the application used before
        NSApp.unhideWithoutActivation()
        hide()
        return false
    }

    /// Wait for the server, starting it first if nothing answers.
    func connect(starting: Bool, attempt: Int = 0) {
        var request = URLRequest(url: home)
        request.timeoutInterval = 3
        URLSession.shared.dataTask(with: request) { _, response, _ in
            DispatchQueue.main.async {
                if self.quitting { return }
                if (response as? HTTPURLResponse)?.statusCode == 200 { return self.load() }
                if starting { self.startServer() }
                if attempt == 60 { self.show(state: "offline", label: "Jarvis did not start, see \(self.settings.log)") }
                DispatchQueue.main.asyncAfter(deadline: .now() + 1) { self.connect(starting: false, attempt: attempt + 1) }
            }
        }.resume()
    }

    func startServer() {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: settings.command[0])
        p.arguments = Array(settings.command.dropFirst())
        p.currentDirectoryURL = URL(fileURLWithPath: settings.folder)
        // Applications start with a bare PATH, without the programs MCP servers need.
        p.environment = ProcessInfo.processInfo.environment.merging(["PATH": settings.path]) { $1 }
        FileManager.default.createFile(atPath: settings.log, contents: nil, attributes: [.posixPermissions: 0o600])
        if let log = FileHandle(forWritingAtPath: settings.log) {
            p.standardOutput = log
            p.standardError = log
        }
        p.terminationHandler = { _ in
            DispatchQueue.main.async {
                self.server = nil
                if !self.quitting { self.show(state: "offline", label: "Jarvis stopped, see \(self.settings.log)") }
            }
        }
        do {
            try p.run()
            server = p
        } catch {
            show(state: "offline", label: "Jarvis could not start: \(error.localizedDescription)")
        }
    }

    func load() {
        guard let key = try? String(contentsOfFile: settings.key, encoding: .utf8) else {
            return show(state: "offline", label: "The access key is missing")
        }
        // As with `jarvis open`, what follows # never leaves the page.
        web.load(URLRequest(url: URL(string: "/#key=\(key.trimmingCharacters(in: .whitespacesAndNewlines))", relativeTo: home)!))
    }

    func show(state: String, label: String) {
        let symbols = ["offline": "exclamationmark.circle", "idle": "mic.slash.circle", "waiting": "mic.slash.circle",
                       "listening": "waveform.circle.fill", "speaking": "speaker.wave.2.circle.fill",
                       "approval": "hand.raised.circle.fill", "thinking": "ellipsis.circle.fill",
                       "transcribing": "ellipsis.circle.fill"]
        item.button?.image = NSImage(systemSymbolName: symbols[state] ?? "waveform.circle", accessibilityDescription: "Jarvis: \(label)")
        status.title = label
    }

    // The page tells what it is doing, and when it has something that must be seen.
    func userContentController(_: WKUserContentController, didReceive message: WKScriptMessage) {
        guard isOurs(message.frameInfo.securityOrigin), message.frameInfo.isMainFrame,
              let body = message.body as? [String: Any] else { return }
        if let state = body["state"] as? String, let label = body["label"] as? String { show(state: state, label: label) }
        if let hearing = body["hearing"] as? Bool { listen.title = hearing ? "Stop Listening" : "Start Listening" }
        if body["attention"] as? Bool == true, hidden {
            reveal()
            window.orderFrontRegardless()  // without taking the keyboard: a key press must not answer it
        }
    }

    func isOurs(_ origin: WKSecurityOrigin) -> Bool {
        origin.`protocol` == home.scheme && origin.host == home.host && origin.port == (home.port ?? 80)
    }

    func webView(_: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin, initiatedByFrame frame: WKFrameInfo,
                 type: WKMediaCaptureType, decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        // macOS itself still asks once whether this application may use the microphone.
        decisionHandler(isOurs(origin) && frame.isMainFrame && type == .microphone ? .grant : .deny)
    }

    func webView(_: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let url = action.request.url
        decisionHandler(url?.host == home.host && url?.port == home.port && url?.scheme == home.scheme ? .allow : .cancel)
    }

    func webViewWebContentProcessDidTerminate(_: WKWebView) { connect(starting: false) }
    func webView(_: WKWebView, didFailProvisionalNavigation _: WKNavigation!, withError _: Error) { connect(starting: false) }

    @objc func open() {
        if hidden { reveal() }
        NSApp.activate(ignoringOtherApps: true)
        window.makeKeyAndOrderFront(nil)
    }

    @objc func toggleListening() { web.evaluateJavaScript("document.getElementById('mic').click()") }
    @objc func hush() { web.evaluateJavaScript("document.getElementById('stop').click()") }
    @objc func quit() { NSApp.terminate(nil) }

    func applicationShouldHandleReopen(_: NSApplication, hasVisibleWindows _: Bool) -> Bool {
        open()
        return false
    }

    func applicationWillTerminate(_: Notification) {
        quitting = true
        guard let server, server.isRunning else { return }  // one started elsewhere keeps running
        server.terminate()
        let end = Date(timeIntervalSinceNow: 5)
        while server.isRunning && Date() < end { usleep(50_000) }
        if server.isRunning { kill(server.processIdentifier, SIGKILL) }
    }
}

let file = Bundle.main.url(forResource: "settings", withExtension: "json")!
let delegate = App(try! JSONDecoder().decode(Settings.self, from: Data(contentsOf: file)))
NSApplication.shared.setActivationPolicy(.accessory)
NSApplication.shared.delegate = delegate
NSApplication.shared.run()
