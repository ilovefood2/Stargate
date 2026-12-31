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
// Keep UI, import and persistence on the real code path, in a temporary directory.
const folder=fs.mkdtempSync(path.join(require("os").tmpdir(),"stargate-inspiration-"));
const python=require("child_process").execFileSync;
const script=[
  "import json,sys,inspiration as lib",
  "folder=lib.Path(sys.argv[1])",
  "req=json.load(sys.stdin)",
  "print(json.dumps(lib.save(folder,req,lambda n: n) if req else lib.load(folder)))"
].join("\n");
function backend(req){
  return JSON.parse(python("python3",["-B","-c",script,folder],{cwd:root,input:JSON.stringify(req||null),encoding:"utf8"}));
}
const models=["fl2va","ref2va"].map(variant=>({variant,family:"minimax-h3",format:"safetensors",
  available:true,name:"minimax_h3_"+variant,label:variant,path:"test"}));
const loras=[{name:"pika",variant:"ref2v",pika:true,steps:6},{name:"portrait",variant:"ref2v",extra:true}];
const errors=[],submits=[];
const preview="a".repeat(32)+".mp4";
let exported;
w.confirm=()=>true;
w.addEventListener("error",e=>errors.push(e.message));
w.fetch=async(url,req)=>{
  const route=new URL(url).pathname.split("/").pop();
  let data={};
  if(route==="models")data={models,paths:{}};
  if(route==="loras")data={loras};
  if(route==="materials")data={items:[{name:"Preview",kind:"video",path:preview}]};
  if(route==="magi2-status")data={ready:false,message:"offline"};
  if(route==="inspiration")data=backend(req?.body&&JSON.parse(req.body));
  if(route==="upload")data={path:"b".repeat(32)+".png"};
  if(route==="generate"||route==="prepare")submits.push(route);
  return {ok:true,json:async()=>data};
};
const scripts=read("webui.py").split("SCRIPTS = (")[1].split(")")[0].match(/[a-z_]+\.js/g).filter(n=>n!=="start.js");
w.eval("const studioEnglish="+read("ui/en.json")+";\n"+scripts.map(f=>read("ui/"+f)).join("\n;\n")+
  ";\nwindow.ui={state,loadModels,loadLoras,bindEvents,bindInspiration,loadPromptLibrary,studioTools};");
