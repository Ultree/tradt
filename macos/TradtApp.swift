import Cocoa
import WebKit
import UserNotifications

class AppDelegate: NSObject, NSApplicationDelegate, WKUIDelegate, WKNavigationDelegate, UNUserNotificationCenterDelegate {
    var window: NSWindow!
    var webView: WKWebView!
    var serverProcess: Process?
    var notifyTimer: Timer?
    var unGranted = false
    var activeBanner: NSPanel?
    var bannerDismissWork: DispatchWorkItem?

    let port = "18765"
    var baseURL: String { "http://127.0.0.1:\(port)" }

    func log(_ msg: String) {
        let line = "[\(Date())] \(msg)\n"
        if let data = line.data(using: .utf8) {
            let path = "/tmp/tradt_app.log"
            if FileManager.default.fileExists(atPath: path),
               let fh = FileHandle(forWritingAtPath: path) {
                fh.seekToEndOfFile()
                fh.write(data)
                fh.closeFile()
            } else {
                try? data.write(to: URL(fileURLWithPath: path))
            }
        }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        log("Tradt.app launching...")
        setupNativeNotifications()
        setupMenus()
        setupWindow()
        showStatusHTML("正在启动 Tradt 本地行情引擎...")
        ensureBackendAndLoad()
    }

    func setupNativeNotifications() {
        let center = UNUserNotificationCenter.current()
        center.delegate = self
        center.requestAuthorization(options: [.alert, .sound, .badge]) { granted, err in
            self.unGranted = granted
            self.log("UNUserNotificationCenter auth granted=\(granted) err=\(err?.localizedDescription ?? "none")")
        }
        notifyTimer = Timer.scheduledTimer(withTimeInterval: 0.35, repeats: true) { [weak self] _ in
            self?.pollNotifyQueue()
        }
    }

