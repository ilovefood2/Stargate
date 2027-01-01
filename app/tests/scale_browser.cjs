// jsdom smoke test. No live gallery, queue or network is used.
const {JSDOM}=require("jsdom");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
(async()=>{
  const dom=new JSDOM(`<html lang="en"><body>
    <dialog id="sgFilm"><select id="sfWork"><option>work.mp4</option></select>
      <video id="sfPlayer"></video>
      <div class="sfSide"><h3>Extend</h3><div class="sgLine"><select id="sfAction"></select></div></div>
    </dialog></body></html>`,{runScripts:"outside-only"});
  const w=dom.window,$=id=>w.document.getElementById(id);
  const tick=()=>new Promise(r=>setImmediate(r));
  w.HTMLDialogElement.prototype.close=function(){this.open=false;};
  let request, available=false,relay=0,decoder=0;
  Object.defineProperties($("sfPlayer"),{videoWidth:{value:1920},videoHeight:{value:1080}});
  Object.assign(w,{$,state:{activeJobs:[]},toast(){},syncGenerateButton(){},startJobPolling(){},addGenPlaceholder(){},
    async api(route,options) {
      if (route==="/api/model-paths") return {items:{relay:{bytes:relay},decoder:{bytes:decoder},seedvr2:{bytes:available?1:0},swiftvr:{bytes:0}}};
      assert.equal(route,"/api/generate");
      request=JSON.parse(options.body);
      return {job_id:"mock"};
    }});
  w.eval(fs.readFileSync(path.join(__dirname,"..","ui","scale.js"),"utf8"));
  $("sgFilm").open=true;
  await tick();assert.ok($("sxGo").disabled);
  $("sgFilm").close();available=true;
  $("sgFilm").open=true;
  await tick();assert.equal($("sxGo").disabled,false);
  assert.throws(()=>$("sgFilm").pairScale({width:3840,height:1080}),/4K/);
  assert.equal($("sgFilm").pairScale({width:1472,height:1312}).body.params.factor,2);
  $("sxFactor").value="4";$("sxFactor").onchange();
  assert.ok($("sxGo").disabled);
  $("sxFactor").value="1.5";$("sxFactor").onchange();
  $("sxGo").click();await tick();
  assert.deepEqual(request.params,{mode:"metal_scale",scale_model:"seedvr2",factor:1.5,
    source_video:"work.mp4",scale_window:9});
  assert.deepEqual(w.state.activeJobs,["mock"]);
  assert.equal($("sgFilm").open,false);
  const options=()=>Array.from($("sxModel").options,o=>o.value).filter(Boolean);
  available=false;relay=1;
  $("sgFilm").open=true;await tick();
  assert.deepEqual(options(),[],"incomplete RelayVSR must stay hidden");
  assert.ok($("sxGo").disabled);
  decoder=1;$("sgFilm").close();$("sgFilm").open=true;await tick();
  assert.deepEqual(options(),["relay"]);
  assert.equal($("sxFactor").value,"2");
  assert.ok($("sxFactor").disabled&&$("sxWindow").hidden);
  assert.match($("sxHelp").textContent,/24 fps/);
  assert.throws(()=>$("sgFilm").pairScale({width:512,height:240,seconds:121}),/120/);
  assert.equal($("sgFilm").pairScale({width:512,height:240}).body.params.mode,"viggle_2x");
  $("sxGo").click();await tick();
  assert.deepEqual(request.params,{mode:"viggle_2x",seed:-1,source_video:"work.mp4"});
  let provider="hyperstack",tela=false;
  w.stargateCompute={provider:()=>provider,engine:()=>"CUDA",tela:()=>tela};
  $("sgFilm").open=true;await tick();
  assert.deepEqual(options(),["seedvr2","swiftvr","relay"]);
  $("sxModel").value="relay";$("sxModel").onchange();
  assert.throws(()=>$("sgFilm").pairScale({width:3840,height:2160}),/1080p/);
  tela=true;w.dispatchEvent(new w.Event("computechange"));
  assert.deepEqual(options(),["seedvr2","relay"]);
  provider="local";tela=false;w.dispatchEvent(new w.Event("computechange"));await tick();
  assert.deepEqual(options(),["relay"]);
  console.log("Scale offline UI passed");
  dom.window.close();
})().catch(e=>{console.error(e);process.exitCode=1});
