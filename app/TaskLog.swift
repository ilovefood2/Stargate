import AppKit

// The log viewer never attaches to, pauses or interrupts a worker.
struct LogSnapshot {
    let stage: String
    var fraction: Double? = nil
    var ended = false

    static func parse(_ text: String, result: Bool, cancelled: Bool = false) -> Self {
        if cancelled {return Self(stage:"已停止",ended:true)}
        if result {return Self(stage:"已完成",fraction:1,ended:true)}
        let names=["denoise enqueue":"采样 · 已提交","denoise":"采样","text encoder":"提示词编码",
                   "refine text":"优化文本特征","tokenizer":"提示词分词","precompute AdaLN":"预计算",
                   "load transformer core":"加载主模型","Qwen vision":"参考图编码",
                   "video VAE encoder":"视频编码","audio VAE":"音频解码","video VAE load":"加载视频解码器",
                   "encode":"视频封装","torch":"MPS 计算"]
        for line in text.split(separator:"\n").reversed() {
            if line.hasPrefix("ERROR ") {
                return Self(stage:line.contains("已停止") ? "已停止" : "生成失败",ended:true)
            }
            if line.hasPrefix("RESULT ") {return Self(stage:"已完成",fraction:1,ended:true)}
            if line.hasPrefix("STAGE ") {return Self(stage:String(line.dropFirst(6)))}
            guard line.hasPrefix("PROGRESS "),let space=line.lastIndex(of:" ") else {continue}
            let key=String(line[..<space].dropFirst(9))
            let parts=line[space...].dropFirst().split(separator:"/")
            guard parts.count==2,let n=Int(parts[0]),let total=Int(parts[1]),n>=0,total>0 else {continue}
            let unit=key.hasPrefix("denoise") || key.contains("采样") ? " 步" : ""
            return Self(stage:"\(names[key] ?? key)  \(n)/\(total)\(unit)",fraction:min(1,Double(n)/Double(total)))
        }
        return Self(stage:"准备中")
    }
}

