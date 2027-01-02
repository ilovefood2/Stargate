// Isolated task manager. No API outside this mock, no job ever runs.
const {JSDOM}=require("jsdom"), assert=require("node:assert/strict"), fs=require("node:fs"), path=require("node:path");
const root=process.env.SG_TEST_RESOURCES||path.resolve(__dirname,"..");
const dom=new JSDOM('<html lang="zh"><body><span id="histCount"></span></body></html>',{runScripts:"outside-only"});
const w=dom.window, $=i=>w.document.getElementById(i);
w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
w.HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new w.Event("close"));};
const items=Array.from({length:45},(_,i)=>({id:'20261231-000000-'+String(i).padStart(8,'0'),
  mode:i===0?"excerpt":"ref2v",status:i===1?"running":i===2?"queued":i===3?"other":i>39?"error":"done",
  retry:i>=4,prompt:i===44?"<b>test</b>":"test",seed:42,gpu:"H100",provider:"hyperstack"}));
let pause=false,confirm=false,requests=[],submitted=[];
w.api=async(url,req)=>{
  assert.equal(url,"/api/tasks");
  if(!req)return {items,paused:pause};
  const b=JSON.parse(req.body);requests.push(b);
  if(b.action==="recipe")return {provider:"hyperstack",body:{params:{prompt:b.id,seed:42}}};
  if(b.action==="pause"){pause=b.paused;return {paused:pause};}
  return {results:b.items.map(i=>({id:i.id,ok:true}))};
};
w.studioLocale={confirm:()=>confirm};
w.stargateCompute={provider:()=>"hyperstack"};
w.videoCloud={submit:async body=>{submitted.push(body);return {job_id:"ok"+submitted.length}}};
w.eval(`const $=i=>document.getElementById(i),state={activeJobs:[]};function syncGenerateButton(){}function startJobPolling(){}function loadHistory(){}function pollActiveJobs(){}function addGenPlaceholder(){}\n`+fs.readFileSync(path.join(root,"ui/task_manager.js"),"utf8"));
(async()=>{
  await $("tmOpen").onclick();
  assert.equal($("tmList").children.length,40);
  $("tmNext").click();assert.equal($("tmList").children.length,5);
  assert.equal($("tmList").querySelectorAll("b").length,0);
  $("tmMatch").click();assert.match($("tmSelected").textContent,/44/);
  $("tmTabs").querySelector('[value="error"]').click();
  assert.equal($("tmList").children.length,5);
  assert.ok($("tmRetry").disabled);
  $("tmAll").click();assert.equal($("tmRetry").disabled,false);
  await $("tmTrash").onclick();assert.equal(requests.length,0);
  confirm=true;
  await $("tmRetry").onclick();
  assert.equal(submitted.length,5);assert.ok(submitted.every(x=>x.params.seed===42));
  $("tmTabs").querySelector('[value="active"]').click();
  $("tmMatch").click();assert.ok($("tmTrash").disabled);
  await $("tmCancel").onclick();
  assert.deepEqual(requests.at(-1).items.map(x=>x.status),["running","queued"]);
  await $("tmPause").onclick();assert.ok(pause);assert.match($("tmOpen").textContent,/已暂停/);
  await $("tmPause").onclick();assert.ok(!pause);
  $("tmTabs").querySelector('[value="done"]').click();
  $("tmSearch").value=items[0].id;$("tmSearch").oninput();
  assert.equal($("tmList").children.length,1);
  $("tmList").querySelector("input").click();assert.ok($("tmRetry").disabled);
  await $("tmTrash").onclick();assert.equal(requests.at(-1).items[0].id,items[0].id);
  $("tmClose").click();assert.equal($("taskManager").open,false);
  Object.assign(items[1],{mode:"viggle_2x",progress:34,relay_file:{original:"source.mp4"},saved_frames:15,total_frames:44});
  Object.assign(items[40],{mode:"viggle_2x",saved_tiles:3,saved_frames:0,total_frames:44});
  w.updateUpscaleStatus(items[1].id,items[1]);
  assert.match($("relayStatus").textContent,/34%/);
  await $("relayStatus").onclick();
  assert.equal($("tmKind").value,"upscale");
  assert.equal($("tmList").children.length,2);
  assert.match($("tmList").textContent,/source.mp4/);
  assert.match($("tmList").textContent,/15 \/ 44/);
  assert.match($("tmList").textContent,/续跑/);
  assert.equal($("tmList").querySelector("progress").value,34);
  w.updateUpscaleStatus(items[1].id,{status:"done"});
  assert.equal($("relayStatus").textContent,"强化状态");
  $("tmClose").click();
  console.log("PASS task filters, pagination, active protection, stop, trash, pause and reviewed retries");
  w.close();
})().catch(e=>{console.error(e);w.close();process.exitCode=1});
