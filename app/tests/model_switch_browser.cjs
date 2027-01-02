// Offline integration. All transports, jobs and credentials are simulated.
const {JSDOM}=require("jsdom"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const root=process.env.SG_TEST_RESOURCES||path.resolve(__dirname,"..");
const read=f=>fs.readFileSync(path.join(root,f),"utf8");
const dom=new JSDOM(read("ui/index.html"),{url:"http://localhost/project/",runScripts:"outside-only",pretendToBeVisual:true});
const w=dom.window,$=id=>w.document.getElementById(id),tick=()=>new Promise(r=>setImmediate(r));
w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
w.HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new w.Event("close"))};
w.HTMLMediaElement.prototype.pause=()=>{};w.HTMLMediaElement.prototype.load=()=>{};
w.HTMLElement.prototype.scrollIntoView=()=>{};
const models=["fl2va","ref2va"].map(variant=>({variant,family:"minimax-h3",format:"safetensors",
  available:true,name:"minimax_h3_"+variant,label:variant,path:"test"}));
const calls=[],jobs=[],errors=[],keys={};
const endpoint="https://10.0.0.127:8082/v1";
let config={provider:"local",endpoint:"",model:"",deepModel:"deepseek-flash"};
function assistant(body){
  const {action,provider,endpoint,model,deepModel,key}=body;
  calls.push(action);
  if(action==="check")return {ready:true,vision:true};
  if(action==="save"){
    config={provider,endpoint,model,deepModel};
    if(key)keys[provider==="deepseek"?"deepseek":endpoint]=key;
  }
  if(action==="test"){
    assert.deepEqual({provider,endpoint,model,deepModel},config);
    return {model:deepModel};
  }
  if(action==="forget")delete keys[provider==="deepseek"?"deepseek":endpoint];
  const available={lan:!!keys[config.endpoint],deepseek:!!keys.deepseek};
  return {...config,hasKey:!!available[config.provider],keys:available};
}
let provider="local",tela=false;
w.addEventListener("error",e=>errors.push(e.message));
w.fetch=async(url,req)=>{
  const body=JSON.parse(req?.body||"{}");let data={};
  const route=new URL(url).pathname.split("/").pop();
  if(route==="models")data={models,paths:{}};
  if(route==="loras")data={loras:[]};
  if(route==="text_encoders")data={text_encoders:["clip"]};
  if(route==="vae")data={vae:["video","audio"]};
  if(route==="refmods")data={items:[],skipped:[]};
  if(route==="magi2-status")data={ready:false,message:"offline"};
  if(route==="glimmer")data=assistant(body);
  if(route==="generate"||route==="prepare")throw Error("unexpected submission");
  return {ok:true,json:async()=>data};
};
const scripts=read("webui.py").split("SCRIPTS = (")[1].split(")")[0].match(/[a-z_]+\.js/g).filter(n=>n!=="start.js");
w.eval("const studioEnglish="+read("ui/en.json")+";\n"+scripts.map(f=>read("ui/"+f)).join("\n;\n")+
  ";\nstartJobPolling=()=>{};addGenPlaceholder=()=>{};window.ui={board:stargateBoard,state,videoDraft,loadModels,bindEvents,refreshComputeCatalog,generate,renderRefs,setFrame,reuseSettings,installVideoDraft,refreshConfiguredModels};");
