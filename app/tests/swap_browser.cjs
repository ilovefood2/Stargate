// Swap-editor integration, no files uploaded and no model requests.
const { JSDOM } = require("jsdom");
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const read = file => fs.readFileSync(path.join(__dirname,"../ui",file),"utf8");
const dom = new JSDOM(read("index.html"),{
  url:"http://localhost/mock/",runScripts:"outside-only",pretendToBeVisual:true
});
const w = dom.window;
const frames = [];
w.HTMLMediaElement.prototype.pause = () => {};
w.HTMLMediaElement.prototype.load = () => {};
w.HTMLElement.prototype.scrollIntoView = () => {};
w.HTMLElement.prototype.setPointerCapture = () => {};
w.HTMLCanvasElement.prototype.getContext = () => ({drawImage(...args){frames.push(args)}});
const scripts = ["language.js","workbench.js","model_settings.js","image_studio.js","duration.js","longform.js",
  "materials.js","swap.js","refmods.js","finishing.js","scale.js","advanced.js","workspace.js"];
w.eval("const studioEnglish="+read("en.json")+";\n"+scripts.map(read).join("\n;\n")+
  ";\nwindow.ex={state,swapStudio,videoDraft,updateModeUI,renderViggleRefs,selectModelForMode,$,bindVigglePanel,reuseSettings};");
const {state,swapStudio:sw,videoDraft:draft,updateModeUI,renderViggleRefs,selectModelForMode,$,bindVigglePanel}=w.ex;
const model={variant:"ref2va",family:"minimax-h3",format:"safetensors",available:true};
state.models=[{...model,name:"base"},{...model,name:"remix",remix:true}];
for(const m of state.models)$("modelSelect").add(new w.Option(m.name,m.name));
state.loras=[{name:"Pika",pika:true,steps:6,variant:"ref2v"},{name:"motion",extra:true,variant:"ref2v"}];
state.mode="viggle";bindVigglePanel();updateModeUI();selectModelForMode();
w.fetch=async(url,request)=>{
  const {action}=JSON.parse(request.body);
  assert.ok(url.endsWith("/api/refmods"));
  return {ok:true,json:async()=>action==="list"?{items:[{file:"test.safetensors",name:"Local",member:-1,kind:"image",tokens:54}],skipped:[],folder:"mock"}:{running:false}};
};
const src="a".repeat(32)+".mp4",img="b".repeat(32)+".png",other="c".repeat(32)+".mp4";
state.viggle.source={path:src,dur:120,url:"blob:mock"};
state.viggle.refs[0]={path:img,url:"b"};
renderViggleRefs();
const make=w.document.createElement.bind(w.document);
let decoder;
w.document.createElement=function(tag,...args){
  const node=make(tag,...args);
  if(tag==="video")decoder=node;
  return node;
};
const preview=$("swPreview");
function available(el){
  Object.defineProperties(el,{videoWidth:{value:640},videoHeight:{value:360},duration:{value:120}});
  el.onloadedmetadata();
}
available(preview);available(decoder);
for(let i=0;i<9;i++)decoder.onseeked();
assert.equal(frames.length,9);
assert.ok(!decoder.hasAttribute("src"));
assert.equal(preview.currentTime,0);
assert.match($("swTiming").textContent,/2:00\.00 · 24 fps · 2880/);
assert.equal($("swSegments").children.length,21);
const strip=$("swStrip");
strip.getBoundingClientRect=()=>({left:0,width:240});
function drag(id,start,end){
  const target=$(id);
  if(target!==strip)target.getBoundingClientRect=()=>({left:start-6.5,width:13});
  const event={button:0,pointerId:42,preventDefault(){},target};
  strip.onpointerdown({...event,clientX:start});
  strip.onpointermove({...event,clientX:(start+end)/2});
  strip.onpointerup({...event,clientX:end});
}
drag("swLeft",0,20);
drag("swRight",240,44);
drag("swStrip",28,33);
assert.equal(preview.currentTime,16.5);
assert.equal($("swStart").valueAsNumber,10);
assert.equal($("swEnd").valueAsNumber,22);
assert.equal($("swSegments").children.length,2);
$("swLeft").dispatchEvent(new w.KeyboardEvent("keydown",{bubbles:true,key:"ArrowRight",shiftKey:true}));
assert.equal($("swStart").valueAsNumber,11);
assert.match($("swTiming").textContent,/0:11\.00/);
$("swEnd").value=16;
$("swEnd").dispatchEvent(new w.Event("input",{bubbles:true}));
assert.equal($("swSegments").children.length,0);
const prompt=sw.prompt();
assert.equal(prompt.split("\n\n").length,6);
for(const key of ["<Video 1>","<Picture 1>","camera movement","lip closure","light direction","overall_soundscape","expressions"])
  assert.ok(prompt.includes(key),key);
