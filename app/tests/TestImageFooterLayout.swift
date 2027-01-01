// Real WebKit geometry in synthetic data only. No provider or inference calls.
import AppKit
import WebKit

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
let config = WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
let width = Double(CommandLine.arguments[2])!
let height = Double(CommandLine.arguments[3])!
let view = WKWebView(frame:NSRect(x:0,y:0,width:width,height:height),configuration:config)
let html = try String(contentsOfFile:CommandLine.arguments[1],encoding:.utf8)
let deadline = Date().addingTimeInterval(60)
var started = false
let check = """
(async()=>{
  const el=id=>document.getElementById(id),tick=async()=>{await Promise.resolve();await Promise.resolve()};
  const footer=document.querySelector("#imageStudio .im-footer");
  const left=()=>footer.getBoundingClientRect().left+parseFloat(getComputedStyle(footer).paddingLeft);
  const right=()=>footer.getBoundingClientRect().right-parseFloat(getComputedStyle(footer).paddingRight);
  const record={job_id:"20261231-005500-00000001",character_sheet:true,image_engine:"edit",width:1440,height:1088,
    steps:40,seed:42,prompt:"Synthetic character",compute_provider:"local",sources:[],
    sheet_recovery:{job_id:"20261231-005500-00000001",accepted:[0,1,2].map(index=>({index})),candidates:[],remaining:1,layout:[2048,864]}};
  await showImageStudio();
  const rect=(id)=>el(id).getBoundingClientRect();
  const equal=(a,b)=>Math.abs(a-b)<=1.5;
  function full(id){
    const r=rect(id);
    if(el(id).hidden||!equal(r.left,left())||!equal(r.right,right())||r.height<23)
      throw Error(id+" not a full-width, usable row "+JSON.stringify({left:r.left,right:r.right,width:r.width,expected:[left(),right()]}));
    const expected=el("imageStudio").getBoundingClientRect();
    if(r.top<expected.top-1||r.bottom>expected.bottom+1||r.bottom>innerHeight+1)
      throw Error(id+" clipped vertically");
  }
  function fit(){
    if(footer.scrollWidth>footer.clientWidth+1)throw Error("Footer horizontal overflow");
    if(document.querySelector("#imageStudio .im-scroll").getBoundingClientRect().height<60)
      throw Error("Footer consumes the controls scroll region");
  }
  let cases=0;
  for(const lang of ["zh-Hans","en"]){
    setInterfaceLanguage(lang);await tick();
    for(const theme of ["dark","light"]){
      el("woTheme").value=theme;el("woTheme").dispatchEvent(new Event("change"));await tick();
      for(const [model,mode] of [["qwen","imAuto"],["qwen","imGenerate"],["qwen","imEdit"],["qwen","imSheet"],
        ["h3","imAuto"],["h3","imSheet"],["ideogram","imAuto"]]){
        el("imBackend").value=model;el("imBackend").dispatchEvent(new Event("change",{bubbles:true}));el(mode).click();
        for(const [unfinished,recoverable,resume] of [[true,false,false],[true,true,false],[false,true,false],[false,false,false],
          ...(mode==="imSheet"?[[true,true,true]]:[])]){
          imState.unfinished=unfinished?record:null;
          imState.recoverable=recoverable?record:null;
          imState.resume=resume?record.sheet_recovery:null;
          imControls();await tick();
          if(el("imRecovery").hidden===unfinished||el("imReviewRecovery").hidden===recoverable||el("imResumeRow").hidden===resume)
            throw Error("Availability changed unexpectedly");
          if(unfinished)full("imRecovery");
          if(recoverable)full("imReviewRecovery");
          full("imRun");fit();cases++;
          if(unfinished&&recoverable&&rect("imRecovery").bottom>rect("imReviewRecovery").top)
            throw Error("Recovery buttons overlap");
          if(lang==="en"&&unfinished&&el("imRecovery").textContent!=="Restore Last Settings")throw Error("English restore label missing");
          if(lang==="zh-Hans"&&unfinished&&el("imRecovery").textContent!=="恢复上次任务参数")throw Error("Chinese restore label missing");
          if(resume){
            const r=rect("imClearResume"),f=footer.getBoundingClientRect();
            if(r.width<20||r.left<left()-1||r.right>right()+1||r.bottom>f.bottom+1)
              throw Error("Resume cancel button clipped");
          }
        }
        imState.resume=null;
      }
      imState.unfinished=record;imState.recoverable=null;
      restoreImageSettings({...record,compute_provider:"hyperstack"});await tick();
      if(el("imCompute").value!=="hyperstack"||!el("imRun").disabled||el("imComputeConfigure").hidden||
         !el("imBlockedReason").textContent.includes(lang==="en"?"Configure image cloud runtime":"配置图片云端环境")||
         !el("imStatus").textContent.includes(lang==="en"?"Settings restored":"已恢复参数"))
        throw Error("Missing cloud configuration is not actionable");
      // Config selection is independent; no auto-copy or submission, even
      // with an unrelated video job in the fixture.
      if(videoCloud.imageConfig("hyperstack",true,"qwen")!==null)throw Error("Unexpected node selection");
      el("imComputeConfigure").scrollIntoView({block:"nearest"});await tick();
      const c=rect("imComputeConfigure"),panel=document.querySelector("#imageStudio .im-scroll").getBoundingClientRect();
      if(c.left<panel.left||c.right>panel.right||c.height<=0)throw Error("Cloud configuration action clipped");
      full("imRecovery");fit();
      restoreImageSettings(record);await tick();
    }
  }
  window.layoutResult="PASS "+cases+" footer states";
})().catch(e=>window.layoutResult=String(e));
"""
view.loadHTMLString(html,baseURL:URL(string:"http://127.0.0.1")!)
let timer=Timer.scheduledTimer(withTimeInterval:0.2,repeats:true){_ in
    if Date()>deadline {print("WKWebView image footer test timeout");exit(1)}
    view.evaluateJavaScript("document.documentElement.dataset.fixtureError || window.layoutResult || (document.documentElement.dataset.fixtureReady==='yes'?'ready':'')"){value,error in
        guard error==nil,let s=value as? String,!s.isEmpty else{return}
        if s=="ready"{
            if !started{started=true;view.evaluateJavaScript(check+";void 0"){_,error in if let error=error{print(error.localizedDescription);exit(1)}}}
        }else{print(s);exit(s.hasPrefix("PASS ") ? 0:1)}
    }
}
app.run()
