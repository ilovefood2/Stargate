// Offline dialog integration. Synthetic files, canvas, media samples and API only.
const {JSDOM}=require("jsdom"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const root=process.env.SG_TEST_RESOURCES||path.resolve(__dirname,"..");
const ids=["mediaBrowse","mediaPick","imMedia","resultVideo","continueMovie","exportMovie","historyStrip",
           "btnInspiration","imChars","imSheet","imPrompt","prompt"];
const dom=new JSDOM('<html lang="zh-CN"><body>'+ids.map(id=>'<button id="'+id+'"></button>').join(""),{runScripts:"outside-only"});
const w=dom.window,$=id=>w.document.getElementById(id),tick=()=>new Promise(r=>setImmediate(r));
const all=q=>[...w.document.querySelectorAll(q)],fields=()=>all(".glItem input[type=text]"),checks=()=>all(".glItem input[type=checkbox]");
const requests=[],errors=[],live=new Set(),released=[];
w.addEventListener("error",e=>errors.push(e.message));
w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
w.HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new w.Event("close"))};
w.HTMLMediaElement.prototype.load=w.HTMLMediaElement.prototype.pause=w.HTMLElement.prototype.scrollIntoView=()=>{};
w.HTMLImageElement.prototype.decode=async()=>{};
for(const k of ["naturalWidth","naturalHeight"])Object.defineProperty(w.HTMLImageElement.prototype,k,{value:1200});
const proto=w.HTMLVideoElement.prototype;
for(const [k,value] of Object.entries({duration:3,videoWidth:1280,videoHeight:720}))Object.defineProperty(proto,k,{value});
let stall=false;
for(const [k,type] of Object.entries({src:"loadeddata",currentTime:"seeked"}))
  Object.defineProperty(proto,k,{set(value){this["_"+k]=value;if(!stall)queueMicrotask(()=>this.dispatchEvent(new w.Event(type)))},get(){return this["_"+k]}});
w.HTMLCanvasElement.prototype.getContext=()=>({drawImage(){}});
w.HTMLCanvasElement.prototype.toDataURL=()=>"data:image/jpeg;base64,/9j/AP/Z";
w.URL.createObjectURL=file=>{const url="blob:"+file.name;live.add(url);return url};
w.URL.revokeObjectURL=url=>{released.push(url);live.delete(url)};
let settings={provider:"local",model:"",endpoint:"",deepModel:"deepseek-flash",keys:{deepseek:true}};
w.api=async(url,req)=>{
  if(url==="/api/materials")return {groups:[],items:["image","video","audio"].map(kind=>({path:kind,name:kind,kind,groups:[]}))};
  assert.equal(url,"/api/glimmer");
  const body=JSON.parse(req.body);
  if(body.action==="check")return {ready:true,vision:true,qwen:{ready:true,vision:true}};
  if(body.action==="save")settings={...settings,provider:body.provider,deepModel:body.deepModel};
  if(body.action==="start"){requests.push(body);return {state:"done",id:"test",text:"ok"}}
  return settings;
};
w.eval('const $=id=>document.getElementById(id),API="/mock",studioEnglish={},uploaded={},pathDialog={},imageStudio={},'+
  'imState={refs:[{url:"blob:editor"}]},state={mode:"ref2v",refAssets:{images:[{path:"other"}],videos:[]}};\n'+
  ["media_views","materials","assistant_media","glimmer"].map(n=>fs.readFileSync(path.join(root,"ui",n+".js"),"utf8")).join("\n;\n"));