assert.ok(!prompt.includes("<Picture 2>")&&!prompt.includes("<Audio 1>"));
sw.addOther([{path:other,name:"video",kind:"video"}]);
$("swExtra").value="motion";
let x=draft();assert.equal(x.params.swap_videos.length,1);
assert.equal(x.params.metal_mode,"quality");
w.stargateCompute={provider:()=>"colab",usesWorkbench:()=>true,engine:()=>"Colab · CUDA"};
w.dispatchEvent(new w.Event("computechange"));
assert.match($("woMetalHint").textContent,/Colab/);
assert.equal($("woMetal").value,"quality");
delete w.stargateCompute;
w.dispatchEvent(new w.Event("computechange"));
assert.doesNotMatch($("woMetalHint").textContent,/Colab/);
for(const mode of ["int8","original","quality"]){
  $("woMetal").value=mode;
  const job=draft().params;
  assert.equal(job.metal_mode,mode);
  assert.equal(job.steps,6);
  assert.equal(job.lora_name,"Pika");
}
assert.equal(x.params.extra_loras[0].name,"motion");assert.equal(x.params.swap_end,16);
assert.equal(x.params.lora_name,"Pika");assert.equal(x.params.steps,6);
$("swRemix").click();assert.equal(draft().model,"remix");
$("swMask").value="ellipse";sw.refresh();x=draft();
assert.equal(x.params.mask_ellipse[1],35);
assert.equal(x.params.swap_mask,"ellipse");
w.URL.revokeObjectURL=()=>{};
sw.restore({...x.params,model:x.model});state.viggle.source.dur=120;
assert.equal(draft().model,"remix");assert.equal(draft().params.swap_videos.length,1);
assert.equal(draft().params.swap_start,11);assert.equal(draft().params.swap_end,16);
$("swPreset").value="25";assert.equal(draft().params.steps,25);assert.equal(draft().params.lora_name,null);
$("swEngine").value="viggle";$("swEngine").dispatchEvent(new w.Event("change",{bubbles:true}));
assert.equal(draft().model,"base");
assert.ok(sw.prompt().includes("<Audio 1>"));
$("swExpand").checked=false;$("prompt").value="Keep these words.";
assert.equal(draft().params.prompt,"Keep these words.");
$("swEngine").value="metal";$("swEngine").dispatchEvent(new w.Event("change",{bubbles:true}));
// A normal history restore must not inherit the prior swap-only model restrictions.
state.models.push({...model,name:"text",variant:"fl2va"});
$("modelSelect").add(new w.Option("Text","text"));
selectModelForMode();
assert.equal($("modelSelect").options[2].disabled,true);
w.ex.reuseSettings({mode:"t2v",model:"text",prompt:"Ordinary",seed:7,seconds:8,steps:20});
assert.equal($("modelSelect").options[2].disabled,false);
assert.equal(draft().model,"text");
assert.equal(draft().params.prompt,"Ordinary");
assert.equal(draft().params.source_video,undefined);
const face={mode:"viggle",model:"base",source_video:src,ref_images:[img],swap_engine:"metal",swap_mask:"faces",
  face_crop:true,crop_size:640,swap_goal:"face",prompt:"A",swap_expand:false,face_scale:1.45,face_rise:-.15,steps:20,
  prompt_only_images:[1],short_edge:736};
