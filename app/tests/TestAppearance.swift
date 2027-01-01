// Offline WebKit CSS test. Pass the built app's Contents/Resources directory.
// The in-process view is only used by this test, with local, bundled code and mock media.
import AppKit
import WebKit

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
let root = URL(fileURLWithPath: CommandLine.arguments[1])
func read(_ path: String) -> String {
    try! String(contentsOf: root.appendingPathComponent(path), encoding: .utf8)
}
let view = WebView(frame: NSRect(x: 0, y: 0, width: 1440, height: 960))
let scripts = read("webui.py").components(separatedBy: "SCRIPTS = (")[1]
    .components(separatedBy: ")")[0].components(separatedBy: ", ")
    .map { $0.trimmingCharacters(in: CharacterSet(charactersIn: "\"")) }
    .filter { $0 != "start.js" }
var html = read("ui/index.html")
for line in html.components(separatedBy:"\n") where line.contains("rel=\"stylesheet\"") {
    let name = line.components(separatedBy:"href=\"")[1].components(separatedBy:"\"")[0]
    html = html.replacingOccurrences(of:line, with:"<style>" + read("ui/" + name) + "</style>")
}
let setup = """
window.errors = [];
window.onerror=(msg,url,n)=>{errors.push(msg+" line "+n)};
window.studioPreferences={theme:"light",language:"zh-Hans",expert:"1"};
let mockAccounts={};
window.fetch=async (url,req)=>({ok:true,json:async()=>{
  if(url.endsWith("/models"))return {models:[{name:"mock",family:"minimax-h3",variant:"fl2va",available:true,label:"H3",format:"gguf",path:"mock"},
    {name:"wan_vace_14b",family:"video-diffusers",modes:["t2v","ref2v","flf2v","i2v"],label:"Wan 2.1 · VACE 14B",
     format:"diffusers",steps:50,fps:16,local:true,available:false,size_gb:69.98,path:"fixture"},
    {name:"wan22_ti2v_5b",family:"video-diffusers",modes:["t2v","i2v"],label:"Wan 2.2 · TI2V 5B",
     format:"diffusers",steps:50,fps:24,local:false,available:false,size_gb:31.85,path:"fixture"},
    ...["fl2va","ref2va"].map(variant=>({name:"mock-sulphur-"+variant,variant,family:"minimax-h3",available:false,
        label:"Sulphur-3",sulphur:true,sulphur_bf16:true,format:"safetensors",size_gb:37.46,path:"Hyperstack"}))],paths:{}};
  if(url.endsWith("/magi2-status"))return {ready:false,message:"No local weights"};
  if(url.endsWith("/glimmer")){
    const body=JSON.parse(req.body);
    if(body.action==="check")return {ready:true,vision:true};
    if(body.action==="test")return {model:"mock-glimmer",connected:true};
    if(body.action==="save"){
      if(body.key)mockAccounts[body.provider]=true;
      return {provider:body.provider,endpoint:body.endpoint,model:body.model,deepModel:body.deepModel,
        hasKey:!!mockAccounts[body.provider],keys:{...mockAccounts}};
    }
    if(body.action==="start")return {state:"done",text:"Mock answer"};
    mockAccounts={};
    return {provider:"local",endpoint:"",model:"",deepModel:"deepseek-flash",hasKey:false,keys:{}};
  }
  if(url.endsWith("/images"))return {items:[],moss:{label:"MOSS-Image SFT · MLX 8-bit",bytes:1,runtime:true,path:"test"},model:{label:"Qwen-Image 2.1",path:"test",bytes:1}};
  if(url.endsWith("/materials"))return {groups:[],items:Array.from({length:110},(_,i)=>({
    name:"Mock "+i,path:i<96?"mock"+i+".png":"audio"+i+".wav",groups:[],size:4,added:0,kind:i<96?"image":"audio"
  }))};
  if(url.endsWith("/inspiration"))return {revision:"r",library:{categories:["One","Two"].map(id=>({id,name:id,items:[{id:id+"-1",title:"Title",prompt:"Body"}]}))}};
  return {items:[],stars:[],presets:[]};
}});
"""
let checks = """
(async()=>{
 function ensure(condition,msg){if(!condition)throw Error(msg)}
 const el=q=>document.querySelector(q);
 const css=q=>getComputedStyle(el(q));
 const background=q=>css(q).backgroundColor;
 function lum(rgb){
   const a=rgb.match(/[0-9.]+/g).slice(0,3).map(x=>x/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4);
   return .2126*a[0]+.7152*a[1]+.0722*a[2];
 }
 function readable(q,parent=q){
   let fg=lum(css(q).color),bg=lum(background(parent));
   let ratio=(Math.max(fg,bg)+.05)/(Math.min(fg,bg)+.05);
   ensure(ratio>=4.5,q+" contrast "+ratio);
 }
 const tick=()=>new Promise(resolve=>setTimeout(resolve,30));
 async function checkQueue(model){
   if(!stargateBoard.status().shots.length){
     const text=["0-4","4-10","10-12.25","12.25-15"].map((r,i)=>
       ["=== FEIHOU_SHOT "+(i+1)+" ===","@range "+r,"@video off","@carry off","@sound generate","@seed "+(61581+i),"Test"].join(String.fromCharCode(10))).join(String.fromCharCode(10));
     await stargateBoard.loadText(text);
   }else await window.openStoryboard("shots");
   await tick();
   ensure(!$("sbSubmit").disabled&&!$("sbBulk").disabled,"queue enabled "+model);
   const shots=stargateBoard.previewShots();
   ensure(shots.length===4&&shots.every(s=>s.model===model)&&shots.map(s=>s.seconds).join(",")==="4,6,2.25,2.75","timeline "+model);
   stargateBoard.exit();await tick();
 }
 bindEvents();bindInspiration();await loadPromptLibrary();await loadModels();applyExpertMode();
 const preset={stargate_preset:"video",version:1,model:"wan22_ti2v_5b",mode:"i2v",
   params:{prompt:"Synthetic river",resolution:"720",portrait:false,seconds:2,steps:30,seed:42,quality:"720"},
   compute:{provider:"hyperstack",gpu:"A6000",engine:"standard-cuda",cache:true},
   sampling:{width:1280,height:736,fps:24,cfg:5,precision:"bf16",offload:"auto-model-cpu"}};
 ensure(sgComposerData.parse(preset)?.preset.model===preset.model,"native preset schema");
 ensure(!sgComposerData.parse({...preset,compute:{...preset.compute,privatePath:"forbidden"}}),"preset path rejected");
 reuseSettings({...preset.params,model:preset.model,mode:"diffusers_video",preset_mode:"i2v"});
 ensure(state.mode==="i2v"&&$("modelSelect").value===preset.model&&$("vmRes").value==="720","native TI2V restore");
 ensure(videoModelStudio.draft().params.height===736&&$("vmQuality").value==="720","native HD and crop");
 ensure($("btnGenerate").disabled,"local cannot run cloud-only model");
 ensure($("scmImport")&&$("scmExportVideoPreset"),"native import/export actions");
 document.querySelector('#modeGroup [data-mode="t2v"]').click();$("modelSelect").value="mock";$("modelSelect").dispatchEvent(new Event("change"));
 for(const language of ["zh-Hans","en"]){
  setInterfaceLanguage(language);
  for(const theme of ["light","dark","light"]){
   const light=theme==="light";
   if(window.checkedTheme){
     $("woTheme").value=theme;
     $("woTheme").dispatchEvent(new Event("change"));
   }
   await tick();
   function surface(q){
     const bg=background(q);
     ensure(!bg.startsWith("rgba")&&(light?lum(bg)>.60:lum(bg)<.13),q+" "+bg);
     ensure(css(q).colorScheme===theme,q+" color scheme "+css(q).colorScheme);
   }
   ensure($("woTheme").value===theme,"preference");
   $("modelSelect").value="wan_vace_14b";$("modelSelect").dispatchEvent(new Event("change"));await tick();
   await checkQueue("wan_vace_14b");
   ensure(!$("vmVace").hidden&&$("vmSteps").value==="50"&&$("btnGenerate").disabled,"VACE missing local weight");
   ensure($("videoFamilyPanel").scrollWidth<=$("videoFamilyPanel").clientWidth+1,"VACE controls fit");
   document.querySelector('#modeGroup [data-mode="ref2v"]').click();await tick();
   ensure(!$("vmRefHint").hidden&&$("modelSelect").value==="wan_vace_14b","VACE guide mode");
   document.querySelector('#modeGroup [data-mode="t2v"]').click();await tick();
   $("modelSelect").value="mock-sulphur-fl2va";$("modelSelect").dispatchEvent(new Event("change"));await tick();
   ensure(!$("sulphurCompute").hidden&&$("btnGenerate").disabled,"BF16 configuration required");
   ensure($("videoLicense").scrollWidth<=$("videoLicense").clientWidth+1,"BF16 details fit");
   document.querySelector('#modeGroup [data-mode="ref2v"]').click();await tick();
   ensure($("modelSelect").value==="mock-sulphur-ref2va"&&$("sulphurVariant").textContent.includes("Ref2VA"),"Sulphur switches to Ref2VA");
   document.querySelector('#modeGroup [data-mode="t2v"]').click();await tick();
   ensure($("modelSelect").value==="mock-sulphur-fl2va","Sulphur returns to FL2VA");
   $("modelSelect").value="magi2_qtip_2bit";$("modelSelect").dispatchEvent(new Event("change"));await tick();
   await checkQueue("magi2_qtip_2bit");
   ensure(css("#secParams").display==="none"&&$("miPlan").offsetHeight>50,"MAGI switch");
   ensure(!$("magiButton") && $("miTools").offsetHeight>0,"single MAGI entry, contextual tools");
   ensure($("btnGenerate").disabled&&$("miStatus").offsetHeight>0,"Mac status");
   ensure($("mgInline").scrollWidth<=$("mgInline").clientWidth+1,"MAGI panel overflow");
   readable("#miSeed");readable("#miStatus","aside.controls");readable("#miSummary","aside.controls");
   $("miSteps").value="16";$("miSteps").dispatchEvent(new Event("change",{bubbles:true}));
   ensure($("miPowerLabel").offsetHeight===0&&$("miPower").disabled,"MAGI power");
   for(const [id,gb,title] of [["magi2_w4a8","295.35","W4A8"],["magi2_int8","506.21","INT8"]]){
     $("modelSelect").value=id;$("modelSelect").dispatchEvent(new Event("change"));await tick();
     ensure($("miNote").textContent.includes(gb+" GB")&&$("miTitle").textContent.includes(title),"precision switch "+id);
     ensure($("miSteps").value==="16"&&$("btnGenerate").disabled,"precision guard "+id);
     ensure($("mgInline").scrollWidth<=$("mgInline").clientWidth+1,"MAGI tier overflow "+id);
     ensure($("miNote").textContent.includes(language==="en"?"Initial download":"首次下载"),"precision translation");
   }
   await magiStudio.open();await tick();
   ensure($("mgPrecision").options.length===3&&$("mgPrecision").value==="magi2_int8","MAGI choices");
   ensure($("mgForm").scrollWidth<=$("mgForm").clientWidth+1,"MAGI dialog overflow");
   $("mgClose").click();
   $("modelSelect").value="mock";$("modelSelect").dispatchEvent(new Event("change"));
   ensure(css("#mgInline").display==="none"&&$("secParams").offsetHeight>0,"H3 switch");
   for(const q of ["body",".topbar","#sgOptions","#pathDialog","#sgBoard","#sgMcpPanel","#sgSkills","#sgFilm","#rfDialog"])surface(q);
   readable("#sgMcpPanel p","#sgMcpPanel");readable("#pathSave");
   $("btnInspiration").click();
   ensure($("inspOverlay").style.display==="flex","open inspiration");
   document.querySelectorAll(".insp-cat")[2].click();
   surface(".insp-panel");surface(".insp-item");
   readable(".insp-head h3",".insp-panel");readable(".it-title",".insp-item");
   readable(".it-prompt",".insp-item");readable(".insp-cat.active");
   readable(".it-src",".insp-item");readable("#inspCount",".insp-panel");readable(".insp-foot",".insp-panel");
   ensure($("inspList").scrollWidth<=$("inspList").clientWidth+1,"inspiration overflow");
   $("inspAdd").click();await tick();
   ensure($("inspSave").offsetWidth>0&&$("inspName").offsetWidth>0,"inspiration editor");
   ensure(el(".ip-form").scrollWidth<=el(".ip-form").clientWidth+1,"inspiration editor overflow");
   readable("#inspSave");readable("#inspText");$("inspBack").click();
   $("inspManage").click();ensure($("inspNewCategory").clientWidth>0,"categories");$("inspBack").click();
   $("btnInspClose").click();
   for(const nested of [false,true]){
     if(nested){
       await showImageStudio();
       $("imPrompt").value="Keep this";
       for(const q of ["#imageStudio",".im-controls","#imCanvas","#imPrompt","#imQuantize",".im-modes"])surface(q);
       readable("#imLabel",".im-controls");readable("#imEmpty strong","#imCanvas");
       $("imBackend").value="moss";$("imBackend").dispatchEvent(new Event("change"));await tick();
       ensure($("imCompute").value==="local"&&!$("imCompute").disabled&&$("imChoose").disabled,"MOSS selectable compute");
       ensure($("imLabel").textContent.includes("MOSS")&&$("imSteps").value==="50","MOSS defaults");
       ensure($("imBackend").closest(".im-row").scrollWidth<=$("imBackend").closest(".im-row").clientWidth+1,"MOSS selector fits");
       ensure(imReadOptions().image_engine==="moss"&&imReadOptions().guidance===3,"MOSS request");
       $("imBackend").value="qwen";$("imBackend").dispatchEvent(new Event("change"));await tick();
       $("imSheet").click();await tick();
       ensure(!$("imSheetOptions").hidden&&$("imFormat").closest(".im-row").hidden,"sheet controls");
       ensure(imReadOptions().character_sheet&&imReadOptions().width===1440,"sheet options");
       ensure(el(".sheetLayout").children.length===4&&el(".sheetLayout").scrollWidth<=el(".sheetLayout").clientWidth+1,"sheet layout");
       ensure($("imSheet").nextElementSibling.getBoundingClientRect().width>40,"sheet mode");
       readable("#imSheet + span");$("imAuto").click();await tick();
       readable("#imPrompt");readable("#imRun");readable("#imStatus",".im-controls");readable("#imAuto + span");
     }
     $(nested?"imGlimmer":"sgGlimmer").click();await tick();
     ensure($("glimmerPanel").open&&$("glProvider").value==="local","local assistant");
     if(nested)ensure($("glInput").value==="Keep this","image assistant draft");
     const provider=$("glProvider");
     provider.value="lan";provider.onchange();
     $("glEndpoint").value="https://10.0.0.127:8082/v1";$("glEndpoint").oninput();
     $("glSecret").value="mock-lan-only";$("glSecret").oninput();
     await $("glSave").onclick();
     ensure(!$("glSecret").value&&!$("glSend").disabled,"saved LAN profile");
     await $("glTest").onclick();
     ensure($("glStatus").textContent.includes("mock-glimmer"),"LAN connection test");
     provider.value="deepseek";provider.onchange();
     ensure(!$("glSecret").value&&$("glSend").disabled,"keys do not cross providers");
     $("glDeepModel").value="deepseek-v4-pro";$("glDeepModel").onchange();
     $("glSecret").value="mock-deepseek-only";$("glSecret").oninput();
     await $("glSave").onclick();
     ensure(!$("glChoose").disabled&&!$("glCapability").hidden&&!$("glSend").disabled,"DeepSeek Pro keeps draft and shows text-only warning");
     $("glInput").value="Ask";await $("glSend").onclick();
     ensure($("glResult").value==="Mock answer","reply review");
     $("glDeepModel").value="deepseek-flash";await $("glDeepModel").onchange();
     ensure(!$("glTest").disabled&&!$("glSend").disabled,"saved key follows DeepSeek model");
     for(const target of ["local","lan","deepseek"]){
       provider.value=target;await provider.onchange();
       if(target!=="local")ensure(!$("glSecret").value&&!$("glTest").disabled&&!$("glSend").disabled,"restore "+target);
     }
     ensure(!$("glChoose").disabled&&$("glimmerPanel").scrollWidth<=$("glimmerPanel").clientWidth+1,"Flash image and width");
     $("glClose").click();await tick();
     $(nested?"imMedia":"mediaBrowse").click();await tick();
     ensure($("mediaLibrary").open,"library");
     for(const q of ["#mediaLibrary","#maQuery","#mediaLibrary section","#maPreview",".maCard",".maThumb","#maTarget"])surface(q);
     readable("#maNew","#mediaLibrary");readable(".maInspector p","#maPreview");
     readable("#maQuery");readable("#maImport");readable("#maGroups .active");
     const grid=$("maGrid"), cards=grid.querySelectorAll(".maCard"), last=cards[cards.length-1];
     ensure(cards.length===(nested?96:110),"material count");
     const h=cards[0].offsetHeight;
     ensure(h>=125 && cards[0].querySelector(".maCaption").offsetHeight+
       cards[0].querySelector(".maThumb").offsetHeight<=h+1,"thumbnail clipped at "+h+"px");
     ensure(grid.scrollHeight>grid.clientHeight && grid.clientHeight>150,"missing material scroll");
     grid.scrollTop=grid.scrollHeight;
     ensure(last.getBoundingClientRect().bottom<=grid.getBoundingClientRect().bottom+1,"last item unreachable");
     last.click();
     ensure(last.getAttribute("aria-pressed")==="true" && !$("maUse").disabled,"last selection");
     grid.scrollTop=0;
     cards[0].click();
     readable(".maCaption",".maCard");surface(".maCard");
     $("maNew").click();surface("#maEditor");surface("#maEditName");readable("#maEditSave");
     $("maEditCancel").click();
     if(nested){
       $("maUse").click();await tick();
       ensure(!$("mediaLibrary").open && imState.refs.map(r=>r.path).join(",")==="mock95.png,mock0.png","reference order");
       imReferences([]);
       ensure($("imageStudio").open&&$("imPrompt").value==="Keep this","image draft");
       $("imClose").click();
     }else $("maClose").click();
     await tick();
   }
   window.checkedTheme=theme;
  }
 }
 window.result="PASS";
})().catch(e=>window.result=e.message+" "+e.stack);
"""
let script = setup + "\nconst studioEnglish=" + read("ui/en.json") + ";\n" +
    scripts.map {read("ui/" + $0)}.joined(separator:"\n;\n") + "\n;\n" + checks
html = html.replacingOccurrences(of:"<script src=\"app.js\"></script>",with:"<script>"+script.replacingOccurrences(of:"</script>",with:"<\\/script>")+"</script>")
view.mainFrame.loadHTMLString(html, baseURL:nil)
let limit = Date().addingTimeInterval(10)
let timer = Timer.scheduledTimer(withTimeInterval:0.2,repeats:true) { _ in
    let status = view.stringByEvaluatingJavaScript(from:"window.result || (window.errors || []).join(' ')") ?? ""
    if !status.isEmpty || Date()>limit {
        print(status.isEmpty ? "WebKit test timeout" : status)
        exit(status=="PASS" ? 0:1)
    }
}
app.run()
