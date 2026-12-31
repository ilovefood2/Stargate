// Real WebKit dialog with synthetic attachment IDs and fully mocked local API.
// No model calls, file access, remote API or user account are used.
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
  const el=id=>document.getElementById(id),tick=()=>new Promise(r=>setTimeout(r,100));
  const fetchFixture=window.fetch;
  let settings,starts=0,confirmations=0;
  window.confirm=()=>{confirmations++;return false};
  window.fetch=async (url,opt)=>{
    if(!url.includes("/api/glimmer"))return fetchFixture(url,opt);
    const req=JSON.parse(opt.body);
    if(req.action==="check")return {ok:true,json:async()=>({ready:true,vision:true,qwen:{ready:true,vision:true}})};
    if(req.action==="save")settings={...settings,provider:req.provider,deepModel:req.deepModel};
    if(req.action==="start"){starts++;throw Error("Unexpected request");}
    return {ok:true,json:async()=>settings};
  };
  state.mode="ref2v";
  state.refAssets={images:[{path:"a".repeat(32)+".png"},{path:"b".repeat(32)+".png"}],videos:[{path:"c".repeat(32)+".mp4"}],audios:[]};
  for(const lang of ["zh-Hans","en"]){
    settings={provider:"deepseek",model:"",endpoint:"",deepModel:"deepseek-v4-pro",keys:{deepseek:true}};
    setInterfaceLanguage(lang);
    el("prompt").value="Compare <Picture 1> and <Picture 2>, then @Video1";
    await el("sgGlimmer").onclick();await tick();
    const cards=[...el("glItems").querySelectorAll("input[type=checkbox]")];
    if(cards.length!==3||cards.some(c=>c.disabled))throw Error("Text-only draft attachment selection inaccessible");
    if(el("glCapability").hidden||el("glUseVision").hidden||!el("glSend").disabled)
      throw Error("Text-only capability/guard unavailable");
    const r=el("glUseVision").getBoundingClientRect(),p=el("glimmerPanel").getBoundingClientRect();
    if(!(r.width>0&&r.height>0&&r.left>=p.left&&r.right<=p.right))throw Error("Vision switch clipped");
    if(!el("glCapabilityText").textContent.includes(lang==="en"?"text-only":"纯文字"))throw Error("Capability localization");
    el("glSelectRefs").click();
    if(cards.some(c=>!c.checked)||!el("glSend").disabled)throw Error("Pro selection not staged safely");
    const draft=el("glInput").value;
    await el("glUseVision").onclick();await tick();
    if(el("glDeepModel").value!=="deepseek-flash"||el("glInput").value!==draft||cards.some(c=>!c.checked)||el("glSend").disabled)
      throw Error("Flash switch lost draft selection or failed to enable sending");
    await el("glSend").onclick();await tick();
    if(starts!==0||confirmations<1)throw Error("Remote media crossed the confirmation boundary");
    el("glClose").click();await tick();
  }
  window.layoutResult="PASS";
})().catch(e=>window.layoutResult=String(e));
"""
view.loadHTMLString(html,baseURL:URL(string:"http://127.0.0.1")!)
let timer=Timer.scheduledTimer(withTimeInterval:0.2,repeats:true){timer in
    if Date()>deadline {print("WKWebView assistant test timeout");exit(1)}
    view.evaluateJavaScript("document.documentElement.dataset.fixtureError || window.layoutResult || (document.documentElement.dataset.fixtureReady==='yes'?'ready':'')"){value,error in
        guard error==nil,let s=value as? String,!s.isEmpty else{return}
        if s=="ready"{
            if !started{started=true;view.evaluateJavaScript(check+";void 0"){_,error in if let error=error{print(error.localizedDescription);exit(1)}}}
        }else{print(s);exit(s=="PASS" ? 0:1)}
    }
}
app.run()
