import AppKit
import WebKit
import Metal
import UniformTypeIdentifiers

final class Studio: NSObject, NSApplicationDelegate, WKUIDelegate, WKNavigationDelegate, WKScriptMessageHandler, WKScriptMessageHandlerWithReply {
    // The web view can redeem only the most recent native selection. The
    // absolute source path travels directly to this app's loopback service.
    private let relayKey = UUID().uuidString
    private var relaySelection: (String,URL)?
    private func relayFile(_ message:WKScriptMessage,_ reply:@escaping(Any?,String?)->Void) {
        guard message.frameInfo.isMainFrame, let endpoint=endpoint, web.url==endpoint,
              message.frameInfo.request.url==endpoint, let action=message.body as? String else {
            reply(nil,"Invalid file request");return
        }
        if action=="choose" {
            relaySelection=nil
            let panel=NSOpenPanel()
            panel.allowedContentTypes=["mp4","mov","m4v","webm","mkv","avi"].compactMap{UTType(filenameExtension:$0)}
            panel.allowsMultipleSelection=false
            panel.canChooseDirectories=false
            panel.message=InterfaceLanguage.current == .english
                ? "Save a separate upscaled video beside the original and in the gallery."
                : "强化后另存到原视频所在目录，同时保留作品库副本。"
            panel.beginSheetModal(for:window){ result in
                guard result == .OK, let url=panel.url else {reply(nil,nil);return}
                guard let info=try? url.resourceValues(forKeys:[.fileSizeKey,.isRegularFileKey,.isSymbolicLinkKey]),
                      info.isRegularFile == true,info.isSymbolicLink != true,let bytes=info.fileSize else {
                    reply(nil,"Invalid video file");return
                }
                let key=UUID().uuidString
                self.relaySelection=(key,url)
                reply(["key":key,"name":url.lastPathComponent,"size":bytes],nil)
            }
            return
        }
        guard let (key,url)=relaySelection,key==action,
              let port=endpoint.port,let body=try? JSONEncoder().encode(["source":url.path]) else {
            reply(nil,"Select the video again");return
        }
        relaySelection=nil
        var req=URLRequest(url:endpoint.appendingPathComponent("api/relay-import"))
        req.httpMethod="POST"
        req.timeoutInterval=300
        req.httpBody=body
        req.setValue("application/json",forHTTPHeaderField:"Content-Type")
        req.setValue("http://127.0.0.1:\(port)",forHTTPHeaderField:"Origin")
        req.setValue(relayKey,forHTTPHeaderField:"X-Stargate-Picker")
        URLSession.shared.dataTask(with:req){ data,response,error in
            DispatchQueue.main.async {
                guard let data=data,(response as? HTTPURLResponse)?.statusCode==200,
                      let result=try? JSONDecoder().decode([String:String].self,from:data) else {
                    reply(nil,error?.localizedDescription ?? "无法导入视频，请检查原文件和可用空间 / Check source and free space")
                    return
                }
                reply(result,nil)
            }
        }.resume()
    }
    private let bundleContainer = Bundle.main.bundleURL.deletingLastPathComponent()
    private(set) lazy var root = ProjectFolders.suggestedRoot(container:bundleContainer)
    let service = Process()
    var window: NSWindow!
    var web: WKWebView!
    var endpoint: URL?
    var quitting = false
    private var layout: ProjectFolders {ProjectFolders(root)}
    private var taskLog: TaskLog?
    var folderAccess: URL?
    var grantedModels = [String:URL]()
    var pendingModels = [String:URL]()
    func add(_ menu:NSMenu,_ title:String,_ selector:Selector,_ key:String="") {
        let item=menu.addItem(withTitle:uiText(title), action:selector,keyEquivalent:key)
        item.target=self
    }
    func menu(_ name:String) -> NSMenu {
        let item=NSMenuItem()
        NSApp.mainMenu!.addItem(item)
        let m=NSMenu(title:uiText(name))
        item.submenu=m
        return m
    }
    private func installMenus() {
        NSApp.mainMenu=NSMenu()
        let app=menu("Stargate")
        add(app,"关于 Stargate",#selector(about))
        let languages=NSMenu(title:"界面语言 / Language")
        let item=app.addItem(withTitle:languages.title,action:nil,keyEquivalent:"")
        item.submenu=languages
        for (title,language) in [("简体中文",InterfaceLanguage.chinese),("English",.english)] {
            let option=languages.addItem(withTitle:title,action:#selector(selectLanguage(_:)),keyEquivalent:"")
            option.representedObject=language.rawValue
            option.target=self
            option.state = language == InterfaceLanguage.current ? .on : .off
        }
        app.addItem(.separator())
        app.addItem(withTitle:uiText("隐藏 Stargate"),action:#selector(NSApplication.hide(_:)),keyEquivalent:"h")
        app.addItem(withTitle:uiText("退出 Stargate"),action:#selector(NSApplication.terminate(_:)),keyEquivalent:"q")
        let edit=menu("编辑")
        for (k,title,sel) in [("z","撤销","undo:"),("x","剪切","cut:"),("c","拷贝","copy:"),("v","粘贴","paste:"),("a","全选","selectAll:")] {
            edit.addItem(withTitle:uiText(title),action:NSSelectorFromString(sel),keyEquivalent:k)
        }
        let tools=menu("工作台")
        add(tools,"人物替换…",#selector(openSwap),"K")
        add(tools,"分镜与预设…",#selector(openShots),"B")
        add(tools,"长镜头树…",#selector(openTakes),"T")
        add(tools,"成片工具…",#selector(openFinish),"E")
        add(tools,"素材库…",#selector(showMedia),"M")
        add(tools,"灵感库…",#selector(showInspirations),"I")
        add(tools,"视频另存为…",#selector(saveCurrent),"s")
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
    }
    private var studioTheme:String {
        UserDefaults.standard.string(forKey:"studioTheme") == "light" ? "light" : "dark"
    }
    private func applyAppearance() {
        NSApp.appearance = NSAppearance(named:studioTheme == "light" ? .aqua : .darkAqua)
    }
    private func installPreferences(in controller:WKUserContentController) {
        // The service uses an ephemeral port. Persist the choice in the app, independent of origin.
        let preferences = ["theme":studioTheme,
                           "zoom":UserDefaults.standard.string(forKey:"studioZoom") ?? "100",
                           "notify":UserDefaults.standard.string(forKey:"studioNotify") ?? "off",
                           "metalMode":UserDefaults.standard.string(forKey:"studioMetalMode") ?? "quality",
                           "expert":UserDefaults.standard.string(forKey:"studioExpert") ?? "0",
                           "language":InterfaceLanguage.current.rawValue,
                           "version":Bundle.main.object(forInfoDictionaryKey:"CFBundleShortVersionString") as? String ?? ""]
        guard let data=try? JSONEncoder().encode(preferences) else {return}
        let source="""
        window.studioPreferences = \(String(decoding:data,as:UTF8.self));
        document.documentElement?.classList.toggle("sgLight",window.studioPreferences.theme==="light");
        """
        controller.removeAllUserScripts()
        controller.addUserScript(WKUserScript(source:source,injectionTime:.atDocumentStart,forMainFrameOnly:true))
    }
    @objc private func selectLanguage(_ sender:NSMenuItem) {
        if let raw=sender.representedObject as? String {applyLanguage(raw)}
    }
    private func applyLanguage(_ raw:String) {
        guard let language=InterfaceLanguage(rawValue:raw),language != InterfaceLanguage.current else {return}
        InterfaceLanguage.current=language
        installMenus()
        installPreferences(in:web.configuration.userContentController)
        taskLog?.updateLanguage()
        web.evaluateJavaScript("window.setInterfaceLanguage?.('\(language.rawValue)');void 0")
    }
    func applicationDidFinishLaunching(_ notification: Notification) {
        applyAppearance()
        installMenus()
        let rect=NSScreen.main?.visibleFrame ?? NSRect(x:0,y:0,width:1440,height:900)
        window=NSWindow(contentRect:NSRect(x:0,y:0,width:min(1530,rect.width-32),height:min(1020,rect.height-35)),styleMask:[.titled,.closable,.miniaturizable,.resizable],backing:.buffered,defer:false)
        window.minSize=NSSize(width:960,height:640)
        let version=Bundle.main.object(forInfoDictionaryKey:"CFBundleShortVersionString") as? String ?? ""
        window.title="Stargate \(version) · Apple Silicon"
        window.isReleasedWhenClosed=false
        NotificationCenter.default.addObserver(self,selector:#selector(closeTaskLog),name:NSWindow.willCloseNotification,object:window)
        let config=WKWebViewConfiguration()
        installPreferences(in:config.userContentController)
        config.userContentController.add(self,name:"folders")
        config.userContentController.addScriptMessageHandler(self,contentWorld:.page,name:"relayFile")
        config.userContentController.addScriptMessageHandler(self,contentWorld:.page,name:"modelPicker")
        config.userContentController.addScriptMessageHandler(self,contentWorld:.page,name:"videoDraft")
        config.userContentController.addScriptMessageHandler(self,contentWorld:.page,name:"inspirationExport")
        config.userContentController.addScriptMessageHandler(self,contentWorld:.page,name:"videoPresetExport")
        config.mediaTypesRequiringUserActionForPlayback=[]
        web=WKWebView(frame:.zero,configuration:config)
        web.uiDelegate=self
        web.navigationDelegate=self
        window.contentView=web
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
        // A deliberately chosen project in this build is authoritative. Migrate
        // old bookmarks only if they point at the inferred real project, not a
        // misplaced app's source worktree.
        for key in ["studioProjectRootV2","studioRoot"] {
            guard let bookmark=UserDefaults.standard.data(forKey:key) else {continue}
            var stale=false
            guard let u=try? URL(resolvingBookmarkData:bookmark,options:[.withSecurityScope,.withoutUI,.withoutMounting],relativeTo:nil,bookmarkDataIsStale:&stale),!stale else {continue}
            let selected=ProjectFolders.canonical(u)
            if key=="studioProjectRootV2",ProjectFolders.selectable(selected) {
                root=selected
            } else {
                root=ProjectFolders.suggestedRoot(container:bundleContainer,remembered:u)
            }
            if selected.path==root.path,ProjectFolders.selectable(root),u.startAccessingSecurityScopedResource() {
                folderAccess=u
                if key=="studioRoot" {UserDefaults.standard.set(bookmark,forKey:"studioProjectRootV2")}
                start()
                return
            }
            if key=="studioProjectRootV2",ProjectFolders.selectable(selected) {break}
        }
        DispatchQueue.main.async {self.choose()}
    }
    func choose(){
        let panel=NSOpenPanel()
        panel.canChooseFiles=false
        panel.canChooseDirectories=true
        panel.allowsMultipleSelection=false
        panel.canCreateDirectories=true
        panel.prompt=uiText("打开项目")
        panel.message=InterfaceLanguage.current == .english
            ? "Choose your existing project folder to keep models, settings and works together, or create a folder for a new project. The app may be stored elsewhere."
            : "请选择已有项目文件夹（保留模型、设置和作品），或创建新项目文件夹。App 可以放在其他位置。"
        panel.directoryURL=root
        panel.beginSheetModal(for:window){ response in
            guard response == .OK, let u=panel.url else {NSApp.terminate(nil);return}
            guard ProjectFolders.selectable(u) else {
                self.alert("无法打开项目",InterfaceLanguage.current == .english
                    ? "This is a source checkout, not a local model project. Choose your existing project folder instead."
                    : "这是源码工作目录，不是模型项目。请选择原项目目录。")
                self.choose();return
            }
            self.root=ProjectFolders.canonical(u)
            if u.startAccessingSecurityScopedResource() {self.folderAccess=u}
            if let data=try? u.bookmarkData(options:.withSecurityScope,includingResourceValuesForKeys:nil,relativeTo:nil) {
                UserDefaults.standard.set(data,forKey:"studioProjectRootV2")
            }
            self.start()
        }
    }
    func start(){
        let version=Bundle.main.object(forInfoDictionaryKey:"CFBundleShortVersionString") as? String ?? ""
        window.title="Stargate \(version) · \(root.lastPathComponent) · Apple Silicon"
        taskLog=TaskLog(layout.history,endpoint:{[weak self] in self?.endpoint})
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
        // Keep an installed project's old-version lock in the resource domain,
        // even if the user explicitly selects a separate project in this window.
        env.removeValue(forKey:"STARGATE_LEGACY_MODELS")
        if let legacy=ProjectFolders.legacyModelDirectory(container:bundleContainer) {
            env["STARGATE_LEGACY_MODELS"]=legacy.path
        }
        env["STARGATE_GPU"]=MTLCreateSystemDefaultDevice()?.name ?? "Metal unavailable"
        env["STARGATE_RAM"]=String(ProcessInfo.processInfo.physicalMemory)
        env["STARGATE_RELAY_KEY"]=relayKey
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
        a.messageText=uiText(title)
        a.informativeText=uiText(text)
        a.addButton(withTitle:uiText("确定"))
        a.runModal()
    }
    @objc func about(){
        let version=InterfaceLanguage.current.version(Bundle.main.infoDictionary ?? [:])
        let summary=uiText("本机视频与图片工作台。常规生成使用 Metal。高级采样、Viggle 与 RelayVSR 使用实验性 MPS 路径。可从工作台打开作品目录。")
        alert("Stargate · Apple Silicon","\(version)\n\n\(summary)")
    }
    @objc func showTaskLog(){taskLog?.show()}
    @objc func closeTaskLog(){taskLog?.close()}
    @objc func models(){ NSWorkspace.shared.open(layout.runtime.appendingPathComponent("weights")) }
    @objc func openSwap(){ web.evaluateJavaScript("window.focusCharacterSwap?.();void 0") }
    @objc func openShots(){ web.evaluateJavaScript("document.getElementById('sgBoardOpen')?.click();void 0") }
    @objc func openTakes(){ web.evaluateJavaScript("document.getElementById('takeOpen')?.click();void 0") }
    @objc func openFinish(){ web.evaluateJavaScript("document.getElementById('sgFinish')?.click();void 0") }
    @objc func reopenVideo(){web.evaluateJavaScript("window.reopenVideo?.(); void 0")}
    @objc func showInspirations(){web.evaluateJavaScript("document.getElementById('btnInspiration')?.click();void 0")}
    @objc func showMedia(){web.evaluateJavaScript("window.browseMaterials?.(); void 0")}
    @objc func saveCurrent(){web.evaluateJavaScript("window.saveSelectedMovie?.(); void 0")}
    func saveMovie(_ name:String, master:Bool = false) {
        guard window.attachedSheet == nil else {return}
        let history = layout.history
        do { _ = try VideoExport.source(name,history:history,master:master) }
        catch { alert("无法读取作品",error.localizedDescription);return }
        let panel=NSSavePanel()
        panel.allowedContentTypes=[.mpeg4Movie]
        panel.title=uiText("视频另存为")
        panel.canCreateDirectories=true
        panel.nameFieldStringValue=(master ? "Stargate-master-" : "Stargate-")+name
        panel.beginSheetModal(for:window){ [weak self] res in
            guard res == .OK, let dest=panel.url else{return}
            DispatchQueue.global(qos:.userInitiated).async {
                do {
                    try VideoExport.save(name,history:history,to:dest,master:master)
                    DispatchQueue.main.async {
                        self?.web.evaluateJavaScript("toast('视频已保存','success');void 0")
                    }
                } catch {
                    DispatchQueue.main.async { self?.alert("保存失败",error.localizedDescription) }
                }
            }
        }
    }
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
        // Never inject a private draft into document-start scripts or expose it to other pages.
        if message.name=="relayFile" {relayFile(message,replyHandler);return}
        if message.name=="videoPresetExport" {
            guard message.frameInfo.isMainFrame, let endpoint=endpoint, web.url==endpoint,
                  message.frameInfo.request.url==endpoint, let text=message.body as? String,
                  text.utf8.count <= 1024*1024,
                  let record=(try? JSONSerialization.jsonObject(with:Data(text.utf8))) as? [String:Any],
                  record["stargate_preset"] as? String=="generation",record["version"] as? Int==2,
                  let kind=record["kind"] as? String, ["video","image"].contains(kind),
                  record["model"] is String else {
                replyHandler(nil,"Invalid video preset");return
            }
            let panel=NSSavePanel()
            panel.allowedContentTypes=[.json]
            panel.nameFieldStringValue="Stargate-Generation-Preset.json"
            panel.beginSheetModal(for:window){ result in
                guard result == .OK, let url=panel.url else {replyHandler(false,nil);return}
                do {try Data(text.utf8).write(to:url,options:.atomic);replyHandler(true,nil)}
                catch {replyHandler(nil,error.localizedDescription)}
            }
            return
        }
        if message.name=="inspirationExport" {
            guard message.frameInfo.isMainFrame, let endpoint=endpoint, web.url==endpoint,
                  message.frameInfo.request.url==endpoint, let text=message.body as? String,
                  text.utf8.count <= 8*1024*1024,
                  let record=(try? JSONSerialization.jsonObject(with:Data(text.utf8))) as? [String:Any],
                  record["categories"] is [Any] else {
                replyHandler(nil,"Invalid library");return
            }
            let panel=NSSavePanel()
            panel.allowedContentTypes=[.json]
            panel.nameFieldStringValue="Stargate-Inspirations.json"
            panel.beginSheetModal(for:window){ result in
                guard result == .OK, let url=panel.url else {replyHandler(false,nil);return}
                do {try Data(text.utf8).write(to:url,options:.atomic);replyHandler(true,nil)}
                catch {replyHandler(nil,error.localizedDescription)}
            }
            return
        }
        if message.name=="videoDraft" {
            guard message.frameInfo.isMainFrame, let endpoint=endpoint, web.url==endpoint,
                  message.frameInfo.request.url==endpoint, let body=message.body as? [String:String] else {
                replyHandler(nil,"Unavailable");return
            }
            let prefs=UserDefaults.standard, key="studioVideoDraftV1"
            // An empty string marks explicit opt-in with no valid draft yet. Absent means off.
            switch body["action"] {
            case "load": replyHandler(prefs.string(forKey:key),nil);return
            case "disable": prefs.removeObject(forKey:key)
            case "enable":
                if prefs.string(forKey:key)==nil {prefs.set("",forKey:key)}
            case "save":
                guard prefs.string(forKey:key) != nil, let text=body["draft"], text.utf8.count<=1048576,
                      let record=(try? JSONSerialization.jsonObject(with:Data(text.utf8))) as? [String:Any],
                      record["prompt"] is String, record["mode"] is String else {
                    replyHandler(nil,"Invalid draft");return
                }
                prefs.set(text,forKey:key)
            default: replyHandler(nil,"Unknown command");return
            }
            replyHandler(true,nil);return
        }
        guard message.frameInfo.isMainFrame, web.url==endpoint,
              let body=message.body as? [String:String],let slot=body["slot"] else {
            replyHandler(nil,uiText("无法打开选择器"));return
        }
        let panel=NSOpenPanel()
        let isFolder=["image","models","h3image","moss","depth","seedvr2","swiftvr","wan21","wan_vace_14b","ltx","hunyuan","wan22_ti2v_5b","ltx25_distilled_22b","magi2"].contains(slot)
        panel.title=uiText(["moss","depth","seedvr2","swiftvr","wan21","wan_vace_14b","ltx","hunyuan","wan22_ti2v_5b","ltx25_distilled_22b","magi2"].contains(slot) ? "选择模型根目录" : slot=="h3image" ? "选择 H3 Image 模型文件夹" : slot=="models" ? "选择模型根目录" : isFolder ? "选择 Qwen-Image 2.1 模型文件夹" : "选择模型文件")
        panel.prompt=uiText("选择")
        panel.canChooseDirectories=isFolder
        panel.canChooseFiles = !isFolder
        panel.allowsMultipleSelection=false
        panel.resolvesAliases=true
        let extensions=slot=="clip" ? ["gguf","safetensors"] : (["fl2va","ref2va"].contains(slot) ? ["gguf","safetensors"] : ["safetensors"])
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
        p.message=uiText("关联已解压的 HyperFlow、MiniMax H3 Turbo LoRA 或 H3 Qwen3 GGUF 文件。只创建符号链接，请保留外置盘。")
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
        if web.url == endpoint, endpoint != nil {
            if x.hasPrefix("skillZip:") {
                let name=String(x.dropFirst("skillZip:".count))
                guard name.range(of:#"^(all|stargate-[a-z]+)-[a-f0-9]{8}\.zip$"#,options:.regularExpression) != nil else{return}
                let file=layout.runtime.appendingPathComponent("skill-exports").appendingPathComponent(name)
                NSWorkspace.shared.activateFileViewerSelecting([file])
                return
            }
            if x=="ltx25OfficialModel" || x=="hfReadTokenSettings" {
                let official=x=="ltx25OfficialModel" ? "https://huggingface.co/Lightricks/LTX-2.5" : "https://huggingface.co/settings/tokens"
                if let url=URL(string:official){ NSWorkspace.shared.open(url) }
                return
            }
            if x=="hyperstackDeploy" {
                if let url=URL(string:"https://console.hyperstack.cloud/deploy-virtual-machine") {
                    NSWorkspace.shared.open(url)
                }
                return
            }
            if x=="colabAPI" {
                if let url=URL(string:"https://console.cloud.google.com/apis/library/colaboratory.googleapis.com") {
                    NSWorkspace.shared.open(url)
                }
                return
            }
            if x=="colabWeb" {
                if let url=URL(string:"https://colab.research.google.com/notebooks/pro.ipynb") {
                    NSWorkspace.shared.open(url)
                }
                return
            }
            if x=="videoDone" {
                if UserDefaults.standard.string(forKey:"studioNotify")=="on" {
                    if !NSApp.isActive { NSApp.requestUserAttention(.informationalRequest) }
                    NSSound(named:"Glass")?.play()
                }
                return
            }
            let fields=x.split(separator:":").map(String.init)
            if fields.count==2, fields[0]=="cloudLogin", ["colab","runpod","modal","colab-switch","deepinfra","deepinfra-forget"].contains(fields[1]),
               let command=Bundle.main.url(forResource:fields[1],withExtension:"command") {
                NSWorkspace.shared.open(command)
                return
            }
            let values=["studioTheme":["light","dark"], "studioZoom":["85","90","100","110","120"],
                        "studioNotify":["on","off"], "studioExpert":["0","1"],
                        "studioMetalMode":["quality","int8","original"]]
            if fields.count==2, values[fields[0]]?.contains(fields[1])==true {
                UserDefaults.standard.set(fields[1],forKey:fields[0])
                if fields[0]=="studioTheme" {applyAppearance()}
                installPreferences(in:web.configuration.userContentController)
                return
            }
        }
        if x.hasPrefix("language:"), web.url == endpoint, endpoint != nil {
            applyLanguage(String(x.dropFirst("language:".count)))
            return
        }
        if x.hasPrefix("revealVideo:"), web.url == endpoint, endpoint != nil {
            if let u=try? VideoExport.source(String(x.dropFirst("revealVideo:".count)),history:layout.history) {
                NSWorkspace.shared.activateFileViewerSelecting([u])
            }
            return
        }
        if x.hasPrefix("saveMaster:"), web.url == endpoint, endpoint != nil {
            saveMovie(String(x.dropFirst("saveMaster:".count)),master:true)
            return
        }
        if x.hasPrefix("saveVideo:"), web.url == endpoint, endpoint != nil {
            saveMovie(String(x.dropFirst("saveVideo:".count)))
            return
        }
        if x=="taskLog" {showTaskLog();return}
        if x.hasPrefix("imageLog:"),web.url==endpoint,endpoint != nil {
            let key=String(x.dropFirst("imageLog:".count))
            if key.range(of:#"^[0-9]{8}-[0-9]{6}-[a-f0-9]{8}$"#,options:.regularExpression) != nil {
                taskLog?.show(job:key)
            }
            return
        }
        if x=="models" {models()}
        if x=="pathsSaved" {syncModelAccess()}
        if x=="pathsCancelled" {pendingModels.removeAll()}
        if x=="history" {output()}
        if x=="uploads",web.url==endpoint,endpoint != nil {
            NSWorkspace.shared.open(layout.runtime.appendingPathComponent("uploads",isDirectory:true))
        }
        if x.range(of: #"^image:[0-9]{8}-[0-9]{6}-[0-9a-f]{8}\.png$"#,options:.regularExpression) != nil {
            let job=String(x.dropFirst(6).dropLast(4))
            let url=layout.history.appendingPathComponent("\(job)/image.png")
            NSWorkspace.shared.activateFileViewerSelecting([url])
        }
    }
    func webView(_ w:WKWebView,decidePolicyFor action:WKNavigationAction,decisionHandler:@escaping (WKNavigationActionPolicy)->Void){
        // A native "Download Video" action may arrive as a navigation.
        if let base=endpoint, w.url == base, let url=action.request.url,
           url.scheme==base.scheme, url.host==base.host, url.port==base.port,
           url.deletingLastPathComponent().path==base.appendingPathComponent("api/output").path,
           action.shouldPerformDownload {
            decisionHandler(.cancel)
            saveMovie(url.lastPathComponent)
            return
        }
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
            a.messageText = uiText("将这件作品移到废纸篓？")
            let details=message.components(separatedBy:"\n").dropFirst()
            a.informativeText=details.prefix(1).joined() + "\n" + details.dropFirst().map(uiText).joined(separator:"\n")
            a.addButton(withTitle:uiText("取消")).keyEquivalent="\r"
            a.addButton(withTitle:uiText("移到废纸篓")).hasDestructiveAction=true
            a.beginSheetModal(for:window){completionHandler($0 == .alertSecondButtonReturn)}
            return
        }
        a.messageText=uiText(message)
        a.addButton(withTitle:uiText("确定"))
        a.addButton(withTitle:uiText("取消"))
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
