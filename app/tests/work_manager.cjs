// Simulated galleries only. Never call a real Trash helper.
const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const {JSDOM}=require("jsdom");
const root=process.env.SG_TEST_RESOURCES||path.resolve(__dirname,"..");
const w=new JSDOM('<html lang="zh"><span id="histCount"></span><span id="imCount"></span><video id="resultVideo"></video><div id="emptyState"></div></html>',{runScripts:"outside-only"}).window;
const $=id=>w.document.getElementById(id),cards=()=>Array.from($("wmList").children);
w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
w.HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new w.Event("close"));};
w.HTMLMediaElement.prototype.pause=w.HTMLMediaElement.prototype.load=()=>{};
const files=["one","two","three","four"].map((prompt,i)=>({name:"20270102-120000-0000000"+i+".mp4",settings:{seed:i,prompt}}));
const pics=files.map(x=>({name:x.name.replace(".mp4",".png")}));
let calls=[],stop=false;
Object.assign(w,{$,state:{history:files,activeJobs:["active"]},imState:{selected:pics[0],lastJob:pics[0].name.slice(0,-4)},
  selectPicture:pic=>w.imState.selected=pic,refreshImages:async()=>{},loadHistory:async()=>{},
  async api(url,req){
    if(url==="/api/history")return {items:files};
    if(url==="/api/images")return {items:pics};
    assert.equal(url,"/api/history/trash");
    const {name}=JSON.parse(req.body);
    calls.push(name);
    if(name===files[1].name)throw Error("busy");
    if(stop)$("wmStop").click();
    return {ok:true};
  }});
w.eval(["media_views.js","work_manager.js"].map(f=>fs.readFileSync(path.join(root,"ui",f),"utf8")).join("\n;"));
(async()=>{
  await $("manageWorks").onclick();
  assert.equal(cards().length,4);
  assert.ok(!$("wmList").textContent.includes("正在读取"));
  cards()[0].click();cards()[2].dispatchEvent(new w.MouseEvent("click",{shiftKey:true}));
  assert.match($("wmCount").textContent,/3 \/ 4/);
  $("wmInvert").click();assert.equal(cards()[3].getAttribute("aria-pressed"),"true");
  $("wmSearch").value="two";$("wmSearch").oninput();
  assert.equal(cards().length,1);assert.ok($("wmReview").disabled);
  $("wmAll").click();$("wmReview").click();$("wmBack").click();
  assert.equal(calls.length,0);
  $("wmSearch").value="";$("wmSearch").oninput();$("wmAll").click();
  cards()[3].click();$("wmReview").click();
  assert.equal(cards().length,3);
  $("resultVideo").src="http://localhost/api/output/"+files[0].name;
  await $("wmConfirm").onclick();
  assert.deepEqual(calls,files.slice(0,3).map(f=>f.name));
  assert.equal(cards().length,2);
  assert.match(cards()[0].textContent,/busy/);assert.equal(cards()[0].getAttribute("aria-pressed"),"true");
  assert.equal($("resultVideo").hasAttribute("src"),false);
  assert.equal(w.state.activeJobs.length,1);
  $("wmClose").click();await $("managePictures").onclick();
  $("wmAll").click();$("wmClear").click();assert.ok($("wmReview").disabled);
  $("wmAll").click();$("wmReview").click();stop=true;
  await $("wmConfirm").onclick();
  assert.deepEqual(calls.slice(3),[pics[0].name]);
  assert.equal(w.imState.selected,null);assert.equal(w.imState.lastJob,null);
  assert.match($("wmCount").textContent,/3 \/ 3/);
  assert.match($("wmMessage").textContent,/已停止/);
  console.log("PASS gallery batch selection, filter, review, partial errors, image/video refresh and stop");
  w.close();
})().catch(e=>{console.error(e);w.close();process.exitCode=1});
