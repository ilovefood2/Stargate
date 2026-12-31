// Actual WebKit pixels and crop UI on a synthetic loopback fixture only.
import AppKit
import WebKit

let app=NSApplication.shared
app.setActivationPolicy(.prohibited)
let config=WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
let view=WKWebView(frame:NSRect(x:0,y:0,width:960,height:640),configuration:config)
let window=NSWindow(contentRect:view.frame,styleMask:.borderless,backing:.buffered,defer:false)
window.contentView=view
let output=URL(fileURLWithPath:CommandLine.arguments[2],isDirectory:true)
let deadline=Date().addingTimeInterval(45)
var started=false
let checks="""
(async()=>{
  const ensure=(ok,label)=>{if(!ok)throw Error(label)};
  const tick=()=>new Promise(r=>setTimeout(r,70));
  const el=id=>document.getElementById(id);
  const original=imState.selected, prompt=el('imPrompt').value;
  window.confirm=()=>true;
  ensure(original.character_sheet&&!el('imUseSheetSource').hidden,'Known sheet action');
  await el('imUseSheetSource').onclick();
  ensure(imState.refs.length===4,'Four individual crops');
  const colors=[[214,226,238],[230,219,198],[211,231,217],[225,217,237]];
  const roles=['identity','front','left','back'];
  for(let i=0;i<4;i++){
    const ref=imState.refs[i],img=new Image();img.src=ref.url;await img.decode();
    ensure(ref.sheetRole===roles[i]&&img.naturalWidth===(i===0?480:320)&&img.naturalHeight===1088,'Crop dimensions/role '+i);
    // Use ImageIO on the actual PNG file bytes rather than a second
    // detached WebKit canvas draw, which can be lazily composited.
    const bytes=new Uint8Array(await ref.file.arrayBuffer());let encoded='';
    for(let j=0;j<bytes.length;j+=2048)encoded+=String.fromCharCode(...bytes.subarray(j,j+2048));
    (window.cropFixturePNGs??=[]).push(btoa(encoded));
  }
  ensure(imState.selected===original&&el('imPrompt').value===prompt,'Preserve original and prompt');
  imReferences([{url:el('imOutput').src}]);el('imCropSheetRef').click();await el('imCropImage').decode();
  ensure(el('imSheetCrop').open,'Accessible manual crop dialog');
  el('imCropPreset').value='sheet1';el('imCropPreset').dispatchEvent(new Event('change'));await el('imCropAdd').onclick();
  el('imCropPreset').value='sheet2';el('imCropPreset').dispatchEvent(new Event('change'));await el('imCropAdd').onclick();
  ensure(el('imCropList').children.length===2,'Two selected crops previewed');
  ensure(imState.refs.length===1,'No draft changes before apply');
  for(const lang of ['en','zh-Hans']){
    setInterfaceLanguage(lang);await tick();
    ensure(el('imCropTitle').textContent.includes(lang==='en'?'Crop character reference':'裁切人物参考图'),'Bilingual crop heading');
    const b=el('imSheetCrop').getBoundingClientRect();
    ensure(b.left>=-1&&b.top>=-1&&b.right<=innerWidth+1&&b.bottom<=innerHeight+1,'Dialog within compact window');
  }
  ensure(!el('imCropApply').disabled,'Apply ready');
  window.referenceTest='PASS';
})().catch(e=>window.referenceTest=String(e));
"""
view.load(URLRequest(url:URL(string:CommandLine.arguments[1])!))
var capturing=false
let timer=Timer.scheduledTimer(withTimeInterval:0.2,repeats:true){_ in
    if Date()>deadline {print("WKWebView crop test timeout");exit(1)}
    if capturing{return}
    view.evaluateJavaScript("document.documentElement.dataset.fixtureError || window.referenceTest || (document.documentElement.dataset.fixtureReady==='yes' && document.getElementById('imOutput').naturalWidth===1440 ? 'ready' : '')"){value,error in
        guard error==nil,let text=value as? String,!text.isEmpty else{return}
        if text=="ready" {
            if !started {started=true;view.evaluateJavaScript(checks+";void 0"){_,error in if let e=error{print(e.localizedDescription);exit(1)}}}
        } else if text=="PASS" {
            capturing=true
            view.evaluateJavaScript("window.cropFixturePNGs"){value,error in
                let colors:[[Int]]=[[214,226,238],[230,219,198],[211,231,217],[225,217,237]]
                guard error==nil,let files=value as? [String],files.count==4 else {print("Crop file readback failed");exit(1)}
                for (i,encoded) in files.enumerated(){
                    guard let data=Data(base64Encoded:encoded),let rep=NSBitmapImageRep(data:data),
                          rep.pixelsWide==(i==0 ? 480 : 320),rep.pixelsHigh==1088,
                          let color=rep.colorAt(x:0,y:0)?.usingColorSpace(.sRGB) else {print("Invalid crop file \(i)");exit(1)}
                    let actual=[color.redComponent,color.greenComponent,color.blueComponent].map{Int(($0*255).rounded())}
                    // PNG color management may convert untagged fixture RGB
                    // when WebKit writes a color-profiled PNG. Compare the
                    // expected panel color within its profile tolerance and
                    // require an opaque pixel (no blank/transparent output).
                    guard zip(actual,colors[i]).allSatisfy({abs($0.0-$0.1)<=12}),color.alphaComponent > 0.99 else {
                        print("Crop pixel mismatch \(i): \(actual), alpha \(color.alphaComponent)");exit(1)
                    }
                }
                view.takeSnapshot(with:nil){image,error in
                    guard let image=image,error==nil,let tiff=image.tiffRepresentation,let bitmap=NSBitmapImageRep(data:tiff),
                          let png=bitmap.representation(using:.png,properties:[:]) else {print("Snapshot unavailable");exit(1)}
                    do {try png.write(to:output.appendingPathComponent("Stargate-sheet-reference-crop.png"))}
                    catch {print(error);exit(1)}
                    print("PASS · actual WebKit PNG source pixels, four roles, manual region preview and compact bilingual dialog")
                    exit(0)
                }
            }
        } else {print(text);exit(1)}
    }
}
app.run()