const change=(id,value)=>{$(id).value=value;$(id).dispatchEvent(new w.Event("change",{bubbles:true}))};
const mode=m=>w.document.querySelector('.seg[data-mode="'+m+'"]').click();
async function switchTo(p){$("glProvider").value=p;await $("glProvider").onchange()}
async function modelTo(m){$("glDeepModel").value=m;$("glDeepModel").oninput();await $("glDeepModel").onchange()}
async function checkStoryboard(model){
  w.confirm=()=>true;
  const board=w.ui.board;
  const md=["0-4","4-10","10-12.25","12.25-15"].map((range,i)=>
    "=== FEIHOU_SHOT "+(i+1)+" ===\n@range "+range+"\n@seed "+(61581+i)+"\n@video off\n@carry off\n@sound generate\nShot "+(i+1)).join("\n");
  await board.loadText(md);await tick();
  assert.ok(!$("sbSubmit").disabled && !$("sbBulk").disabled,"batch should be available for "+model);
  assert.equal(w.document.querySelectorAll("#sbList textarea").length,4);
  const plan=board.previewShots();
  assert.deepEqual(Array.from(plan,p=>p.seconds),[4,6,2.25,2.75]);
  assert.deepEqual(Array.from(plan,p=>p.seed),[61581,61582,61583,61584]);
  assert.ok(plan.every(p=>p.model===model));
  const original=w.stargateCompute.prepareStoryboard;
  let reviewed;
  w.stargateCompute.prepareStoryboard=async req=>{
    reviewed=req;
    return {ticket:"dry",count:req.shots.length,paid_count:0,shots:req.shots.map(s=>({
      ...s,seconds:s.params.seconds,requested_audio:s.sound==="generate",silent:s.params.mode==="diffusers_video",
      prompt:s.params.prompt,seed:s.params.seed}))};
  };
  $("sbSubmit").click();await tick();
  assert.ok($("sbBatchReview")?.open);
  assert.ok(reviewed.shots.every(s=>s.model===model&&s.sound==="generate"));
  assert.equal(reviewed.merge,true);
  assert.equal($("sbBatchReviewRows").children.length,4);
  if(model==="wan_vace_14b")assert.match($("sbBatchNotice").textContent,/无声|without audio/);
  $("sbBatchCancel").click();await tick();
  w.stargateCompute.prepareStoryboard=original;
  board.exit();await tick();
}
(async()=>{
  const {state,videoDraft,loadModels,bindEvents,refreshComputeCatalog,generate,renderRefs,setFrame,reuseSettings}=w.ui;
  Object.assign(w.stargateCompute,{provider:()=>provider,tela:()=>tela,usesWorkbench:()=>provider!=="local",
    submit:async job=>{jobs.push(job);await tick();return {job_id:"mock"+jobs.length}}});
  state.expertMode=state.serviceReady=true;state.mode="t2v";await loadModels();bindEvents();
  const magi=w.magiStudio.id;
  assert.equal(magi,"magi2_int8");
  assert.equal($("magiButton"),null,"No duplicate top MAGI entry");
  assert.ok($("miTools").hidden,"Standalone tools only appear for selected MAGI model");
  assert.equal($("modelSelect").value,models[0].name);
  assert.equal($("modelSelect").lastElementChild.label,"Sand.ai");
  const precisionIDs=[magi,"magi2_w4a8","magi2_qtip_2bit"];
  assert.deepEqual([...$("modelSelect").lastElementChild.children].map(x=>x.value),precisionIDs);
  $("prompt").value="windmill";$("steps").value="27";
  change("modelSelect",magi);await tick();
  assert.equal($("mgInline").hidden,false);
  const originalPrompt=$("prompt").value;
  $("prompt").value="";
  await checkStoryboard(magi);
  $("prompt").value=originalPrompt;
  assert.ok(!$("miTools").hidden);
  await $("miTools").onclick();
  assert.ok($("magiStudio").open);
  assert.equal($("mgPrecision").value,magi);
  assert.equal(jobs.length,0);
  $("mgClose").click();
  assert.equal($("miSec").value,"1");
  change("modelSelect",models[0].name);
  assert.ok($("miTools").hidden);
  assert.equal($("steps").value,"27","restored H3 sampling");
  change("modelSelect",magi);await tick();
  assert.ok($("btnGenerate").disabled);
  assert.match($("miError").textContent,/offline/);assert.doesNotMatch($("miError").textContent,/Hyperstack/);
  assert.equal(jobs.length,0);
  provider="hyperstack";tela=true;w.dispatchEvent(new w.Event("computechange"));
  assert.match($("miError").textContent,/CUDA/);await generate();assert.equal(jobs.length,0);
  tela=false;w.dispatchEvent(new w.Event("computechange"));
  assert.ok(!$("btnGenerate").disabled);
  change("miSteps","16");change("miAspect","9:16");change("miSec","4");change("miSeed","77");
  assert.ok($("miPower").disabled);await refreshComputeCatalog();
  assert.equal($("modelSelect").value,magi);
  assert.equal($("miSeed").value,"77");
  assert.equal($("miSteps").value,"16");
  assert.equal($("miAspect").value,"9:16");
  for(const [id,gb] of [["magi2_w4a8","295.35"],["magi2_qtip_2bit","157.64"],[magi,"506.21"]]){
    change("modelSelect",id);
    assert.ok($("miNote").textContent.includes(gb+" GB"));
    await w.ui.refreshConfiguredModels();
    assert.equal(videoDraft().model,id);
    assert.equal(videoDraft().params.seed,77);
    await w.magiStudio.open();
    assert.equal($("mgPrecision").value,id);
    $("mgClose").click();
  }
  assert.equal(jobs.length,0);
  await Promise.all([generate(),generate()]);
  assert.equal(jobs.length,1);
  const body=jobs[0];
  assert.equal(body.model,magi);
  assert.equal(body.params.mode,"magi2");
  assert.equal(body.params.magi_mode,"t2v");
  assert.equal(body.params.magi_lora,0);
  assert.equal(body.params.seed,77);
  assert.equal(body.params.prompt,"windmill");
  assert.ok(!("lora_name" in body.params)&&!("sampler_name" in body.params)&&!("auto_relay" in body));
  const image="a".repeat(32)+".png",video="b".repeat(32)+".mp4";
  mode("i2v");assert.ok($("btnGenerate").disabled);
  setFrame("first",image);assert.ok(!$("btnGenerate").disabled);await generate();
  assert.equal(jobs[1].params.refs.images[0],image);
  assert.equal(jobs[1].params.magi_mode,"i2v");
  mode("ref2v");assert.equal($("modelSelect").value,magi);
  assert.ok($("btnGenerate").disabled);
  state.refAssets.videos=[{path:video,file:{name:"v"},audioPath:"bound",audioFile:{name:"audio"}}];
  renderRefs();assert.ok($("btnGenerate").disabled);
  state.refAssets.videos[0].audioPath=null;renderRefs();
  $("miAudio").checked=true;change("miSteps","8");change("miPower","0.85");
  assert.equal($("refVidCount").textContent,"1 / 3");
  assert.equal(videoDraft().params.refs.videos[0],video);
  assert.equal(videoDraft(true).params.mode,"magi2");
  assert.equal(videoDraft(true).model,magi);
  assert.equal(videoDraft(true).params.refs.videos[0],video);
  state.refAssets.images.push({path:image,file:{name:"image"},promptOnly:true});renderRefs();
  assert.ok($("btnGenerate").disabled);
  $("refImages").nextElementSibling.querySelector("input").click();
  assert.ok(!$("btnGenerate").disabled);
  await generate();assert.equal(jobs[2].params.magi_mode,"ref2v");
  assert.equal(jobs[2].params.magi_lora,.85);
  assert.equal(jobs[2].params.video_audio,true);
  change("modelSelect",models[1].name);
  assert.ok($("mgInline").hidden);assert.equal($("refVidCount").textContent,"1 / 4");
  assert.equal(videoDraft().params.refs.videos[0].video,video);
  change("modelSelect",magi);assert.equal($("miSeed").value,"77");
  mode("flf2v");assert.ok($("mgInline").hidden);
  assert.equal($("modelSelect").value,models[0].name);
  for(const id of precisionIDs)assert.ok($("modelSelect").querySelector('option[value="'+id+'"]').disabled);
  reuseSettings({...jobs[2].params,model:magi});
  assert.equal($("modelSelect").value,magi);
  assert.equal(state.mode,"ref2v");
  assert.equal(videoDraft().params.refs.videos[0],video);
  await w.magiStudio.open({magi_mode:"t2v",seed:99,seconds:1,prompt:"separate draft"});
  $("mgClose").click();assert.equal($("miSeed").value,"77");
  assert.equal($("prompt").value,"windmill");
  assert.equal(jobs.length,3);
  const saved=JSON.stringify({...jobs[2].params,model:"magi2_w4a8"});
  w.webkit={messageHandlers:{videoDraft:{postMessage:async({action})=>action==="load"?saved:null}}};
  w.confirm=()=>true;
  await w.ui.installVideoDraft();
  change("modelSelect","magi2_qtip_2bit");
  await $("vdRestore").onclick();
  assert.equal(videoDraft().model,"magi2_w4a8");
  assert.equal(videoDraft().params.refs.videos[0],video);
  assert.equal(jobs.length,3);
  $("expertToggle").checked=false;$("expertToggle").dispatchEvent(new w.Event("change"));
  assert.ok($("mgInline").hidden);
  await $("sgGlimmer").onclick();
  await switchTo("lan");
  $("glEndpoint").value=endpoint;$("glEndpoint").oninput();
  $("glSecret").value="mock-lan";$("glSecret").oninput();await $("glSave").onclick();
  await switchTo("deepseek");
  assert.ok($("glTest").disabled);assert.equal($("glSecret").value,"");
  $("glSecret").value="mock-deep";$("glSecret").oninput();await $("glSave").onclick();
  await modelTo("deepseek-v4-pro");assert.ok(!$("glChoose").disabled);assert.ok(!$("glCapability").hidden);assert.match($("glCapabilityText").textContent,/纯文字/);
  await switchTo("local");await switchTo("lan");assert.ok(!$("glTest").disabled);
  $("glEndpoint").value="https://10.0.0.128:8082/v1";$("glEndpoint").oninput();
  assert.ok($("glTest").disabled);assert.ok($("glForget").hidden);
  $("glSecret").value="unsaved";$("glSecret").oninput();
  await switchTo("deepseek");
  assert.ok(!$("glSend").disabled&&!$("glTest").disabled);
  assert.equal($("glSecret").value,"");assert.match($("glSecret").placeholder,/已保存/);
  assert.equal($("glDeepModel").value,"deepseek-v4-pro");
  assert.ok(!calls.includes("test")&&!calls.includes("start"));
  await modelTo("deepseek-flash");
  assert.ok(!$("glChoose").disabled&&!$("glTest").disabled);
  assert.equal(config.deepModel,"deepseek-flash");
  await $("glTest").onclick();assert.match($("glStatus").textContent,/deepseek-flash/);
  $("glClose").click();await $("sgGlimmer").onclick();
  assert.equal($("glProvider").value,"deepseek");assert.ok(!$("glTest").disabled);
  assert.deepEqual(keys,{deepseek:"mock-deep",[endpoint]:"mock-lan"});
  assert.equal($("glSecret").value,"");assert.deepEqual(errors,[]);
  console.log("PASS · MAGI selection, three modes, resource changes, job routing and assistant keys");
})().catch(err=>{console.error(err);process.exitCode=1}).finally(()=>dom.window.close());
