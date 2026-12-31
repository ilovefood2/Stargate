// Real WKWebView compact layout test using the offline synthetic UI fixture.
// No server, file picker, user projects or models are accessed.
import AppKit
import WebKit

let app=NSApplication.shared
app.setActivationPolicy(.prohibited)
let html=try String(contentsOfFile:CommandLine.arguments[1],encoding:.utf8)
let config=WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
let view=WKWebView(frame:NSRect(x:0,y:0,width:640,height:520),configuration:config)
let deadline=Date().addingTimeInterval(30)
var started=false
let check="""
(async()=>{
  const el=id=>document.getElementById(id);
  const tick=()=>new Promise(r=>setTimeout(r,110));
  let fixtureBatch=null;
  const fetchFixture=window.fetch;
  window.fetch=async (url,opt)=>url.includes("/api/storyboard-batch")?
    {ok:true,json:async()=>({batch:fixtureBatch})}:fetchFixture(url,opt);
  const fits=(id)=>{
    const e=el(id),r=e?.getBoundingClientRect();
    if(!r||!(r.width>0&&r.height>0&&r.left>=-1&&r.right<=innerWidth+1&&r.top>=-1&&r.bottom<=innerHeight+1))
      throw Error(id+" clipped: "+JSON.stringify(r?.toJSON()));
  };
  for(const lang of ["zh-Hans","en"]){
    setInterfaceLanguage(lang);
    for(const theme of ["dark","light"]){
      el("woTheme").value=theme;el("woTheme").dispatchEvent(new Event("change"));
      el("woScale").value="100";el("woScale").dispatchEvent(new Event("change"));
      await tick();
      for(const family of ["magi-active","video-family-active"]){
        document.body.classList.add(family);
        if(getComputedStyle(el("sgBoardOpen")).display==="none")throw Error(family+" hides the editor");
        document.body.classList.remove(family);
      }
      fixtureBatch=null;
      await window.openStoryboard("shots");await tick();
      fits("sbRead");fits("sbClose");
      if(el("sbRead").disabled||!el("sbRead").closest("header"))throw Error("Import unavailable in edit mode");
      fixtureBatch={id:"fixture-running-"+lang+theme,status:"running",provider:"hyperstack",count:1,shots:[{index:0,title:"Synthetic shot",status:"running"}]};
      await stargateBoard.recover();await tick();
      fits("sbRead");fits("sbImportHint");
      if(!el("sbRead").disabled||!el("sbImportHint").textContent.includes(lang==="en"?"locked":"锁定"))
        throw Error("Active batch import lock not explained");
      fixtureBatch={...fixtureBatch,status:"done",shots:[{index:0,title:"Synthetic shot",status:"done"}]};
      await stargateBoard.recover();await tick();
      fits("sbRead");
      if(el("sbRead").disabled)throw Error("Import disabled after completion");
      el("sbClose").click();
      await window.openStoryboard("shots");await tick();
      fits("sbRead");fits("sbBatchHistory");
      if(el("sbBatchBack")||el("sbBatchHistory").hidden||!document.querySelector("#sbList textarea"))
        throw Error("Terminal batch reopened as history");
      el("sbBatchHistory").click();await tick();
      fits("sbRead");
      if(!el("sbBatchBack"))throw Error("Last batch unavailable");
      el("sbBatchBack").click();await tick();
      fits("sbBatchHistory");
      if(!document.querySelector("#sbList textarea"))throw Error("Return to edit failed");
      el("sbClose").click();
    }
  }
  window.layoutResult="PASS";
})().catch(e=>window.layoutResult=String(e));
"""
view.loadHTMLString(html,baseURL:URL(string:"http://127.0.0.1")!)
let timer=Timer.scheduledTimer(withTimeInterval:0.2,repeats:true){timer in
    if Date()>deadline {print("WKWebView storyboard test timeout");exit(1)}
    view.evaluateJavaScript("document.documentElement.dataset.fixtureError || window.layoutResult || (document.documentElement.dataset.fixtureReady==='yes'?'ready':'')"){value,error in
        guard error==nil,let s=value as? String,!s.isEmpty else{return}
        if s=="ready"{
            if !started{started=true;view.evaluateJavaScript(check+";void 0"){_,error in if let error=error{print(error.localizedDescription);exit(1)}}}
        }else{print(s);exit(s=="PASS" ? 0:1)}
    }
}
app.run()
