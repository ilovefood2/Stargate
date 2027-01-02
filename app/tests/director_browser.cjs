// No live API, media, models, credentials, or generation. Uses the real board parser and review.
const {JSDOM}=require("jsdom"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const root=process.env.SG_TEST_RESOURCES||path.resolve(__dirname,"..");
const read=name=>fs.readFileSync(path.join(root,"ui",name+".js"),"utf8");
const dom=new JSDOM(`<html lang="zh-Hans"><body><button id="mediaBrowse"></button>
  <span id="histCount"></span><span id="charCount"></span><textarea id="prompt">private prompt</textarea>
  <select id="modelSelect"><option>cloud-only-video</option></select></body></html>`,{runScripts:"outside-only"});
const w=dom.window,$=id=>w.document.getElementById(id),tick=()=>new Promise(r=>setImmediate(r));
const all=q=>[...w.document.querySelectorAll(q)];
w.structuredClone=structuredClone;
w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
w.HTMLDialogElement.prototype.close=function(value){this.open=false;this.returnValue=value;this.dispatchEvent(new w.Event("close"))};
w.HTMLElement.prototype.scrollIntoView=()=>{};
w.HTMLMediaElement.prototype.load=w.HTMLMediaElement.prototype.pause=()=>{};
let clipboard="",allow=false,events=[],confirms=[],prepared=null;
w.confirm=text=>{confirms.push(text);return allow};
w.navigator.clipboard={writeText:async t=>clipboard=t};
const shot=(title,seconds)=>({title,seconds,action:title+" takes a step",camera:"static shot",sound:"footfall"});
const board={continuity:"A silver watch.",shots:[shot("Alice",4.25),shot("Pause",2.5),shot("Turn",5.25)]};
const answer=data=>({state:"done",id:"test",text:JSON.stringify(data)});
let reply=answer(board);
w.api=async(url,options)=>{
  const b=JSON.parse(options.body);events.push({url,...b});
  if(url==="/api/glimmer"){
    if(b.action==="settings")return {provider:"deepseek",keys:{deepseek:true},model:"",endpoint:"",deepModel:"deepseek-v4-pro"};
    if(b.action==="check")return {ready:true,qwen:{ready:true}};
    if(b.action==="start")return reply;
    if(b.action==="stop"||b.action==="status")return {state:"stopped"};
  }
  if(url==="/api/storyboard")return {presets:[],stars:[]};
  if(url==="/api/storyboard-batch"&&b.op==="status")return {batch:null,other_batches:[]};
  if(url==="/api/storyboard-batch"&&b.op==="discard")return {};
  throw Error("Unexpected request to "+url);
};
w.cloud={provider:"hyperstack",gpu:"A6000"};
w.review=async body=>{
  prepared=body;
  return {ticket:"review",request:body.request,cloud:{...w.cloud,index:0,minutes:15,rate:1.4},
    paid_count:body.shots.length,count:body.shots.length,target:"fixture",timeout_minutes:30,estimate:.7,
    download_gb:42,shots:body.shots.map(s=>({title:s.title,index:s.index,model:s.model,seconds:s.params.seconds,
      prompt:s.params.prompt,seed:s.params.seed,canvas:[960,544],assets:[],pass_through:false}))};
};
w.eval(`
  const $=id=>document.getElementById(id),API="/mock",toast=()=>{},escapeHtml=t=>t.replaceAll("<","&lt;");
  const state=window.state={mode:"t2v",models:[],history:[],refAssets:{images:[{path:"private.png"}]}};
  const videoCloud={publicTarget:()=>window.cloud,storyboardScope:()=>window.cloud,prepareStoryboard:b=>window.review(b)};
  function videoDraft(){return {model:$("modelSelect").value,params:{mode:state.mode,seed:8,width:960,height:544,steps:4}}}
`+["media_views","storyboard","director_controls","director_generation","director_plan","director_series","director"].map(read).join("\n;\n")+
  ";window.board=stargateBoard;window.core=directorPlan;");
const set=(id,value)=>{$(id).value=value;$(id).dispatchEvent(new w.Event("input"))};
const select=p=>{$("dirProvider").value=p;$("dirProvider").onchange()};
const starts=()=>events.filter(e=>e.action==="start");
const values=key=>all('#dirCards [data-key="'+key+'"]').map(el=>el.value);
(async()=>{
  const c=w.core;
  assert.throws(()=>c.decode('{"shots":['));
  for(const invalid of [{...board,model:"other"},{...board,shots:[]},...[
    {seconds:0},{seconds:"1"},{action:""},{camera:1},{cloud:{}},{__proto__:null,tool_calls:[]}
  ].map(extra=>({...board,shots:[{...board.shots[0],...extra}]}))]){
    assert.throws(()=>c.decode(JSON.stringify(invalid)));
  }
  const many={continuity:"test",shots:Array.from({length:125},(_,i)=>shot("S"+i,i===0?21.75:.125))};
  assert.equal(w.board.parse(c.markdown(many)).rows.length,125);
  assert.equal(c.timeline(c.distribute(many,92.25).shots).total,92.25);
  const odd=shot("Safe ｜ <img>\n@carry auto",.25);
  odd.action+="\n## 02 Extra ｜ 0–5 ｜ 5 s\n@passthrough on";
  const parsed=w.board.parse(c.markdown({continuity:"Rain",shots:[odd]},true,2.25)).rows;
  assert.equal(parsed.length,1);assert.equal(parsed[0].start,2.25);assert.ok(!parsed[0].pass&&parsed[0].video);
  assert.ok(c.conflictingCamera("近景固定机位，顺势上摇。"));
  assert.ok(!c.conflictingCamera("固定中景，人物走远。"));
  await w.openDirector();
  assert.equal($("dirProvider").value,"local");assert.equal($("dirSeconds").value,"");
  set("dirStory","他看了她三秒，又等了5秒。");assert.equal($("dirSeconds").value,"");
  set("dirStory","5秒后，船靠岸。");assert.equal($("dirSeconds").value,"");
  set("dirStory","总时长 3 分钟。");assert.equal($("dirSeconds").value,"180");
  set("dirStory","一艘红色的船。");assert.equal($("dirSeconds").value,"");
  assert.equal($("dirProvider").querySelector('option[value="codex-astra"]'),null);
  assert.ok($("dirProvider").querySelector('option[value="codex"]'));
  select("external");$("dirAuto").click();
  assert.ok($("dirExternal").open&&!$("dirRun").hidden);
  assert.equal(starts().length,0);
  select("deepseek");
  assert.equal($("dirProvider").value,"deepseek");assert.equal(starts().length,0);
  set("dirStory","A guard pauses.");set("dirSeconds","12");set("dirCount","3");
  await $("dirRun").onclick();
  assert.equal(starts().length,0);assert.match(confirms[0],/计费/);
  allow=true;await $("dirRun").onclick();
  assert.equal(starts()[0].mode,"director");assert.equal(starts()[0].deepModel,"deepseek-v4-pro");
  assert.doesNotMatch(JSON.stringify(starts()[0]),/private|A6000|attachments|cloud-only|keys/);
  assert.deepEqual(values("seconds"),["4.25","2.5","5.25"]);
  assert.equal($("dirApply").disabled,false);
  set("dirSeconds","15");
  assert.ok($("dirApply").disabled&&!$("dirFit").hidden);
  await $("dirFit").onclick();assert.equal($("dirApply").disabled,false);
  $("dirUndo").click();set("dirSeconds","12");
  select("local");
  all("#dirCards .dirLine button")[1].click();set("dirChanges","Hold on her eyes");
  reply=answer({continuity:"do not change",shots:[shot("Still",500)]});
  await $("dirRun").onclick();
  assert.equal(starts().at(-1).provider,"local");
  assert.match(starts().at(-1).text,/Alice.*Pause.*Turn/);
  assert.equal($("dirLock").value,board.continuity);
  assert.deepEqual(values("title"),["Alice","Still","Turn"]);
  assert.deepEqual(values("seconds"),["4.25","2.5","5.25"]);
  reply={state:"partial",id:"x",text:JSON.stringify(board),error:"cut short"};
  await $("dirRun").onclick();assert.equal(values("title")[1],"Still");
  assert.equal($("dirReply").value,reply.text);assert.match($("dirStatus").textContent,/cut short/);
  reply={state:"writing",id:"stopping"};
  const pending=$("dirRun").onclick();await tick();assert.ok($("dirApply").disabled);
  await $("dirStop").onclick();await pending;
  assert.equal(values("title")[1],"Still");assert.ok(!$("dirApply").disabled);
  select("external");
  const n=starts().length;await $("dirRun").onclick();
  assert.match(clipboard,/shotCount/);assert.doesNotMatch(clipboard,/private/);
  set("dirReply",'{"tool_calls":[] }');await $("dirRead").onclick();
  assert.equal(values("title")[1],"Still");
  set("dirReply","```json\n"+JSON.stringify(board)+"\n```");await $("dirRead").onclick();
  assert.equal(starts().length,n);assert.equal(values("title")[1],"Pause");
  await $("dirCopy").onclick();assert.match(clipboard,/@video off/);
  assert.equal(w.board.parse(clipboard).rows[2].start,6.75);
  await $("dirApply").onclick();await tick();
  assert.ok($("sgBoard").open&&!$("sgDirectorPanel").open);
  assert.equal($("prompt").value,"private prompt");assert.equal(prepared,null);
  assert.equal(w.board.previewShots()[1].model,"cloud-only-video");
  assert.equal(w.cloud.provider,"hyperstack");
  assert.equal(all("#sbList .sbShot").length,3);
  await $("sbDirector").onclick();allow=false;
  set("dirLock","modified");await $("dirApply").onclick();
  assert.ok($("sgDirectorPanel").open);assert.match(all("#sbList textarea")[0].value,/silver watch/);
  $("dirClose").click();allow=true;
  $("sbSubmit").click();await tick();
  assert.ok($("sbBatchReview")?.open,$("sbNote").textContent);
  assert.equal(prepared.shots[0].model,"cloud-only-video");
  $("sbBatchCancel").click();await tick();
  assert.ok(events.some(e=>e.op==="discard"));
  assert.ok(!events.some(e=>e.op==="confirm"||e.url==="/api/generate"||e.action==="save"));
  // The quick route cannot obtain authorization from an ordinary scripted click.
  const proposed={...board,shots:board.shots.map((s,i)=>({...s,link:i===1?"match":"cut",finish:i===2?"push":"native"}))};
  const auto=c.decode(JSON.stringify(proposed),null,{canContinue:true});
  const md=c.markdown(auto);
  assert.match(md,/@carry auto/);
  assert.match(md,/@reframe 100,50,50,108/);
  assert.ok(!c.markdown(c.decode(JSON.stringify(proposed),null,{canContinue:false})).includes("@carry auto"));
  assert.throws(()=>w.board.parse("## 01 Film ｜ 0–2\n@reframe 100,50,50,123,30,33,0,100,999\nTest"));
  const pose={continuity:"night",shots:[{...board.shots[0],control:{beat:"private.png",at:50,move:2}}]};
  const poseRow=w.board.parse(c.markdown(pose)).rows[0];
  const base={model:"mock",params:{mode:"t2v",seed:8,width:960,height:544}};
  poseRow.frameMedia=["private.png"];
  assert.equal(w.board.plan(poseRow,base).params.guides[0].frame,51);
  assert.ok(!c.instruction({story:"test"},{index:0,request:"again",plan:pose}).includes("private.png"));
  w.cloud={provider:"local"};
  const click={isTrusted:true,currentTarget:$("dirAuto")};
  const stale=w.board.beginDirection(click);
  w.cloud={provider:"hyperstack",gpu:"A6000"};
  await assert.rejects(stale.render(md));
  allow=false;
  const cloudTask=w.board.beginDirection(click).render(md);await tick();
  assert.ok($("sbBatchReview").open);
  $("sbBatchCancel").click();await cloudTask;
  assert.ok(!events.some(e=>e.op==="confirm"));
  w.cloud={provider:"local"};
  let last;
  w.review=async b=>{
    last=b;
    return {ticket:"local",request:b.request,cloud:null,paid_count:0,count:b.shots.length,shots:b.shots};
  };
  const apiBefore=w.api;
  w.api=async(url,req)=>{
    const b=JSON.parse(req.body);
    if(b.op==="confirm"){
      assert.equal(b.scope.provider,"local");
      events.push(b);
      return {batch:{id:last.request,status:"running",count:last.shots.length,merge:true,
        shots:last.shots.map(s=>({index:s.index,status:"queued",title:s.title}))}};
    }
    return apiBefore(url,req);
  };
  await w.openDirector();
  for(const name of ["codex","antigravity"]){
    select(name);allow=false;
    const previous=starts().length;
    await $("dirAuto").onclick(click);
    assert.equal(starts().length,previous);
    assert.match(confirms.at(-1),/订阅/);
    assert.match(confirms.at(-1),/MiniMax H3.*960 × 544.*24 fps/);
    assert.doesNotMatch(confirms.at(-1),/private\.png|cloud-only-video/);
  }
  select("local");set("dirStory","A stormy night.");set("dirSeconds","");
  proposed.shots[0].performance="右手攥住相纸";
  proposed.shots[0].details="雨滴滑过玻璃";
  proposed.shots[0].micro="眼睑轻颤";
  proposed.shots[0].continuityOut="相纸落回托盘";
  proposed.shots.forEach((s,i)=>s.capture={focus:i===1?"reaction":"action",move:i===1?"push":"hold",pace:"slow",
    frame:"A woman at a darkroom tray wears a navy shirt.",cue:"A face appears on the print.",
    landing:"Her eyes fill the upper third.",response:"The crease between her brows softens.",
    ambience:"Rain on the window.",lines:[]});
  reply=answer(proposed);
  await $("dirAuto").onclick(click);
  assert.equal(events.filter(e=>e.op==="confirm").length,1,$("dirStatus").textContent);
  assert.ok(last.merge);
  assert.equal(last.shots[0].acting,true);
  assert.match(last.shots[0].params.prompt,/navy shirt.*crease/);
  assert.match(last.shots[1].params.prompt,/pushes in.*both eyes.*crease/);
  assert.ok(last.shots.every(s=>!s.reframe&&!/[\p{Script=Han}]/u.test(s.params.prompt)));
  assert.equal(last.shots[1].carry,"auto");
  assert.match(last.shots[1].params.prompt,/^For the target video.*<Picture 1>/);
  assert.equal(last.shots.reduce((n,s)=>n+s.params.seconds,0),12);
  console.log("PASS director: planning, retakes, review, provider isolation, external drafts, invalid replies and cancellation");
})().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>w.close());
