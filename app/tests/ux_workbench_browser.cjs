// Synthetic regression for the core workbench; no live app, media or model access.
const {JSDOM}=require("jsdom"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const root=path.resolve(__dirname,".."),read=f=>fs.readFileSync(path.join(root,f),"utf8");
const dom=new JSDOM(read("ui/index.html"),{url:"http://localhost/mock/",runScripts:"outside-only"});
const w=dom.window,$=id=>w.document.getElementById(id);
const observers=[],Observer=w.MutationObserver;
w.MutationObserver=class extends Observer{constructor(fn){super(fn);observers.push(this)}};
const close=()=>{observers.forEach(o=>o.disconnect());w.close()};
w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
w.HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new w.Event("close"))};
w.HTMLMediaElement.prototype.load=w.HTMLMediaElement.prototype.pause=w.HTMLElement.prototype.scrollIntoView=()=>{};
w.HTMLMediaElement.prototype.play=async()=>{};
w.confirm=()=>true;
const alpha={name:"minimax_h3_fl2va_a",variant:"fl2va",family:"minimax-h3",format:"gguf",label:"A",available:true,path:"fixture-A"};
const beta={...alpha,name:"minimax_h3_fl2va_b",label:"B",path:"fixture-B"};
const ref={...alpha,name:"minimax_h3_ref2va",variant:"ref2va",label:"REF",path:"fixture-ref"};
const p={fl2va:{bytes:1},ref2va:{bytes:0},clip:{bytes:1},video:{bytes:1},audio:{bytes:1},relay:{bytes:0},decoder:{bytes:0},viggle:{bytes:0}};
let models=[alpha,beta,{...ref,available:false}],loras=[],catalogCalls=0,legacyCalls=0;
const items=[{name:"demo.mp4",settings:{mode:"t2v",model:alpha.name,seed:1,prompt:"demo"}}];
const response=data=>({ok:true,json:async()=>data});
w.fetch=async(url,req={})=>{
  const route=new URL(url).pathname.split("/").pop();
  switch(route){
    case "catalog":catalogCalls++;return response({models:models.map(m=>({...m})),paths:p,encoder_paths:{clip:"fixture-clip"},loras,text_encoders:["clip"],vae:["video","audio"]});
    case "models":legacyCalls++;return response({models:models.map(m=>({...m})),paths:p,encoder_paths:{clip:"fixture-clip"}});
    case "loras":return response({loras});
    case "text_encoders":return response({text_encoders:["clip"]});
    case "vae":return response({vae:["video","audio"]});
    case "history":return response({items});
    case "refmods":return response({items:[]});
    case "magi2-status":return response({ready:false});
    default:return response({});
  }
};
const scripts=read("webui.py").split("SCRIPTS = (")[1].split(")")[0].match(/[a-z_]+\.js/g).filter(n=>n!=="start.js");
w.eval("const studioEnglish="+read("ui/en.json")+";\n"+scripts.map(f=>read("ui/"+f)).join("\n;\n")+
  ";\nwindow.test={state,loadModels,loadSelects,loadLoras,loadCatalog,bindEvents,selectModelForMode,pickLoraSteps,refreshConfiguredModels,modelCheckup,loadHistory,updateModelMeta,renderRefs};");
(async()=>{
 const a=w.test;
 a.state.expertMode=a.state.serviceReady=true;
 await a.loadLoras();await a.loadSelects();await a.loadModels();a.bindEvents();
 a.pickLoraSteps(4);
 assert.equal($("steps").value,"20","when no matching FL2V LoRA is installed, native H3 must not silently run 4 steps");
 loras=[{name:"offline4",steps:4,variant:"fl2v",available:false}];await a.loadLoras();a.pickLoraSteps(4);
 assert.equal($("loraSelect").value,"","unavailable custom LoRA must not be chosen");
 assert.equal($("steps").value,"20");
 $("modelSelect").value=beta.name;a.updateModelMeta();
 $("steps").value="27";$("sampler").value="heun";$("loraStrength").value=".65";
 const baseline=legacyCalls;await a.refreshConfiguredModels();
 assert.equal(catalogCalls,1);assert.equal(legacyCalls,baseline,"refresh should use one catalog snapshot");
 assert.equal($("modelSelect").value,beta.name,"refresh must retain the explicitly selected compatible model");
 assert.equal($("steps").value,"27");
 assert.equal($("sampler").value,"heun");
 assert.equal(Number($("loraStrength").value),.65);
 // Only the actual configured VAE kind is offered, never the other kind.
 await a.loadSelects({text_encoders:["clip"],vae:["audio"]});
 assert.equal($("vaeVideo").value,"");assert.ok($("vaeVideo").disabled);
 assert.equal($("vaeAudio").value,"audio");
 await a.loadSelects({text_encoders:["clip"],vae:["video","audio"]});
 // If a previous adapter disappears, keep the safe new default step count.
 loras=[{name:"turbo8",steps:8,variant:"fl2v",available:true}];await a.loadLoras();
 a.updateModelMeta();assert.equal($("loraSelect").value,"turbo8");assert.equal($("steps").value,"8");
 loras=[{...loras[0],available:false}];await a.refreshConfiguredModels();
 assert.equal($("loraSelect").value,"");assert.equal($("steps").value,"20");
 await a.modelCheckup();
 assert.equal($("checkupBanner").style.display,"none","missing optional/other-mode weights should not block a healthy T2V setup");
 w.document.querySelector('[data-mode="ref2v"]').click();await a.modelCheckup();
 assert.notEqual($("checkupBanner").style.display,"none");
 assert.match($("ckText").textContent,/Ref2VA/);
 // Removing a referenced picture must not silently retarget its tags.
 a.state.refAssets.images=[{path:"a.png",file:{name:"A"}},{path:"b.png",file:{name:"B"}},{path:"c.png",file:{name:"C"}}];
 $("prompt").value="Use <Picture 1> with <Picture 2> and <Picture 3>";
 a.renderRefs();w.confirm=()=>false;
 w.document.querySelector('[data-ref-del="images"]').click();assert.equal(a.state.refAssets.images.length,3);
 w.confirm=()=>true;w.document.querySelector('[data-ref-del="images"]').click();assert.equal(a.state.refAssets.images.length,2);
 assert.equal($("prompt").value,"Use  with <Picture 1> and <Picture 2>");
 a.state.refAssets.videos=[{path:"demo.mp4",file:{name:"demo"}}];a.renderRefs();
 assert.doesNotMatch($("refVideos").textContent,/<Audio 0>/);
 await a.loadHistory();
 const card=w.document.querySelector(".hist-card");
 assert.equal(card.tabIndex,0,"video cards must be keyboard reachable");
 card.dispatchEvent(new w.KeyboardEvent("keydown",{key:"Enter",bubbles:true}));
 assert.match($("resultVideo").src,/demo\.mp4/);
 close();console.log("PASS · native fallback, offline adapters, persistent model settings, contextual readiness and keyboard gallery");
})().catch(e=>{console.error(e);close();process.exitCode=1});
