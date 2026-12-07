import AppKit
import UniformTypeIdentifiers
import WebKit

private let assets: [String: (file: String, mime: String)] = [
    "/": ("index.html", "text/html"),
    "/bench": ("bench.html", "text/html"),
    "/bench.css": ("bench.css", "text/css"),
    "/bench.js": ("bench.js", "text/javascript"),
    "/integration": ("integration.html", "text/html"),
    "/calibration": ("calibration.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/integration.js": ("integration.js", "text/javascript"),
    "/calibration.js": ("calibration.js", "text/javascript"),
]

final class Stand: NSObject, NSApplicationDelegate, WKURLSchemeHandler, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandlerWithReply {
    private let resources = Bundle.main.resourceURL!
    private var window: NSWindow!
    private var webView: WKWebView!

    func applicationDidFinishLaunching(_ notification: Notification) {
        configureMenu()
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        configuration.setURLSchemeHandler(self, forURLScheme: "gatewaylab")
        let bridge = try! String(contentsOf: resources.appendingPathComponent("bridge.js"), encoding: .utf8)
        configuration.userContentController.addUserScript(
            WKUserScript(source: bridge, injectionTime: .atDocumentStart, forMainFrameOnly: true)
        )
        configuration.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "gateway")
        webView = WKWebView(frame: .zero, configuration: configuration)
        webView.navigationDelegate = self
        webView.uiDelegate = self
        window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 1120, height: 800),
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered, defer: false
        )
        window.title = "Виртуальный стенд автомобильного шлюза"
        window.minSize = NSSize(width: 680, height: 480)
        window.contentView = webView
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        webView.load(URLRequest(url: URL(string: "gatewaylab://stand/bench")!))
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    private func configureMenu() {
        let menu = NSMenu()
        let application = NSMenuItem()
        menu.addItem(application)
        application.submenu = NSMenu()
        application.submenu?.addItem(withTitle: "Завершить работу", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let edit = NSMenuItem()
        edit.submenu = NSMenu(title: "Правка")
        edit.submenu?.addItem(withTitle: "Вырезать", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.submenu?.addItem(withTitle: "Копировать", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.submenu?.addItem(withTitle: "Вставить", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.submenu?.addItem(withTitle: "Выбрать всё", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        menu.addItem(edit)
        NSApp.mainMenu = menu
    }

    func webView(_ webView: WKWebView, start urlSchemeTask: WKURLSchemeTask) {
        guard let url = urlSchemeTask.request.url, url.host == "stand",
              let asset = assets[url.path.isEmpty ? "/" : url.path],
              let data = try? Data(contentsOf: resources.appendingPathComponent("web").appendingPathComponent(asset.file)) else {
            urlSchemeTask.didFailWithError(URLError(.fileDoesNotExist))
            return
        }
        urlSchemeTask.didReceive(URLResponse(url: url, mimeType: asset.mime,
                                           expectedContentLength: data.count, textEncodingName: "utf-8"))
        urlSchemeTask.didReceive(data)
        urlSchemeTask.didFinish()
    }

    func webView(_ webView: WKWebView, stop urlSchemeTask: WKURLSchemeTask) {}

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.json]
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.beginSheetModal(for: window) { response in
            completionHandler(response == .OK ? panel.urls : nil)
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url else {
            decisionHandler(.cancel)
            return
        }
        if url.scheme == "gatewaylab", url.host == "stand" {
            decisionHandler(.allow)
        } else {
            decisionHandler(.cancel)
            if navigationAction.navigationType == .linkActivated, url.scheme == "https" {
                NSWorkspace.shared.open(url)
            }
        }
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?, String?) -> Void) {
        guard message.frameInfo.isMainFrame, message.frameInfo.request.url?.scheme == "gatewaylab",
              let request = message.body as? [String: String] else {
            replyHandler(nil, "Запрос отклонён")
            return
        }
        if let name = request["name"], let content = request["content"] {
            let panel = NSSavePanel()
            panel.nameFieldStringValue = name
            panel.beginSheetModal(for: window) { response in
                guard response == .OK, let url = panel.url else {
                    replyHandler(false, nil)
                    return
                }
                do {
                    try content.write(to: url, atomically: true, encoding: .utf8)
                    replyHandler(true, nil)
                } catch {
                    replyHandler(nil, "Не удалось сохранить отчёт. \(error.localizedDescription)")
                }
            }
            return
        }
        guard let path = request["path"], let body = request["body"], body.utf8.count <= 256 * 1024 else {
            replyHandler(nil, "Проверьте размер и формат запроса")
            return
        }
        let resources = self.resources
        DispatchQueue.global(qos: .userInitiated).async {
            do {
                let result = try runEngine(resources: resources, path: path, body: body)
                DispatchQueue.main.async { replyHandler(result, nil) }
            } catch {
                DispatchQueue.main.async { replyHandler(nil, "Не удалось запустить расчёт. \(error.localizedDescription)") }
            }
        }
    }
}

private func runEngine(resources: URL, path: String, body: String) throws -> Any {
    let runtime = resources.appendingPathComponent("Python")
    let process = Process()
    let input = Pipe(), output = Pipe()
    process.executableURL = runtime.appendingPathComponent("bin/python3.14")
    process.currentDirectoryURL = resources.appendingPathComponent("engine")
    process.environment = ["PYTHONHOME": runtime.path, "PYTHONUTF8": "1"]
    process.arguments = ["-s", "-B", "engine.py", path]
    process.standardInput = input
    process.standardOutput = output
    process.standardError = FileHandle.nullDevice
    try process.run()
    try input.fileHandleForWriting.write(contentsOf: Data(body.utf8))
    try input.fileHandleForWriting.close()
    let data = output.fileHandleForReading.readDataToEndOfFile()
    process.waitUntilExit()
    guard process.terminationStatus == 0 else { throw CocoaError(.executableLoad) }
    return try JSONSerialization.jsonObject(with: data)
}

let app = NSApplication.shared
let stand = Stand()
app.delegate = stand
app.setActivationPolicy(.regular)
app.run()