    func showDesktopBanner(title: String, subtitle: String, body: String) {
        DispatchQueue.main.async { [weak self] in
            guard let self = self else { return }
            self.bannerDismissWork?.cancel()
            self.activeBanner?.orderOut(nil)

            guard let screen = self.window?.screen ?? NSScreen.main ?? NSScreen.screens.first else { return }
            let vf = screen.visibleFrame
            let w: CGFloat = 360
            let hasSub = !subtitle.isEmpty
            let textX: CGFloat = 62
            let rightPad: CGFloat = 14
            let textW: CGFloat = w - textX - rightPad

            let bodyFont = NSFont.systemFont(ofSize: 12, weight: .regular)
            let measured = (body as NSString).boundingRect(
                with: NSSize(width: textW, height: 120),
                options: [.usesLineFragmentOrigin, .usesFontLeading],
                attributes: [.font: bodyFont]
            )
            let bodyH = max(20, ceil(measured.height) + 6)
            let topBlock: CGFloat = hasSub ? 48 : 30
            let h: CGFloat = max(76, topBlock + bodyH + 14)

            let finalX = floor(vf.maxX - w - 18)
            let finalY = floor(vf.maxY - h - 14)

            let panel = NSPanel(
                contentRect: NSRect(x: finalX, y: finalY, width: w, height: h),
                styleMask: [.borderless, .nonactivatingPanel],
                backing: .buffered,
                defer: false
            )
            panel.appearance = NSAppearance(named: .darkAqua)
            panel.isFloatingPanel = true
            panel.level = .statusBar
            panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .transient]
            panel.isOpaque = false
            panel.backgroundColor = .clear
            panel.hasShadow = true

            let bg = NSVisualEffectView(frame: NSRect(x: 0, y: 0, width: w, height: h))
            bg.material = .hudWindow
            bg.blendingMode = .behindWindow
            bg.state = .active
            bg.wantsLayer = true
            bg.layer?.cornerRadius = 16
            bg.layer?.masksToBounds = true
            bg.layer?.borderWidth = 0.8
            bg.layer?.borderColor = NSColor(calibratedWhite: 1.0, alpha: 0.16).cgColor

            // 左侧 Tradt 应用图标（标准 38x38 居中）
            let iconSize: CGFloat = 38
            let iconView = NSImageView(frame: NSRect(x: 14, y: (h - iconSize) / 2, width: iconSize, height: iconSize))
            iconView.image = NSApp.applicationIconImage
            iconView.imageScaling = .scaleProportionallyUpOrDown
            bg.addSubview(iconView)

            // 顶部标题 + 右侧「现在」时间字样（1:1 贴近 macOS 原生通知）
            let timeLbl = NSTextField(labelWithString: "现在")
            timeLbl.frame = NSRect(x: w - rightPad - 34, y: h - 26, width: 34, height: 15)
            timeLbl.alignment = .right
            timeLbl.font = NSFont.systemFont(ofSize: 11, weight: .regular)
            timeLbl.textColor = NSColor(calibratedWhite: 1.0, alpha: 0.45)
            bg.addSubview(timeLbl)

            let titleLbl = NSTextField(labelWithString: title.isEmpty ? "Tradt" : title)
            titleLbl.frame = NSRect(x: textX, y: h - 27, width: textW - 38, height: 17)
            titleLbl.font = NSFont.systemFont(ofSize: 13, weight: .semibold)
            titleLbl.textColor = NSColor(calibratedWhite: 1.0, alpha: 0.96)
            titleLbl.lineBreakMode = .byTruncatingTail
            bg.addSubview(titleLbl)

            if hasSub {
                let subLbl = NSTextField(labelWithString: subtitle)
                subLbl.frame = NSRect(x: textX, y: h - 46, width: textW, height: 17)
                subLbl.font = NSFont.systemFont(ofSize: 12, weight: .medium)
                subLbl.textColor = NSColor(calibratedWhite: 1.0, alpha: 0.88)
                subLbl.lineBreakMode = .byTruncatingTail
                bg.addSubview(subLbl)
            }

            let bodyLbl = NSTextField(wrappingLabelWithString: body)
            bodyLbl.frame = NSRect(x: textX, y: 12, width: textW, height: bodyH)
            bodyLbl.font = bodyFont
            bodyLbl.textColor = NSColor(calibratedWhite: 1.0, alpha: 0.74)
            bodyLbl.maximumNumberOfLines = 0
            bg.addSubview(bodyLbl)

            let clickOverlay = NSClickGestureRecognizer(target: self, action: #selector(self.onBannerClicked))
            bg.addGestureRecognizer(clickOverlay)

            panel.contentView = bg
            panel.setFrame(NSRect(x: finalX, y: finalY, width: w, height: h), display: true)
            panel.alphaValue = 0
            panel.orderFrontRegardless()
            self.activeBanner = panel

            NSSound(named: NSSound.Name("Glass"))?.play()

            NSAnimationContext.runAnimationGroup { ctx in
                ctx.duration = 0.2
                panel.animator().alphaValue = 1.0
            }

            let work = DispatchWorkItem { [weak self] in
                self?.dismissDesktopBanner()
            }
            self.bannerDismissWork = work
            DispatchQueue.main.asyncAfter(deadline: .now() + 5.0, execute: work)
        }
    }

    @objc func dismissDesktopBanner() {
        bannerDismissWork?.cancel()
        guard let panel = activeBanner else { return }
        NSAnimationContext.runAnimationGroup({ ctx in
            ctx.duration = 0.2
            panel.animator().alphaValue = 0
        }, completionHandler: {
            panel.orderOut(nil)
            if self.activeBanner === panel {
                self.activeBanner = nil
            }
        })
    }

    @objc func onBannerClicked() {
        dismissDesktopBanner()
        NSApp.activate(ignoringOtherApps: true)
        window?.makeKeyAndOrderFront(nil)
    }

    func pollNotifyQueue() {
        let qpath = "\(resolveDataDir())/notify_queue.jsonl"
        let fm = FileManager.default
        guard fm.fileExists(atPath: qpath),
              let raw = try? String(contentsOfFile: qpath, encoding: .utf8),
              !raw.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            return
        }
        try? "".write(toFile: qpath, atomically: true, encoding: .utf8)

