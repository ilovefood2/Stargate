// Isolated DOM integration. Run with Node and jsdom. All endpoints are mocks.
const {JSDOM}=require("jsdom");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
(async()=>{
  const dom=new JSDOM(`<html lang="en"><body>
   <div><button id="charCount"></button></div><div id="histCount"></div>
   <textarea id="prompt">Hold.</textarea><video id="resultVideo"></video><div id="emptyState"></div></body></html>`,
   {runScripts:"outside-only"});
  const w=dom.window, $=q=>w.document.querySelector(q);
  const tick=()=>new Promise(r=>setImmediate(r));
  w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
  w.HTMLMediaElement.prototype.load=()=>{};
  w.HTMLMediaElement.prototype.pause=()=>{};
  w.HTMLDialogElement.prototype.close=function(value){this.returnValue=value||"";this.open=false;this.dispatchEvent(new w.Event("close"));};
  w.confirm=()=>true;
  w.eval(`
   const $=id=>document.getElementById(id), API="/mock";
   const state=window.state={models:[{name:"test",available:true}], mode:"ref2v", history:[], activeJobs:[], serviceReady:true};
   async function waitForVideoJob(id){
     const result=await api("/api/job/"+id);
     forgetVideoJob(id);
     if(result.status!=="done")throw Error(result.error);
     return id+".mp4";
   }
   const videoCloud={submit:body=>api("/api/generate",{body:JSON.stringify(body)}),prepareStoryboard:body=>api("/api/storyboard-batch",{body:JSON.stringify({...body,cloud:{provider:"hyperstack"}})})};
   const videoDraft=()=>({model:"test",params:{prompt:"Hold.",width:960,height:544,mode:state.mode,seed:5,
      refs:{images:["first"],videos:(state.refAssets?.videos||[]).map(x=>({video:x.path})),audios:[]}}});
   const escapeHtml=t=>{let n=document.createElement("span");n.textContent=t;return n.innerHTML;};
   const noop=()=>{};
   const reuseSettings=noop, renderRefs=noop;
   const toast=noop, addGenPlaceholder=noop, startJobPolling=noop, syncGenerateButton=noop, loadHistory=noop;
   const forgetVideoJob=id=>state.activeJobs=state.activeJobs.filter(k=>k!==id);
   window.calls=[]; window.items={stars:[],presets:[]};
   async function api(url,opts) {
     const data=JSON.parse(opts?.body||"{}");calls.push([url,data]);
     if(url==="/api/history/trash" && data.name===window.failName)throw Error("busy");
     if(url==="/api/storyboard-batch"){
       if(data.op==="status")return {batch:window.batchResult||null};
       if(data.op==="prepare"){
         window.prepared=data;
         return {ticket:"review",request:data.request,cloud:{provider:"hyperstack",gpu:"A100",index:0,minutes:15,rate:1.4},paid_count:data.shots.filter(s=>!s.pass).length,count:data.shots.length,target:"fixture",timeout_minutes:30,estimate:.7,download_gb:42,continuation:data.relay,shots:data.shots.map(s=>({title:s.title,index:s.index,model:s.model,seconds:2,prompt:s.params.prompt,seed:s.params.seed,canvas:[960,544],assets:["first"],pass_through:s.pass}))};
       }
       if(data.op==="discard")return {ok:true};
       if(data.op==="confirm"){
         const r=window.prepared;
         window.batchResult={id:r.request,status:window.error?"error":"done",provider:"hyperstack",count:r.shots.length,shots:r.shots.map((s,i)=>({index:s.index,title:s.title,status:window.error?(i===0?"error":"blocked"):"done",output:window.error?"":"clip"+i+".mp4"})),message:window.error?"render failed":"",output:window.error?"":"joined.mp4"};
         return {batch:window.batchResult};
       }
     }
     if(url==="/api/generate")return {job_id:"id"+calls.length};
     if(url==="/api/last-frame")return {path:"tail"};
     if(url.startsWith("/api/job/"))return {status:window.error?"error":"done",error:"render failed"};
     if(data.op==="detect")return {cuts:[0,1,2,4]};
     if(data.op==="probe")return {seconds:4};
     if(data.op==="excerpt")return {name:"original.mp4"};
     if(data.op==="slice")return {path:"cut_"+data.start+".mp4"};
     if(data.op==="assign")return {folders:{[data.names[0]]:data.folder}};
     if(data.op==="merge")return {name:"joined.mp4"};
     if(data.op==="save")items.presets.push(data);
     return items;
   }
  `+fs.readFileSync(path.join(__dirname,"..","ui","media_views.js"),"utf8")+"\n;"+fs.readFileSync(path.join(__dirname,"..","ui","storyboard.js"),"utf8")+";window.boardTest=stargateBoard;");
  const parsed=w.boardTest.parse("# Story\n## 角色锁定\nSame adult character\n## Shot 1\nFirst scene\n## Shot 2\nSecond scene");
  assert.equal(parsed.rows.length,2);assert.ok(parsed.sharedContext);assert.ok(parsed.rows.every(r=>r.prompt.includes("Same adult character")));
  $("#sgBoardOpen").click();
  await tick();
  assert.equal($("#sbList textarea").value,"Hold.");
  $("#sbCapture").click();
  const area=$("#sbList article:last-child textarea");area.value="Move right.";area.dispatchEvent(new w.Event("input"));
  $("#sbVary").click();$("#sbRelay").click();
  $("#sbSubmit").click();
  await tick();
  assert.ok($("#sbBatchReview").open);
  assert.equal($("#sbBatchReviewRows").children.length,2);
  assert.equal(w.calls.filter(([,d])=>d.op==="confirm").length,0);
  const frozen=w.prepared.shots;
  assert.equal(frozen.length,2);assert.deepEqual([...frozen[0].params.refs.images],["first"]);
  assert.deepEqual([...frozen[1].params.refs.images],["first"]);assert.equal(frozen[1].params.seed,6);
  assert.equal(w.prepared.relay,true);
  $("#sbBatchYes").click();await tick();
  assert.match($("#sbNote").textContent,/Completed 2 \/ 2/);
  assert.equal(w.calls.filter(([url,d])=>url==="/api/storyboard-batch"&&d.op==="confirm").length,1);
  assert.equal(w.calls.filter(([url])=>url==="/api/generate").length,0);
  $("#sbBatchBack").click();
  $('[data-tab="presets"]').click();
  $("#sbTitleField").value="Saved setup";
  $("#sbSave").click();await tick();
  assert.ok($("[data-use]"));
  $('[data-tab="shots"]').click();
  await $("#sbFile").onchange({target:{files:[{name:"story.md",size:16,text:async()=>"A\n---\nB\n---\nC"}]}});
  assert.ok($("#sbCheck2"));
  w.error=true;w.calls=[];
  $("#sbSubmit").click();await tick();$("#sbBatchYes").click();await tick();
  assert.match($("#sbNote").textContent,/render failed/);
  assert.equal(w.calls.filter(([url,d])=>url==="/api/storyboard-batch"&&d.op==="confirm").length,1);
  assert.equal(w.calls.filter(([url])=>url==="/api/generate").length,0);
  $("#sbBatchBack").click();
  $("#sbClose").click();
  w.state.history=["a.mp4","b.mp4"].map(name=>({name,settings:{prompt:"Hello",model:"test",mode:"t2v"}}));
  $("#sgHistoryOpen").click();await tick();
  $('article:last-child [data-act="pick"]').click();
  $('article:first-child [data-act="pick"]').click();
  $("#sbMerge").click();await tick();
  assert.deepEqual([...w.calls.at(-1)[1].names],["b.mp4","a.mp4"]);
  w.state.history[0].settings.finish_op="dub";
  w.state.refAssets={videos:[{path:"a".repeat(32)+".mp4"}]};
  w.error=false;w.calls=[];
  $("#sbClose").click();
  $("#sgHistoryOpen").click();await tick();
  assert.equal($('article:first-child [data-act="reuse"]'),null);
  $('article:first-child [data-act="pick"]').click();
  $("#sbAssignName").value="Scenes";$("#sbAssign").click();await tick();
  assert.equal($("#sbFolder").value,"Scenes");
  assert.equal(w.document.querySelectorAll("#sbList article").length,1);
  $('[data-tab="shots"]').click();
  $("#sbGuess").click();await tick();
  assert.equal(w.document.querySelectorAll(".sbShot").length,3);
  $("#sbPass1").click();
  $('[data-tab="presets"]').click();
  $("#sbTitleField").value="Sequence";$("#sbSaveBoard").click();await tick();
  $('[data-use="1"]').click(); await tick();
  assert.ok($("#sbPass1").checked);
  assert.equal(w.calls.filter(([url])=>url==="/api/generate").length,0);
  $("#sbSubmit").click();await tick();$("#sbBatchYes").click();await tick();
  assert.equal(w.calls.filter(([url])=>url==="/api/generate").length,0);
  assert.equal(w.calls.filter(([url,d])=>url==="/api/storyboard-batch"&&d.op==="confirm").length,1);
  assert.deepEqual([...w.prepared.shots.filter(s=>!s.pass&&s.slice).map(s=>s.range.start)],[0,2]);
  assert.equal(w.prepared.shots[1].pass,true);
  assert.match($("#sbNote").textContent,/Completed 3 \/ 3/);
  $("#sbBatchBack").click();
  w.calls=[];
  const first="20261227-112233-aaaa0001.mp4",last="20261227-112233-bbbb0002.mp4";
  w.state.history=[first,last].map(name=>({name,settings:{mode:"t2v"}}));
  w.failName=last;
  $('[data-tab="gallery"]').click();
  for(const b of w.document.querySelectorAll('[data-act="pick"]')) b.click();
  $("#sbSearch").value="aaaa";$("#sbSearch").oninput({target:$("#sbSearch")});
  $("#sbTrash").click();
  assert.equal(w.document.querySelectorAll("#sbReview li").length,2);
  $("#sbKeep").click();await tick();
  assert.equal(w.calls.length,0);
  $("#resultVideo").src="https://example.com/api/output/"+first;
  $("#sbTrash").click();$("#sbConfirmTrash").click();await tick();
  assert.deepEqual([...w.calls.map(([url,d])=>[url,d.name])],[first,last].map(n=>["/api/history/trash",n]));
  assert.equal($("#resultVideo").hasAttribute("src"),false);
  assert.match($("#sbNote").textContent,/busy/);
  assert.equal(w.state.history.length,1);
  dom.window.close();
  console.log("Storyboard offline UI passed");
})().catch(e=>{console.error(e);process.exitCode=1});
