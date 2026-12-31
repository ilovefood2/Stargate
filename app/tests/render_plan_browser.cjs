// Offline integration with the complete bundled page. Never submit a real render.
const {JSDOM}=require("jsdom"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const root=process.env.SG_TEST_RESOURCES||path.resolve(__dirname,"..");
const read=f=>fs.readFileSync(path.join(root,f),"utf8");
const dom=new JSDOM(read("ui/index.html"),{url:"http://localhost/project/",runScripts:"outside-only",pretendToBeVisual:true});
const w=dom.window,$=id=>w.document.getElementById(id),tick=()=>new Promise(r=>setImmediate(r));
w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
w.HTMLDialogElement.prototype.close=function(v){this.returnValue=v;this.open=false;this.dispatchEvent(new w.Event("close"))};
w.HTMLMediaElement.prototype.pause=()=>{};w.HTMLMediaElement.prototype.load=()=>{};
w.HTMLElement.prototype.scrollIntoView=()=>{};
const models=["fl2va","ref2va"].map(variant=>({variant,family:"minimax-h3",format:"safetensors",
  available:true,name:"minimax_h3_"+variant,label:variant,path:"test"}));
const calls=[];
w.fetch=async(url,req)=>{
  const body=JSON.parse(req?.body||"{}");let data={};
  if(url.endsWith("/models"))data={models,paths:{}};
  if(url.endsWith("/loras"))data={loras:[]};
  if(url.endsWith("/text_encoders"))data={text_encoders:["clip"]};
  if(url.endsWith("/vae"))data={vae:["video","audio"]};
  if(url.endsWith("/refmods"))data={items:[],skipped:[]};
  if(url.endsWith("/video-plan")){
    calls.push(body);
    const p=body.params,metal=p.local_render!=="mps"&&p.sampler_name==="euler";
    data={backend:metal?"metal":"mps",canvas:metal?[1344,768]:[1920,1088],requested:[1920,1088],
      steps:p.steps,seconds:3,images:5,guides:[0],quality:"1080",level:0,peak:35.4,ram:48,cost:1.706};
  }
  assert.ok(!url.endsWith("/generate"),"review submitted unexpectedly");
  return {ok:true,json:async()=>data};
};
const scripts=read("webui.py").split("SCRIPTS = (")[1].split(")")[0].match(/[a-z_]+\.js/g).filter(n=>n!=="start.js");
w.eval("const studioEnglish="+read("ui/en.json")+";\n"+scripts.map(f=>read("ui/"+f)).join("\n;\n")+
  ";\nwindow.ui={imState,imControls,imReadOptions,workspaceTools,state,videoDraft,selectModelForMode,reuseSettings,bindEvents,refreshComputeCatalog};");
(async()=>{
  const {state,videoDraft,selectModelForMode,reuseSettings,bindEvents,refreshComputeCatalog}=w.ui;
  state.models=models;state.loras=[];state.expertMode=true;
  for(const m of models)$("modelSelect").add(new w.Option(m.label,m.name));
  state.mode="t2v";selectModelForMode();bindEvents();await tick();
  const video={mode:"ref2v",model:models[0].name,prompt:"Test",width:1920,height:1088,seed:42,
    refs:{images:[],videos:[],audios:[]},steps:4,sampler_name:"euler",seconds:3};
  reuseSettings(video);
  assert.equal(videoDraft().model,models[1].name,"restored an incompatible model");
  assert.ok($("modelSelect").options[0].disabled);
  $("modelSelect").value=models[0].name;
  state.currentModel=models[0];
  assert.equal(videoDraft().model,models[1].name,"stale selector submitted a FL2VA job");
  $("modelSelect").value=models[0].name;
  await refreshComputeCatalog();
  assert.equal(state.currentModel.name,models[1].name,"provider change restored a disabled option");
  reuseSettings({...video,mode:"i2v",model:models[1].name});
  assert.equal(videoDraft().model,models[0].name);
  for(const lang of ["zh-Hans","en"]){
    w.setInterfaceLanguage(lang);
    const body={model:models[1].name,params:{...video,guides:[{frame:0,path:"frame.png"}],quality:"1080"}};
    const review=w.reviewLocalVideo(body);await tick();
    assert.ok($("renderPlan").open);assert.match($("rpSize").textContent,/1344 × 768/);
    assert.match($("rpInput").textContent,/#0/);assert.match($("rpMemory").textContent,/35.4/);
    assert.match($("rpExport").textContent,/1920 × 1080/);
    $("rpPixels").value="500000";await $("rpPixels").onchange();
    assert.equal(calls.at(-1).params.ref_pixels,500000);
    $("rpExact").checked=true;await $("rpExact").onchange();
    assert.equal(calls.at(-1).params.ref_pixels,undefined);assert.match($("rpEngine").textContent,/MPS/);
    $("rpCancel").click();assert.equal(await review,false);
    body.params.sampler_name="res_multistep";
    const second=w.reviewLocalVideo(body);await tick();
    assert.match($("rpEngine").textContent,/MPS/);assert.equal($("rpSampling").hidden,false);
    $("rpEuler").checked=true;await $("rpEuler").onchange();assert.equal($("rpEngine").textContent,"Metal");
    $("rpQueue").click();assert.equal(await second,true);
    assert.equal(body.params.sampler_name,"euler");assert.equal(body.params.steps,4);
    w.renderStage("demo",{backend:"metal",note:"Qwen vision",input_stage:"视觉编码 4/5",step:7,total:27,elapsed:63});
    assert.ok(!$("renderStage").hidden);assert.match($("renderStage").textContent,/4\/5.*7\/27/);
    w.clearRenderStage("demo");assert.ok($("renderStage").hidden);
  }
  const {imState,imControls,imReadOptions,workspaceTools}=w.ui;
  imState.ideogram={label:"Ideogram 4.6 dev",path:"test",bytes:1};
  imState.model={label:"Qwen",path:"qwen",bytes:1};
  $("imBackend").value="qwen";
  $("imSteps").value=32;
  $("imBackend").value="ideogram";
  $("imBackend").onchange();
  $("imPrompt").value="Example";
  imControls();
  assert.equal($("imRun").disabled,false);
  assert.equal(imReadOptions().image_engine,"ideogram");
  assert.equal(imReadOptions().steps,16);
  assert.ok($("imAdvanced").hidden);
  imState.refs=[{name:"test.png"}];
  imControls();
  assert.equal($("imRun").disabled,true);
  imState.refs=[];
  $("imBackend").value="qwen";
  $("imBackend").onchange();
  assert.equal($("imSteps").value,"32");
  assert.equal($("imAdvanced").hidden,false);
  $("woSpark").value="35";$("woPlato").value="2";
  $("woResident").checked=$("woDNA").checked=true;
  const payload={...video};
  workspaceTools.apply(payload);
  assert.equal(payload.spark,"35");assert.equal(payload.plato,"2");
  assert.ok(payload.resident && payload.dna);
  console.log("PASS Ideogram controls and Metal options");
  console.log("PASS model restore, provider synchronization, review, cancellation, Euler opt-in and progress");
  w.close();
})().catch(err=>{console.error(err);w.close();process.exitCode=1});