const select=async id=>{$("glProvider").value=id;await $("glProvider").onchange()};
const rename=(i,name)=>{const el=fields()[i];el.value=name;el.onchange()};
function choose(files){
  Object.defineProperty($("glFile"),"files",{value:files,configurable:true});
  $("glFile").onchange();
}
const photo=name=>new w.File([""],name,{type:"image/jpeg"});
const clip=name=>new w.File([""],name,{type:"video/mp4"});
(async()=>{
  await $("sgGlimmer").onclick();
  assert.equal(checks().length,1);assert.ok(!checks()[0].checked);
  await select("qwen");assert.match($("glLocal").textContent,/Qwen4.*Q4_K_M.*High/);
  assert.ok($("glFile").multiple);assert.match($("glFile").accept,/video/);
  choose([photo("private.jpg"),new w.File([""],"private.mov")]);await tick();
  assert.deepEqual(checks().map(el=>el.checked),[false,true,true]);
  assert.equal(all(".glMini.video img").length,1);
  const input=$("glInput");
  rename(1,"男主");rename(2,"@动作");
  all(".glInsert")[1].click();
  input.value+="参考 @动";input.setSelectionRange(input.value.length,input.value.length);input.oninput();
  assert.equal($("glMentions").childElementCount,1);
  input.dispatchEvent(new w.KeyboardEvent("keydown",{key:"Tab",cancelable:true}));
  assert.equal(input.value,"@男主 参考 @动作 ");
  rename(1,"主角");assert.equal(input.value,"@主角 参考 @动作 ");
  rename(2,"主角");assert.equal(fields()[2].value,"动作");
  assert.match($("glStatus").textContent,/重复/);
  await $("glSend").onclick();
  assert.equal(requests.length,1);assert.equal(requests[0].provider,"qwen");
  assert.deepEqual(requests[0].attachments.map(i=>[i.kind,i.name]),[["image","主角"],["video","动作"]]);
  assert.deepEqual(requests[0].attachments[1].frames.map(f=>f.at),[.25,.75,1.25,1.75,2.25,2.75]);
  assert.doesNotMatch(JSON.stringify(requests),/private|blob:|\/mock/);
  assert.equal($("glResult").value,"ok");
  await select("deepseek");assert.ok(!checks().some(e=>e.checked));
  await $("glSend").onclick();assert.equal(requests.length,1);
  await select("qwen");all(".glRemove")[2].click();
  checks()[1].click();await $("glSend").onclick();
  assert.match($("glStatus").textContent,/@动作/);assert.equal(requests.length,1);
  assert.equal(live.size,1);
  $("glClear").click();assert.equal(live.size,0);input.value="";
  choose(Array.from({length:5},(_,i)=>clip(i+".mp4")));
  assert.equal(fields().length,0);assert.equal(live.size,0);
  const drop=new w.Event("drop",{bubbles:true,cancelable:true});
  drop.dataTransfer={files:[...Array.from({length:8},(_,i)=>photo(i+".jpg")),...Array.from({length:4},(_,i)=>clip(i+".mp4"))]};
  $("glimmerPanel").dispatchEvent(drop);
  assert.equal(fields().length,12);choose([photo("excess.jpg")]);assert.equal(fields().length,12);
  await $("glSend").onclick();assert.equal(requests[1].attachments.flatMap(i=>i.frames).length,16);
  stall=true;
  const pending=$("glSend").onclick();await tick();$("glStop").click();await pending;
  assert.equal(requests.length,2);assert.match($("glStatus").textContent,/已停止/);stall=false;
  $("glClose").click();assert.equal(live.size,0);assert.equal(all(".glItem").length,0);
  await $("imGlimmer").onclick();assert.equal($("glProvider").value,"qwen");
  $("glLibrary").click();await tick();assert.ok($("maTarget").hidden);
  assert.equal(all(".maCard").length,2);
  $("maAll").click();$("maUse").click();await tick();
  assert.deepEqual(checks().map(el=>el.checked),[false,true,true]);
  all(".glMini")[2].click();assert.equal(all("#glViewer video").length,1);
  $("glViewer").close();assert.equal(all("#glViewer video").length,0);
  await $("glSend").onclick();assert.equal(requests[2].mode,"image");
  $("glClose").click();assert.ok(!released.includes("blob:editor"));
  $("mediaBrowse").click();await tick();
  assert.equal(all(".maCard").length,3);assert.ok(!$("maTarget").hidden);
  assert.deepEqual(errors,[]);
  console.log("PASS · multi-file and library, Qwen, @names, sampling, limits, cancellation and cleanup");
})().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>w.close());
