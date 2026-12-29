// Mock only loopback API requests. Never dispatch a provider job.
const {JSDOM}=require("jsdom"),fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
(async()=>{
  const dom=new JSDOM('<html lang="en"><body><section><button id="btnGenerate"></button><p class="disclaimer">Local</p></section></body></html>',
    {runScripts:"outside-only"});
  let retained=null,confirmRelease=false;
  const w=dom.window,$=id=>w.document.getElementById(id),calls=[],native=[];
  w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
  w.HTMLDialogElement.prototype.close=function(answer){this.open=false;this.returnValue=answer;this.dispatchEvent(new w.Event("close"))};
  const tick=()=>new Promise(r=>setImmediate(r));
  Object.assign(w,{$,confirm:()=>confirmRelease,API:"/mock",studioEnglish:{},checkService(){},toast(message){throw Error(message)},
    webkit:{messageHandlers:{folders:{postMessage:x=>native.push(x)}}},
    async api(url,opts){
      const body=JSON.parse(opts?.body||"{}");
      calls.push({url,body});
      if(url==="/api/cloud/web")return {connected:true,runtimes:[
        {ref:"a".repeat(64),gpu:"L4",shape:"STANDARD",compatible:true},
        {ref:"b".repeat(64),gpu:"A100",shape:"STANDARD",compatible:false}]};
      if(url==="/api/cloud/release"){retained=null;return {ok:true}}
      if(url==="/api/cloud")return {colab_runtime:retained,installed:{colab:true,runpod:true,modal:true,deepinfra:true,deepinfra_ssh:true},ssh:{key:true,rates:{H200:27.92,B200:39.12,B300:47.12}},tools:"/path with spaces",
        colab_high_ram:["A100","T4"],gpus:{colab:["A100","H100","G4","L4","T4"],runpod:["H100","H200","A100"],modal:["H100","H200","A100"]}};
      if(url==="/api/cloud/ssh-probe"){
        if(!body.fingerprint)return {challenge:{...body,fingerprint:"SHA256:example"}};
        return {node:{id:"verified",target:body,python:"3.12.1",disk:100*1024**3,
          cards:[{gpu:"H200",index:0,total:141000,free:31000},{gpu:"H200",index:1,total:141000,free:140000}]}};
      }
      if(url==="/api/cloud/prepare"&&body.cloud.provider==="deepinfra_ssh")return {
        ticket:"ssh-only",cloud:body.cloud,workbench:true,sshTarget:"user@render.example:22",model:"Remix",
        prompt:"Synthetic",photos:[],width:640,height:384,sampler:"euler",steps:6,windows:2};
      if(url==="/api/cloud/usage")return {connected:true,retained:retained&&{name:retained.name,verified:true},balance:31.5,hourly:1.32,assignments:1,active:["T4"],eligible:["A100","G4","L4","T4"],denied:["H100"]};
      if(url==="/api/cloud/deepinfra")return {connected:true};
      if(url==="/api/cloud/prepare" && ["deepinfra","colab"].includes(body.cloud.provider))return {
        acceleration:body.cloud.provider==="colab"?{en:["BF16 · SDPA","Window cache"],zh:["BF16"]}:null,
        ticket:"only",cloud:{gpu:"H100",...body.cloud,reuse:retained?.name},workbench:true,deepinfra:body.cloud.provider==="deepinfra",
        model:body.cloud.provider==="colab"?"Remix":"Wan",photos:["a.png"],width:640,height:384,
        prompt:"demo",sampler:"lcm",steps:6,windows:2,weights:{adapter:"Pika"},loras:[1],download:42};
      if(url==="/api/cloud/prepare")return {ticket:"single",cloud:body.cloud,prompt:body.params.prompt,
        photos:["first"],model:"pi-H3 1.5",width:768,height:1344,seconds:4,seed:21};
      return {job_id:"mock"};
    }});
  w.eval(["ssh_gpu.js","cloud.js"].map(name=>fs.readFileSync(path.join(__dirname,"..","ui",name),"utf8")).join("\n;\n")+";window.compute=videoCloud");
  const data={params:{mode:"i2v",prompt:"<img src=x>",image_path:"a.png",cloud_render:{provider:"modal"}}};
  await w.compute.submit(data);
  assert.equal(calls[0].url,"/api/generate");
  $("computeButton").click();await tick();
  const change=(id,value)=>{const e=$(id);e.value=value;e.dispatchEvent(new w.Event("change"))};
  change("computeProvider","colab");
  assert.doesNotMatch($("computeGPU").textContent,/H200/);
  assert.equal($("computeGPU").value,"A100");
  assert.equal($("colabRAM").hidden,false);
  assert.equal($("computeKeep").checked,false);
  assert.equal($("colabIndicator").hidden,true);
  assert.ok($("colabRAM").querySelector("input:checked:disabled"));
  $("computeLogin").click();assert.deepEqual(native,["cloudLogin:colab"]);
  assert.equal($("computeCache").checked,false);
  change("computeProvider","modal");
  change("computeGPU","H200");
  $("computeRate").value="4";
  $("computeApply").click();
  const cancel=w.compute.submit(data);await tick();
  assert.equal(calls.at(-1).url,"/api/cloud/prepare");
  assert.equal($("reviewPrompt").textContent,data.params.prompt);
  assert.equal($("reviewPrompt").querySelector("img"),null);
  assert.equal($("reviewPhotos").children.length,1);
  assert.equal($("reviewCancel"),w.document.activeElement);
  $("reviewCancel").click();await assert.rejects(cancel,/cancelled/);
  assert.equal(calls.at(-1).url,"/api/cloud/discard");
  const submit=w.compute.submit(data);await tick();
  assert.match($("reviewGPU").textContent,/Modal · H200/);
  assert.match($("reviewPrice").textContent,/3.00 USD/);
  $("reviewApprove").click();await submit;
  assert.deepEqual(calls.at(-1),{url:"/api/cloud/confirm",body:{ticket:"single"}});
  $("computeButton").click();await tick();
  change("computeProvider","local");$("computeApply").click();
  await w.compute.submit(data);
  assert.equal(calls.at(-1).url,"/api/generate");
  $("computeButton").click();await tick();
  change("computeProvider","colab");
  assert.equal($("computeProfile").parentElement.hidden,true);
  $("computeBalance").click();await tick();
  assert.match($("computeAccount").textContent,/31.5 CU/);
  assert.match($("computeAccount").textContent,/T4/);
  assert.equal($("computeGPU").value,"A100");
  assert.ok([...$("computeGPU").options].find(o=>o.value==="H100").disabled);
  assert.match([...$("computeGPU").options].find(o=>o.value==="auto").textContent,/A100/);
  for(const card of ["G4","L4","T4"]){
    change("computeGPU",card);
    assert.equal($("computeApply").disabled,false);
    assert.equal($("colabHighRAM").hidden,card!=="T4");
    assert.match($("colabGPUHint").textContent,card==="G4"?/RTX PRO 6000/:/Limited VRAM/);
    $("computeApply").click();
    const pending=w.compute.submit(data);await tick();
    assert.equal(calls.at(-1).body.cloud.gpu,card);
    assert.equal(calls.at(-1).body.cloud.high_ram,card==="T4");
    assert.match($("reviewGPU").textContent,card==="T4"?/High-RAM/:/Fixed RAM/);
    if(card!=="G4")assert.match($("reviewJob").textContent,/Limited VRAM/);
    $("reviewCancel").click();await assert.rejects(pending,/cancelled/);
    $("computeButton").click();await tick();
    assert.equal($("computeGPU").value,card);
  }
  change("computeGPU","A100");
  $("computeApply").click();
  const wb=w.compute.submit(data);await tick();
  assert.equal(calls.at(-1).body.cloud.profile,"workbench");
  assert.equal(calls.at(-1).body.cloud.gpu,"A100");
  assert.equal(calls.at(-1).body.cloud.high_ram,true);
  assert.match($("reviewGPU").textContent,/High-RAM/);
  assert.match($("reviewGPU").textContent,/lcm × 6/);
  assert.match($("reviewModels").textContent,/Pika/);
  assert.equal($("reviewCUDA").hidden,false);
  assert.match($("reviewCUDA").textContent,/BF16 · SDPA/);
  $("reviewCancel").click();await assert.rejects(wb,/cancelled/);
  $("computeButton").click();await tick();
  assert.equal($("computeKeep").disabled,false);
  $("computeKeep").click();
  $("computeApply").click();
  const first=w.compute.submit(data);await tick();
  assert.equal(calls.at(-1).body.cloud.keep,true);
  assert.equal(calls.at(-1).body.cloud.cache,false);
  assert.match($("computeReview").textContent,/Release manually/);
  assert.doesNotMatch($("computeReview").textContent,/GPU release request/);
  $("reviewApprove").click();await first;
  retained={name:"sg123456abcdef",gpu:"A100",state:"ready",cache:false};
  w.compute.syncRuntime({colab_runtime:retained});
  assert.equal($("colabIndicator").hidden,false);
  $("colabIndicator").click();await tick();
  assert.equal($("computeKeep").checked,true);
  assert.equal($("computeKeep").disabled,true);
  assert.match($("colabSessionName").textContent,/sg123456abcdef/);
  $("computeBalance").click();await tick();
  assert.match($("computeAccount").textContent,/Verified runtime sg123456abcdef/);
  w.compute.syncRuntime({colab_runtime:retained,colab_busy:true});
  assert.equal($("colabRelease").disabled,true);
  w.compute.syncRuntime({colab_runtime:retained,colab_busy:false});
  $("computeClose").click();
  const next=w.compute.submit(data);await tick();
  assert.match($("reviewGPU").textContent,/Reuse sg123456abcdef/);
  $("reviewCancel").click();await assert.rejects(next,/cancelled/);
  $("computeButton").click();await tick();
  change("computeProvider","local");$("computeApply").click();
  $("colabIndicator").click();await tick();
  assert.equal($("colabSession").hidden,false);
  const before=calls.length;
  $("colabRelease").click();await tick();
  assert.equal(calls.length,before);
  confirmRelease=true;
  $("colabRelease").click();await tick();
  assert.deepEqual(calls.at(-1),{url:"/api/cloud/release",body:{name:"sg123456abcdef"}});
  assert.match($("colabReleaseInfo").textContent,/Release confirmed/);
  assert.equal($("colabIndicator").hidden,true);
  change("computeProvider","colab");
  $("computeWeb").click();await tick();
  assert.equal(calls.at(-1).url,"/api/cloud/web");
  assert.equal($("computeApply").disabled,true);
  assert.equal($("webTargets").options[2].disabled,true);
  change("webTargets","a".repeat(64));
  assert.equal($("computeGPU").value,"L4");
  assert.equal($("computeGPU").disabled,true);
  assert.equal($("computeApply").disabled,false);
  assert.equal($("managedKeep").hidden,true);
  $("computeApply").click();
  const webPlan=w.compute.submit(data);await tick();
  assert.equal(calls.at(-1).body.cloud.gpu,"L4");
  assert.equal(calls.at(-1).body.cloud.web,"a".repeat(64));
  assert.equal(calls.at(-1).body.cloud.keep,true);
  assert.match($("reviewGPU").textContent,/Web aaaaaaaaaa/);
  assert.match($("computeReview").textContent,/Manage sessions/);
  assert.doesNotMatch($("computeReview").textContent,/GPU release request/);
  $("reviewCancel").click();await assert.rejects(webPlan,/cancelled/);
  $("computeButton").click();await tick();await tick();
  assert.equal($("computeWeb").checked,true);
  assert.equal($("computeGPU").value,"L4");
  $("computeWeb").click();
  assert.equal($("computeGPU").disabled,false);
  change("computeProvider","deepinfra");
  assert.equal($("computeGPU").parentElement.hidden,true);
  assert.equal($("colabRAM").hidden,true);
  assert.equal($("computeResolution").parentElement.hidden,false);
  $("computeLogin").click();assert.equal(native.at(-1),"cloudLogin:deepinfra");
  $("computeBalance").click();await tick();
  assert.match($("computeAccount").textContent,/Connected/);
  $("computeApply").click();
  const hosted=w.compute.submit(data);await tick();
  assert.deepEqual(Object.keys(calls.at(-1).body.cloud).sort(),["minutes","provider","resolution"]);
  assert.match($("reviewGPU").textContent,/DeepInfra/);
  assert.equal($("reviewCUDA").hidden,true);
  $("reviewApprove").click();await hosted;
  assert.deepEqual(calls.at(-1).body,{ticket:"only"});
  $("computeButton").click();await tick();
  change("computeProvider","deepinfra_ssh");
  assert.equal($("computeProfile").parentElement.hidden,true);
  assert.equal($("computeApply").disabled,true);
  assert.match($("sshPrices").textContent,/H200 \$27.92/);
  assert.match($("sshEstimate").textContent,/4.65/);
  $("sshAddress").value="user@render.example";
  $("sshAddress").dispatchEvent(new w.Event("input"));
  $("sshConnect").click();await tick();
  assert.match($("sshFingerprint").textContent,/SHA256/);
  assert.equal($("computeApply").disabled,true);
  assert.equal($("sshConnect").disabled,true);
  $("sshTrustCheck").click();$("sshConnect").click();await tick();
  assert.equal($("computeApply").disabled,false);
  assert.equal($("computeGPU").value,"1");
  assert.equal($("computeRate").value,"27.92");
  $("computeRate").value="24";
  $("computeApply").click();
  assert.equal(w.compute.usesWorkbench(),true);
  const ssh=w.compute.submit(data);await tick();
  assert.equal(calls.at(-1).body.cloud.node_id,"verified");
  assert.equal(calls.at(-1).body.cloud.index,1);
  assert.equal(calls.at(-1).body.cloud.rate,24);
  assert.match($("reviewGPU").textContent,/user@render.example:22/);
  assert.match($("reviewPrice").textContent,/18.00 USD/);
  assert.doesNotMatch($("computeReview").textContent,/release request/);
  $("reviewCancel").click();await assert.rejects(ssh,/cancelled/);
  dom.window.close();
  console.log("Cloud review UI passed");
})().catch(err=>{console.error(err);process.exitCode=1});
