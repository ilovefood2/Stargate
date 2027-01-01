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
 const route=url.split("/api/").pop();if(["generate","cloud/prepare","cloud/confirm"].includes(route)){window.renderRequests=(window.renderRequests||0)+1;throw Error("No fixture render permitted");}
 if(route==="models")return {models:[
 {name:"mock",variant:"fl2va",family:"minimax-h3",format:"gguf",available:true,label:"Mock H3",path:"fixture"},
 {name:"wan22_ti2v_5b",variant:"t2v",family:"video-diffusers",format:"diffusers",available:false,label:"Wan 2.2",local:false,modes:["t2v","i2v"],fps:24,steps:50,path:"fixture",size_gb:31.85},
 {name:"ltx",variant:"t2v",family:"video-diffusers",format:"diffusers",available:true,label:"LTX 0.9",local:true,modes:["t2v","i2v"],fps:24,steps:30,path:"fixture",size_gb:26},
 {name:"ltx25_distilled_22b",variant:"t2v",family:"video-diffusers",format:"native LTX",available:false,label:"LTX 2.5",local:false,modes:["t2v","i2v","flf2v","ref2v"],fps:24,steps:11,path:"fixture",size_gb:66.23,gated:true}],paths:{}};
 if(route==="images")return {model:{label:"Qwen",bytes:1,path:"fixture"},h3:{bytes:1,path:"fixture"},ideogram:{bytes:1,path:"fixture"},moss:{bytes:1,path:"fixture",runtime:true},items:[]};
 return {items:[],presets:[],stars:[]};
}});
"""
let test="""
(async()=>{
 const check=(ok,s)=>{if(!ok)throw Error(s)},change=(id,v)=>{$(id).value=v;$(id).dispatchEvent(new Event("change",{bubbles:true}))};
 function checkButton(id){
   const e=$(id),rect=e.getBoundingClientRect(),style=getComputedStyle(e);
   const lum=color=>color.match(/[0-9.]+/g).slice(0,3).map(v=>v/255)
      .map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4)
      .reduce((sum,v,i)=>sum+v*[.2126,.7152,.0722][i],0);
   const fg=lum(style.color),bg=lum(style.backgroundColor);
   check((Math.max(fg,bg)+.05)/(Math.min(fg,bg)+.05)>=4.5,"Low contrast "+id);
   check(rect.height>=34&&rect.width>0&&e.scrollWidth<=e.clientWidth+1,"Hidden or clipped "+id);
 }
 bindEvents();await loadModels();state.expertMode=true;applyExpertMode();
 const loadPreset=async(id,p,wait)=>{const transfer=new DataTransfer();transfer.items.add(new File([JSON.stringify(p)],"fixture.json",{type:"application/json"}));const e=$(id);e.files=transfer.files;e.dispatchEvent(new Event("change"));for(let i=0;i<100&&!wait();i++)await new Promise(r=>setTimeout(r,20));check(wait(),"Native preset file import failed")};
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
   pick("ltx","t2v");$("prompt").value="Original prompt retained";change("vmSeed","19");
   check(getComputedStyle($("vmLtx25")).display==="none","Nonapplicable LTX 2.5 controls must be hidden");
   $("scmComposer").open=false;
   for(const id of ["btnInspiration","sgGlimmer","woSpeech","scmImport","scmExportVideoPreset"])checkButton(id);
   await loadPreset("scmFile",l,()=>!$("scmPreset").hidden);
   check($("scmPreset").contains($("scmDraft"))&&$("scmDraft").value===l.controls.prompt,"Draft is not in the preview");
   check($("scmStats").textContent.includes("1080p")&&$("scmStats").textContent.includes("42"),"Missing preset summary");
   check($("scmPresetSummary").textContent.includes("vmLtxOffload")&&!$("scmPresetSummary").textContent.includes(l.controls.prompt),"Preset details must omit prompts");
   check($("scmTools").scrollWidth<=$("scmTools").clientWidth+1,"Preset overflow");
   for(const id of ["scmApplyVideoPreset","scmDiscardVideoPreset","scmPendingJump"])checkButton(id);
   check(videoPresetPreview.pending()&&$("btnGenerate").disabled&&!$("scmPendingJump").hidden,"Native video preview must block old generation");
   check($("modelSelect").value==="ltx"&&$("prompt").value==="Original prompt retained"&&$("vmSeed").value==="19","Preview changed old model or draft");
   await generate();check(!window.renderRequests,"Preview submitted old task");
   window.confirm=()=>false;$("scmApplyVideoPreset").click();check(videoPresetPreview.pending()&&$("modelSelect").value==="ltx","Cancel confirmation applied preset");
   $("scmDiscardVideoPreset").click();check(!videoPresetPreview.pending()&&$("prompt").value==="Original prompt retained"&&$("vmSeed").value==="19","Discard lost original draft");
   $("scmComposer").open=true;
   check($("scmComposer").contains($("scmDraft")),"Draft lost after discard");
   for(const id of ["scmBuild","scmRead","scmAppend","scmReplace"])checkButton(id);
   $("scmRead").click();check($("scmDraft").value===$("prompt").value,"Copy prompt");
   const parts=document.querySelectorAll("[data-composer-field]");
   parts[0].value="Forest";parts[1].value="Blue";
   $("scmBuild").click();check($("scmDraft").value==="Forest"+String.fromCharCode(10)+"Blue","Build draft");
   check($("prompt").value==="Original prompt retained","Building changed original prompt");
   await loadPreset("scmFile",l,()=>!$("scmPreset").hidden);
   window.confirm=()=>true;$("scmApplyVideoPreset").click();
   check(!videoPresetPreview.pending()&&$("scmPreset").hidden&&$("modelSelect").value==="ltx25_distilled_22b"&&$("prompt").value===l.controls.prompt&&$("vmSeed").value==="42","Native complete application failed");
   check(getComputedStyle($("vmLtx25")).display!=="none","LTX 2.5 controls must be visible for exact model");
   $("vmLtxAccess").open=true;
   for(const id of ["vmLtxOfficial","vmLtxTokens","vmLtxAccessCheck"]){const e=$(id);e.scrollIntoView({block:"nearest"});const r=e.getBoundingClientRect();check(r.width>0&&r.left>=-1&&r.right<=innerWidth+1,"compact model license control "+id)}
   pick("magi2_qtip_2bit","t2v");change("miSeed","42");const m=stargatePreset.capture("video");
   change("miSeed","8");stargatePreset.apply(m);check($("modelSelect").value===m.model&&$("miSeed").value==="42","MAGI roundtrip");
   await showImageStudio();
   change("imBackend","qwen");$("imSheet").click();change("imSeed","42");
   const q=stargatePreset.capture("image");change("imSeed","9");stargatePreset.apply(q);
   check($("imSeed").value==="42"&&$("imSheet").checked,"image roundtrip");
   $("imPrompt").value="Original image prompt";change("imSeed","31");
   await loadPreset("imPresetFile",q,()=>!$("imPresetReview").hidden);
   check(stargatePreset.imagePending()&&$("imRun").disabled&&$("imPrompt").value==="Original image prompt","Image preview must block old generation");
   window.confirm=()=>false;$("imPresetApply").click();check(stargatePreset.imagePending(),"Image confirmation canceled but applied");
   $("imPresetClose").click();check(!stargatePreset.imagePending()&&$("imPrompt").value==="Original image prompt"&&$("imSeed").value==="31","Image discard lost draft");
   await loadPreset("imPresetFile",q,()=>!$("imPresetReview").hidden);
   window.confirm=()=>true;$("imPresetApply").click();check(!stargatePreset.imagePending()&&$("imSeed").value==="42"&&$("imPrompt").value===q.controls.imPrompt,"Image native application failed");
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