final class TaskLog: NSObject, NSWindowDelegate {
    let dir:URL
    private let window=NSWindow(contentRect:NSRect(x:0,y:0,width:760,height:500),styleMask:[.titled,.closable,.resizable,.miniaturizable],backing:.buffered,defer:false)
    private let stage=NSTextField(labelWithString:"")
    private let info=NSTextField(labelWithString:"")
    private let text=NSTextView()
    private let bar=NSProgressIndicator()
    private lazy var closeButton=NSButton(title:"",target:window,action:#selector(NSWindow.performClose(_:)))
    private let follow=NSButton(checkboxWithTitle:"",target:nil,action:nil)
    private let auto=NSButton(checkboxWithTitle:"",target:nil,action:nil)
    private let copyButton=NSButton(title:"",target:nil,action:nil)
    private let reveal=NSButton(title:"",target:nil,action:nil)
    private var timer:Timer?
    private var current:URL?
    private var previous=""
    private var scroll=NSScrollView()
    private var paths:[URL]=[]
    private var menu=NSPopUpButton(frame:.zero,pullsDown:false)
    private static let date:DateFormatter={
        let f=DateFormatter(); f.locale=Locale(identifier:"en_US_POSIX")
        f.dateFormat="MM-dd HH:mm:ss";return f
    }()
    init(_ history:URL) {
        self.dir=history
        super.init()
        updateLanguage()
        window.isReleasedWhenClosed=false
        window.minSize=NSSize(width:600,height:380)
        window.setFrameAutosaveName("StargateTaskLog")
        window.appearance=NSAppearance(named:.darkAqua)
        window.delegate=self
        if !window.setFrameUsingName("StargateTaskLog") {window.center()}
        stage.font=NSFont.systemFont(ofSize:20,weight:.semibold)
        info.textColor = .secondaryLabelColor
        info.font=NSFont.monospacedDigitSystemFont(ofSize:12,weight:.regular)
        for field in [stage,info] {
            field.lineBreakMode = .byTruncatingTail
            field.setContentCompressionResistancePriority(.defaultLow,for:.horizontal)
        }
        bar.style = .bar
        bar.minValue=0;bar.maxValue=1;bar.isIndeterminate=false
        text.isEditable=false;text.isSelectable=true;text.isRichText=false
        text.font=NSFont.monospacedSystemFont(ofSize:12,weight:.regular)
        text.backgroundColor=NSColor(srgbRed:0.045,green:0.055,blue:0.085,alpha:1)
        text.textColor=NSColor(srgbRed:0.81,green:0.85,blue:0.95,alpha:1)
        text.textContainerInset=NSSize(width:10,height:12)
        text.isVerticallyResizable=true;text.isHorizontallyResizable=false
        text.autoresizingMask=[.width]
        text.textContainer?.widthTracksTextView=true
        scroll.hasVerticalScroller=true
        scroll.documentView=text
        scroll.drawsBackground=true;scroll.backgroundColor=text.backgroundColor
        auto.state = .on;auto.target=self;auto.action = #selector(goEnd)
        follow.state = .on;follow.target=self;follow.action = #selector(update)
        menu.target=self;menu.action = #selector(pick)
        menu.setContentCompressionResistancePriority(.defaultLow,for:.horizontal)
        copyButton.target=self;copyButton.action = #selector(copyAll)
        reveal.target=self;reveal.action = #selector(locate)
        let top=NSStackView(views:[menu,follow])
        closeButton.keyEquivalent="w"
        closeButton.keyEquivalentModifierMask = .command
        let bottom=NSStackView(views:[auto,NSView(),reveal,copyButton,closeButton])
        for stack in [top,bottom] {stack.orientation = .horizontal;stack.spacing=12}
        let base=window.contentView!
        var prev=base.topAnchor
        for v:NSView in [top,stage,info,bar,scroll,bottom] {
            v.translatesAutoresizingMaskIntoConstraints=false
            base.addSubview(v)
            NSLayoutConstraint.activate([
                v.leadingAnchor.constraint(equalTo:base.leadingAnchor,constant:18),
                v.trailingAnchor.constraint(equalTo:base.trailingAnchor,constant:-18),
                v.topAnchor.constraint(equalTo:prev,constant:v===top ? 16:10)])
            prev=v.bottomAnchor
        }
        bottom.bottomAnchor.constraint(equalTo:base.bottomAnchor,constant:-16).isActive=true
        scroll.heightAnchor.constraint(greaterThanOrEqualToConstant:120).isActive=true
    }
    func updateLanguage() {
        window.title="Stargate  ·  " + uiText("任务日志")
        stage.stringValue=uiText("等待任务")
        follow.title=uiText("跟随最新日志")
        auto.title=uiText("自动滚动")
        copyButton.title=uiText("复制日志")
        reveal.title=uiText("在访达显示")
        closeButton.title=uiText("关闭")
        closeButton.toolTip=uiText("关闭任务日志（⌘W），生成会继续运行")
        for (item,path) in zip(menu.itemArray,paths) {item.title=caption(path)}
        if window.isVisible {update()}
    }
    func show(job:String?=nil) {
        window.makeKeyAndOrderFront(nil)
        follow.state = job == nil ? .on:.off
        refreshLog(preferred:job)
        if timer==nil {
            timer=Timer.scheduledTimer(withTimeInterval:1,repeats:true){[weak self] _ in self?.update()}
        }
    }
    func windowWillClose(_ notification:Notification){timer?.invalidate();timer=nil}
    func close(){window.close()}
    @objc private func goEnd(){
        if auto.state == .on {text.scrollToEndOfDocument(nil)}
    }
    @objc private func pick(){follow.state = .off;update()}
    @objc private func copyAll(){
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(text.string,forType:.string)
    }
    @objc private func locate(){
        if let path=current {NSWorkspace.shared.activateFileViewerSelecting([path])}
    }
    private func tail(_ url:URL)->String {
        guard let f=try? FileHandle(forReadingFrom:url) else {return ""}
        defer {try? f.close()}
        do {
            let end=try f.seekToEnd()
            let n:UInt64=192*1024
            try f.seek(toOffset:end>n ? end-n : 0)
            let data=try f.read(upToCount:Int(n)) ?? Data()
            return String(decoding:data,as:UTF8.self).split(separator:"\n").suffix(350).joined(separator:"\n")
        }catch{return ""}
    }
    private func valid(_ url:URL)->Bool {
        guard let meta=try? url.resourceValues(forKeys:[.isRegularFileKey,.isSymbolicLinkKey]) else {return false}
        return meta.isRegularFile==true && meta.isSymbolicLink != true
    }
    private func caption(_ path:URL)->String {
        let folder=path.deletingLastPathComponent()
        let meta=folder.appendingPathComponent("job.json")
        let name=folder.lastPathComponent
        var mode=""
        if valid(meta),let size=try? meta.resourceValues(forKeys:[.fileSizeKey]).fileSize,size<262144,
           let raw=try? Data(contentsOf:meta),let job=try? JSONSerialization.jsonObject(with:raw) as? [String:Any],
           let k=job["mode"] as? String {
            mode=["image":"图片","t2v":"文生视频","ref2v":"参考生成","flf2v":"首尾帧","i2v":"首帧生成",
                  "viggle":"角色替换","viggle_2x":"视频放大","test_viggle":"模型测试"][k] ?? "任务"
        }
        let date=(try? path.resourceValues(forKeys:[.creationDateKey]).creationDate).map{Self.date.string(from:$0)} ?? ""
        return "\(date)   ·   \(uiText(mode))   ·   \(name.suffix(8))"
    }
    @objc private func update() {refreshLog(preferred:nil)}
    private func refreshLog(preferred:String?) {
        if menu.isHighlighted {return}
        let selected=paths.indices.contains(menu.indexOfSelectedItem) ? paths[menu.indexOfSelectedItem]:nil
        let fm=FileManager.default
        let folders=(try? fm.contentsOfDirectory(at:dir,includingPropertiesForKeys:[.isDirectoryKey,.isSymbolicLinkKey],options:.skipsHiddenFiles)) ?? []
        var logs:[(URL,Date)]=[]
        for d in folders {
            guard d.lastPathComponent.range(of:#"^\d{8}-\d{6}-[a-f0-9]{8}$"#,options:.regularExpression) != nil,
                  let dv=try? d.resourceValues(forKeys:[.isDirectoryKey,.isSymbolicLinkKey]),
                  dv.isDirectory==true,dv.isSymbolicLink != true else {continue}
            let p=d.appendingPathComponent("render.log")
            guard let attr=try? p.resourceValues(forKeys:[.isRegularFileKey,.isSymbolicLinkKey,.creationDateKey]),
                  attr.isRegularFile==true,attr.isSymbolicLink != true,let date=attr.creationDate else {continue}
            logs.append((p,date))
        }
        let sorted=logs.sorted{$0.1>$1.1}.map{$0.0}
        var list=Array(sorted.prefix(40))
        let focus:URL?
        if let job=preferred {
            focus=sorted.first{$0.deletingLastPathComponent().lastPathComponent==job}
        } else {
            focus=follow.state == .on ? nil:selected
        }
        if let target=focus,!list.contains(target),sorted.contains(target){list.append(target)}
        if list != paths {
            menu.removeAllItems();paths=list
            for p in paths {menu.addItem(withTitle:caption(p))}
        }
        let index=focus.flatMap{paths.firstIndex(of:$0)} ?? 0
        if (preferred != nil || (follow.state == .off && selected == nil)) && focus == nil {
            stage.stringValue=uiText("这张图片暂无日志");info.stringValue=uiText("可从上方列表选择其他任务")
            menu.select(nil);text.string="";previous="";current=nil;bar.doubleValue=0
            reveal.isEnabled=false;copyButton.isEnabled=false
            return
        }
        guard paths.indices.contains(index) else {
            stage.stringValue=uiText("暂无任务日志");info.stringValue=uiText("开始生成后会在这里显示进度")
            text.string="";previous="";current=nil;bar.doubleValue=0;reveal.isEnabled=false;copyButton.isEnabled=false
            return
        }
        menu.selectItem(at:index)
        let file=paths[index],folder=file.deletingLastPathComponent()
        guard let meta=try? file.resourceValues(forKeys:[.creationDateKey,.contentModificationDateKey]),
              let start=meta.creationDate,let last=meta.contentModificationDate else {return}
        let content=tail(file)
        let result=valid(folder.appendingPathComponent("image.png")) || valid(folder.appendingPathComponent("video.mp4"))
        let snap=LogSnapshot.parse(content,result:result,cancelled:valid(folder.appendingPathComponent(".cancelled")))
        let age=Int(max(0,(snap.ended ? last:Date()).timeIntervalSince(start)))
        let time=String(format:"%02d:%02d:%02d",age/3600,age/60%60,age%60)
        let pct=snap.fraction.map{"    ·    \(uiText("本阶段")) \(Int(($0*100).rounded()))%"} ?? ""
        stage.stringValue=InterfaceLanguage.current.stage(snap.stage)+pct
        stage.toolTip=stage.stringValue
        bar.doubleValue=snap.fraction ?? 0
        let stale = !snap.ended && Date().timeIntervalSince(last)>300 ? "    ·    "+uiText("已超过 5 分钟无新日志") : ""
        info.stringValue="\(uiText("总用时")) \(time)    ·    \(uiText("最后更新")) \(Self.date.string(from:last))\(stale)"
        reveal.isEnabled=true;copyButton.isEnabled = !content.isEmpty
        if file != current || previous != content {
            let offset=scroll.contentView.bounds.origin
            text.string=content
            if auto.state == .on || file != current {text.scrollToEndOfDocument(nil)}
            else {scroll.contentView.scroll(to:offset);scroll.reflectScrolledClipView(scroll.contentView)}
            current=file;previous=content
        }
    }
}
