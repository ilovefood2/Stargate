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
   const videoCloud={storyboardScope:()=>window.selectedScope||{provider:"hyperstack",node_id:"fixture",index:0,gpu:"A6000"},submit:body=>api("/api/generate",{body:JSON.stringify(body)}),prepareStoryboard:body=>api("/api/storyboard-batch",{body:JSON.stringify({...body,cloud:{provider:"hyperstack"}})})};
   const videoDraft=(forBoard)=>{if(forBoard&&window.blockBoard)throw Error("Model requires single-shot confirmation");
      return {model:"test",params:{prompt:"Hold.",width:960,height:544,mode:state.mode,seed:5,
      refs:{images:["first"],videos:(state.refAssets?.videos||[]).map(x=>({video:x.path})),audios:[]}}}};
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
       if(data.op==="status")return {batch:window.batchResult||null,other_batches:window.foreignBatches||[],conflict:window.scopeConflict||""};
       if(data.op==="receipt")return window.batchResult?.id===data.id?{batch:window.batchResult}:{not_submitted:true};
       if(data.op==="prepare"){
         window.prepared=data;
         return {ticket:"review",request:data.request,cloud:{provider:"hyperstack",gpu:"A100",index:0,minutes:15,rate:1.4},paid_count:data.shots.filter(s=>!s.pass).length,count:data.shots.length,target:"fixture",timeout_minutes:30,estimate:.7,download_gb:42,continuation:data.relay,shots:data.shots.map(s=>({title:s.title,index:s.index,model:s.model,seconds:2,prompt:s.params.prompt,seed:s.params.seed,canvas:[960,544],assets:["first"],pass_through:s.pass}))};
       }
       if(data.op==="discard")return {ok:true};
       if(data.op==="confirm"){
         const r=window.prepared;
         window.batchResult={id:r.request,status:window.error?"error":"done",provider:"hyperstack",count:r.shots.length,shots:r.shots.map((s,i)=>({index:s.index,title:s.title,status:window.error?(i===0?"error":"blocked"):"done",output:window.error?"":"clip"+i+".mp4"})),message:window.error?"render failed":"",output:window.error?"":"joined.mp4"};
         if(window.loseReceipt){window.loseReceipt=false;throw Error("synthetic lost response")}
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
  const change=(q,value)=>{$(q).value=value;$(q).dispatchEvent(new w.Event("change"))};
  const beforeBulk=w.calls.length;
  $("#sbBulk").click();await tick();
  assert.ok($("#sbBulkDialog").open);
  assert.equal($("#sbBulkApply").disabled,true,"each field is opt-in");
  change("#sbBulkDuration","fixed");change("#sbBulkSeconds","10");
  change("#sbBulkSeed","fixed");change("#sbBulkSeedValue","42");
  change("#sbBulkCarry","auto");
  assert.equal($("#sbBulkApply").disabled,false);
  $("#sbBulkApply").click();await tick();
  assert.deepEqual([...w.document.querySelectorAll(".sbDuration")].map(x=>x.value),["10","10"]);
  assert.deepEqual([...w.document.querySelectorAll(".sbSeed")].map(x=>x.value),["42","42"]);
  assert.deepEqual([...w.document.querySelectorAll(".sbCarry")].map(x=>x.value),["off","auto"]);
  assert.match($("#sbNote").textContent,/First shot has no predecessor/);
  assert.equal(w.calls.length,beforeBulk,"bulk edits never submit or contact cloud");
  w.document.documentElement.lang="zh-CN";$("#sbBulk").click();await tick();
  assert.match($("#sbBulkTitle").textContent,/批量设置/);$("#sbBulkCancel").click();
  w.document.documentElement.lang="en";

  // Restore fixture values for the existing increment/global-chain regression.
  for(const x of w.document.querySelectorAll(".sbDuration,.sbSeed")){x.value="";x.dispatchEvent(new w.Event("input"))}
  for(const x of w.document.querySelectorAll(".sbCarry")){x.value="";x.dispatchEvent(new w.Event("change"))}
  const original=[{checked:false,duration:"7",seed:"8",carry:56},{checked:true,duration:"",seed:"",carry:0},
    {checked:true,duration:"4",seed:"5",carry:56},{checked:true,pass:true,duration:"2",seed:"",carry:0},
    {checked:true,seed:"",duration:"",carry:0}];
  const opts={durationMode:"fixed",durationValue:10,seedMode:"increment",seedValue:42,carryMode:"auto",replace:false};
  const mixed=w.boardTest.bulkSettings(original,opts,{params:{mode:"ref2v",refs:{images:["fixture"]}}});
  assert.deepEqual(JSON.parse(JSON.stringify(mixed.rows[0])),original[0]);
  assert.equal(mixed.rows[1].seed,"42");assert.equal(mixed.rows[1].carry,"off");
  assert.equal(mixed.rows[2].duration,"4");assert.equal(mixed.rows[2].seed,"5");assert.equal(mixed.rows[2].carry,56);
  assert.equal(mixed.rows[3].duration,"2");assert.equal(mixed.rows[4].seed,"44");assert.equal(mixed.rows[4].carry,"auto");
  assert.equal(original[1].duration,"","original draft unchanged until apply");
  const changed=w.boardTest.bulkSettings(original,{...opts,replace:true,seedMode:"random",durationMode:"follow",carryMode:"off"},{params:{mode:"ref2v",refs:{images:["fixture"]}}});
  assert.equal(changed.rows[2].seed,"-1");assert.equal(changed.rows[2].duration,"");assert.equal(changed.rows[4].carry,"off");
  assert.throws(()=>w.boardTest.bulkSettings([{checked:false}],opts,{params:{mode:"t2v"}}));
  assert.throws(()=>w.boardTest.bulkSettings(original,{...opts,durationValue:-1},{params:{mode:"t2v"}}));
  const markdown=w.boardTest.parse("=== FEIHOU_SHOT 1 ===\n@range 0-1\n@carry off\nStart\n=== FEIHOU_SHOT 2 ===\n@range 1-2\n@carry auto\nContinue");
  assert.equal(markdown.rows[0].carry,"off");assert.equal(markdown.rows[1].carry,"auto");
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
  assert.ok($("#sbRead"),"import remains visible on a completed batch");
  assert.equal($("#sbRead").disabled,false);
  // Declining an import leaves the batch history and existing draft intact.
  const savedBatch=JSON.stringify(w.batchResult),numConfirm=w.calls.filter(([,d])=>d.op==="confirm").length;
  w.confirm=()=>false;
  await $("#sbFile").onchange({target:{files:[{name:"new.md",size:16,text:async()=>"Not accepted"}]}});
  assert.ok($("#sbBatchBack"));
  w.confirm=()=>true;
  $("#sbClose").click();$("#sgBoardOpen").click();await tick();
  assert.ok($("#sbRead"),"import still visible when reopening terminal batch");
  assert.equal($("#sbRead").disabled,false);
  assert.ok($("#sbList textarea"),"reopening a completed batch defaults to editing");
  assert.equal($("#sbBatchBack"),null);
  assert.equal($("#sbBatchHistory").hidden,false);
  $("#sbBatchHistory").click();
  assert.ok($("#sbBatchBack"),"last batch remains explicitly viewable");
  assert.equal($("#sbBatchHistory").hidden,true);
  $("#sbBatchBack").click();
  assert.ok($("#sbList textarea"));
  assert.equal($("#sbBatchHistory").hidden,false);
  let pickedFile=false;$("#sbFile").click=()=>{pickedFile=true};$("#sbRead").click();assert.ok(pickedFile);
  await $("#sbFile").onchange({target:{files:[{name:"new.md",size:40,text:async()=>"# Story\n## Character lock\nA shared identity\n## Shot 1\nNew scene"}]}});
  assert.match($("#sbList textarea").value,/A shared identity[\s\S]*New scene/);
  assert.equal($("#sbList textarea").parentNode.querySelectorAll("textarea").length,1);
  assert.equal(JSON.stringify(w.batchResult),savedBatch,"import does not modify persisted batch");
  assert.equal(w.calls.filter(([,d])=>d.op==="confirm").length,numConfirm);
  $("#sbClose").click();$("#sgBoardOpen").click();await tick();
  assert.ok($("#sbList textarea"),"terminal status is not re-shown over new import");
  assert.equal($("#sbList textarea").value.includes("New scene"),true);
  assert.equal($("#sbBatchHistory").hidden,false,"import keeps history discoverable");
  // Simulate a fresh idle poll of a different terminal record. Never replace
  // the editor with history, nor change the user's draft/submit a job.
  const priorDraft=$("#sbList textarea").value;
  w.batchResult={...w.batchResult,id:"other-terminal",status:"done"};
  await w.boardTest.recover();await tick();
  assert.equal($("#sbList textarea").value,priorDraft);
  assert.equal($("#sbBatchBack"),null);
  $("#sbBatchHistory").click();assert.ok($("#sbBatchBack"));
  $("#sbBatchBack").click();
  assert.equal($("#sbList textarea").value,priorDraft);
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
  assert.equal($("#sbRead").disabled,false,"failed batch can begin a new import");
  $("#sbClose").click();$("#sgBoardOpen").click();await tick();
  assert.equal($("#sbBatchBack"),null,"failed batch also defaults to editor");
  assert.ok($("#sbList textarea"));assert.equal($("#sbBatchHistory").hidden,false);
  $("#sbBatchHistory").click();assert.ok($("#sbBatchBack"));
  const failed=JSON.parse(JSON.stringify(w.batchResult));
  w.foreignBatches=[{...failed,id:"fixture-active",status:"running",provider:"hyperstack",gpu:"H100",owner_local:false,
    shots:failed.shots.map((s,i)=>({...s,status:i===0?"running":"queued",job:i===0?"foreign-leaf":null,job_local:false}))}];
  await w.boardTest.recover();await tick();
  $("#sbClose").click();$("#sgBoardOpen").click();await tick();
  assert.ok($("#sbRead"));assert.equal($("#sbRead").disabled,false,"different-node batch must not block import");
  assert.match($("#sbForeignNotice").textContent,/H100/);
  assert.ok($("#sbList textarea"));assert.equal($("#sbCancelBatch"),null,"cannot cancel a foreign batch");
  assert.ok(!w.state.activeJobs.includes("foreign-leaf"),"foreign leaf never becomes an owned queue placeholder");
  w.scopeConflict="same_node";await w.boardTest.recover();await tick();
  assert.equal($("#sbRead").disabled,false,"even the same node may import/edit locally");
  assert.equal($("#sbSubmit").disabled,true,"same physical node cannot queue");
  await $("#sbFile").onchange({target:{files:[{name:"independent.md",size:10,text:async()=>"Independent A6000 shot"}]}});
  assert.equal($("#sbList textarea").value,"Independent A6000 shot");
  w.scopeConflict="";await w.boardTest.recover();await tick();
  assert.equal($("#sbSubmit").disabled,false);
  const currentPreview=$("#resultVideo").src;
  w.foreignBatches=[];await w.boardTest.recover();await tick();
  assert.equal($("#resultVideo").src,currentPreview,"foreign completion never replaces current video preview");
  assert.equal($("#sbList textarea").value,"Independent A6000 shot","foreign completion must not overwrite staged draft");
  assert.equal($("#sbRead").disabled,false);
  assert.equal(w.calls.filter(([url])=>url==="/api/job/foreign-leaf").length,0);
  $("#sbClose").click();$("#sgBoardOpen").click();await tick();
  assert.ok($("#sbList textarea"));assert.equal($("#sbBatchHistory").hidden,false);
  // Specialized models keep the editor and file picker discoverable;
  // they cannot escape their per-shot approval or license gate.
  $("#sbClose").click();w.blockBoard=true;$("#sgBoardOpen").click();await tick();
  assert.ok($("#sbRead"));assert.equal($("#sbRead").disabled,false);
  await $("#sbFile").onchange({target:{files:[{name:"solo.txt",size:6,text:async()=>"New shot"}]}});
  assert.equal($("#sbList textarea").value,"New shot");
  assert.equal($("#sbSubmit").disabled,true);
  assert.match($("#sbTools").textContent,/single-shot confirmation/);
  w.document.documentElement.lang="zh-CN";$('[data-tab="shots"]').click();
  assert.match($("#sbRead").textContent,/导入分镜/);
  assert.equal($("#sbSubmit").disabled,true);
  w.blockBoard=false;w.document.documentElement.lang="en";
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
  w.loseReceipt=true;
  $("#sbSubmit").click();await tick();$("#sbBatchYes").click();await tick();
  assert.match($("#sbForeignNotice").textContent,/receipt is uncertain/);
  assert.equal($("#sbSubmit").disabled,true);
  await w.boardTest.recover();await tick();
  assert.equal(w.calls.filter(([url])=>url==="/api/generate").length,0);
  assert.equal(w.calls.filter(([url,d])=>url==="/api/storyboard-batch"&&d.op==="confirm").length,1);
  assert.equal(w.calls.filter(([url,d])=>url==="/api/storyboard-batch"&&d.op==="receipt").length,1);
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
