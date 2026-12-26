import AppKit
import WebKit
import Metal
import UniformTypeIdentifiers

final class Studio: NSObject, NSApplicationDelegate, WKUIDelegate, WKNavigationDelegate, WKScriptMessageHandler, WKScriptMessageHandlerWithReply {
    let root = Bundle.main.bundleURL.deletingLastPathComponent().standardizedFileURL
    let service = Process()
    var window: NSWindow!
    var web: WKWebView!
    var endpoint: URL?
    var quitting = false
    private lazy var layout = ProjectFolders(root)
    private lazy var taskLog = TaskLog(layout.history)
    var folderAccess: URL?
    var grantedModels = [String:URL]()
    var pendingModels = [String:URL]()
    func add(_ menu:NSMenu,_ title:String,_ selector:Selector,_ key:String="") {
        let item=menu.addItem(withTitle:title, action:selector,keyEquivalent:key)
        item.target=self
    }
    func menu(_ name:String) -> NSMenu {
        let item=NSMenuItem()
        NSApp.mainMenu!.addItem(item)
        let m=NSMenu(title:name)
        item.submenu=m
        return m
    }
    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.mainMenu=NSMenu()
        let app=menu("Stargate")
        add(app,"关于 Stargate",#selector(about))
        app.addItem(.separator())
        app.addItem(withTitle:"隐藏 Stargate",action:#selector(NSApplication.hide(_:)),keyEquivalent:"h")
        app.addItem(withTitle:"退出 Stargate",action:#selector(NSApplication.terminate(_:)),keyEquivalent:"q")
        let edit=menu("编辑")
        for (k,title,sel) in [("z","撤销","undo:"),("x","剪切","cut:"),("c","拷贝","copy:"),("v","粘贴","paste:"),("a","全选","selectAll:")] {
            edit.addItem(withTitle:title,action:NSSelectorFromString(sel),keyEquivalent:k)
        }
        let tools=menu("工作台")
        add(tools,"图片生成…",#selector(showImages),"i")
        add(tools,"模型路径…",#selector(showModelPaths),",")
        add(tools,"恢复最近一次视频参数",#selector(reopenVideo))
        add(tools,"任务日志…",#selector(showTaskLog),"l")
        add(tools,"打开作品目录",#selector(output),"o")
        add(tools,"打开模型目录",#selector(models))
        add(tools,"关联外置模型…",#selector(link))
        tools.addItem(.separator())
        add(tools,"测试 RelayVSR 2×（6 帧）",#selector(test))
        add(tools,"测试 Viggle 模型（5 帧色卡）",#selector(testViggle))
        add(tools,"测试 Metal 生成（1 秒）",#selector(testH3))
        add(tools,"测试 FL2VA INT8（1 秒）",#selector(testINT8))
        add(tools,"测试 Ref2V Turbo（4 步）",#selector(testReference))
        add(tools,"重新加载工作台",#selector(reload),"r")
        let rect=NSScreen.main?.visibleFrame ?? NSRect(x:0,y:0,width:1440,height:900)
        window=NSWindow(contentRect:NSRect(x:0,y:0,width:min(1530,rect.width-32),height:min(1020,rect.height-35)),styleMask:[.titled,.closable,.miniaturizable,.resizable],backing:.buffered,defer:false)
        window.minSize=NSSize(width:960,height:640)
        window.title="Stargate · Apple Silicon"
        window.isReleasedWhenClosed=false
        NotificationCenter.default.addObserver(self,selector:#selector(closeTaskLog),name:NSWindow.willCloseNotification,object:window)
        let config=WKWebViewConfiguration()
        config.userContentController.add(self,name:"folders")
        config.userContentController.addScriptMessageHandler(self,contentWorld:.page,name:"modelPicker")
        config.mediaTypesRequiringUserActionForPlayback=[]
        web=WKWebView(frame:.zero,configuration:config)
        web.uiDelegate=self
        web.navigationDelegate=self
        window.contentView=web
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
        if let bookmark=UserDefaults.standard.data(forKey:"studioRoot") {
            var stale=false
            if let u=try? URL(resolvingBookmarkData:bookmark,options:[.withSecurityScope,.withoutUI],relativeTo:nil,bookmarkDataIsStale:&stale), !stale, u.standardizedFileURL.path==root.path, u.startAccessingSecurityScopedResource() {
                folderAccess=u
                start()
                return
            }
        }
        DispatchQueue.main.async {self.choose()}
    }
    func choose(){
        let panel=NSOpenPanel()
        panel.canChooseFiles=false
        panel.canChooseDirectories=true
        panel.allowsMultipleSelection=false
        panel.prompt="打开项目"
        panel.message="请选择 Stargate 所在的项目文件夹 \(root.lastPathComponent)，以读取本地模型和保存作品。"
        panel.directoryURL=root
        panel.beginSheetModal(for:window){ response in
            guard response == .OK, let u=panel.url else {NSApp.terminate(nil);return}
            if u.standardizedFileURL.path != self.root.path {self.choose();return}
            if let data=try? u.bookmarkData(options:.withSecurityScope,includingResourceValuesForKeys:nil,relativeTo:nil) {
                UserDefaults.standard.set(data,forKey:"studioRoot")
            }
            self.start()
        }
    }
    func start(){
        syncModelAccess()
        let out=Pipe()
        let err=Pipe()
        let res=Bundle.main.resourceURL!
        service.executableURL=URL(fileURLWithPath:"/usr/bin/python3")
        service.arguments=["-ISBu",res.appendingPathComponent("studio_server.py").path,root.path]
        service.standardOutput=out
        service.standardError=err
        service.standardInput=FileHandle.nullDevice
        service.currentDirectoryURL=root
        var env=ProcessInfo.processInfo.environment
        env["STARGATE_GPU"]=MTLCreateSystemDefaultDevice()?.name ?? "Metal unavailable"
        env["STARGATE_RAM"]=String(ProcessInfo.processInfo.physicalMemory)
        service.environment=env
        service.terminationHandler={ _ in
            let reason=String(data:err.fileHandleForReading.readDataToEndOfFile(),encoding:.utf8) ?? ""
            DispatchQueue.main.async {if !self.quitting {self.alert("本地服务已停止",String(reason.suffix(700)))}}
        }
        do{try service.run()}catch{alert("无法启动",error.localizedDescription);return}
        DispatchQueue.global().async {
            let line=String(data:out.fileHandleForReading.availableData,encoding:.utf8)?.trimmingCharacters(in:.whitespacesAndNewlines) ?? ""
            guard let url=URL(string:line),url.host=="127.0.0.1",url.scheme=="http",url.port != nil else{return}
            DispatchQueue.main.async {self.endpoint=url;self.web.load(URLRequest(url:url))}
        }
    }
    func alert(_ title:String,_ text:String){
        let a=NSAlert()
        a.messageText=title
        a.informativeText=text
        a.runModal()
    }
    @objc func about(){alert("Stargate · Apple Silicon","本机视频与图片工作台。常规生成使用 Metal。高级采样、Viggle 与 RelayVSR 使用实验性 MPS 路径。可从工作台打开作品目录。")}
    @objc func showTaskLog(){taskLog.show()}
    @objc func closeTaskLog(){taskLog.close()}
    @objc func models(){ NSWorkspace.shared.open(layout.runtime.appendingPathComponent("weights")) }
    @objc func reopenVideo(){web.evaluateJavaScript("window.reopenVideo?.(); void 0")}
    @objc func showImages(){web.evaluateJavaScript("window.showImageStudio?.(); void 0")}
    @objc func showModelPaths(){web.evaluateJavaScript("window.showModelPaths?.(); void 0")}
    func syncModelAccess(){
        let settings=layout.runtime.appendingPathComponent("model-paths.json")
        guard let data=try? Data(contentsOf:settings),
              let doc=try? JSONSerialization.jsonObject(with:data) as? [String:Any],
              let slots=doc["slots"] as? [String:[String:Any]] else{return}
        let wanted=Set(slots.values.compactMap{$0["path"] as? String})
        let defaults=UserDefaults.standard
        let key="modelAccess:"+root.path
        var saved=(defaults.dictionary(forKey:key) as? [String:Data] ?? [:]).filter{wanted.contains($0.key)}
        for path in Array(grantedModels.keys) where !wanted.contains(path) {
            grantedModels.removeValue(forKey:path)?.stopAccessingSecurityScopedResource()
        }
        for path in wanted {
            if let url=pendingModels[path],
               let bookmark=try? url.bookmarkData(options:[.withSecurityScope,.securityScopeAllowOnlyReadAccess],
                                                  includingResourceValuesForKeys:nil,relativeTo:nil) {
                saved[path]=bookmark
            }
            var stale=false
            if grantedModels[path]==nil,let bookmark=saved[path],
               let url=try? URL(resolvingBookmarkData:bookmark,options:[.withSecurityScope,.withoutUI,.withoutMounting],
                                relativeTo:nil,bookmarkDataIsStale:&stale),
               url.path==path,url.startAccessingSecurityScopedResource() {
                grantedModels[path]=url
            }
        }
        defaults.set(saved,forKey:key)
        pendingModels.removeAll()
    }
    func userContentController(_ controller:WKUserContentController,didReceive message:WKScriptMessage,
                               replyHandler:@escaping(Any?,String?)->Void) {
        guard message.frameInfo.isMainFrame, web.url==endpoint,
              let body=message.body as? [String:String],let slot=body["slot"] else {
            replyHandler(nil,"无法打开选择器");return
        }
        let panel=NSOpenPanel()
        let isFolder=slot=="image"
        panel.title=isFolder ? "选择 Qwen-Image 2.1 模型文件夹" : "选择模型文件"
        panel.prompt="选择"
        panel.canChooseDirectories=isFolder
        panel.canChooseFiles = !isFolder
        panel.allowsMultipleSelection=false
        panel.resolvesAliases=true
        let extensions=slot=="clip" ? ["gguf"] : (["fl2va","ref2va"].contains(slot) ? ["gguf","safetensors"] : ["safetensors"])
        if !isFolder {panel.allowedContentTypes=extensions.compactMap{UTType(filenameExtension:$0)}}
        let current=((body["path"] ?? "") as NSString).expandingTildeInPath
        if current.hasPrefix("/") {panel.directoryURL=URL(fileURLWithPath:current).deletingLastPathComponent()}
        panel.beginSheetModal(for:window){result in
            if result == .OK,let u=panel.url?.resolvingSymlinksInPath() {
                self.pendingModels[u.path]=u
                replyHandler(u.path,nil)
            } else {replyHandler(nil,nil)}
        }
    }
    @objc func output(){ NSWorkspace.shared.open(layout.history) }
    @objc func reload(){if let u=endpoint {web.load(URLRequest(url:u))}}
    @objc func link(){
        let p=NSOpenPanel()
        p.allowsMultipleSelection=true
        p.message="关联已解压的 HyperFlow、MiniMax H3 Turbo LoRA 或 H3 Qwen3 GGUF 文件。只创建符号链接，请保留外置盘。"
        guard p.runModal() == .OK else{return}
        for url in p.urls {
            let n=url.lastPathComponent.lowercased()
            guard ["safetensors","gguf"].contains(url.pathExtension.lowercased()),(n.hasPrefix("minimax_h3_") || (n.hasPrefix("qwen3") && n.contains("h3"))) else {alert("无法识别该模型",url.lastPathComponent);continue}
            do {try FileManager.default.createSymbolicLink(at:layout.runtime.appendingPathComponent("weights").appendingPathComponent(url.lastPathComponent),withDestinationURL:url)} catch {alert("关联失败",error.localizedDescription)}
        }
        web.evaluateJavaScript("refreshConfiguredModels(); void 0")
    }
    @objc func test(){runTest("test_relay")}
    @objc func testViggle(){runTest("test_viggle")}
    @objc func testH3(){runTest("test_metal")}
    @objc func testINT8(){runTest("test_int8")}
    @objc func testReference(){runTest("test_ref_turbo")}
    func runTest(_ kind:String){
        guard endpoint != nil else{return}
        web.evaluateJavaScript("""
        api("/api/\(kind)",{method:"POST"}).then(x=>{state.activeJobs.push(x.job_id);addGenPlaceholder(x.job_id);startJobPolling();syncGenerateButton();toast("已提交本机测试","success")}).catch(e=>toast(e.message,"error"));void 0
        """){_,e in if let e=e {self.alert("测试未启动",e.localizedDescription)}}
    }
    func userContentController(_ userContentController:WKUserContentController,didReceive message:WKScriptMessage){
        guard message.frameInfo.isMainFrame,let x=message.body as? String else{return}
        if x=="taskLog" {showTaskLog()}
        if x=="models" {models()}
        if x=="pathsSaved" {syncModelAccess()}
        if x=="pathsCancelled" {pendingModels.removeAll()}
        if x=="history" {output()}
        if x.range(of: #"^image:[0-9]{8}-[0-9]{6}-[0-9a-f]{8}\.png$"#,options:.regularExpression) != nil {
            let job=String(x.dropFirst(6).dropLast(4))
            let url=layout.history.appendingPathComponent("\(job)/image.png")
            NSWorkspace.shared.activateFileViewerSelecting([url])
        }
    }
    func webView(_ w:WKWebView,decidePolicyFor action:WKNavigationAction,decisionHandler:@escaping (WKNavigationActionPolicy)->Void){
        decisionHandler(action.request.url == endpoint ? .allow:.cancel)
    }
    func webView(_ webView:WKWebView,runOpenPanelWith parameters:WKOpenPanelParameters,initiatedByFrame frame:WKFrameInfo,completionHandler:@escaping ([URL]?)->Void){
        let p=NSOpenPanel()
        p.allowsMultipleSelection=parameters.allowsMultipleSelection
        p.canChooseDirectories=false
        p.beginSheetModal(for:window){res in completionHandler(res == .OK ? p.urls:nil)}
    }
    func webView(_ webView:WKWebView,runJavaScriptConfirmPanelWithMessage message:String,initiatedByFrame frame:WKFrameInfo,completionHandler:@escaping(Bool)->Void){
        let a=NSAlert()
        if message.hasPrefix("将这件作品移到废纸篓？\n") {
            a.alertStyle = .warning
            a.messageText = "将这件作品移到废纸篓？"
            a.informativeText = String(message.dropFirst("将这件作品移到废纸篓？\n".count))
            a.addButton(withTitle:"取消").keyEquivalent="\r"
            a.addButton(withTitle:"移到废纸篓").hasDestructiveAction=true
            a.beginSheetModal(for:window){completionHandler($0 == .alertSecondButtonReturn)}
            return
        }
        a.messageText=message
        a.addButton(withTitle:"确定")
        a.addButton(withTitle:"取消")
        a.beginSheetModal(for:window){completionHandler($0 == .alertFirstButtonReturn)}
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool{return true}
    func applicationWillTerminate(_ notification:Notification){
        quitting=true
        if service.isRunning {service.terminate()}
        for url in grantedModels.values {url.stopAccessingSecurityScopedResource()}
        folderAccess?.stopAccessingSecurityScopedResource()
    }
}
@main
struct StargateMain {
    static func main() {
        let app=NSApplication.shared
        let controller=Studio()
        app.setActivationPolicy(.regular)
        app.delegate=controller
        withExtendedLifetime(controller) { app.run() }
    }
}
