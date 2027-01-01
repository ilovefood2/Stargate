// Actual app UI and paid review flow, fake loopback transport, no GPU/network.
const {JSDOM}=require("jsdom"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const base=process.env.SG_TEST_RESOURCES||path.resolve(__dirname,".."),read=f=>fs.readFileSync(path.join(base,f),"utf8");
const dom=new JSDOM(read("ui/index.html"),{url:"http://localhost/fixture/",runScripts:"outside-only",pretendToBeVisual:true});
const w=dom.window,$=id=>w.document.getElementById(id),tick=()=>new Promise(r=>setImmediate(r));
w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
w.HTMLDialogElement.prototype.close=function(answer){this.open=false;this.returnValue=answer;this.dispatchEvent(new w.Event("close"))};
w.HTMLMediaElement.prototype.pause=w.HTMLMediaElement.prototype.load=w.HTMLElement.prototype.scrollIntoView=()=>{};
w.confirm=()=>true;w.TextDecoder=TextDecoder;w.TextEncoder=TextEncoder;
const frame="a".repeat(32)+".png",models=[
  {name:"local-fixture",family:"minimax-h3",variant:"fl2va",available:true,label:"Synthetic H3",format:"gguf",path:"fixture"},
  {name:"ref-fixture",family:"minimax-h3",variant:"ref2va",available:true,label:"Synthetic H3 Ref",format:"gguf",path:"fixture"},
  {name:"ltx",family:"video-diffusers",variant:"t2v",available:true,label:"LTX",format:"diffusers",path:"fixture",local:true,modes:["t2v","i2v"],fps:24,size_gb:26,steps:30},
  {name:"wan_vace_14b",family:"video-diffusers",variant:"t2v",available:true,label:"VACE",format:"diffusers",path:"fixture",local:true,modes:["t2v","i2v","ref2v","flf2v"],fps:16,size_gb:70,steps:50},
  {name:"wan22_ti2v_5b",family:"video-diffusers",variant:"t2v",available:true,label:"Wan 2.2 · TI2V 5B",format:"diffusers",path:"CUDA",local:false,modes:["t2v","i2v"],fps:24,size_gb:31.85,steps:50}];
const preset={stargate_preset:"video",version:1,model:"wan22_ti2v_5b",mode:"i2v",params:{prompt:"Synthetic tree moves gently",resolution:"720",portrait:false,seconds:2,steps:30,seed:42,quality:"720"},
  compute:{provider:"hyperstack",gpu:"A6000",engine:"standard-cuda",cache:true},sampling:{width:1280,height:736,fps:24,cfg:5,precision:"bf16",offload:"auto-model-cpu"}};
const cloud={installed:{hyperstack:true},hyperstack:{key:true,rates:{},node:{id:"fixture",target:{address:"user@fixture.invalid",port:22,fingerprint:"SHA256:fixture"},python:"3.12.3",venv:true,disk:100*1024**3,cards:[{gpu:"A6000",index:0,total:46068,free:45000}]}},ssh:{key:false,node:null},tela_gpus:{},gpus:{hyperstack:["A6000"]},tools:"fixture"};
const calls=[],queue=[],replies=[];let pending=null;
w.fetch=async(url,opt)=>{
  const route=new URL(url).pathname.replace("/fixture",""),a=JSON.parse(opt?.body||"{}");calls.push({route,a});
  let data={};
  if(route==="/api/models")data={models,paths:{}};
  else if(route==="/api/catalog")data={models,paths:{},loras:[],text_encoders:["clip"],vae:["video","audio"]};
  else if(route==="/api/cloud")data=cloud;
  else if(route==="/api/images")data={model:{label:"Qwen",path:"fixture",bytes:1},h3:{label:"H3",path:"fixture",bytes:1},ideogram:{label:"Ideogram",path:"fixture",bytes:1},moss:{label:"MOSS",path:"fixture",bytes:1,runtime:true},items:[]};
  else if(route==="/api/cloud/prepare"){
    assert.equal(a.model,"wan22_ti2v_5b");assert.equal(a.cloud.gpu,"A6000");assert.equal(a.params.image_path,frame);
    assert.equal(a.params.height,736);assert.equal(a.params.quality,"720");assert.equal(a.params.steps,30);
    data={ticket:"fixture-ticket",cloud:a.cloud,workbench:true,sshTarget:"user@fixture.invalid:22",model:"Wan 2.2 TI2V 5B",prompt:a.params.prompt,
      photos:[frame],width:1280,height:736,seconds:2,steps:30,sampler:"UniPC",seed:42,windows:1,download:34.20,weights:{base:"fixture"}};
  }else if(route==="/api/cloud/confirm"){assert.equal(a.ticket,"fixture-ticket");data={job_id:"fixture-job"}}
  else if(route==="/api/assistant"){
    if(a.action==="status")data={enabled:true,control:true,calls:1,pending};
    if(a.action==="take")data={command:queue.shift()};
    if(a.action==="reply")replies.push(a.response);
    if(a.action==="accept"){data={accepted:pending.settings,enabled:true,control:true,calls:2};pending=null;}
  }else if(route==="/api/refmods")data={items:[]};
  return {ok:true,json:async()=>data};
};
const scripts=read("webui.py").split("SCRIPTS = (")[1].split(")")[0].match(/[a-z_]+.js/g).filter(n=>n!=="start.js");
w.eval("const studioEnglish="+read("ui/en.json")+";\n"+scripts.map(f=>read("ui/"+f)).join("\n;\n")+
 "\n;checkService=()=>Promise.resolve();refreshComputeCatalog=()=>Promise.resolve();startJobPolling=()=>{};addGenPlaceholder=()=>{};window.ui={state,loadModels,bindEvents,videoDraft,setFrame,sgComposerData};");
const change=(id,value)=>{$(id).value=value;$(id).dispatchEvent(new w.Event("change",{bubbles:true}))};
const count=r=>calls.filter(c=>c.route===r).length;
async function relay(name,args){
  queue.push({name,args,id:"test-"+name});
  w.sgControlPolling(true);await tick();w.sgControlPolling(false);await tick();
  assert.ok(replies.length,name);return replies.shift();
}
(async()=>{
  const ui=w.ui;ui.state.expertMode=ui.state.serviceReady=true;await ui.loadModels();ui.bindEvents();
  assert.ok(ui.sgComposerData.parse(preset).preset);
  assert.equal(ui.sgComposerData.parse({...preset,compute:{...preset.compute,host:"private.invalid"}}),null);
  assert.equal(ui.sgComposerData.parse({...preset,sampling:{...preset.sampling,width:1280,height:704}}),null);
  // The actual file-picker path reads and stages the JSON, then a deliberate
  // Apply click selects I2V + exact model while remaining local and unsubmitted.
  const raw=Buffer.from(JSON.stringify(preset)),f={name:"fixture.json",size:raw.length,slice:(a,b)=>({arrayBuffer:async()=>Uint8Array.from(raw.subarray(a,b)).buffer})};
  Object.defineProperty($("scmFile"),"files",{value:[f],configurable:true});
  const oldModel=$("modelSelect").value,oldMode=ui.state.mode;
  $("prompt").value="Original unmodified workbench draft";
  $("scmFile").dispatchEvent(new w.Event("change"));assert.equal($("btnGenerate").disabled,true);await tick();
  assert.equal($("scmPreset").hidden,false);assert.equal(w.videoPresetPreview.pending(),true);
  assert.equal($("scmPendingJump").hidden,false);assert.equal($("btnGenerate").disabled,true);
  assert.equal($("prompt").value,"Original unmodified workbench draft");assert.equal($("modelSelect").value,oldModel);
  await w.generate();assert.equal(count("/api/generate"),0);assert.equal(count("/api/cloud/prepare"),0);
  assert.equal($("scmReplace").disabled,true);assert.equal($("scmRead").disabled,true);
  w.confirm=()=>false;$("scmApplyVideoPreset").click();await tick();assert.equal(w.videoPresetPreview.pending(),true);
  assert.equal($("modelSelect").value,oldModel);assert.equal($("prompt").value,"Original unmodified workbench draft");
  $("scmDiscardVideoPreset").click();await tick();
  assert.equal(w.videoPresetPreview.pending(),false);assert.equal($("scmPreset").hidden,true);
  assert.equal($("prompt").value,"Original unmodified workbench draft");assert.equal($("modelSelect").value,oldModel);assert.equal(ui.state.mode,oldMode);
  $("scmFile").dispatchEvent(new w.Event("change"));await tick();
  w.confirm=()=>true;$("scmApplyVideoPreset").click();await tick();
  assert.equal($("scmPreset").hidden,true);assert.equal(w.videoPresetPreview.pending(),false);
  assert.equal($("prompt").value,preset.version===2?preset.controls.prompt:preset.params.prompt);
  assert.equal(ui.state.mode,"i2v");assert.equal($("modelSelect").value,preset.model);
  assert.equal(w.stargateCompute.provider(),"local");assert.equal(count("/api/cloud/prepare"),0);
  assert.equal($("vmSec").value,"2");assert.equal($("vmSteps").value,"30");assert.equal($("vmSeed").value,"42");
  assert.equal($("vmQuality").value,"720");assert.equal($("btnGenerate").disabled,true);
  // Choose the existing verified node using the real compute dialog. Never
  // trust provider/GPU values merely from the preset or MCP.
  $("computeButton").click();await tick();change("computeProvider","hyperstack");
  $("computeCache").checked=true;$("computeMinutes").value="90";$("computeRate").value="2";
  $("computeApply").click();await tick();
  assert.equal(w.stargateCompute.publicTarget().gpu,"A6000");assert.equal(w.stargateCompute.provider(),"hyperstack");
  // Stage a genuine pending MCP draft and apply it via the explicit UI.
  pending={id:"fixture-draft",settings:{...preset.params,mode:"diffusers_video",model:preset.model,width:1280,height:736,image_path:frame,requested_runtime:"hyperstack",requested_gpu:"A6000"}};
  $("sgAssistant").click();await tick();assert.equal($("sgMcpReview").hidden,false);
  $("sgMcpApply").click();await tick();w.sgControlPolling(false);
  assert.equal(pending,null);assert.equal(ui.videoDraft().model,preset.model);
  assert.equal(ui.videoDraft().params.image_path,frame);assert.equal(count("/api/cloud/prepare"),0);
  let exported;
  w.webkit={messageHandlers:{videoPresetExport:{postMessage:async text=>{exported=JSON.parse(text);return true}}}};
  await $("scmExportVideoPreset").onclick();
  assert.ok(ui.sgComposerData.parse(exported).preset);
  assert.equal(exported.model,preset.model);assert.equal(exported.mode,"i2v");
  assert.equal(exported.version,2);assert.equal(exported.controls.vmRes,"720");
  assert.equal(exported.controls.vmSteps,"30");assert.equal(exported.controls.vmQuality,"720");
  assert.equal(exported.controls.vmSec,"2");assert.equal(exported.controls.vmSeed,"42");
  change("vmSec","1");w.stargatePreset.apply(exported);assert.equal($("vmSec").value,"2");
  assert.ok(!JSON.stringify(exported).includes(frame));assert.ok(!JSON.stringify(exported).includes("fixture.invalid"));
  const arg={expected_provider:"hyperstack",expected_model:preset.model,expected_gpu:"A6000"};
  const wrong=await relay("generate",{...arg,expected_gpu:"H100"});assert.ok(wrong.error);assert.equal(count("/api/cloud/prepare"),0);
  const preview=await relay("preview_generation",{});assert.equal(preview.value.params.height,736);
  const first=await relay("generate",arg);assert.equal(first.value.status,"review_requested_in_window");
  await tick();assert.equal($("computeReview").open,true);assert.equal(count("/api/cloud/prepare"),1);assert.equal(count("/api/cloud/confirm"),0);
  $("reviewCancel").click();await tick();assert.equal(count("/api/cloud/confirm"),0);assert.equal(count("/api/cloud/discard"),1);
  const second=await relay("generate",arg);assert.equal(second.value.status,"review_requested_in_window");
  await tick();assert.equal(count("/api/cloud/confirm"),0);
  $("reviewApprove").click();await tick();assert.equal(count("/api/cloud/confirm"),1);assert.equal(count("/api/generate"),0);
  // Universal v2 round trips physical model picks and exact per-family controls.
  const select=(model,mode)=>{
    w.document.querySelector('.seg[data-mode="'+mode+'"]').click();change("modelSelect",model);
  };
  for(const [model,mode,control,testValue] of [["local-fixture","t2v","seed","123"],["ref-fixture","ref2v","seed","4242"],
    ["ltx","i2v","vmSec","3"],["wan_vace_14b","flf2v","vmCfg","4.5"],["magi2_qtip_2bit","t2v","miSeed","44"],["ref-fixture","viggle","swSeed","17"]]){
    select(model,mode);$("prompt").value="Synthetic "+model;change(control,testValue);
    const p=w.stargatePreset.capture("video");
    assert.equal(p.model,model);assert.equal(p.mode,mode);assert.ok(w.stargatePreset.parse(p));
    assert.equal(p.controls[control],testValue);
    const bad={...p,controls:{...p.controls,private_path:"/private/user"}};
    assert.equal(w.stargatePreset.parse(bad),null);
    const badID={...p,model:"does-not-exist"};
    assert.throws(()=>w.stargatePreset.apply(badID));
    assert.equal($("modelSelect").value,model);
    change(control,control==="vmCfg"?"5":"1");
    w.stargatePreset.apply(p);assert.equal($("modelSelect").value,model);assert.equal($(control).value,testValue);
  }
  await w.showImageStudio();await tick();
  for(const [model,mode] of [["qwen","sheet"],["h3","sheet"],["ideogram","auto"],["moss","auto"]]){
    change("imBackend",model);w.document.querySelector('input[name=imMode][value="'+mode+'"]').click();
    $("imPrompt").value="Synthetic still";change("imSeed","27");
    const p=w.stargatePreset.capture("image");
    assert.equal(p.model,model);assert.equal(p.mode,mode);assert.ok(w.stargatePreset.parse(p));
    change("imSeed","9");w.stargatePreset.apply(p);assert.equal($("imSeed").value,"27");assert.equal($("imBackend").value,model);
  }
  // Image imports have the same pending guard, including custom model CTAs.
  change("imBackend","qwen");w.document.querySelector('input[name=imMode][value="auto"]').click();
  $("imPrompt").value="Imported image prompt";const imagePreset=w.stargatePreset.capture("image");
  const imageRaw=Buffer.from(JSON.stringify(imagePreset)),imageFile={name:"image.json",size:imageRaw.length,slice:(a,b)=>({arrayBuffer:async()=>Uint8Array.from(imageRaw.subarray(a,b)).buffer})};
  Object.defineProperty($("imPresetFile"),"files",{value:[imageFile],configurable:true});
  for(const model of ["qwen","h3","ideogram","moss"]){
    change("imBackend",model);$("imPrompt").value="Original image draft";
    $("imPresetFile").dispatchEvent(new w.Event("change"));await tick();
    assert.equal(w.stargatePreset.imagePending(),true);assert.equal($("imPresetReview").hidden,false);
    assert.equal($("imRun").disabled,true);assert.match($("imRun").textContent,/应用|Apply/);
    assert.equal($("imPrompt").value,"Original image draft");assert.equal($("imBackend").value,model);
    await $("imRun").onclick();assert.equal(count("/api/generate"),0);assert.equal(count("/api/cloud/confirm"),1);
    w.confirm=()=>false;$("imPresetApply").click();await tick();assert.equal(w.stargatePreset.imagePending(),true);
    $("imPresetClose").click();assert.equal(w.stargatePreset.imagePending(),false);assert.equal($("imPrompt").value,"Original image draft");assert.equal($("imBackend").value,model);
  }
  $("imPresetFile").dispatchEvent(new w.Event("change"));await tick();w.confirm=()=>true;$("imPresetApply").click();await tick();
  assert.equal(w.stargatePreset.imagePending(),false);assert.equal($("imBackend").value,"qwen");assert.equal($("imPrompt").value,"Imported image prompt");
  console.log("PASS universal video and image preset roundtrips, legacy HD preset, approved MCP staging, A6000-only scope, cancelled review, explicit cloud confirmation");
})().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>w.close());
