// Actual WebKit test using only a loopback synthetic fixture PNG. No model jobs.
import AppKit
import WebKit

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
let config = WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
let compact = CommandLine.arguments.contains("--compact")
let view = WKWebView(frame:NSRect(x:0,y:0,width:compact ? 960:1280,height:compact ? 640:900),configuration:config)
let window = NSWindow(contentRect:view.frame, styleMask:.borderless, backing:.buffered, defer:false)
window.contentView=view
let output = URL(fileURLWithPath:CommandLine.arguments[2],isDirectory:true)
let deadline = Date().addingTimeInterval(40)
var started = false
let checks = """
(async()=>{
  const ensure=(ok,label)=>{if(!ok)throw Error(label)};
  const tick=()=>new Promise(r=>setTimeout(r,60));
  const el=id=>document.getElementById(id);
  const order=el('imSheetOptions').querySelector('.sheetLayout');
  const buttons=[...el('imSheetPreview').querySelectorAll('button')];
  const img=el('imOutput'),canvas=el('imSheetPanel');
  ensure(order.tagName==='OL' && order.children.length===4,'Static ordered list');
  ensure(!order.querySelector('button,[tabindex],[role=button]'),'No fake buttons');
  for(const li of order.children){
    ensure(getComputedStyle(li).backgroundColor==='rgba(0, 0, 0, 0)','No selectable tile background');
    ensure(getComputedStyle(li).cursor!=='pointer','Order row must not invite clicking');
  }
  ensure(img.complete && img.naturalWidth===1440,'Actual fixture PNG not loaded');
  const colors=[[214,226,238],[230,219,198],[211,231,217],[225,217,237]];
  for(const lang of ['zh-Hans','en']){
    setInterfaceLanguage(lang);
    for(const theme of ['dark','light']){
      el('woTheme').value=theme;el('woTheme').dispatchEvent(new Event('change'));await tick();
      ensure(el('imSheetOptions').textContent.includes(lang==='en'?'Automatic generation order':'自动生成顺序'),'Localized static order');
      ensure(el('imSheetPreview').textContent.includes(lang==='en'?'Full sheet':'整张'),'Localized preview controls');
      ensure(order.scrollWidth<=order.clientWidth+1,'Four steps clipped');
      ensure(el('imSheetPreview').scrollWidth<=el('imSheetPreview').clientWidth+1,'Preview controls clipped');
      for(let i=1;i<=4;i++){
        ensure(!buttons[i].disabled && buttons[i].tabIndex===0,'Preview is accessible');
        buttons[i].click();
        ensure(!canvas.hidden && img.hidden,'Single-view preview visible');
        ensure(canvas.width===(i===1?480:320)&&canvas.height===1088,'Correct panel geometry');
        const rgba=[...canvas.getContext('2d').getImageData(0,0,1,1).data];
        ensure(rgba.slice(0,3).join()===colors[i-1].join(),'Wrong panel crop '+i);
        ensure(buttons[i].getAttribute('aria-pressed')==='true'&&buttons.filter(b=>b.getAttribute('aria-pressed')==='true').length===1,'Selection state');
        ensure(imState.selected.name==='fixture-sheet.png','Underlying full sheet must remain selected');
      }
      buttons[0].click();ensure(canvas.hidden&&!img.hidden,'Full sheet restored');
    }
  }
  setInterfaceLanguage('zh-Hans');el('woTheme').value='dark';el('woTheme').dispatchEvent(new Event('change'));
  for(const scale of ['85','100','120']){
    el('woScale').value=scale;el('woScale').dispatchEvent(new Event('change'));await tick();
    const canvasBounds=el('imCanvas').getBoundingClientRect();
    ensure(canvasBounds.width>100&&canvasBounds.height>60,'Preview area collapsed at '+scale+'%');
    const dialog=el('imageStudio').getBoundingClientRect();
    const controls=el('imSheetPreview').getBoundingClientRect();
    ensure(controls.left>=dialog.left-1&&controls.right<=dialog.right+1&&controls.bottom<=dialog.bottom+1,'Preview controls clipped at '+scale+'%');
  }
  el('woScale').value='100';el('woScale').dispatchEvent(new Event('change'));await tick();
  window.sheetTest='PASS';
})().catch(e=>window.sheetTest=String(e));
"""
func snapshot(_ name:String, then: @escaping () -> Void) {
    // No desktop/window capture: only our isolated web view and its fixture.
    view.takeSnapshot(with:nil){image,error in
        guard let image=image,error==nil,let tiff=image.tiffRepresentation,
              let bitmap=NSBitmapImageRep(data:tiff),let png=bitmap.representation(using:.png,properties:[:]) else {
            print("Snapshot failed: \(String(describing:error))");exit(1)
        }
        do {try png.write(to:output.appendingPathComponent(name))} catch {print(error);exit(1)}
        then()
    }
}
view.load(URLRequest(url:URL(string:CommandLine.arguments[1])!))
var capturing=false
let timer=Timer.scheduledTimer(withTimeInterval:0.2,repeats:true){timer in
    if Date()>deadline {print("WKWebView sheet test timeout");exit(1)}
    if capturing{return}
    view.evaluateJavaScript("document.documentElement.dataset.fixtureError || window.sheetTest || (document.documentElement.dataset.fixtureReady==='yes' && document.getElementById('imOutput').naturalWidth===1440 ? 'ready' : '')"){value,error in
        guard error==nil,let s=value as? String,!s.isEmpty else{return}
        if s=="ready" {
            if !started{started=true;view.evaluateJavaScript(checks+";void 0"){_,error in if let error=error{print(error.localizedDescription);exit(1)}}}
        }else if s=="PASS" {
            capturing=true
            snapshot("Stargate-2.37-sheet-full.png"){
                view.evaluateJavaScript("document.querySelector('[data-sheet-view=\\\"3\\\"]').click();void 0"){_,error in
                    if let error=error {print(error);exit(1)}
                    DispatchQueue.main.asyncAfter(deadline:.now()+0.25) {
                        snapshot("Stargate-2.37-sheet-profile.png"){
                            print("PASS · actual WebKit pixels, four view selection, full-sheet preservation, dual language and theme");exit(0)
                        }
                    }
                }
            }
        }else{print(s);exit(1)}
    }
}
app.run()
