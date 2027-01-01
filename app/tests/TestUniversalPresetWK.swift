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
window.onerror=(msg,src,line,col)=>{window.result=String(msg)+" @"+line+":"+col};
window.addEventListener("unhandledrejection",e=>{window.result=String(e.reason)});
window.studioPreferences={theme:"dark",language:"zh-Hans",expert:"1"};
window.fetch=async(url,req)=>({ok:true,json:async()=>{
 const route=url.split("/api/").pop();if(["generate","cloud/prepare","cloud/confirm"].includes(route)){window.renderRequests=(window.renderRequests||0)+1;throw Error("No fixture render permitted");}
 if(route==="models")return {models:[
 {name:"mock",variant:"fl2va",family:"minimax-h3",format:"gguf",available:true,label:"Mock H3",path:"fixture"},
 {name:"wan22_ti2v_5b",variant:"t2v",family:"video-diffusers",format:"diffusers",available:false,label:"Wan 2.2",local:false,modes:["t2v","i2v"],fps:24,steps:50,path:"fixture",size_gb:31.85},
 {name:"ltx",variant:"t2v",family:"video-diffusers",format:"diffusers",available:true,label:"LTX 0.9",local:true,modes:["t2v","i2v"],fps:24,steps:30,path:"fixture",size_gb:26},
 {name:"ltx25_distilled_22b",variant:"t2v",family:"video-diffusers",format:"native LTX",available:false,label:"LTX 2.5",local:false,modes:["t2v","i2v","flf2v","ref2v"],fps:24,steps:11,path:"fixture",size_gb:66.23,gated:true}],paths:{}};
 if(route==="storyboard-bundle-preview"){window.bundlePreviews=(window.bundlePreviews||0)+1;return window.bundleFixture}
 if(route.startsWith("storyboard-bundle-import?digest=")){window.bundleImports=(window.bundleImports||0)+1;return {digest:window.bundleFixture.digest,manifest:window.bundleFixture.manifest,assets:window.bundleAssets}}
 if(route==="storyboard-batch"){const p=JSON.parse(req.body);if(p.op==="status")return {batch:null,other_batches:window.fixtureForeign?[{id:"f".repeat(32),provider:"hyperstack",gpu:"H100",count:4,status:"running",owner_local:false,shots:[{status:"running",job:"foreign",job_local:false},{status:"queued"},{status:"queued"},{status:"queued"}]}]:[],conflict:window.fixtureScopeConflict||""};window.renderRequests=(window.renderRequests||0)+1;throw Error("No fixture queue permitted");}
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
   window.testStage="portable-start";const portable=JSON.parse(JSON.stringify(l));portable.mode="flf2v";
   Object.assign(portable.controls,{vmRes:"720",vmQuality:"720",vmSec:"2",vmSeed:"42",prompt:"Synthetic board"});
   const sizes=[[65,[0,64]],[96,[0,17,39,55,95]],[80,[0,39,79]]];let counter=0;
   window.bundleAssets={};const anchors=[],shots=sizes.map(([frames,indices],i)=>({title:"Test "+i,frames,seed:42,prompt:"Synthetic shot "+i,keyframes:indices.map(frame=>{
     const id=++counter,file="anchors/fixture-"+id+".png";bundleAssets[file]=id.toString(16).padStart(32,"0")+".png";
     anchors.push({file,width:16,height:16,bytes:32,thumbnail:"/9j/2Q=="});return {frame,file};
   })}));
   window.bundleFixture={digest:"a".repeat(64),manifest:{stargate_storyboard:"timeline",version:1,title:"Synthetic portable board",fps:24,preset:portable,shots},anchors,total_frames:241,total_bytes:320};
   const oldModel=$("modelSelect").value,oldMode=state.mode,before=window.bundleImports||0;
   window.fixtureForeign=true;window.testStage="opening-board";const oldFile=$("sbFile");$("sgBoardOpen").click();
   for(let i=0;i<100&&(!$("sgBoard").open||$("sbFile")===oldFile||!$("sbFile"));i++)await new Promise(r=>setTimeout(r,20));
   check($("sgBoard").open&&$("sbFile")&&$("sbFile")!==oldFile,"Native storyboard is not open");
   check(!$("sbRead").disabled&&$("sbForeignNotice").textContent.includes("H100"),"Foreign node must not block portable imports");
   window.testStage="board-opened";const importBundle=async()=>{
     const dt=new DataTransfer();dt.items.add(new File(["fixture"],"fixture.zip",{type:"application/zip"}));
     window.testStage="dispatching-zip";$("sbFile").files=dt.files;$("sbFile").dispatchEvent(new Event("change"));
     window.testStage="waiting-preview";for(let i=0;i<100&&!$("sbBundleReview")?.open;i++)await new Promise(r=>setTimeout(r,20));
     check($("sbBundleReview")?.open,"Native portable bundle preview missing: "+$("sbNote").textContent);
   };
   await importBundle();window.testStage="portable-preview";
   check($("sbBundleRows").querySelectorAll("figure").length===10&&$("sbBundleScope").textContent.includes("241"),"Native preview lacks exact timing/anchors");
   check($("modelSelect").value===oldModel&&state.mode===oldMode&&(window.bundleImports||0)===before,"Preview mutated model or imported without approval");
   const confirmButton=$("sbBundleYes").getBoundingClientRect();
   check(confirmButton.width>0&&confirmButton.left>=-1&&confirmButton.right<=innerWidth+1,"Portable import action clipped");
   $("sbBundleCancel").click();for(let i=0;i<100&&$("sbBundleReview");i++)await new Promise(r=>setTimeout(r,20));
   check((window.bundleImports||0)===before,"Cancel imported anchors");
   window.testStage="portable-confirm";await importBundle();$("sbBundleYes").click();
   for(let i=0;i<100&&((window.bundleImports||0)!==before+1||state.mode!=="flf2v"||document.querySelectorAll(".sbImportedAnchors figure").length!==10||$("sbBundleReview"));i++)await new Promise(r=>setTimeout(r,20));
   check(document.querySelectorAll(".sbImportedAnchors figure").length===10,"Native imported rows missing: "+$("sbNote").textContent);
   check(state.mode==="flf2v"&&$("vmRes").value==="720"&&$("vmQuality").value==="720","Imported exact preset not applied");
   check([...document.querySelectorAll(".sbDuration")].every(x=>x.readOnly),"Anchor duration not locked");
   const prepared=stargateBoard.previewShots();
   check(prepared.length===3&&prepared.map(x=>x.exact.frames).join(",")==="65,96,80"&&prepared[1].anchor_frames.join(",")==="0,17,39,55,95"&&prepared[1].model_mode==="ref2v","Native shot plan incorrect");
   check((window.bundleImports||0)===before+1&&!window.renderRequests,"Imported package submitted or duplicated work");
   window.fixtureScopeConflict="same_node";await stargateBoard.recover();
   check(!$("sbRead").disabled&&$("sbSubmit").disabled,"Same node must block submission only, not local import");
   window.fixtureScopeConflict="";window.fixtureForeign=false;await stargateBoard.recover();
   check(document.querySelectorAll(".sbImportedAnchors figure").length===10,"Foreign completion displaced portable draft");
   window.testStage="portable-done";$("sbClose").click();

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
 if Date()>deadline{view.evaluateJavaScript("JSON.stringify({stage:window.testStage,note:document.getElementById('sbNote')?.textContent,opened:document.getElementById('sgBoard')?.open,file:!!document.getElementById('sbFile'),preview:document.getElementById('sbBundleReview')?.open,previews:window.bundlePreviews,imports:window.bundleImports,ready:document.readyState})"){v,e in print("WK preset timeout",v ?? "",e ?? "");exit(1)};return}
 view.evaluateJavaScript("window.result||''"){value,error in
  if let s=value as? String,!s.isEmpty {print(s);exit(s=="PASS" ? 0:1)}
 }
}
app.run()