w.ex.reuseSettings(face);
assert.throws(()=>draft(),/源视频|source video/);
available(preview);
assert.equal(draft().params.face_scale,1.45);
assert.equal(draft().params.face_rise,-.15);
assert.equal(draft().params.steps,20);
assert.equal(draft().params.prompt_only_images[0],1);
assert.equal(draft().params.short_edge,736);
assert.equal(draft().params.crop_size,640);
assert.equal(draft().params.swap_end,15);
assert.equal($("swBlend").hidden,true);
$("swAll").click();assert.throws(()=>draft(),/15/);
assert.equal(draft(true).params.swap_end,120);
$("swCrop").value="";sw.refresh();assert.equal($("swBlend").hidden,false);
$("swFeather").value="3.5";assert.throws(()=>draft(),/羽化|feather/i);
$("swFeather").value="3";$("swInvert").checked=true;
assert.equal(draft().params.mask_invert,true);assert.equal(draft().params.mask_feather,3);
sw.restore({...face,swap_start:2,swap_end:7,mask_invert:true,mask_grow:6});
available(preview);
assert.equal(draft().params.swap_end,7);
assert.equal(draft().params.mask_grow,undefined);
assert.equal(draft().params.mask_invert,undefined);
$("swMask").value="off";sw.refresh();
assert.equal(draft().params.face_crop,undefined);
assert.equal(draft().params.mask_invert,undefined);
sw.restore({swap_engine:"metal",ref_images:[img],prompt:"Replace"});
assert.equal($("swRange").hidden,true);$("swAll").click();
assert.throws(()=>draft(),/源视频|source video/);
sw.restore({...face,swap_engine:"viggle",model:"remix",swap_start:0,swap_end:6});
available(preview);
assert.equal(draft().model,"base");
assert.equal(draft().params.crop_size,undefined);
assert.equal(draft().params.prompt_only_images,undefined);
sw.restore({...face,swap_engine:"metal",swap_start:0,swap_end:6});
available(preview);
state.models[0].available=false;
state.models.push({...model,preferred:true,name:"custom"});
$("modelSelect").add(new w.Option("Custom","custom"));
sw.refresh();$("swBase").click();
assert.equal(draft().model,"custom");
$("swRemix").click();
assert.equal(draft().model,"remix");
assert.equal(draft().params.steps,6);
assert.equal(draft().params.short_edge,736);
$("rmBox").open=true;$("rmBox").ontoggle().then(()=>{
  $("rmAdd").click();
  const weight=$("rmLayers").querySelector("input");
  weight.value=".45";weight.oninput();
  const copies=$("rmLayers").querySelector("select");copies.value=3;copies.onchange();
  const [mod]=draft().params.refmods;
  assert.equal(mod.strength,.45);assert.equal(mod.copies,3);assert.equal(mod.file,"test.safetensors");
  $("rmLayers").querySelector("button").click();assert.equal(draft().params.refmods,undefined);
  return (async()=>{
    const sent=[];
    w.fetch=async(url,request)=>{
      assert.ok(url.endsWith("/api/generate"));
      sent.push(JSON.parse(request.body));
      return {ok:true,json:async()=>({job_id:"previewid"})};
    };
    sw.restore({swap_engine:"metal",swap_mask:"faces",source_video:src,swap_start:2,swap_end:6,face_target:"largest"});
    available(preview);
    assert.equal(sent.length,0);
    state.currentModel=null;
    await $("swPreviewFace").onclick();
    assert.equal(sent.length,1);
    const {params}=sent[0];
    assert.equal(params.mode,"face_preview");
    assert.equal(params.ref_images,undefined);
    assert.equal(params.prompt,undefined);
    assert.equal(params.source_video,src);
    assert.equal(params.swap_start,2);
    assert.equal(params.swap_end,6);
    assert.equal(params.face_target,"largest");
    assert.ok($("histGen-previewid"));
    state.history=[{name:"preview.mp4",settings:{...params,face_tracked:true,face_gaps:[[12,20]]}}];
    sw.refresh();assert.equal($("swGaps").hidden,false);
    $("swGaps").lastElementChild.click();
    assert.equal(preview.currentTime,2.5);
    $("swGaps").firstElementChild.click();
    assert.ok($("resultVideo").src.endsWith("/api/output/preview.mp4"));
    sw.restore({swap_engine:"metal"});
    assert.equal($("swGaps").hidden,true);
    await $("swPreviewFace").onclick();
    assert.equal(sent.length,1);
    // Source comparison must stay on the local finishing route even when
    // the selected compute provider is Colab.
    const work={name:"20261228-120000-00000001.mp4",settings:{mode:"viggle",source_video:src,swap_start:2}},
          pair={name:"20261228-120001-00000002.mp4",settings:{mode:"finish"}};
    const edits=[],messages=[];
    w.webkit={messageHandlers:{folders:{postMessage:value=>messages.push(value)}}};
    w.stargateCompute={usesWorkbench:()=>true,provider:()=>"colab",engine:()=>"Colab · CUDA"};
    w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
    w.fetch=async(url,request)=>{
      if(url.endsWith("/api/history"))return {ok:true,json:async()=>({items:edits.length?[pair,work]:[work]})};
      if(url.endsWith("/api/materials"))return {ok:true,json:async()=>({items:[]})};
      assert.ok(url.endsWith("/api/finish"),url);
      const body=JSON.parse(request.body);
      if(body.op==="info")return {ok:true,json:async()=>({seconds:2,fps:24,width:256,height:160,bytes:100,audio:true,master:body.name===work.name})};
      edits.push(body);
      return {ok:true,json:async()=>({name:pair.name,mode:"finish"})};
    };
    await $("sgFinish").onclick();
    assert.equal($("sfPair").disabled,false);
    assert.equal($("sfCompare").selectedOptions[0].dataset.start,"2");
    $("sfCompare").selectedIndex=0;$("sfCompare").onchange();
    assert.equal($("sfPair").disabled,true);
    $("sfCompare").selectedIndex=1;$("sfCompare").onchange();
    await $("sfPair").onclick();
    assert.deepEqual(edits,[{name:work.name,op:"pair"}]);
    assert.equal($("sfWork").value,pair.name);
    assert.equal($("sfPair").disabled,true);
    assert.equal($("sfMaster").disabled,false);
    $("sfMaster").click();
    assert.deepEqual(messages,["saveVideo:"+pair.name]);
    setImmediate(()=>{dom.window.close();console.log("Swap and local side-by-side export tests passed")});
  })();
});
