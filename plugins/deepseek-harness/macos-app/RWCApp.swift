import AppKit
import CFNetwork
import Foundation
import WebKit

private let kAppVersion = "0.5.0"
private let kNativeHandlerName = "rwcNative"

private struct PreflightCheck {
    let id: String
    let labelZh: String
    let labelEn: String
    let ok: Bool
    let required: Bool
    let detail: String
}

final class RwcAppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
    private var window: NSWindow!
    private var webView: WKWebView!
    private var statusItem: NSStatusItem!
    private var statusLabelItem: NSMenuItem!
    private var dshProcess: Process?
    private var setupProcess: Process?
    private var activeUrl: URL?
    private var activePort: UInt16 = 0
    private var outputBuffer = ""
    private var isTerminating = false

    private var isZh: Bool {
        let lang = Locale.preferredLanguages.first?.lowercased() ?? "en"
        return lang.hasPrefix("zh")
    }

    private func t(_ zh: String, _ en: String) -> String {
        return isZh ? zh : en
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        setupMainMenu()
        setupStatusBarItem()
        setupMainWindow()
        bootOrShowOnboarding()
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
        stopSetupProcess()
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
        appMenu.addItem(withTitle: t("关于 RWC", "About RWC"), action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: t("隐藏 RWC", "Hide RWC"), action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: t("退出 RWC", "Quit RWC"), action: #selector(quitApp), keyEquivalent: "q")
        appMenuItem.submenu = appMenu

        let editMenuItem = NSMenuItem()
        mainMenu.addItem(editMenuItem)
        let editMenu = NSMenu(title: t("编辑", "Edit"))
        editMenu.addItem(withTitle: t("撤销", "Undo"), action: Selector(("undo:")), keyEquivalent: "z")
        editMenu.addItem(withTitle: t("重做", "Redo"), action: Selector(("redo:")), keyEquivalent: "Z")
        editMenu.addItem(NSMenuItem.separator())
        editMenu.addItem(withTitle: t("剪切", "Cut"), action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: t("拷贝", "Copy"), action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: t("粘贴", "Paste"), action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: t("全选", "Select All"), action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editMenuItem.submenu = editMenu

        let viewMenuItem = NSMenuItem()
        mainMenu.addItem(viewMenuItem)
        let viewMenu = NSMenu(title: t("视图", "View"))
        viewMenu.addItem(withTitle: t("刷新界面", "Reload RWC"), action: #selector(reloadWebView), keyEquivalent: "r")
        viewMenu.addItem(withTitle: t("重启 RWC 引擎", "Restart RWC Engine"), action: #selector(restartEngine), keyEquivalent: "R")
        viewMenu.addItem(withTitle: t("环境自检与初始化", "Environment Diagnostics"), action: #selector(showDiagnostics), keyEquivalent: "d")
        viewMenu.addItem(withTitle: t("打开运行时目录", "Open Runtime Folder"), action: #selector(openRuntimeFolder), keyEquivalent: "o")
        viewMenu.addItem(withTitle: t("复制本地地址", "Copy Local URL"), action: #selector(copyLocalUrl), keyEquivalent: "l")
        viewMenuItem.submenu = viewMenu

        let winMenuItem = NSMenuItem()
        mainMenu.addItem(winMenuItem)
        let winMenu = NSMenu(title: t("窗口", "Window"))
        winMenu.addItem(withTitle: t("显示 RWC 主窗口", "Show RWC Window"), action: #selector(showWindow), keyEquivalent: "1")
        winMenu.addItem(withTitle: t("最小化", "Minimize"), action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        winMenuItem.submenu = winMenu

        NSApp.mainMenu = mainMenu
    }

    private func setupStatusBarItem() {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let btn = statusItem.button {
            btn.title = "RWC"
            btn.font = NSFont.monospacedSystemFont(ofSize: 11.5, weight: .bold)
            btn.toolTip = "RWC Desktop v\(kAppVersion)"
        }
        let menu = NSMenu()
        statusLabelItem = NSMenuItem(title: t("引擎：正在检测...", "Engine: Checking..."), action: nil, keyEquivalent: "")
        statusLabelItem.isEnabled = false
        menu.addItem(statusLabelItem)
        menu.addItem(NSMenuItem.separator())
        menu.addItem(withTitle: t("显示 RWC 主窗口", "Show RWC Window"), action: #selector(showWindow), keyEquivalent: "")
        menu.addItem(withTitle: t("刷新界面", "Reload Interface"), action: #selector(reloadWebView), keyEquivalent: "")
        menu.addItem(withTitle: t("环境自检", "Environment Diagnostics"), action: #selector(showDiagnostics), keyEquivalent: "")
        menu.addItem(withTitle: t("打开运行时目录", "Open Runtime Folder"), action: #selector(openRuntimeFolder), keyEquivalent: "")
        menu.addItem(withTitle: t("复制本地地址", "Copy Local URL"), action: #selector(copyLocalUrl), keyEquivalent: "")
        menu.addItem(withTitle: t("重启 RWC 引擎", "Restart RWC Engine"), action: #selector(restartEngine), keyEquivalent: "")
        menu.addItem(NSMenuItem.separator())
        menu.addItem(withTitle: t("退出 RWC", "Quit RWC"), action: #selector(quitApp), keyEquivalent: "q")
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

        let userContent = WKUserContentController()
        userContent.add(self, name: kNativeHandlerName)

        let cfg = WKWebViewConfiguration()
        cfg.userContentController = userContent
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

    // MARK: - Preflight & Onboarding UI

    private func htmlEscape(_ s: String) -> String {
        return s
            .replacingOccurrences(of: "&", with: "&amp;")
            .replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;")
            .replacingOccurrences(of: "\"", with: "&quot;")
    }

    private func resolveExecutable(_ names: [String], extraCandidates: [String] = []) -> String? {
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        var candidates = extraCandidates
        let dirs = ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "\(home)/.npm-global/bin", "\(home)/.nvm/current/bin", "\(home)/.local/bin"]
        for d in dirs {
            for n in names {
                candidates.append("\(d)/\(n)")
            }
        }
        for c in candidates where !c.isEmpty {
            if FileManager.default.isExecutableFile(atPath: c) {
                return c
            }
        }
        return nil
    }

    private func resolveDshBinary() -> String? {
        let override = ProcessInfo.processInfo.environment["RWC_DSH_BIN"] ?? ""
        return resolveExecutable(["dsh"], extraCandidates: [override])
    }

    private func resolveRuntimeDir() -> String {
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        let raw = ProcessInfo.processInfo.environment["RWC_RUNTIME_DIR"] ?? ""
        return raw.isEmpty ? "\(home)/rwc-runtime" : raw
    }

    private func resolveProfileInstallerScript() -> String? {
        let envRepo = ProcessInfo.processInfo.environment["RWC_REPO_DIR"] ?? ""
        var candidates: [String] = []
        if !envRepo.isEmpty {
            candidates.append("\(envRepo)/plugins/deepseek-harness/install_rwc_profile.sh")
        }
        if let resPath = Bundle.main.resourcePath {
            candidates.append("\(resPath)/install_rwc_profile.sh")
        }
        for c in candidates where FileManager.default.isExecutableFile(atPath: c) || FileManager.default.fileExists(atPath: c) {
            return c
        }
        return nil
    }

    private func runPreflightChecks() -> [PreflightCheck] {
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        let nodeBin = resolveExecutable(["node"])
        let pyBin = resolveExecutable(["python3"])
        let dshBin = resolveDshBinary()
        let profilePatch = "\(home)/.dsh/profiles/rwc/cordis.patch.yml"
        let profileOk = FileManager.default.fileExists(atPath: profilePatch)
        let runtimeDir = resolveRuntimeDir()
        let runtimeOk = FileManager.default.fileExists(atPath: "\(runtimeDir)/WORLD_STATE.json")

        return [
            PreflightCheck(
                id: "node",
                labelZh: "Node.js 运行环境",
                labelEn: "Node.js Runtime",
                ok: nodeBin != nil,
                required: true,
                detail: nodeBin != nil ? t("已就绪", "Ready") : t("未检测到 node（建议 brew install node）", "Not found (brew install node)")
            ),
            PreflightCheck(
                id: "python3",
                labelZh: "Python 3 运行环境",
                labelEn: "Python 3 Runtime",
                ok: pyBin != nil,
                required: true,
                detail: pyBin != nil ? t("已就绪", "Ready") : t("未检测到 python3", "Not found")
            ),
            PreflightCheck(
                id: "dsh",
                labelZh: "本地引擎 CLI (dsh)",
                labelEn: "Local Engine CLI (dsh)",
                ok: dshBin != nil,
                required: true,
                detail: dshBin != nil ? t("已安装", "Installed") : t("未安装，请运行 npm i -g @deepseek-ai/dsh", "Missing: npm i -g @deepseek-ai/dsh")
            ),
            PreflightCheck(
                id: "profile",
                labelZh: "RWC 配置文件 (~/.dsh/profiles/rwc)",
                labelEn: "RWC Profile (~/.dsh/profiles/rwc)",
                ok: profileOk,
                required: true,
                detail: profileOk ? t("已配置", "Configured") : t("待初始化，运行 install_rwc_profile.sh", "Needs setup via install_rwc_profile.sh")
            ),
            PreflightCheck(
                id: "runtime",
                labelZh: "实例运行时目录 (~/rwc-runtime)",
                labelEn: "Instance Runtime (~/rwc-runtime)",
                ok: runtimeOk,
                required: false,
                detail: runtimeOk ? t("已初始化", "Initialized") : t("可选：首次连接硬件或工单前初始化", "Optional: initialize before hardware/work-orders")
            ),
        ]
    }

    private func bootOrShowOnboarding() {
        let checks = runPreflightChecks()
        let ready = checks.filter { $0.required }.allSatisfy { $0.ok }
        if ready {
            showBootSplash(statusText: t("正在启动本地设备与制造引擎...", "Starting local RWC engine..."))
            launchRwcEngine()
        } else {
            statusLabelItem.title = t("引擎：待初始化", "Engine: Setup Required")
            showOnboardingScreen(checks: checks, notice: nil, isError: false)
        }
    }

    private func showBootSplash(statusText: String, isError: Bool = false) {
        let color = isError ? "#FCA5A5" : "#FF875C"
        let escaped = htmlEscape(statusText)
        let actionHtml = isError
            ? "<div class='actions'><button onclick=\"window.webkit.messageHandlers.\(kNativeHandlerName).postMessage({action:'recheck'})\">\(htmlEscape(t("环境自检", "Diagnostics")))</button><button class='primary' onclick=\"window.webkit.messageHandlers.\(kNativeHandlerName).postMessage({action:'restart'})\">\(htmlEscape(t("重试启动", "Retry")))</button></div>"
            : ""
        let html = """
        <!doctype html>
        <html>
        <head><meta charset="utf-8" /><style>
        html,body{margin:0;height:100%;background:#0E1114;color:#F4F1EA;font-family:-apple-system,BlinkMacSystemFont,sans-serif;display:flex;align-items:center;justify-content:center;user-select:none;}
        .box{text-align:center;max-width:480px;padding:34px 36px;border:1px solid rgba(244,241,234,0.1);border-radius:14px;background:#121518;}
        .mark{width:54px;height:54px;margin:0 auto 16px;}
        .title{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:18px;font-weight:800;letter-spacing:0.18em;margin:0 0 8px;}
        .sub{font-size:13px;color:\(color);line-height:1.6;margin:0;}
        .actions{margin-top:18px;display:flex;gap:10px;justify-content:center;}
        button{padding:7px 14px;border-radius:7px;border:1px solid rgba(244,241,234,0.16);background:#171B20;color:#F4F1EA;font-size:12px;font-weight:600;cursor:pointer;}
        button.primary{background:rgba(255,84,22,0.18);border-color:rgba(255,84,22,0.5);}
        </style></head>
        <body><div class="box">
        <svg class="mark" viewBox="0 0 64 64" fill="none">
          <polygon points="18,4 46,4 60,18 60,46 46,60 18,60 4,46 4,18" fill="#121518" stroke="#FF5416" stroke-width="4"/>
          <path d="M18 24L32 16L46 24V40L32 48L18 40V24Z" stroke="#F4F1EA" stroke-width="3.2" stroke-linejoin="round"/>
          <path d="M32 16V32M32 32L45 24.5M32 32L19 24.5" stroke="#FF5416" stroke-width="3.2" stroke-linecap="round"/>
          <circle cx="32" cy="32" r="4.6" fill="#FF5416"/>
        </svg>
        <div class="title">RWC</div>
        <p class="sub">\(escaped)</p>
        \(actionHtml)
        </div></body></html>
        """
        DispatchQueue.main.async {
            self.webView.loadHTMLString(html, baseURL: nil)
        }
    }

    private func showOnboardingScreen(checks: [PreflightCheck], notice: String?, isError: Bool) {
        let ready = checks.filter { $0.required }.allSatisfy { $0.ok }
        let hasInstaller = resolveProfileInstallerScript() != nil
        var rowsHtml = ""
        for item in checks {
            let dotColor = item.ok ? "#22C55E" : (item.required ? "#F59E0B" : "#79828D")
            let badge = item.ok ? "✓" : (item.required ? "!" : "○")
            let label = htmlEscape(isZh ? item.labelZh : item.labelEn)
            let detail = htmlEscape(item.detail)
            rowsHtml += """
            <div class="row">
              <span class="dot" style="color:\(dotColor);border-color:\(dotColor)">\(badge)</span>
              <div class="meta">
                <div class="lbl">\(label)</div>
                <div class="det">\(detail)</div>
              </div>
            </div>
            """
        }
        let noticeHtml = notice.map {
            let col = isError ? "#FCA5A5" : "#86EFAC"
            let bg = isError ? "rgba(239,68,68,0.14)" : "rgba(34,197,94,0.12)"
            return "<div class='notice' style='color:\(col);background:\(bg)'>\(htmlEscape($0))</div>"
        } ?? ""

        let autoBtn = (!ready && hasInstaller)
            ? "<button class='primary' onclick=\"window.webkit.messageHandlers.\(kNativeHandlerName).postMessage({action:'autoSetup'})\">\(htmlEscape(t("一键初始化 RWC 配置", "Auto-Setup RWC Profile")))</button>"
            : ""
        let launchBtn = ready
            ? "<button class='primary' onclick=\"window.webkit.messageHandlers.\(kNativeHandlerName).postMessage({action:'launch'})\">\(htmlEscape(t("进入 RWC 工作台", "Launch RWC")))</button>"
            : ""

        let title = htmlEscape(ready ? t("RWC 环境自检通过", "RWC Environment Ready") : t("欢迎使用 RWC · 首次运行引导", "Welcome to RWC · First-Run Setup"))
        let subtitle = htmlEscape(ready
            ? t("所有核心组件均已就绪，可随时启动或重启本地引擎。", "All required components are ready.")
            : t("检测到部分本地依赖尚未初始化。完成以下检查后即可直接进入 RWC 控制台。", "Complete the required checks below to start the local RWC engine."))

        let html = """
        <!doctype html>
        <html>
        <head><meta charset="utf-8" /><style>
        html,body{margin:0;height:100%;background:#0E1114;color:#F4F1EA;font-family:-apple-system,BlinkMacSystemFont,sans-serif;display:flex;align-items:center;justify-content:center;}
        .card{width:min(560px,92vw);padding:26px 28px;border:1px solid rgba(244,241,234,0.1);border-radius:14px;background:#121518;box-sizing:border-box;}
        .hdr{display:flex;align-items:center;gap:12px;margin-bottom:14px;}
        .hdr svg{width:38px;height:38px;flex-shrink:0;}
        h1{margin:0;font-size:17px;font-weight:700;}
        .sub{margin:4px 0 0;font-size:12.5px;color:#B0B7C0;line-height:1.5;}
        .rows{display:flex;flex-direction:column;gap:8px;margin:16px 0;}
        .row{display:flex;align-items:center;gap:11px;padding:9px 11px;border-radius:8px;background:#171B20;border:1px solid rgba(244,241,234,0.06);}
        .dot{width:22px;height:22px;border-radius:50%;border:1.5px solid;display:inline-flex;align-items:center;justify-content:center;font-family:ui-monospace,monospace;font-size:11px;font-weight:700;flex-shrink:0;}
        .lbl{font-size:13px;font-weight:600;color:#F4F1EA;}
        .det{font-family:ui-monospace,monospace;font-size:11px;color:#8D96A3;margin-top:2px;}
        .notice{padding:9px 11px;border-radius:8px;font-size:12px;margin-bottom:12px;line-height:1.45;}
        .cmd{background:#0B0E11;border:1px solid rgba(244,241,234,0.08);border-radius:8px;padding:9px 11px;font-family:ui-monospace,monospace;font-size:11px;color:#CBD5E1;overflow-x:auto;margin-bottom:14px;}
        .actions{display:flex;flex-wrap:wrap;gap:8px;justify-content:flex-end;}
        button{padding:7px 13px;border-radius:7px;border:1px solid rgba(244,241,234,0.16);background:#171B20;color:#F4F1EA;font-size:12px;font-weight:600;cursor:pointer;}
        button.primary{background:rgba(255,84,22,0.2);border-color:rgba(255,84,22,0.55);}
        </style></head>
        <body><div class="card">
          <div class="hdr">
            <svg viewBox="0 0 64 64" fill="none">
              <polygon points="18,4 46,4 60,18 60,46 46,60 18,60 4,46 4,18" fill="#121518" stroke="#FF5416" stroke-width="4"/>
              <path d="M18 24L32 16L46 24V40L32 48L18 40V24Z" stroke="#F4F1EA" stroke-width="3.2" stroke-linejoin="round"/>
              <path d="M32 16V32M32 32L45 24.5M32 32L19 24.5" stroke="#FF5416" stroke-width="3.2" stroke-linecap="round"/>
              <circle cx="32" cy="32" r="4.6" fill="#FF5416"/>
            </svg>
            <div><h1>\(title)</h1><p class="sub">\(subtitle)</p></div>
          </div>
          \(noticeHtml)
          <div class="rows">\(rowsHtml)</div>
          <div class="cmd">git clone https://github.com/brianzhibo-design/RealWorldClaw.git &amp;&amp; bash RealWorldClaw/plugins/deepseek-harness/install_rwc_profile.sh</div>
          <div class="actions">
            <button onclick="window.webkit.messageHandlers.\(kNativeHandlerName).postMessage({action:'copySetupCmd'})">\(htmlEscape(t("复制安装命令", "Copy Setup Command")))</button>
            <button onclick="window.webkit.messageHandlers.\(kNativeHandlerName).postMessage({action:'recheck'})">\(htmlEscape(t("重新检测", "Recheck")))</button>
            \(autoBtn)
            \(launchBtn)
          </div>
        </div></body></html>
        """
        DispatchQueue.main.async {
            self.webView.loadHTMLString(html, baseURL: nil)
        }
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.name == kNativeHandlerName,
              let body = message.body as? [String: Any],
              let action = body["action"] as? String else { return }
        switch action {
        case "recheck":
            let checks = runPreflightChecks()
            showOnboardingScreen(checks: checks, notice: nil, isError: false)
        case "launch", "restart":
            showBootSplash(statusText: t("正在启动本地设备与制造引擎...", "Starting local RWC engine..."))
            launchRwcEngine()
        case "copySetupCmd":
            let pb = NSPasteboard.general
            pb.clearContents()
            pb.setString("git clone https://github.com/brianzhibo-design/RealWorldClaw.git && bash RealWorldClaw/plugins/deepseek-harness/install_rwc_profile.sh", forType: .string)
            showOnboardingScreen(checks: runPreflightChecks(), notice: t("已复制安装命令到剪贴板。", "Setup command copied to clipboard."), isError: false)
        case "autoSetup":
            runAutoProfileSetup()
        default:
            break
        }
    }

    private func runAutoProfileSetup() {
        guard let installer = resolveProfileInstallerScript() else {
            showOnboardingScreen(checks: runPreflightChecks(), notice: t("未找到本地 install_rwc_profile.sh，请复制命令运行。", "Local install_rwc_profile.sh not found."), isError: true)
            return
        }
        stopSetupProcess()
        showBootSplash(statusText: t("正在自动初始化 RWC 配置，请稍候...", "Initializing RWC profile..."))
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        var env = ProcessInfo.processInfo.environment
        let basePath = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:\(home)/.local/bin"
        env["PATH"] = (env["PATH"] ?? "").isEmpty ? basePath : "\(basePath):\(env["PATH"]!)"
        applyMacSystemProxy(to: &env)

        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/bin/bash")
        proc.arguments = [installer]
        proc.environment = env
        proc.terminationHandler = { [weak self] p in
            DispatchQueue.main.async {
                guard let self = self else { return }
                self.setupProcess = nil
                if p.terminationStatus == 0 {
                    self.bootOrShowOnboarding()
                } else {
                    self.showOnboardingScreen(
                        checks: self.runPreflightChecks(),
                        notice: self.t("自动初始化失败（退出码 \(p.terminationStatus)），请检查终端输出。", "Auto-setup exited with code \(p.terminationStatus)."),
                        isError: true
                    )
                }
            }
        }
        do {
            try proc.run()
            setupProcess = proc
        } catch {
            showOnboardingScreen(checks: runPreflightChecks(), notice: error.localizedDescription, isError: true)
        }
    }

    private func stopSetupProcess() {
        if let p = setupProcess, p.isRunning {
            p.terminate()
        }
        setupProcess = nil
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

    private func launchRwcEngine() {
        stopRwcEngine()
        guard let dshBin = resolveDshBinary() else {
            statusLabelItem.title = t("引擎：未安装 CLI", "Engine: dsh not found")
            showOnboardingScreen(checks: runPreflightChecks(), notice: nil, isError: false)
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
                self.statusLabelItem.title = self.t("引擎：已停止 (rc=\(p.terminationStatus))", "Engine: Stopped (rc=\(p.terminationStatus))")
                if self.activeUrl == nil {
                    self.showBootSplash(
                        statusText: self.t("RWC 引擎异常退出（代码 \(p.terminationStatus)），请点击重试或运行环境自检。", "RWC engine exited (rc=\(p.terminationStatus)). Click Retry or open Diagnostics."),
                        isError: true
                    )
                }
            }
        }

        do {
            try proc.run()
            dshProcess = proc
            statusLabelItem.title = t("引擎：启动中 (:\(port))...", "Engine: Booting (:\(port))...")
        } catch {
            statusLabelItem.title = t("引擎：启动失败", "Engine: Launch failed")
            showBootSplash(statusText: "\(t("引擎启动失败", "Failed to start RWC engine")): \(error.localizedDescription)", isError: true)
        }
    }

    private func handleEngineOutput(_ chunk: String) {
        outputBuffer += chunk
        if activeUrl != nil { return }
        let pattern = #"http://127\.0\.0\.1:\d+/\?token=[A-Za-z0-9._~-]+"#
        if let range = outputBuffer.range(of: pattern, options: .regularExpression),
           let url = URL(string: String(outputBuffer[range])) {
            activeUrl = url
            self.statusLabelItem.title = t("引擎：运行中 (127.0.0.1:\(self.activePort))", "Engine: Live (127.0.0.1:\(self.activePort))")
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

    @objc private func showDiagnostics() {
        showWindow()
        showOnboardingScreen(checks: runPreflightChecks(), notice: nil, isError: false)
    }

    @objc private func openRuntimeFolder() {
        let dir = resolveRuntimeDir()
        if FileManager.default.fileExists(atPath: dir) {
            NSWorkspace.shared.open(URL(fileURLWithPath: dir))
        } else {
            NSWorkspace.shared.open(FileManager.default.homeDirectoryForCurrentUser)
        }
    }

    @objc private func reloadWebView() {
        if let url = activeUrl {
            webView.load(URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 30))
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
        showBootSplash(statusText: t("正在重启本地引擎...", "Restarting RWC engine..."))
        launchRwcEngine()
    }

    @objc private func quitApp() {
        isTerminating = true
        stopSetupProcess()
        stopRwcEngine()
        NSApp.terminate(nil)
    }
}

let app = NSApplication.shared
let delegate = RwcAppDelegate()
app.delegate = delegate
app.run()
