// Cross-panel regression against the bundled UI. No server, real files or GPU.
const {JSDOM}=require("jsdom"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const read=f=>fs.readFileSync(path.join(__dirname,"../ui",f),"utf8");
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const dom=new JSDOM(read("index.html"),{url:"http://localhost/mock/",runScripts:"outside-only"});
const w=dom.window,$=id=>w.document.getElementById(id),all=q=>[...w.document.querySelectorAll(q)],first=q=>w.document.querySelector(q);
w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
w.HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new w.Event("close"))};
w.HTMLMediaElement.prototype.load=w.HTMLMediaElement.prototype.pause=w.HTMLElement.prototype.scrollIntoView=()=>{};
w.HTMLMediaElement.prototype.play=w.HTMLImageElement.prototype.decode=async()=>{};
w.HTMLCanvasElement.prototype.getContext=()=>({drawImage(){}});
w.confirm=()=>true;
const videos=[],released=[],create=w.document.createElement.bind(w.document);
w.document.createElement=(tag,...args)=>{
  const el=create(tag,...args);
  if(tag==="video"){Object.defineProperty(el,"duration",{value:2});videos.push(el)}
  return el;
};
w.URL.createObjectURL=f=>"blob:"+f.name;
w.URL.revokeObjectURL=id=>released.push(id);
const id=i=>i.toString(16).padStart(32,"0");
const gallery=Array.from({length:45},(_,i)=>({name:"20261231-001122-"+id(i).slice(-8)+".mp4",
  settings:{mode:"t2v",model:"fake",seed:i,prompt:"test"}}));
const items=Array.from({length:128},(_,i)=>({path:id(i)+(i<16?".mp4":".png"),kind:i<16?"video":"image",
  name:"asset "+i,groups:[],size:8192,added:10000}));
const images=n=>({model:{label:"local",path:"mock",bytes:1},items:Array.from({length:n},(_,i)=>({
  name:"image"+i+".png",width:640,height:360,steps:4,seed:i}))});
const uploads=[],polls=[],refreshes=[];
w.apiMock=async(url,opts)=>{
  if(url==="/api/upload")return new Promise((resolve,reject)=>uploads.push({resolve,reject}));
  if(url.startsWith("/api/job/"))return new Promise(resolve=>polls.push(resolve));
  if(url.startsWith("/api/cancel/"))return {ok:true,pending:true};
  if(url==="/api/images")return new Promise(resolve=>refreshes.push(resolve));
  if(url==="/api/history")return {items:gallery};
  if(url==="/api/storyboard")return {presets:[],stars:[],timings:{},folders:{}};
  if(url==="/api/materials")return {groups:[],items};
  if(url==="/api/refmods")return {items:[]};
  throw Error("Unexpected request "+url);
};
const scripts=["language","media_views","workbench","model_settings","image_studio","duration","longform","materials",
  "swap","refmods","finishing","scale","advanced","storyboard","workspace"];
w.eval("const studioEnglish="+read("en.json")+";\n"+scripts.map(x=>read(x+".js")).join("\n;\n")+
  "\n;api=window.apiMock;const videoCloud={active:()=>true,submit:async()=>({job_id:'job'})};currentModeModel=()=>({available:true,name:'mock'});"+
  "window.audit={state,uploaded,setFrame,videoDraft,uploadImageFile,uploadViggleSource,generate,loadHistory,pollActiveJobs,cancelVideoJobs,refreshImages,imageStudio,bindRefPanel,renderRefs,waitForVideoJob};");
