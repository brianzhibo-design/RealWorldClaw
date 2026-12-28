import AppKit
import CFNetwork
import Foundation
import WebKit

private let kBundleId = "org.realworldclaw.desktop"

final class RwcAppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate {
    private var window: NSWindow!
    private var webView: WKWebView!
    private var statusItem: NSStatusItem!
    private var statusLabelItem: NSMenuItem!
    private var dshProcess: Process?
    private var activeUrl: URL?
    private var activePort: UInt16 = 0
    private var outputBuffer = ""
    private var isTerminating = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        setupMainMenu()
        setupStatusBarItem()
        setupMainWindow()
        showBootSplash(statusText: "Initializing RWC Sovereign Engine (Soul M0–M2 + 5 MCP Servers)...")
        launchRwcEngine()
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !flag {
            showWindow()
        }
        return true
    }

    func applicationWillTerminate(_ notification: Notification) {
        isTerminating = true
        stopRwcEngine()
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        // Hide cleanly to Dock & Menu Bar without killing the local RWC engine
        sender.orderOut(nil)
        return false
    }

    // MARK: - UI Setup

    private func setupMainMenu() {
        let mainMenu = NSMenu()

        let appMenuItem = NSMenuItem()
        mainMenu.addItem(appMenuItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "About RWC", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "Hide RWC", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: "Quit RWC", action: #selector(quitApp), keyEquivalent: "q")
        appMenuItem.submenu = appMenu

        let editMenuItem = NSMenuItem()
        mainMenu.addItem(editMenuItem)
        let editMenu = NSMenu(title: "Edit")
        editMenu.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        editMenu.addItem(withTitle: "Redo", action: Selector(("redo:")), keyEquivalent: "Z")
        editMenu.addItem(NSMenuItem.separator())
        editMenu.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editMenuItem.submenu = editMenu

        let viewMenuItem = NSMenuItem()
        mainMenu.addItem(viewMenuItem)
        let viewMenu = NSMenu(title: "View")
        viewMenu.addItem(withTitle: "Reload RWC", action: #selector(reloadWebView), keyEquivalent: "r")
        viewMenu.addItem(withTitle: "Restart RWC Engine", action: #selector(restartEngine), keyEquivalent: "R")
        viewMenu.addItem(withTitle: "Copy Local URL", action: #selector(copyLocalUrl), keyEquivalent: "l")
        viewMenuItem.submenu = viewMenu

        let winMenuItem = NSMenuItem()
        mainMenu.addItem(winMenuItem)
        let winMenu = NSMenu(title: "Window")
        winMenu.addItem(withTitle: "Show RWC Window", action: #selector(showWindow), keyEquivalent: "1")
        winMenu.addItem(withTitle: "Minimize", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        winMenuItem.submenu = winMenu

        NSApp.mainMenu = mainMenu
    }

    private func setupStatusBarItem() {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let btn = statusItem.button {
            btn.title = "RWC"
            btn.font = NSFont.monospacedSystemFont(ofSize: 11.5, weight: .bold)
            btn.toolTip = "RWC Sovereign Control"
        }
        let menu = NSMenu()
        statusLabelItem = NSMenuItem(title: "Engine: Starting...", action: nil, keyEquivalent: "")
        statusLabelItem.isEnabled = false
        menu.addItem(statusLabelItem)
        menu.addItem(NSMenuItem.separator())
        menu.addItem(withTitle: "Show RWC Window", action: #selector(showWindow), keyEquivalent: "")
        menu.addItem(withTitle: "Reload Interface", action: #selector(reloadWebView), keyEquivalent: "")
        menu.addItem(withTitle: "Copy Local URL", action: #selector(copyLocalUrl), keyEquivalent: "")
        menu.addItem(withTitle: "Restart RWC Engine", action: #selector(restartEngine), keyEquivalent: "")
        menu.addItem(NSMenuItem.separator())
        menu.addItem(withTitle: "Quit RWC", action: #selector(quitApp), keyEquivalent: "q")
        statusItem.menu = menu
    }

    private func setupMainWindow() {
        let frame = NSRect(x: 0, y: 0, width: 1420, height: 900)
        window = NSWindow(
            contentRect: frame,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.title = "RWC"
        window.minSize = NSSize(width: 980, height: 640)
        window.backgroundColor = NSColor(red: 14.0/255.0, green: 17.0/255.0, blue: 20.0/255.0, alpha: 1.0)
        window.appearance = NSAppearance(named: .darkAqua)
        window.titlebarAppearsTransparent = false
        window.titleVisibility = .visible
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.center()

        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .default()
        cfg.preferences.setValue(true, forKey: "developerExtrasEnabled")

        webView = WKWebView(frame: window.contentView!.bounds, configuration: cfg)
        webView.autoresizingMask = [.width, .height]
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.setValue(false, forKey: "drawsBackground")

        let container = NSView(frame: window.contentView!.bounds)
        container.autoresizingMask = [.width, .height]
        container.wantsLayer = true
        container.layer?.backgroundColor = NSColor(red: 14.0/255.0, green: 17.0/255.0, blue: 20.0/255.0, alpha: 1.0).cgColor
        container.addSubview(webView)
        window.contentView = container
        window.makeKeyAndOrderFront(nil)
    }

    private func showBootSplash(statusText: String, isError: Bool = false) {
        let color = isError ? "#FCA5A5" : "#FF875C"
        let escaped = statusText
            .replacingOccurrences(of: "&", with: "&amp;")
            .replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;")
        let html = """
        <!doctype html>
        <html>
        <head><meta charset="utf-8" /><style>
        html,body{margin:0;height:100%;background:#0E1114;color:#F4F1EA;font-family:-apple-system,BlinkMacSystemFont,sans-serif;display:flex;align-items:center;justify-content:center;user-select:none;}
        .box{text-align:center;max-width:520px;padding:32px;border:1px solid rgba(244,241,234,0.1);border-radius:14px;background:#121518;}
        .mark{width:56px;height:56px;margin:0 auto 18px;}
        .title{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:18px;font-weight:800;letter-spacing:0.16em;margin:0 0 8px;}
        .sub{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;color:\(color);line-height:1.6;margin:0;}
        </style></head>
        <body><div class="box">
        <svg class="mark" viewBox="0 0 64 64" fill="none">
          <polygon points="18,4 46,4 60,18 60,46 46,60 18,60 4,46 4,18" fill="#121518" stroke="#FF5416" stroke-width="4"/>
          <path d="M18 24L32 16L46 24V40L32 48L18 40V24Z" stroke="#F4F1EA" stroke-width="3.2" stroke-linejoin="round"/>
          <path d="M32 16V32M32 32L45 24.5M32 32L19 24.5" stroke="#FF5416" stroke-width="3.2" stroke-linecap="round"/>
          <circle cx="32" cy="32" r="4.6" fill="#FF5416"/>
        </svg>
        <div class="title">RWC SOVEREIGN CONTROL</div>
        <p class="sub">\(escaped)</p>
        </div></body></html>
        """
        DispatchQueue.main.async {
            self.webView.loadHTMLString(html, baseURL: nil)
        }
    }

    // MARK: - Local Engine Lifecycle

    private func findFreeLoopbackPort() -> UInt16 {
        let fd = Darwin.socket(AF_INET, SOCK_STREAM, 0)
        if fd < 0 { return 18765 }
        defer { Darwin.close(fd) }
        var addr = sockaddr_in()
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = 0
        addr.sin_addr.s_addr = inet_addr("127.0.0.1")
        let bindRes = withUnsafePointer(to: &addr) { ptr in
            ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) { sa in
                Darwin.bind(fd, sa, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        if bindRes != 0 { return 18765 }
        var len = socklen_t(MemoryLayout<sockaddr_in>.size)
        let nameRes = withUnsafeMutablePointer(to: &addr) { ptr in
            ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) { sa in
                Darwin.getsockname(fd, sa, &len)
            }
        }
        if nameRes != 0 { return 18765 }
        return UInt16(bigEndian: addr.sin_port)
    }

    private func applyMacSystemProxy(to env: inout [String: String]) {
        guard let unmanaged = CFNetworkCopySystemProxySettings(),
              let settings = unmanaged.takeRetainedValue() as? [String: Any] else {
            return
        }
        let httpEnabled = (settings[kCFNetworkProxiesHTTPEnable as String] as? NSNumber)?.intValue == 1
        if httpEnabled,
           (env["HTTP_PROXY"] ?? env["http_proxy"] ?? "").isEmpty,
           let host = settings[kCFNetworkProxiesHTTPProxy as String] as? String,
           let port = (settings[kCFNetworkProxiesHTTPPort as String] as? NSNumber)?.intValue,
           !host.isEmpty, port > 0 {
            env["HTTP_PROXY"] = "http://\(host):\(port)"
        }
        let httpsEnabled = (settings[kCFNetworkProxiesHTTPSEnable as String] as? NSNumber)?.intValue == 1
        if httpsEnabled,
           (env["HTTPS_PROXY"] ?? env["https_proxy"] ?? "").isEmpty,
           let host = settings[kCFNetworkProxiesHTTPSProxy as String] as? String,
           let port = (settings[kCFNetworkProxiesHTTPSPort as String] as? NSNumber)?.intValue,
           !host.isEmpty, port > 0 {
            env["HTTPS_PROXY"] = "http://\(host):\(port)"
        }
        if (env["NO_PROXY"] ?? env["no_proxy"] ?? "").isEmpty {
            var bypass = ["127.0.0.1", "localhost", "::1"]
            if let exceptions = settings[kCFNetworkProxiesExceptionsList as String] as? [String] {
                for item in exceptions where !item.isEmpty && !bypass.contains(item) {
                    bypass.append(item)
                }
            }
            env["NO_PROXY"] = bypass.joined(separator: ",")
        }
    }

    private func resolveDshBinary() -> String? {
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        let candidates = [
            ProcessInfo.processInfo.environment["RWC_DSH_BIN"] ?? "",
            "/opt/homebrew/bin/dsh",
            "/usr/local/bin/dsh",
            "\(home)/.npm-global/bin/dsh",
            "\(home)/.nvm/current/bin/dsh",
        ]
        for c in candidates where !c.isEmpty {
            if FileManager.default.isExecutableFile(atPath: c) {
                return c
            }
        }
        return nil
    }

    private func launchRwcEngine() {
        stopRwcEngine()
        guard let dshBin = resolveDshBinary() else {
            statusLabelItem.title = "Engine: dsh not found"
            showBootSplash(
                statusText: "dsh CLI not found on PATH. Install @deepseek-ai/dsh and run plugins/deepseek-harness/install_rwc_profile.sh.",
                isError: true
            )
            return
        }

        let port = findFreeLoopbackPort()
        activePort = port
        activeUrl = nil
        outputBuffer = ""

        let home = FileManager.default.homeDirectoryForCurrentUser.path
        var env = ProcessInfo.processInfo.environment
        let basePath = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:\(home)/.local/bin"
        env["PATH"] = (env["PATH"] ?? "").isEmpty ? basePath : "\(basePath):\(env["PATH"]!)"
        if (env["RWC_RUNTIME_DIR"] ?? "").isEmpty {
            env["RWC_RUNTIME_DIR"] = "\(home)/rwc-runtime"
        }
        applyMacSystemProxy(to: &env)

        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: dshBin)
        proc.arguments = ["--profile", "rwc", "--no-open", "--host", "127.0.0.1", "--port", String(port)]
        proc.environment = env
        let workspaceOverride = env["RWC_WORKSPACE_DIR"] ?? ""
        if !workspaceOverride.isEmpty && FileManager.default.fileExists(atPath: workspaceOverride) {
            proc.currentDirectoryURL = URL(fileURLWithPath: workspaceOverride)
        } else if FileManager.default.fileExists(atPath: "\(home)/rwc-runtime") {
            proc.currentDirectoryURL = URL(fileURLWithPath: "\(home)/rwc-runtime")
        } else {
            proc.currentDirectoryURL = URL(fileURLWithPath: home)
        }

        let pipe = Pipe()
        proc.standardOutput = pipe
        proc.standardError = pipe

        pipe.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            guard !data.isEmpty, let chunk = String(data: data, encoding: .utf8) else { return }
            DispatchQueue.main.async {
                self?.handleEngineOutput(chunk)
            }
        }

        proc.terminationHandler = { [weak self] p in
            pipe.fileHandleForReading.readabilityHandler = nil
            DispatchQueue.main.async {
                guard let self = self, !self.isTerminating else { return }
                self.statusLabelItem.title = "Engine: Stopped (rc=\(p.terminationStatus))"
                if self.activeUrl == nil {
                    self.showBootSplash(
                        statusText: "RWC engine exited (rc=\(p.terminationStatus)). Use View -> Restart RWC Engine.",
                        isError: true
                    )
                }
            }
        }

        do {
            try proc.run()
            dshProcess = proc
            statusLabelItem.title = "Engine: Booting (:\(port))..."
        } catch {
            statusLabelItem.title = "Engine: Launch failed"
            showBootSplash(statusText: "Failed to start RWC engine: \(error.localizedDescription)", isError: true)
        }
    }

    private func handleEngineOutput(_ chunk: String) {
        outputBuffer += chunk
        if activeUrl != nil { return }
        // Match `dsh web: http://127.0.0.1:<port>/?token=...`
        let pattern = #"http://127\.0\.0\.1:\d+/\?token=[A-Za-z0-9._~-]+"#
        if let range = outputBuffer.range(of: pattern, options: .regularExpression),
           let url = URL(string: String(outputBuffer[range])) {
            activeUrl = url
            self.statusLabelItem.title = "Engine: Live (127.0.0.1:\(self.activePort))"
            let req = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 30)
            self.webView.load(req)
        }
    }

    private func stopRwcEngine() {
        if let proc = dshProcess, proc.isRunning {
            proc.terminate()
            let deadline = Date().addingTimeInterval(2.0)
            while proc.isRunning && Date() < deadline {
                Thread.sleep(forTimeInterval: 0.05)
            }
            if proc.isRunning {
                Darwin.kill(proc.processIdentifier, SIGKILL)
            }
        }
        dshProcess = nil
    }

    // MARK: - WKWebView Delegates

    func webView(
        _ webView: WKWebView,
        createWebViewWith configuration: WKWebViewConfiguration,
        for navigationAction: WKNavigationAction,
        windowFeatures: WKWindowFeatures
    ) -> WKWebView? {
        if let url = navigationAction.request.url {
            NSWorkspace.shared.open(url)
        }
        return nil
    }

    func webView(
        _ webView: WKWebView,
        decidePolicyFor navigationAction: WKNavigationAction,
        decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
    ) {
        guard let url = navigationAction.request.url else {
            decisionHandler(.allow)
            return
        }
        let host = (url.host ?? "").lowercased()
        if url.scheme == "about" || host == "127.0.0.1" || host == "localhost" {
            decisionHandler(.allow)
            return
        }
        NSWorkspace.shared.open(url)
        decisionHandler(.cancel)
    }

    // MARK: - Actions

    @objc private func showWindow() {
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    @objc private func reloadWebView() {
        if let url = activeUrl {
            webView.load(URLRequest(url: url))
        } else {
            webView.reload()
        }
    }

    @objc private func copyLocalUrl() {
        guard let url = activeUrl else { return }
        let pb = NSPasteboard.general
        pb.clearContents()
        pb.setString(url.absoluteString, forType: .string)
    }

    @objc private func restartEngine() {
        showBootSplash(statusText: "Restarting RWC Sovereign Engine...")
        launchRwcEngine()
    }

    @objc private func quitApp() {
        isTerminating = true
        stopRwcEngine()
        NSApp.terminate(nil)
    }
}

let app = NSApplication.shared
let delegate = RwcAppDelegate()
app.delegate = delegate
app.run()
