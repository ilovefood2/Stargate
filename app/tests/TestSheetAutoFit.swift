// Actual WebKit controls using the offline synthetic fixture. No generation.
import AppKit
import WebKit

let app=NSApplication.shared
app.setActivationPolicy(.prohibited)
let config=WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
let view=WKWebView(frame:NSRect(x:0,y:0,width:640,height:520),configuration:config)
let html=try String(contentsOfFile:CommandLine.arguments[1],encoding:.utf8)
let deadline=Date().addingTimeInterval(60)
var started=false
let check="""
(async()=>{
  const el=id=>document.getElementById(id),tick=()=>new Promise(r=>setTimeout(r,80));
  await showImageStudio();
  el("imSheet").click();await tick();
  el("imPrompt").value="Synthetic character with broad wings";
  el("imPrompt").dispatchEvent(new Event("input",{bubbles:true}));
  const size=el("imSheetSize"),auto=el("imSheetAutoFit");
  const expected=["1152x864","1440x1088","1728x1280","2048x864","2048x640"];
  if(expected.join()!==[...size.options].map(x=>x.value).join()||!auto.checked||auto.disabled)
    throw Error("Real selectable layout options or auto-fit default missing");
  for(const lang of ["zh-Hans","en"]){
    setInterfaceLanguage(lang);await tick();
    for(const theme of ["dark","light"]){
      el("woTheme").value=theme;el("woTheme").dispatchEvent(new Event("change"));await tick();
      for(const id of ["imSheetSize","imSheetAutoFit"]){
        const e=el(id);e.scrollIntoView({block:"nearest"});await tick();
        const r=e.getBoundingClientRect(),p=el("imageStudio").getBoundingClientRect();
        if(!(r.width>0&&r.height>0&&r.left>=p.left-1&&r.right<=p.right+1))
          throw Error("Control clipped "+id);
      }
      if(!el("imSheetOptions").textContent.includes(lang==="en"?"Auto-fit wider panels":"自动适配宽分栏"))
        throw Error("Auto-fit localized label missing");
      size.value="2048x864";size.dispatchEvent(new Event("change",{bubbles:true}));
      if(imReadOptions().width!==2048||imReadOptions().height!==864||!imReadOptions().sheet_auto_fit)
        throw Error("Wide selection not submitted correctly");
      size.value="2048x640";size.dispatchEvent(new Event("change",{bubbles:true}));
      if(imReadOptions().height!==640)throw Error("Extra-wide selection unavailable");
      auto.click();if(imReadOptions().sheet_auto_fit)throw Error("Cannot opt out of adaptive layout");
      imApplyOptions({character_sheet:true,width:2048,height:864,requested_width:1440,requested_height:1088,sheet_auto_fit:true,image_engine:"generate",seed:42,steps:40});
      if(size.value!=="1440x1088"||!auto.checked)throw Error("Restore must use original requested size");
      // H3 has a real Hyperstack route even without a local model. The
      // dropdown must not present an unusable grey cloud option.
      const runtime=el("imCompute"),backend=el("imBackend");
      backend.value="h3";backend.dispatchEvent(new Event("change",{bubbles:true}));
      if(runtime.querySelector('[value="hyperstack"]').disabled)throw Error("H3 sheet cloud runtime disabled");
      if(["colab","deepinfra_ssh","deepinfra"].some(p=>!runtime.querySelector('[value="'+p+'"]').disabled))
        throw Error("Unsupported sheet cloud runtime enabled");
      runtime.value="hyperstack";runtime.dispatchEvent(new Event("change",{bubbles:true}));await tick();
      if(runtime.value!=="hyperstack"||el("imH3SheetLicense").hidden||el("imComputeConfigure").hidden||!el("imRun").disabled)
        throw Error("H3 cloud preflight/license controls unavailable");
      if(!el("imH3UserRegion").querySelector('[value="CA"]')||!el("imH3NodeRegion").querySelector('[value="US"]'))
        throw Error("Actual region options missing");
      for(const id of ["imCompute","imH3UserRegion","imH3NodeRegion","imH3LicenseCheck"]){
        const e=el(id);e.scrollIntoView({block:"nearest"});await tick();
        const r=e.getBoundingClientRect(),p=el("imageStudio").getBoundingClientRect();
        if(!(r.width>0&&r.height>0&&r.left>=p.left-1&&r.right<=p.right+1))throw Error("H3 control clipped "+id);
      }
      if(imReadOptions().image_engine!=="h3"||imReadOptions().steps!==6)throw Error("Wrong H3 parameters");
      runtime.value="local";runtime.dispatchEvent(new Event("change",{bubbles:true}));
      backend.value="qwen";backend.dispatchEvent(new Event("change",{bubbles:true}));
      if(!el("imH3SheetLicense").hidden)throw Error("H3 license should not appear for Qwen local");
      backend.value="ideogram";backend.dispatchEvent(new Event("change",{bubbles:true}));
      if(runtime.querySelector('[value="hyperstack"]').disabled||runtime.querySelector('[value="deepinfra_ssh"]').disabled)
        throw Error("Ideogram exact cloud runtime options missing");
      if(["colab","deepinfra"].some(p=>!runtime.querySelector('[value="'+p+'"]').disabled))throw Error("Unsupported Ideogram provider enabled");
      runtime.value="hyperstack";runtime.dispatchEvent(new Event("change",{bubbles:true}));await tick();
      if(runtime.value!=="hyperstack"||el("imComputeConfigure").hidden||!el("imRun").disabled)
        throw Error("Ideogram cloud not awaiting runtime and gated-cache confirmation");
      runtime.scrollIntoView({block:"nearest"});await tick();
      const rr=runtime.getBoundingClientRect(),dialogRect=el("imageStudio").getBoundingClientRect();
      if(rr.width<=0||rr.right>dialogRect.right+1)throw Error("Ideogram runtime selector clipped");
      if(imReadOptions().image_engine!=="ideogram")throw Error("Ideogram silently substituted");
      runtime.value="local";runtime.dispatchEvent(new Event("change",{bubbles:true}));
      backend.value="qwen";backend.dispatchEvent(new Event("change",{bubbles:true}));el("imSheet").click();
      // Explicit recovery chooser must work in the compact native view,
      // not auto-display history or treat uncertain candidates as accepted.
      const recovered={job_id:"20261231-005500-00000001",character_sheet:true,image_engine:"generate",width:1440,height:1088,
        steps:40,seed:42,prompt:"Synthetic character",compute_provider:"local",sources:[],
        sheet_recovery:{job_id:"20261231-005500-00000001",accepted:[0,1,2].map(i=>({index:i,file:"panel-"+i+"-"+"a".repeat(24)+".png"})),
          candidates:[{index:3,file:"candidate-3-"+"b".repeat(24)+".png",seed:53,reason:"无法确认全身姿势"}],remaining:1,layout:[2048,864]}};
      imState.recoverable=recovered;imControls();await tick();
      if(el("imReviewRecovery").hidden||el("imRecoveryDialog").open)throw Error("Recovery should be explicit");
      el("imReviewRecovery").click();await tick();
      if(!el("imRecoveryDialog").open||el("imRecoveryGrid").querySelectorAll("button").length!==4)throw Error("Recovery preview missing");
      el("imRecoveryGrid").querySelectorAll("button")[3].click();await tick();
      if(el("imManualRearReview").hidden||!el("imManualRearFinish").disabled)throw Error("Manual confirmation controls incorrect");
      for(const id of ["imManualRearCheck","imManualRearFinish","imResumeRecovery"]){
        const e=el(id);e.scrollIntoView({block:"nearest"});await tick();
        const r=e.getBoundingClientRect(),d=el("imRecoveryDialog").getBoundingClientRect();
        if(r.width<=0||r.right>d.right+1)throw Error("Recovery control clipped "+id);
      }
      // The synthetic native fixture has no live image endpoint, so the
      // checkbox must stay unavailable until an actual preview loads.
      if(!el("imManualRearCheck").disabled)throw Error("Manual checkbox enabled without a loaded candidate");
      // No local manual-finish or GPU submit in the native fixture.
      el("imRecoveryClose").click();imState.recoverable=null;imControls();
      for(const height of [864,640]){
        const last=imSheetBounds(2048,height,4);
        if(last.join()!==[1536,0,512,height].join())throw Error("Actual wide panel crop is wrong");
      }
    }
  }
  el("imClose").click();
  window.layoutResult="PASS";
})().catch(e=>window.layoutResult=String(e));
"""
view.loadHTMLString(html,baseURL:URL(string:"http://127.0.0.1")!)
let timer=Timer.scheduledTimer(withTimeInterval:0.2,repeats:true){timer in
    if Date()>deadline {print("WKWebView sheet auto-fit test timeout");exit(1)}
    view.evaluateJavaScript("document.documentElement.dataset.fixtureError || window.layoutResult || (document.documentElement.dataset.fixtureReady==='yes'?'ready':'')"){value,error in
        guard error==nil,let s=value as? String,!s.isEmpty else{return}
        if s=="ready"{
            if !started{started=true;view.evaluateJavaScript(check+";void 0"){_,error in if let error=error{print(error.localizedDescription);exit(1)}}}
        }else{print(s);exit(s=="PASS" ? 0:1)}
    }
}
app.run()