const a=w.audit,state=a.state;
const image=n=>new w.File(["test"],n,{type:"image/png"}),video=n=>new w.File(["test"],n,{type:"video/mp4"});
(async()=>{
  state.mode="flf2v";state.serviceReady=true;$("prompt").value="test";
  a.setFrame("first",id(0)+".png");
  const bad=a.uploadImageFile(image("bad.png"),"thumbFirst");
  assert.throws(()=>a.videoDraft(),/导入/);
  uploads[0].reject(Error("broken"));await bad;
  assert.equal(a.uploaded.first,id(0)+".png");
  assert.ok(first("#thumbFirst img").src.endsWith(a.uploaded.first));
  for(const slot of ["first","last"]){
    const thumb=slot==="first"?"thumbFirst":"thumbLast";
    const old=a.uploadImageFile(image("A.png"),thumb);
    const newer=a.uploadImageFile(image("B.png"),thumb);
    uploads.at(-1).resolve({path:id(2)+".png"});await newer;
    uploads.at(-2).resolve({path:id(1)+".png"});await old;
    assert.equal(a.uploaded[slot],id(2)+".png");
    assert.ok(first("#"+thumb+" img").src.endsWith(a.uploaded[slot]));
  }
  assert.equal(a.videoDraft().params.image_path,a.uploaded.first);
  assert.equal(a.videoDraft().params.last_image_path,a.uploaded.last);
  const old=a.uploadViggleSource(video("first.mp4"));videos.at(-1).onloadedmetadata();await tick();
  const newer=a.uploadViggleSource(video("last.mp4"));videos.at(-1).onloadedmetadata();await tick();
  uploads.at(-1).resolve({path:id(4)+".mp4"});await newer;
  uploads.at(-2).resolve({path:id(3)+".mp4"});await old;
  assert.equal(state.viggle.source.path,id(4)+".mp4");
  assert.ok(released.includes("blob:first.mp4")&&released.includes("blob:last.mp4"));
  a.bindRefPanel();
  state.refAssets.images=[{path:"x.png",preview:"blob:replaced",file:{name:"x.png"}}];a.renderRefs();
  first('[data-ref-del="images"]').click();assert.ok(released.includes("blob:replaced"));

  state.mode="t2v";await a.loadHistory();
  $("sgHistoryOpen").click();await tick();
  assert.equal(all("#sbList article").length,45);
  assert.equal(all("#sbList video").length,0);
  const row=first("#sbList article");
  $("sbSearch").value="test";$("sbSearch").oninput({target:$("sbSearch")});
  assert.equal(first("#sbList article"),row);
  first(".sbCover").click();const player=first("#sbList video");
  all(".sbCover")[1].click();
  assert.equal(all("#sbList video").length,1);
  assert.ok(!player.getAttribute("src"));
  $("sbClose").click();assert.equal(all("#sbList video").length,0);
  $("mediaBrowse").click();await tick();
  const asset=first(".maCard");assert.equal(all(".maCard").length,128);
  assert.equal(all("#maGrid video").length,0);
  asset.click();const inspect=first("#maPreview video");
  $("maQuery").value="asset";$("maQuery").oninput();
  assert.equal(first(".maCard"),asset);
  $("maQuery").value="asset 12";$("maQuery").oninput();
  assert.match($("maCount").textContent,/筛选外 1/);
  $("maClose").click();assert.ok(!inspect.hasAttribute("src"));
  a.imageStudio.showModal();
  const stale=a.refreshImages(),fresh=a.refreshImages();
  refreshes[1](images(13));await fresh;
  const tile=first("#imStrip button");
  refreshes[0](images(12));await stale;
  assert.equal(all("#imStrip > div").length,13);
  assert.ok(!$("imOutput").hasAttribute("src"),"gallery refresh never auto-selects previous work");
  tile.click();assert.ok($("imOutput").hasAttribute("src"),"explicit selection still opens a previous result");
  const same=a.refreshImages();refreshes[2](images(13));await same;
  assert.equal(first("#imStrip button"),tile);
  $("imClose").click();
  assert.equal(all("#imStrip > div").length,0);
  assert.ok(!$("imOutput").hasAttribute("src"));

  const result=$("resultVideo");result.src="http://localhost/mock/api/output/"+gallery[0].name;
  result.style.display="block";result.currentTime=.6;
  w.videoDraft=()=>({params:{mode:"t2v",prompt:"example",seed:0}});
  await a.generate();w.clearInterval(state.pollTimer);state.pollTimer=null;
  assert.equal(state.currentJob,"job");
  const progress=[],complete=a.waitForVideoJob("job",t=>progress.push(t.note)).catch(err=>err.message);
  const both=Promise.all([a.pollActiveJobs(),a.pollActiveJobs()]);await tick();
  assert.equal(polls.length,1);
  polls[0]({status:"running",note:"sampling",elapsed:25});await both;
  assert.equal(progress[0],"sampling");
  const late=a.pollActiveJobs();await a.cancelVideoJobs(["job"]);
  polls[1]({status:"running",note:"earlier",elapsed:20});await late;
  assert.doesNotMatch(first(".hg-text").textContent,/earlier/);
  assert.ok($("histGen-job"));
  const final=a.pollActiveJobs();
  polls[2]({status:"cancelled",provider:"hyperstack",cloud:true,remote_cleanup:"unknown"});
  await final;await complete;
  assert.equal(state.activeJobs.length,0);
  assert.equal(result.style.display,"block");
  assert.equal(result.currentTime,.6);
  assert.match($("jobReceipts").textContent,/清理未确认/);
  assert.match($("jobReceipts").textContent,/不会退租/);
  await a.generate();w.clearInterval(state.pollTimer);
  const error=a.pollActiveJobs();polls[3]({status:"error",error:"test"});await error;
  assert.equal(result.style.display,"block");
  assert.equal(result.currentTime,.6);
  await a.generate();w.clearInterval(state.pollTimer);
  const foreign=a.pollActiveJobs();polls[4]({status:"unavailable",owned:false});await foreign;
  assert.equal(state.activeJobs.length,0);
  assert.equal($("histGen-job"),null);
  assert.equal($("btnStop").style.display,"none");
  assert.doesNotMatch($("toast").textContent,/生成失败|任务不存在/);
  assert.match($("toast").textContent,/无法读取|cannot read/);
  w.close();
  console.log("Lifecycle passed: latest selection, lazy galleries, cancellation receipts, shared polling, preview recovery");
})().catch(e=>{console.error(e);w.close();process.exitCode=1});
