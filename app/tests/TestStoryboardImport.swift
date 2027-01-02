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
let deadline=Date().addingTimeInterval(90)
var started=false
let check="""
(async()=>{
  const el=id=>document.getElementById(id);
  const tick=()=>new Promise(r=>setTimeout(r,110));
  let fixtureBatch=null;
  const fetchFixture=window.fetch;
  window.fetch=async (url,opt)=>{
    if(url.includes("/api/storyboard-batch"))return {ok:true,json:async()=>({batch:fixtureBatch})};
    if(url.includes("/api/images"))return {ok:true,json:async()=>({model:{label:"Fixture",bytes:1,path:"Fixture"},items:[{name:"20261231-005500-00000001.png",width:1440,height:1088,character_sheet:true,steps:40,seed:42}],unfinished:{job_id:"20261231-005500-00000002",reason:"Old synthetic history error"}})};
    return fetchFixture(url,opt);
  };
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
      el("manageWorks").click();await tick();
      for(const id of ["wmSearch","wmAll","wmInvert","wmClear","wmReview","wmClose"])fits(id);
      el("wmAll").click();el("wmReview").click();await tick();
      fits("wmConfirm");fits("wmBack");
      if(el("wmList").children.length!==3||el("wmList").firstElementChild.offsetHeight<110)
        throw Error("Batch thumbnails missing or collapsed");
      el("wmBack").click();el("wmClose").click();await tick();
      for(const family of ["magi-active","video-family-active"]){
        document.body.classList.add(family);
        if(getComputedStyle(el("sgBoardOpen")).display==="none")throw Error(family+" hides the editor");
        document.body.classList.remove(family);
      }
      fixtureBatch=null;
      await window.openStoryboard("shots");await tick();
      fits("sbRead");fits("sbClose");
      if(el("sbRead").disabled||!el("sbRead").closest("header"))throw Error("Import unavailable in edit mode");
      fixtureBatch={id:"fixture-running-"+lang+theme,status:"running",provider:"hyperstack",owner_local:false,count:1,shots:[{index:0,title:"Synthetic shot",status:"running",job:"foreign-synthetic-leaf",job_local:false}]};
      await stargateBoard.recover();await tick();
      fits("sbRead");fits("sbImportHint");
      if(!el("sbRead").disabled||!el("sbImportHint").textContent.includes(lang==="en"?"locked":"锁定"))
        throw Error("Active batch import lock not explained");
      if(state.activeJobs.includes("foreign-synthetic-leaf")||el("histGen-foreign-synthetic-leaf"))
        throw Error("Foreign batch registered a local job");
      if(el("sbList").querySelector("progress").hasAttribute("value"))
        throw Error("Foreign progress shown as measured");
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
  await showImageStudio();await tick();
  if(imState.selected||el("imOutput").hasAttribute("src"))throw Error("Image workspace selected prior history");
  if(el("imStatus").textContent.includes("Old synthetic history error")||el("imRecovery").hidden)
    throw Error("Old failure displayed by default or recovery unavailable");
  const card=el("imStrip").querySelector("button");card.click();await tick();
  if(!imState.selected||!el("imOutput").hasAttribute("src"))throw Error("Explicit history image inaccessible");
  el("managePictures").click();await tick();
  fits("wmAll");fits("wmReview");
  if(el("wmList").children.length!==1)throw Error("Image batch list missing");
  el("wmClose").click();el("imClose").click();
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
