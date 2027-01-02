// Exercise real WKWebView layout with an offline synthetic fixture from ux_fixture.py.
// The app is never launched and no user project or model is accessed.
import AppKit
import WebKit

let app=NSApplication.shared
app.setActivationPolicy(.prohibited)
let html=try String(contentsOfFile:CommandLine.arguments[1],encoding:.utf8)
let config=WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
let view=WKWebView(frame:NSRect(x:0,y:0,width:960,height:640),configuration:config)
let deadline=Date().addingTimeInterval(45)
var started=false
let check="""
(async()=>{
  const controls=["btnGenerate","interfaceLanguage","statusChip","modelPathsButton","macExport","tmOpen"];
  const el=id=>document.getElementById(id);
  const tick=()=>new Promise(r=>setTimeout(r,80));
  for(const lang of ["zh-Hans","en"]){
    setInterfaceLanguage(lang);
    for(const theme of ["dark","light"]){
      el("woTheme").value=theme;
      el("woTheme").dispatchEvent(new Event("change"));
      for(const zoom of ["85","100","120"]){
        el("woScale").value=zoom;el("woScale").dispatchEvent(new Event("change"));
        await tick();
        for(const id of controls){
          const r=el(id).getBoundingClientRect();
          if(!(r.width>0&&r.height>0&&r.left>=-1&&r.right<=innerWidth+1&&r.bottom<=innerHeight+1)){
            throw Error(lang+" "+theme+" "+zoom+" "+id+" clipped: "+JSON.stringify(r.toJSON()));
          }
        }
        if(getComputedStyle(document.documentElement).colorScheme!==theme)throw Error("Theme mismatch");
        if(document.querySelectorAll("#modeGroup [aria-pressed=true]").length!==1)throw Error("Mode selection unclear");
      }
    }
  }
  for(const lang of ["zh-Hans","en"]){
    setInterfaceLanguage(lang); await tick();
    await window.openDirector();
    if(el("dirTitle").textContent!==(lang==="en"?"Director":"导演模式"))throw Error("Director locale");
    if(!el("sgDirectorPanel").classList.contains("dirSimple"))throw Error("Not in automatic mode");
    el("dirAdvanced").click();
    if(lang==="zh-Hans")el("dirExample").click();
    if(el("dirApply").disabled||el("dirTimeline").children.length!==3)throw Error("Invalid preview");
    for(const theme of ["light","dark"]){
      el("woTheme").value=theme; el("woTheme").dispatchEvent(new Event("change"));
      for(const zoom of ["85","100","120"]){
        el("woScale").value=zoom;el("woScale").dispatchEvent(new Event("change"));await tick();
        for(const id of ["dirClose","dirApply","dirCopy","dirTitle"]){
          let r=el(id).getBoundingClientRect();
          if(!(r.width>0&&r.height>0&&r.left>=-1&&r.right<=innerWidth+1&&r.top>=-1&&r.bottom<=innerHeight+1))
            throw Error("Director clipped "+id+" "+lang+" "+zoom+" "+JSON.stringify(r.toJSON()));
        }
        for(const selector of [".dirBrief","#dirPlan","#sgDirectorPanel",".dirReview"]){
          let n=document.querySelector(selector);
          if(n.scrollWidth>n.clientWidth+1)throw Error("Horizontal overflow "+selector+" "+lang+" "+zoom);
        }
      }
    }
    if(lang==="zh-Hans")el("dirClose").click();
    else {
      el("dirApply").click();await tick();await tick();
      if(!el("sgBoard").open||document.querySelectorAll("#sbList .sbShot").length!==3)
        throw Error("Director handoff failed: "+el("dirStatus").textContent);
    }
  }
  window.layoutResult="PASS";
})().catch(e=>window.layoutResult=String(e));
"""
view.loadHTMLString(html,baseURL:URL(string:"http://127.0.0.1")!)
let timer=Timer.scheduledTimer(withTimeInterval:0.2,repeats:true){timer in
    if Date()>deadline {print("WKWebView test timeout");exit(1)}
    view.evaluateJavaScript("document.documentElement.dataset.fixtureError || window.layoutResult || (document.documentElement.dataset.fixtureReady==='yes'?'ready':'')"){value,error in
        guard error==nil,let s=value as? String,!s.isEmpty else{return}
        if s=="ready"{
            if !started{started=true;view.evaluateJavaScript(check+";void 0"){_,error in if let error=error{print(error.localizedDescription);exit(1)}}}
        }else{print(s);exit(s=="PASS" ? 0:1)}
    }
}
app.run()
