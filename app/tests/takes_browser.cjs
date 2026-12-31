const {JSDOM}=require("jsdom");
const fs=require("node:fs"), path=require("node:path"),assert=require("node:assert/strict");
const load=name=>fs.readFileSync(path.join(__dirname,"..","ui",name),"utf8");
async function test(lang,light) {
  const dom=new JSDOM(`<html lang="${lang}" class="${light?"sgLight":""}"><body>
    <span id="histCount"></span><video id="resultVideo"></video>
    <div class="param-grid"><select id="duration"><option selected>auto</option><option>15</option></select></div>
    <textarea id="prompt">go</textarea><input id="width" value="960"><input id="height" value="544"></body></html>`,
    {runScripts:"outside-only",url:"http://localhost/"});
  const w=dom.window,$=id=>w.document.getElementById(id);
  w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
  w.HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new w.Event("close"))};
  w.HTMLMediaElement.prototype.pause=w.HTMLMediaElement.prototype.load=()=>{};
  const name="20261230-000000-aaaaaaaa.mp4",newer="20261230-000001-bbbbbbbb.mp4";
  const take={width:960,height:544,prompt:"go",style:"portrait",action:"draft",bytes:1234,seeds:[1,2,3],
    parts:[[0,192,192,0],[153,192,192,39],[306,90,84,39]]};
  let rows=[],request;
  const state={mode:"ref2v",activeJobs:[]};
  Object.assign(w,{$,API:"",state,scheduleTiming(){},syncGenerateButton(){},startJobPolling(){},addGenPlaceholder(){},toast(){},
    api:async(url,opts)=>{
      if(url==="/api/history")return {items:rows};
      if(url==="/api/materials")return {items:[{kind:"video",name:"example",path:"input.mp4"}]};
      assert.equal(url,"/api/takes");request=JSON.parse(opts.body);return {job_id:"new"};
    }});
  w.eval(load("longform.js")+";window.lv=longVideo");
  w.eval(load("takes.js"));
  $("lvOn").click();$("lvFace").click();$("lvLoop").click();
  const p={mode:state.mode,prompt:"go"};
  w.lv.apply(p);
  assert.ok(p.longform.chain&&p.longform.face&&p.longform.loop);
  assert.equal(p.length%17,0);
  assert.match($("lvStorage").textContent,/MiB/);
  w.stargateCompute={active:()=>true,provider:()=>"colab"};
  w.dispatchEvent(new w.Event("computechange"));
  w.lv.apply(p);
  assert.equal(p.longform.chain,undefined);
  assert.ok($("lvLocal").hidden);
  await $("takeOpen").onclick();assert.ok(!$("takeEmpty").hidden);
  await $("takeImport").onclick();$("takeFile").value="asset:input.mp4";$("takeIn").value="3.5";
  await $("takeEncode").onclick();assert.deepEqual(request,{action:"import",asset:"input.mp4",in:3.5,out:null});
  rows=[{name:newer,take:{...take,action:"retake",parent:name,start:0,end:0}},{name,take},{name:"other.mp4"}];
  $("resultVideo").src="/api/output/"+name+"?t=33";
  await $("takeOpen").onclick();
  assert.equal($("takeTree").children.length,2);
  assert.equal($("takeTree").firstChild.getAttribute("aria-current"),"true");
  assert.equal($("takeTitle").textContent,lang==="en"?"Long take tree":"长镜头树");
  assert.equal($("takeTone").value,"portrait");
  $("takeTrack").children[1].click();
  $("takeOp").value="branch";$("takeOp").onchange();
  assert.equal($("takeB").value,"2");assert.ok($("takeB").disabled);
  $("takeOffset").value="34";$("takeOffset").onchange();
  $("takeTexts").querySelector("textarea").value="turn";$("takeTexts").querySelector("textarea").oninput();
  await $("takeSubmit").onclick();
  assert.deepEqual(request,{source:name,action:"branch",start:1,end:2,offset:34,prompts:["turn","go"]});
  assert.equal(state.activeJobs[0],"new");assert.ok(!$("takeDialog").open);
  await $("takeOpen").onclick();
  assert.ok($("takeCompare").hidden);$("takeTree").lastChild.click();
  assert.ok(!$("takeCompare").hidden);
  $("takeOp").value="refine";$("takeOp").onchange();
  assert.ok(!$("takeHD").hidden);assert.equal($("takeScale").value,"1.25");
  assert.match($("takeScale").selectedOptions[0].textContent,/1216 × 672/);
  await $("takeSubmit").onclick();assert.equal(request.source,newer);assert.equal(request.strength,.3);
  await $("takeOpen").onclick();
  $("takeOp").value="export";$("takeOp").onchange();
  $("takeQuality").value="fit24";await $("takeSubmit").onclick();
  assert.equal(request.quality,"fit24");assert.equal(request.end,2);
  const styles=load("style.css");
  const theme=styles.split(":root.sgLight {")[light?1:0].split("}")[0];
  assert.ok(theme.includes(light?"--panel: #fff":"--panel: #151925"));
  assert.ok(load("finishing.css").includes("background:var(--panel);color:var(--text)"));
  dom.window.close();
}
(async()=>{for(const lang of ["zh","en"])for(const light of [true,false])await test(lang,light);
console.log("Take tree DOM passed");})().catch(e=>{console.error(e);process.exitCode=1});
