// The gallery must keep completed cards alive through queue and network changes.
const {JSDOM}=require("jsdom"),fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
(async()=>{
  const read=file=>fs.readFileSync(path.join(__dirname,"../ui",file),"utf8");
  const dom=new JSDOM(read("index.html"),{url:"http://localhost/test/",runScripts:"outside-only"});
  const w=dom.window,$=id=>w.document.getElementById(id),strip=$("historyStrip");
  const cards=()=>[...strip.querySelectorAll(".hist-card")];
  const tick=()=>new Promise(resolve=>setImmediate(resolve));
  strip.getBoundingClientRect=()=>({left:0,right:960,width:960});
  w.HTMLElement.prototype.getBoundingClientRect=function(){
    const left=[...strip.children].indexOf(this)*159-strip.scrollLeft;
    return {left,right:left+150,width:150};
  };
  w.HTMLMediaElement.prototype.play=async()=>{};
  w.HTMLMediaElement.prototype.pause=w.HTMLMediaElement.prototype.load=()=>{};
  w.HTMLImageElement.prototype.decode=async()=>{};
  const make=i=>({name:"20261231-000000-"+i.toString(16).padStart(8,"0")+".mp4",cover_version:"v1",
    settings:{mode:"t2v",backend:"cloud",cloud_render:{gpu:"A100",provider:"Hyperstack",profile:"tela"},seed:i,model:"demo"}});
  let rows=Array.from({length:45},(_,i)=>make(i+1)),inflight=0,peak=0,fail=false;
  const covers=[],calls=[];
  const mock=async(url,opts)=>{
    calls.push(url);
    if(url==="/api/history")return {items:rows};
    if(url.startsWith("/api/history/cover/")){
      const name=url.split("/").pop();
      covers.push(name);
      peak=Math.max(peak,++inflight);
      await Promise.resolve();
      --inflight;
      if(fail&&name===rows[0].name)throw Error("bad movie");
      return {jpeg:"AQID",seconds:2.5};
    }
    if(url.startsWith("/api/job/"))return {status:"running",note:"Hyperstack SSH · CUDA dependencies",elapsed:12};
    if(url==="/api/history/trash"){
      rows=rows.filter(r=>r.name!==JSON.parse(opts.body).name);
      return {ok:true};
    }
    throw Error("Unexpected request: "+url);
  };
  const reused=[],queued=[];
  Object.assign(w,{mock,studioLocale:{confirm:()=>true},workspaceTools:{progress(){},dismissPreview(){}},
    videoCloud:{submit:async body=>{queued.push(body.params.source_video);return {job_id:"relay"}}},
    reuse:row=>reused.push(row.seed)});
  w.eval(read("media_views.js")+"\n;"+read("workbench.js")+"\n;api=window.mock; reuseSettings=window.reuse; window.gallery={state,loadHistory,addGenPlaceholder,pollActiveJobs,forgetVideoJob};");
  const g=w.gallery;
  g.state.serviceReady=true;
  await g.loadHistory();await tick();
  assert.equal(cards().length,45);
  assert.equal(strip.querySelectorAll("video").length,0);
  assert.ok(covers.length>5&&covers.length<15);
  assert.equal(peak,2);
  const first=cards()[0],img=first.querySelector("img"),initialRequests=covers.length;
  assert.ok(img);
  assert.equal(first.querySelector(".hist-dur").textContent,"2.5s");
  g.state.activeJobs.push("demo");
  g.addGenPlaceholder("demo","Test ".repeat(500));
  const pending=strip.firstElementChild;
  await g.pollActiveJobs();
  assert.match(pending.textContent,/CUDA dependencies/);
  assert.equal($("histCount").textContent,"45 个作品");
  assert.equal(cards()[0],first);
  assert.equal(first.querySelector("img"),img);
  await g.loadHistory();await tick();
  assert.equal(covers.length,initialRequests);
  assert.equal(strip.firstElementChild,pending);
  assert.equal(cards()[0],first);
  assert.equal(first.querySelector("img"),img);
  strip.scrollLeft=4400;strip.dispatchEvent(new w.Event("scroll"));await tick();
  assert.ok(cards()[29].querySelector("img"));
  assert.ok(covers.length<45);
  strip.scrollLeft=0;
  let unblock;
  w.api=()=>new Promise(resolve=>{unblock=resolve});
  const late=g.loadHistory();
  w.api=mock;
  rows=[make(99),...rows];
  await g.loadHistory();await tick();
  unblock({items:[]});await late;
  assert.equal(cards().length,46);
  assert.equal(strip.firstElementChild,pending);
  assert.equal(cards()[1],first);
  g.forgetVideoJob("demo");
  assert.equal(strip.querySelector(".hist-gen"),null);
  assert.equal(cards().length,46);
  fail=true;rows[0].cover_version="v2";
  await g.loadHistory();await tick();
  assert.equal(cards()[0].dataset.cover,"failed");
  assert.equal(cards()[1].querySelector("img"),img);
  cards()[0].querySelector(".hist-thumb").click();
  assert.ok($("resultVideo").src.endsWith(rows[0].name));
  fail=false;await g.loadHistory();await tick();
  assert.equal(cards()[0].dataset.cover,"ready");
  cards()[0].querySelector(".hist-trash").click();await tick();
  assert.equal(cards().length,45);
  assert.equal(cards()[0],first);
  first.querySelector(".hist-reuse").click();
  assert.deepEqual(reused,[1]);
  first.querySelector(".hist-up2x").click();await tick();
  assert.deepEqual(queued,[first.title]);
  assert.ok($("histGen-relay"));
  assert.ok(calls.every(url=>url.startsWith("/api/history")||url.startsWith("/api/job/")));
  w.close();
  console.log("Gallery queue, refresh, scroll and playback passed");
})().catch(err=>{console.error(err);process.exitCode=1});
