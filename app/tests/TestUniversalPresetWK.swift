// Real WKWebView with packaged UI and inert loopback fixture; no inference.
import AppKit
import WebKit
let app=NSApplication.shared
app.setActivationPolicy(.prohibited)
let root=URL(fileURLWithPath:CommandLine.arguments[1])
func read(_ p:String)->String{try! String(contentsOf:root.appendingPathComponent(p),encoding:.utf8)}
let view=WKWebView(frame:NSRect(x:0,y:0,width:640,height:520))
var html=read("ui/index.html")
for line in html.components(separatedBy:"\n") where line.contains("rel=\"stylesheet\""){
 let name=line.components(separatedBy:"href=\"")[1].components(separatedBy:"\"")[0]
 html=html.replacingOccurrences(of:line,with:"<style>"+read("ui/"+name)+"</style>")
}
let scripts=read("webui.py").components(separatedBy:"SCRIPTS = (")[1].components(separatedBy:")")[0].components(separatedBy:", ").map{$0.trimmingCharacters(in:CharacterSet(charactersIn:"\""))}.filter{$0 != "start.js"}
let setup="""
window.studioPreferences={theme:"dark",language:"zh-Hans",expert:"1"};
window.fetch=async(url,req)=>({ok:true,json:async()=>{
 const route=url.split("/api/").pop();
 if(route==="models")return {models:[
 {name:"mock",variant:"fl2va",family:"minimax-h3",format:"gguf",available:true,label:"Mock H3",path:"fixture"},
 {name:"wan22_ti2v_5b",variant:"t2v",family:"video-diffusers",format:"diffusers",available:false,label:"Wan 2.2",local:false,modes:["t2v","i2v"],fps:24,steps:50,path:"fixture",size_gb:31.85},
 {name:"ltx25_distilled_22b",variant:"t2v",family:"video-diffusers",format:"native LTX",available:false,label:"LTX 2.5",local:false,modes:["t2v","i2v","flf2v","ref2v"],fps:24,steps:11,path:"fixture",size_gb:66.23,gated:true}],paths:{}};
 if(route==="images")return {model:{label:"Qwen",bytes:1,path:"fixture"},h3:{bytes:1,path:"fixture"},ideogram:{bytes:1,path:"fixture"},moss:{bytes:1,path:"fixture",runtime:true},items:[]};
 return {items:[],presets:[],stars:[]};
}});
"""
let test="""
(async()=>{
 const check=(ok,s)=>{if(!ok)throw Error(s)},change=(id,v)=>{$(id).value=v;$(id).dispatchEvent(new Event("change",{bubbles:true}))};
 bindEvents();await loadModels();state.expertMode=true;applyExpertMode();
 const pick=(model,mode)=>{document.querySelector('#modeGroup [data-mode="'+mode+'"]').click();change("modelSelect",model)};
 for(const lang of ["zh-Hans","en"]){
  setInterfaceLanguage(lang);
  for(const theme of ["dark","light"]){
   $("woTheme").value=theme;$("woTheme").dispatchEvent(new Event("change"));
   pick("mock","t2v");change("seed","42");$("prompt").value="Synthetic";
   const h=stargatePreset.capture("video");change("seed","2");stargatePreset.apply(h);check($("seed").value==="42","H3 roundtrip");
   pick("wan22_ti2v_5b","i2v");change("vmRes","720");change("vmQuality","720");change("vmSeed","42");
   const v=stargatePreset.capture("video");check(v.model==="wan22_ti2v_5b"&&v.controls.vmQuality==="720","Wan model");
   change("vmSeed","7");stargatePreset.apply(v);check($("vmSeed").value==="42","Wan roundtrip");
   pick("ltx25_distilled_22b","i2v");change("vmRes","1080");change("vmQuality","1080");change("vmLtxOffload","disk");change("vmSeed","42");
   const l=stargatePreset.capture("video");
   check(l.family==="ltx25"&&l.controls.vmSteps==="11"&&l.controls.vmQuality==="1080","LTX 2.5 fixed native preset");
   change("vmSeed","9");stargatePreset.apply(l);check($("vmSeed").value==="42"&&!$("vmLicenseCheck").checked,"LTX 2.5 roundtrip without consent");
   $("vmLtxAccess").open=true;
   for(const id of ["vmLtxOfficial","vmLtxTokens","vmLtxAccessCheck"]){const e=$(id);e.scrollIntoView({block:"nearest"});const r=e.getBoundingClientRect();check(r.width>0&&r.left>=-1&&r.right<=innerWidth+1,"compact model license control "+id)}
   pick("magi2_qtip_2bit","t2v");change("miSeed","42");const m=stargatePreset.capture("video");
   change("miSeed","8");stargatePreset.apply(m);check($("modelSelect").value===m.model&&$("miSeed").value==="42","MAGI roundtrip");
   await showImageStudio();
   change("imBackend","qwen");$("imSheet").click();change("imSeed","42");
   const q=stargatePreset.capture("image");change("imSeed","9");stargatePreset.apply(q);
   check($("imSeed").value==="42"&&$("imSheet").checked,"image roundtrip");
   for(const id of ["imPresetImport","imPresetExport"]){
     const e=$(id);e.scrollIntoView({block:"nearest"});const r=e.getBoundingClientRect(),d=$("imageStudio").getBoundingClientRect();
     check(r.width>0&&r.left>=d.left-1&&r.right<=d.right+1,"compact control clipped "+id);
   }
   $("imClose").click();
  }
 }
 window.result="PASS";
})().catch(e=>window.result=String(e));
"""
let script=setup+"\nconst studioEnglish="+read("ui/en.json")+";\n"+scripts.map{read("ui/"+$0)}.joined(separator:"\n;\n")+"\n;"+test
html=html.replacingOccurrences(of:"<script src=\"app.js\"></script>",with:"<script>"+script.replacingOccurrences(of:"</script>",with:"<\\/script>")+"</script>")
view.loadHTMLString(html,baseURL:URL(string:"http://127.0.0.1")!)
let deadline=Date().addingTimeInterval(30)
let timer=Timer.scheduledTimer(withTimeInterval:0.2,repeats:true){_ in
 if Date()>deadline{print("WK preset timeout");exit(1)}
 view.evaluateJavaScript("window.result||''"){value,error in
  if let s=value as? String,!s.isEmpty {print(s);exit(s=="PASS" ? 0:1)}
 }
}
app.run()