const change=(id,value)=>{$(id).value=value;$(id).dispatchEvent(new w.Event("change",{bubbles:true}))};
const mode=m=>w.document.querySelector('.seg[data-mode="'+m+'"]').click();
const el=selector=>w.document.querySelector(selector);
const click=async selector=>{assert.ok(el(selector),selector+" "+$("inspNotice").textContent);el(selector).click();await tick()};
const find=text=>{$("inspQuery").value=text;$("inspQuery").dispatchEvent(new w.Event("input"))};
const all=async()=>{await click(".insp-cat");find("")};
const upload=async(id,files)=>{
  Object.defineProperty($(id),"files",{value:files,configurable:true});
  $(id).dispatchEvent(new w.Event("change",{bubbles:true}));await tick();
};
(async()=>{
  const {state,loadModels,loadLoras,bindEvents,bindInspiration,loadPromptLibrary,studioTools}=w.ui;
  state.expertMode=state.serviceReady=true;
  await loadModels();await loadLoras();bindEvents();bindInspiration();await loadPromptLibrary();
  mode("ref2v");change("loraSelect","pika");$("sgStack").click();
  assert.equal(studioTools.adapters()[0].name,"portrait");
  $("width").value="960";$("height").value="544";$("seed").value="77";$("loraStrength").value=".85";
  $("woCount").value="141";change("duration","frames");$("prompt").value="雨中的灯市";
  await click("#btnInspiration");await click("#inspCurrent");
  assert.equal($("inspText").value,"雨中的灯市");assert.equal($("inspSettings").value,"current");
  change("inspCategory","");$("inspNewName").value="晶晶";
  await click("#inspPick");change("inspMedia",preview);await click("#inspSave");
  assert.equal(backend().library.categories.at(-1).items[0].preview,preview);
  await click(".ip-cover");assert.ok(el(".ip-view video").src.endsWith(preview));await click("#inspBack");
  await click(".ip-star");await click(".insp-cat:nth-child(2)");assert.equal(el(".it-title").textContent,"雨中的灯市");
  await click(".ip-edit");assert.equal($("inspSettings").value,"keep");$("inspName").value="灯市挥剑";await click("#inspSave");
  await click("#btnInspClose");
  mode("t2v");$("width").value="1344";$("loraStrength").value="1";$("seed").value="13";$("prompt").value="";
  change("duration","auto");studioTools.setAdapters([]);
  state.refAssets.images=[{path:"existing.png",file:{name:"existing.png"},preview:"blob:test"}];
  await loadPromptLibrary();await click("#btnInspiration");await all();
  find("不存在");assert.ok(el(".ip-empty"));
  find("晶晶 pika");await click(".ip-use");
  assert.equal(state.mode,"ref2v");assert.equal($("modelSelect").value,models[1].name);
  assert.equal($("prompt").value,"雨中的灯市");assert.equal($("steps").value,"6");
  assert.equal($("loraSelect").value,"pika");assert.equal(Number($("loraStrength").value),.85);
  assert.equal($("width").value,"960");assert.equal($("height").value,"544");assert.equal($("seed").value,"77");
  assert.equal($("duration").value,"frames");assert.equal($("woCount").value,"141");
  assert.equal(studioTools.adapters()[0].name,"portrait");assert.equal(state.refAssets.images[0].path,"existing.png");
  await click("#btnInspiration");await click("#inspAdd");$("inspName").value="片头";
  $("inspText").value="<img src=evil> original";await click("#inspSave");assert.ok(!el(".it-prompt img"));
  $("prompt").value="Hello ";$("prompt").setSelectionRange(6,6);
  await click(".ip-body");assert.equal($("prompt").value,"Hello <img src=evil> original");
  change("modelSelect","magi2_w4a8");await tick();
  $("miSteps").value="8";$("miSec").value="3";$("miSeed").value="4321";$("miSecond").checked=true;
  $("prompt").value="MAGI coastline";
  await click("#btnInspiration");await click("#inspCurrent");await click("#inspSave");await click("#btnInspClose");
  change("modelSelect",models[1].name);$("miSteps").value="4";$("miSeed").value="12";$("miSecond").checked=false;
  await click("#btnInspiration");find("coastline");await click(".ip-use");
  assert.equal($("modelSelect").value,"magi2_w4a8");assert.equal($("miSteps").value,"8");
  assert.equal($("miSeed").value,"4321");assert.ok($("miSecond").checked);
  mode("viggle");$("swPreset").value="pika";$("swExtra").value="portrait";$("swSeed").value="456";$("prompt").value="Swap test";
  await click("#btnInspiration");await click("#inspCurrent");await click("#inspSave");await click("#btnInspClose");
  mode("t2v");$("swPreset").value="20";$("swExtra").value="";$("swSeed").value="1";
  await click("#btnInspiration");find("swap test");await click(".ip-use");
  assert.equal(state.mode,"viggle");assert.equal($("swPreset").value,"pika");assert.equal($("swSeed").value,"456");
  assert.equal($("swExtra").value,"portrait");assert.equal($("prompt").value,"Swap test");
  await click("#btnInspiration");await all();
  w.webkit={messageHandlers:{inspirationExport:{postMessage:async raw=>{exported=JSON.parse(raw);return true}}}};
  await click("#inspExport");assert.equal(exported.categories.length,2);
  await upload("inspFiles",[{text:async()=>JSON.stringify(exported),name:"test.json",size:500}]);
  assert.match($("inspNotice").textContent,/跳过 6/);
  await upload("inspFiles",[{text:async()=>"oops",name:"test.json",size:4}]);
  assert.match($("inspNotice").textContent,/JSON/);
  await upload("inspFiles",[{text:async()=>JSON.stringify([{title:"Missing",prompt:"External",settings:{mode:"ref2v",model:"unavailable"}}]),name:"new.json",size:100}]);
  find("Missing");await click(".ip-use");assert.ok($("inspOverlay").open);assert.equal($("prompt").value,"Swap test");
  await click(".ip-danger");assert.ok(el(".ip-empty"));
  await click("#inspManage");$("inspNewCategory").value="剧集";await click("#inspCreate");
  el(".ip-group:last-child input").value="项目";await click(".ip-group:last-child .ip-rename");
  assert.equal(backend().library.categories.at(-1).name,"项目");
  await click(".ip-group:last-child .ip-danger");await click("#inspBack");
  assert.equal(backend().library.categories.length,3);
  await all();find("灯市");await click(".ip-edit");
  const revoked=[];
  w.URL.createObjectURL=()=>"blob:sample";w.URL.revokeObjectURL=url=>revoked.push(url);
  await upload("inspFile",[new w.File(["x"],"test.png",{type:"image/png"})]);await click("#inspSave");
  assert.ok(revoked.includes("blob:sample"));
  await click(".ip-cover");assert.ok(el(".ip-view img").src.endsWith(".png"));
  await click("#btnInspClose");
  assert.deepEqual(errors,[]);assert.deepEqual(submits,[]);
  console.log("PASS inspiration CRUD, preview, import/export, H3, swap, MAGI, no submissions");
})().catch(e=>{console.error(e,$("inspNotice")?.textContent,errors);process.exitCode=1}).finally(()=>{
  w.close();fs.rmSync(folder,{recursive:true,force:true});
});