        let lines = raw.components(separatedBy: .newlines).filter { !$0.trimmingCharacters(in: .whitespaces).isEmpty }
        let center = UNUserNotificationCenter.current()
        for line in lines {
            guard let data = line.data(using: .utf8),
                  let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                continue
            }
            let title = (obj["title"] as? String) ?? "Tradt"
            let sub = (obj["subtitle"] as? String) ?? ""
            let msg = (obj["message"] as? String) ?? ""

            if unGranted {
                let content = UNMutableNotificationContent()
                content.title = title
                if !sub.isEmpty { content.subtitle = sub }
                content.body = msg
                content.sound = .default
                let req = UNNotificationRequest(identifier: UUID().uuidString, content: content, trigger: nil)
                center.add(req) { err in
                    if err != nil {
                        self.showDesktopBanner(title: title, subtitle: sub, body: msg)
                    }
                }
            } else {
                // 未签名/未授权系统通知中心时，直接由 Tradt.app 弹出原生磨砂玻璃桌面横幅（带 Tradt 图标 + 提示音）
                showDesktopBanner(title: title, subtitle: sub, body: msg)
            }
        }
    }

    func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        willPresent notification: UNNotification,
        withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void
    ) {
        if #available(macOS 11.0, *) {
            completionHandler([.banner, .list, .sound])
        } else {
            completionHandler([.alert, .sound])
        }
    }

    func makeActionItem(_ title: String, actionId: String, key: String = "", mods: NSEvent.ModifierFlags = [.command]) -> NSMenuItem {
        let item = NSMenuItem(title: title, action: #selector(handleWebMenuAction(_:)), keyEquivalent: key)
        item.target = self
        item.representedObject = actionId
        if !key.isEmpty {
            item.keyEquivalentModifierMask = mods
        }
        return item
    }

    @objc func handleWebMenuAction(_ sender: NSMenuItem) {
        guard let actionId = sender.representedObject as? String else { return }
        let js = "window.tradtMenuAction && window.tradtMenuAction('\(actionId)');"
        webView.evaluateJavaScript(js, completionHandler: nil)
    }

    @objc func showAbout() {
        let alert = NSAlert()
        alert.messageText = "Tradt 2.0"
        alert.informativeText = "A股右侧趋势看盘与多策略分析桌面终端\n支持分时/日K/周K、五档盘口、资金雷达、汪汪队宽基观测、仓位计算器与 AI 投研分析。"
        alert.addButton(withTitle: "好")
        alert.runModal()
    }

    func setupMenus() {
        let mainMenu = NSMenu()

        // 1. Tradt 应用菜单
        let appItem = NSMenuItem()
        mainMenu.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(makeActionItem("关于 Tradt", actionId: "open_about"))
        appMenu.addItem(makeActionItem("检查版本更新...", actionId: "open_update"))
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(makeActionItem("AI 模型设置...", actionId: "open_ai_cfg", key: ","))
        appMenu.addItem(NSMenuItem.separator())
        let reloadWeb = NSMenuItem(title: "刷新界面", action: #selector(reloadPage), keyEquivalent: "r")
        reloadWeb.target = self
        appMenu.addItem(reloadWeb)
        appMenu.addItem(makeActionItem("刷新当前行情", actionId: "refresh_all", key: "r", mods: [.command, .shift]))
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "隐藏 Tradt", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "退出 Tradt", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu

        // 2. 编辑菜单（保证 ⌘C / ⌘V / ⌘A 正常使用）
        let editItem = NSMenuItem()
        mainMenu.addItem(editItem)
        let editMenu = NSMenu(title: "编辑")
        editMenu.addItem(withTitle: "撤销", action: Selector(("undo:")), keyEquivalent: "z")
        editMenu.addItem(withTitle: "重做", action: Selector(("redo:")), keyEquivalent: "Z")
        editMenu.addItem(NSMenuItem.separator())
        editMenu.addItem(withTitle: "剪切", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "复制", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "粘贴", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "全选", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = editMenu

        // 3. 视图菜单（主页面切换 / K线周期 / 面板开关）
        let viewItem = NSMenuItem()
        mainMenu.addItem(viewItem)
        let viewMenu = NSMenu(title: "视图")
        viewMenu.addItem(makeActionItem("个股看盘", actionId: "view_stock", key: "1"))
        viewMenu.addItem(makeActionItem("资金雷达", actionId: "view_market", key: "2"))
        viewMenu.addItem(makeActionItem("宽基观测", actionId: "view_national", key: "3"))
        viewMenu.addItem(makeActionItem("全球股市", actionId: "view_global", key: "4"))
        viewMenu.addItem(makeActionItem("今日热点", actionId: "view_hot", key: "5"))
        viewMenu.addItem(NSMenuItem.separator())
        viewMenu.addItem(makeActionItem("分时图", actionId: "period_intraday", key: "1", mods: [.option]))
        viewMenu.addItem(makeActionItem("日K线", actionId: "period_day", key: "2", mods: [.option]))
        viewMenu.addItem(makeActionItem("周K线", actionId: "period_week", key: "3", mods: [.option]))
        viewMenu.addItem(NSMenuItem.separator())
        viewMenu.addItem(makeActionItem("折叠 / 展开左侧栏", actionId: "toggle_sidebar", key: "\\"))
        viewMenu.addItem(makeActionItem("打开 / 关闭 AI 分析", actionId: "toggle_ai", key: "j"))
        viewMenu.addItem(makeActionItem("显示 / 隐藏五档盘口", actionId: "toggle_orderbook", key: "b"))
        viewMenu.addItem(makeActionItem("显示 / 隐藏 MACD 副图", actionId: "toggle_macd", key: "d"))
        viewMenu.addItem(makeActionItem("展开 / 还原底部面板", actionId: "toggle_bottom", key: "e"))
        viewItem.submenu = viewMenu

        // 4. 功能菜单（核心交易与 AI 工具）
        let toolItem = NSMenuItem()
        mainMenu.addItem(toolItem)
        let toolMenu = NSMenu(title: "功能")
        toolMenu.addItem(makeActionItem("扫描自选信号", actionId: "scan_watchlist", key: "s", mods: [.command, .shift]))
        toolMenu.addItem(makeActionItem("仓位 & 盈亏比计算器", actionId: "open_calc", key: "k"))
        toolMenu.addItem(makeActionItem("录入 / 修改持仓...", actionId: "open_add_pos", key: "n"))
        toolMenu.addItem(NSMenuItem.separator())
        toolMenu.addItem(makeActionItem("左侧切到「我的自选」", actionId: "sb_watchlist"))
        toolMenu.addItem(makeActionItem("左侧切到「我的持仓」", actionId: "sb_positions"))
        toolMenu.addItem(NSMenuItem.separator())
        toolMenu.addItem(makeActionItem("AI 大盘分析", actionId: "ai_market", key: "1", mods: [.command, .shift]))
        toolMenu.addItem(makeActionItem("AI 持仓体检", actionId: "ai_portfolio", key: "2", mods: [.command, .shift]))
        toolMenu.addItem(makeActionItem("AI 诊当前股", actionId: "ai_stock", key: "3", mods: [.command, .shift]))
        toolMenu.addItem(NSMenuItem.separator())
        toolMenu.addItem(makeActionItem("测试 Mac 桌面弹窗预警", actionId: "test_notify"))
        toolItem.submenu = toolMenu

        // 5. 底部看板菜单（直达 7 个分析标签）
        let panelItem = NSMenuItem()
        mainMenu.addItem(panelItem)
        let panelMenu = NSMenu(title: "看板")
        panelMenu.addItem(makeActionItem("盘面诊断", actionId: "tab_diagnosis"))
        panelMenu.addItem(makeActionItem("资金流向", actionId: "tab_fundflow"))
        panelMenu.addItem(makeActionItem("策略信号", actionId: "tab_backtest"))
        panelMenu.addItem(makeActionItem("我的策略", actionId: "tab_strategies"))
        panelMenu.addItem(makeActionItem("买卖记录", actionId: "tab_trades"))
        panelMenu.addItem(makeActionItem("弹窗预警", actionId: "tab_alerts"))
        panelMenu.addItem(makeActionItem("最新资讯", actionId: "tab_news"))
        panelItem.submenu = panelMenu

        // 6. 窗口菜单
        let winItem = NSMenuItem()
        mainMenu.addItem(winItem)
        let winMenu = NSMenu(title: "窗口")
        winMenu.addItem(withTitle: "最小化", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        winMenu.addItem(withTitle: "缩放", action: #selector(NSWindow.performZoom(_:)), keyEquivalent: "")
        winItem.submenu = winMenu
        NSApp.windowsMenu = winMenu

        // 7. 帮助菜单
        let helpItem = NSMenuItem()
        mainMenu.addItem(helpItem)
        let helpMenu = NSMenu(title: "帮助")
        helpMenu.addItem(makeActionItem("问题反馈...", actionId: "open_feedback"))
        helpMenu.addItem(makeActionItem("版本更新...", actionId: "open_update"))
        helpMenu.addItem(NSMenuItem.separator())
        helpMenu.addItem(makeActionItem("关于 Tradt", actionId: "open_about"))
        helpItem.submenu = helpMenu

        NSApp.mainMenu = mainMenu
    }

    func setupWindow() {
        let screenFrame = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let w = min(1480.0, screenFrame.width * 0.92)
        let h = min(920.0, screenFrame.height * 0.92)
        let rect = NSRect(
            x: screenFrame.midX - w / 2.0,
            y: screenFrame.midY - h / 2.0,
            width: w,
            height: h
        )

        window = NSWindow(
            contentRect: rect,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.title = ""
        window.titleVisibility = .hidden
        window.appearance = NSAppearance(named: .darkAqua)
        window.backgroundColor = NSColor(calibratedRed: 0.043, green: 0.059, blue: 0.090, alpha: 1.0)

        let config = WKWebViewConfiguration()
        config.preferences.setValue(true, forKey: "developerExtrasEnabled")
        webView = WKWebView(frame: NSRect(x: 0, y: 0, width: w, height: h), configuration: config)
        webView.uiDelegate = self
        webView.navigationDelegate = self
        window.contentView = webView

        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func showStatusHTML(_ text: String) {
        let html = """
        <!doctype html><html><body style="background:#0b0f17;color:#94a3b8;font-family:-apple-system,sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;flex-direction:column;gap:12px;">
        <div style="font-size:36px;font-weight:800;color:#fff;letter-spacing:-1px;">Tradt<span style="color:#ef4444;">.</span></div>
        <div style="font-size:14px;">\(text)</div>
        </body></html>
        """
        webView.loadHTMLString(html, baseURL: nil)
    }

    func resolveBackendDir() -> String {
        if let resPath = Bundle.main.resourcePath {
            let bundled = "\(resPath)/backend"
            if FileManager.default.fileExists(atPath: "\(bundled)/server.py") {
                return bundled
            }
        }
        return Bundle.main.bundlePath
    }

    func resolvePythonPath() -> String {
        let candidates = [
            "/opt/homebrew/bin/python3",
            "/usr/local/bin/python3",
            "/Library/Frameworks/Python.framework/Versions/Current/bin/python3",
            "/usr/bin/python3",
        ]
        for p in candidates {
            if FileManager.default.isExecutableFile(atPath: p) {
                let test = Process()
                test.executableURL = URL(fileURLWithPath: p)
                test.arguments = ["-c", "import sys"]
                test.standardOutput = FileHandle.nullDevice
                test.standardError = FileHandle.nullDevice
                if (try? test.run()) != nil {
                    test.waitUntilExit()
                    if test.terminationStatus == 0 {
                        return p
                    }
                }
            }
        }
        return "/usr/bin/python3"
    }

    func resolveDataDir() -> String {
        let appSup = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first!
        let dir = appSup.appendingPathComponent("Tradt", isDirectory: true).path
        try? FileManager.default.createDirectory(atPath: dir, withIntermediateDirectories: true)
        return dir
    }

    func checkHealth(completion: @escaping (Bool) -> Void) {
        guard let url = URL(string: "\(baseURL)/api/health") else {
            completion(false)
            return
        }
        var req = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 1.2)
        req.httpMethod = "GET"
        URLSession.shared.dataTask(with: req) { _, resp, err in
            let code = (resp as? HTTPURLResponse)?.statusCode ?? -1
            let ok = (err == nil) && (code == 200)
            DispatchQueue.main.async { completion(ok) }
        }.resume()
    }

    func ensureBackendAndLoad() {
        checkHealth { [weak self] healthy in
            guard let self = self else { return }
            if healthy {
                self.log("backend already running on \(self.port)")
                self.loadHome()
                return
            }
            self.startLocalServer()
            self.waitForServer(retries: 35)
        }
    }

    func startLocalServer() {
        let backendDir = resolveBackendDir()
        let pyPath = resolvePythonPath()
        let dataDir = resolveDataDir()

        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: pyPath)
        proc.arguments = ["\(backendDir)/server.py"]
        proc.currentDirectoryURL = URL(fileURLWithPath: backendDir)
        var env = ProcessInfo.processInfo.environment
        env["PORT"] = port
        env["TRADT_DATA_DIR"] = dataDir
        env["TRADT_NATIVE_NOTIFY"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        proc.environment = env
        proc.standardOutput = FileHandle.nullDevice
        proc.standardError = FileHandle.nullDevice
        do {
            try proc.run()
            self.serverProcess = proc
            log("started bundled server pid=\(proc.processIdentifier) dir=\(backendDir) data=\(dataDir)")
        } catch {
            log("startLocalServer failed: \(error.localizedDescription)")
            showStatusHTML("启动本地行情引擎失败：\(error.localizedDescription)")
        }
    }

    func waitForServer(retries: Int) {
        if retries <= 0 {
            log("waitForServer timed out")
            showStatusHTML("本地行情服务启动超时，请按 ⌘R 重试。")
            return
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.2) { [weak self] in
            guard let self = self else { return }
            self.checkHealth { ok in
                if ok {
                    self.log("backend ready!")
                    self.loadHome()
                } else {
                    self.waitForServer(retries: retries - 1)
                }
            }
        }
    }

    func loadHome() {
        log("loading \(baseURL)")
        if let url = URL(string: baseURL) {
            webView.load(URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 15))
        }
    }

    @objc func reloadPage() {
        webView.reloadFromOrigin()
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        log("didFinish url=\(webView.url?.absoluteString ?? "nil")")
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        log("didFail: \(error.localizedDescription)")
        showStatusHTML("页面加载失败：\(error.localizedDescription)")
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        log("didFailProvisional: \(error.localizedDescription)")
        showStatusHTML("无法连接到本地服务：\(error.localizedDescription)")
    }

    func webView(
        _ webView: WKWebView,
        decidePolicyFor navigationAction: WKNavigationAction,
        decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
    ) {
        if let url = navigationAction.request.url, let scheme = url.scheme?.lowercased() {
            if scheme == "mailto" {
                NSWorkspace.shared.open(url)
                decisionHandler(.cancel)
                return
            }
            if (scheme == "http" || scheme == "https"), url.host != "127.0.0.1" && url.host != "localhost" {
                NSWorkspace.shared.open(url)
                decisionHandler(.cancel)
                return
            }
        }
        decisionHandler(.allow)
    }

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
        runJavaScriptAlertPanelWithMessage message: String,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping () -> Void
    ) {
        let alert = NSAlert()
        alert.messageText = "Tradt"
        alert.informativeText = message
        alert.addButton(withTitle: "确定")
        alert.runModal()
        completionHandler()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        return true
    }

    func applicationWillTerminate(_ notification: Notification) {
        if let proc = serverProcess, proc.isRunning {
            proc.terminate()
        }
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let delegate = AppDelegate()
app.delegate = delegate
app.run()
