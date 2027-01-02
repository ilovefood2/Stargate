// Full bundled image + compute UI; all queue, SSH and review calls synthetic.
const {JSDOM}=require("jsdom"),fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const base=path.join(__dirname,".."),read=f=>fs.readFileSync(path.join(base,f),"utf8"),tick=()=>new Promise(r=>setImmediate(r));
const dom=new JSDOM(read("ui/index.html"),{url:"http://localhost/mock/",runScripts:"outside-only",pretendToBeVisual:true});
const w=dom.window,$=id=>w.document.getElementById(id),calls=[];
w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
w.HTMLDialogElement.prototype.close=function(answer){this.open=false;this.returnValue=answer;this.dispatchEvent(new w.Event("close"))};
w.HTMLMediaElement.prototype.pause=w.HTMLMediaElement.prototype.load=w.HTMLElement.prototype.scrollIntoView=()=>{};
w.confirm=()=>true;
const cropDraws=[],revoked=[];let fakeFile=0;
w.HTMLImageElement.prototype.decode=async()=>{};
for(const [field,normal,sheet] of [["naturalWidth",2048,1440],["naturalHeight",1152,1088]])
  Object.defineProperty(w.HTMLImageElement.prototype,field,{configurable:true,get(){return this.src.includes("/api/still/")?sheet:normal}});
w.HTMLCanvasElement.prototype.getContext=()=>({drawImage(...args){cropDraws.push(args.slice(1))},clearRect(){},
  getImageData(){return {data:Uint8ClampedArray.from([100,100,100,255])}},putImageData(){}});
w.HTMLCanvasElement.prototype.toBlob=function(fn){fn(new w.Blob(["fixture-pixels"],{type:"image/png"}))};
w.URL.createObjectURL=()=> "blob:fixture-"+(++fakeFile);
w.URL.revokeObjectURL=url=>revoked.push(url);
const ref="a".repeat(32)+".png", mask="b".repeat(32)+".png";
const sheet={job_id:"20261231-001122-aabbccdd",character_sheet:true,image_engine:"edit",width:1440,height:1088,seed:42,steps:40,quantize:4,prompt:"Fictional character",sources:[ref],compute_provider:"local",missing_sources:[]};
const cloudState={installed:{hyperstack:true,deepinfra_ssh:true,deepinfra:true,colab:true,runpod:true,modal:true},
  hyperstack:{key:true,rates:{},node:{id:"fixture-node",target:{address:"ubuntu@fixture.invalid",port:22,fingerprint:"SHA256:fixture"},
    python:"3.12.1",venv:true,disk:100*1024**3,cards:[{gpu:"A100",index:0,total:81920,free:81000}]}},
  ssh:{key:true,rates:{},node:null},tela_gpus:{hyperstack:["A100"],deepinfra_ssh:["H200"]},gpus:{colab:["A100"],hyperstack:["A100"]},colab_high_ram:["A100"]};
let recoverable=null,modelReady=true,unfinished={...sheet,reason:"Old unrelated fixture failure"},items=[{...sheet,name:"20261231-001111-aabbccdd.png"}];
w.fetch=async(url,r)=>{
  const route=new URL(url).pathname.replace("/mock",""),body=JSON.parse(r?.body||"{}");calls.push({route,body});
  let response={};
  if(route==="/api/cloud")response=cloudState;
  else if(route==="/api/images")response={moss:{bytes:1,label:"MOSS-Image SFT",path:"mock-MOSS",runtime:true},model:{bytes:modelReady?1:0,label:"Qwen",path:"mock-Qwen"},h3:{bytes:1,label:"H3",path:"mock-H3"},ideogram:{bytes:1,label:"Ideogram"},items,unfinished,recoverable};
  else if(route==="/api/generate")response={job_id:"local-job"};
  else if(route==="/api/cloud/prepare"){assert.equal(body.params.mode,"image");response={ticket:"cloud-ticket",cloud:body.cloud,workbench:true,photos:[],model:"Synthetic image",width:body.params.width,height:body.params.height,seed:body.params.seed,prompt:body.params.prompt,weights:{base:"fixture"},sheet_views:body.params.character_sheet?4:null,sheet_resume_count:body.params.sheet_resume?3:0}}
  else if(route==="/api/cloud/confirm")response={job_id:"cloud-job"};
  else if(route==="/api/sheet-recovery/manual-profile"){
    assert.equal(body.confirmed,true);
    response={ok:true,checkpoint:{job_id:"20270101-010203-bbbbbbbb",accepted:[{index:0},{index:1},{index:2}],remaining:1,candidates:[]}};
  }
  else if(route==="/api/sheet-recovery/manual-finish"){
    const image="20261231-223344-aabbccdd.png";
    items=[{...sheet,name:image,width:2048,height:864,sheet_manual_reviewed:true},...items];
    response={ok:true,image,manual_reviewed:true};
  }
  else if(route==="/api/sheet-recovery/discard"){recoverable=null;response={ok:true}}

  else if(route.startsWith("/api/job/"))response={status:"queued",ahead:1,elapsed:0};
  else if(route==="/api/cloud/discard")response={ok:true};
  return {ok:true,json:async()=>response};
};
const scripts=read("webui.py").split("SCRIPTS = (")[1].split(")")[0].match(/[a-z_]+\.js/g).filter(n=>n!=="start.js");
w.eval("const studioEnglish="+read("ui/en.json")+";\n"+scripts.map(f=>read("ui/"+f)).join("\n;\n")+
"; checkService=()=>Promise.resolve();refreshComputeCatalog=()=>Promise.resolve();window.ex={videoCloud,imState,imControls,imReadOptions,restoreImageSettings,imReferences,refreshImages,syncGenerateButton,state,selectPicture,imCropRectangle};");
const ex=w.ex,im=ex.imState;
const change=(id,value)=>{const el=$(id);el.value=value;el.dispatchEvent(new w.Event("change",{bubbles:true}))};
const count=route=>calls.filter(c=>c.route===route).length;
function endMockJob(){w.clearTimeout(im.timer);im.job=null;im.batch=null;im.loading=false;ex.imControls()}
(async()=>{
  // Global video setting remains Hyperstack; restore a local-only sheet.
  $("computeButton").click();await tick();change("computeProvider","hyperstack");
  $("computeMinutes").value="47";$("computeRate").value="1.25";
  $("computeApply").click();assert.equal(ex.videoCloud.provider(),"hyperstack");
  await w.showImageStudio();
  assert.equal(im.selected,null,"fresh image workspace does not select an old result");
  assert.ok(!$("imOutput").hasAttribute("src"));
  assert.doesNotMatch($("imStatus").textContent,/Old unrelated fixture failure/);
  assert.equal(w.imageLogID(),unfinished.job_id,"old log only accessed via explicit log action");
  $("imStrip").querySelector("button").click();
  assert.equal(im.selected.name,items[0].name);
  assert.equal(w.imageLogID(),items[0].name.replace(/\.png$/,""));
  ex.selectPicture(null);
  // The global video connection does not implicitly become the image connection
  // when restoring saved cloud settings after launching a new session.
  ex.restoreImageSettings({...sheet,compute_provider:"hyperstack"},true);
  assert.equal($("imCompute").value,"hyperstack");
  assert.equal(ex.videoCloud.imageConfig("hyperstack",true,"qwen"),null);
  assert.equal($("imRun").disabled,true);
  assert.match($("imBlockedReason").textContent,/配置图片云端环境/);
  assert.match($("imStatus").textContent,/已恢复参数.*待配置/);
  assert.equal($("imComputeConfigure").textContent,"配置图片云端环境…");
  assert.equal($("imPrompt").value,sheet.prompt);assert.equal(im.refs[0].path,ref);
  assert.equal(count("/api/cloud/prepare"),0);assert.equal(count("/api/generate"),0);
  $("imComputeConfigure").click();await tick();
  assert.equal($("computeDialog").open,true);
  assert.match($("computeTitle").textContent,/图片运行环境/);
  $("computeDialog").close();
  assert.equal(ex.videoCloud.provider(),"hyperstack");
  assert.equal(ex.videoCloud.imageConfig("hyperstack",true,"qwen"),null);
  assert.equal($("imRun").disabled,true);
  $("imRecovery").click();
  assert.equal($("imCompute").value,"local");
  const size=$("imSheetSize"),fit=$("imSheetAutoFit");
  assert.ok([...size.options].some(x=>x.value==="2048x864"),"wide option must actually exist in DOM");
  assert.ok([...size.options].some(x=>x.value==="2048x640"),"extra-wide option must actually exist in DOM");
  assert.equal(fit.checked,true);
  fit.click();assert.equal(ex.imReadOptions().sheet_auto_fit,false);
  change("imSheetSize","2048x864");assert.equal(ex.imReadOptions().width,2048);
  ex.restoreImageSettings({...sheet,width:2048,height:864,requested_width:1440,requested_height:1088,sheet_auto_fit:true});
  assert.equal(size.value,"1440x1088");assert.equal(fit.checked,true);
  assert.equal(ex.imReadOptions().sheet_auto_fit,true);
  assert.equal($("imCompute").querySelector('[value="hyperstack"]').disabled,false);
  assert.equal($("imCompute").querySelector('[value="colab"]').disabled,true);
  assert.match($("imComputeStatus").textContent,/支持本机或 Hyperstack/);
  assert.match($("imDevice").textContent,/Apple Silicon/);
  assert.equal($("imRun").disabled,false);
  const restored=ex.imReadOptions();
  assert.equal(restored.character_sheet,true);assert.equal(restored.seed,42);assert.equal(restored.steps,40);
  assert.equal($("imPrompt").value,sheet.prompt);assert.equal(im.refs[0].path,ref);
  assert.equal(ex.videoCloud.provider(),"hyperstack");assert.equal(count("/api/generate"),0);
  await $("imRun").onclick();await tick();
  assert.equal(count("/api/generate"),1);assert.equal(count("/api/cloud/prepare"),0);
  const local=calls.find(c=>c.route==="/api/generate").body;
  assert.equal(local.params.character_sheet,true);assert.equal(local.params.seed,42);assert.equal(local.params.sources[0],ref);
  assert.equal(local.cloud,undefined);assert.equal($("imCompute").disabled,true);
  change("imCompute","hyperstack");assert.equal($("imCompute").value,"local");
  endMockJob();

  // Explicit regular image cloud choice inherits current pinned node once.
  $("imAuto").click();change("imCompute","hyperstack");
  assert.equal(ex.videoCloud.imageConfig("hyperstack").minutes,47);
  assert.equal($("imRun").disabled,false);assert.match($("imRun").textContent,/云端/);
  $("imSheet").click();assert.equal($("imCompute").value,"local");
  $("imAuto").click();assert.equal($("imCompute").value,"hyperstack"); // local-only override preserved the preference

  // Configure the IMAGE runtime separately, then change only VIDEO runtime.
  $("imComputeConfigure").click();await tick();
  assert.match($("computeTitle").textContent,/图片运行环境/);
  $("computeMinutes").value="61";$("computeRate").value="2.25";$("computeCache").checked=false;$("computeApply").click();
  assert.equal(ex.videoCloud.imageConfig("hyperstack").minutes,61);
  $("computeButton").click();await tick();change("computeProvider","local");$("computeApply").click();
  assert.equal(ex.videoCloud.provider(),"local");assert.equal($("imCompute").value,"hyperstack");
  const paid=$("imRun").onclick();await tick();
  assert.equal(count("/api/cloud/prepare"),1);assert.equal(count("/api/cloud/confirm"),0);
  assert.equal(calls.find(c=>c.route==="/api/cloud/prepare").body.cloud.minutes,61);
  assert.equal($("computeReview").open,true);$("reviewCancel").click();await paid;
  assert.equal(count("/api/cloud/discard"),1);assert.equal(count("/api/cloud/confirm"),0);
  const accepted=$("imRun").onclick();await tick();$("reviewApprove").click();await accepted;await tick();
  assert.equal(count("/api/cloud/confirm"),1);assert.equal(count("/api/generate"),1);endMockJob();

  // Genuine sheet cloud route: independently select, require cache, explicit cost review.
  ex.restoreImageSettings(sheet);
  change("imCompute","hyperstack");assert.equal($("imCompute").value,"hyperstack");
  assert.equal($("imRun").disabled,true);assert.match($("imBlockedReason").textContent,/缓存/);
  $("imComputeConfigure").click();await tick();$("computeCache").checked=true;
  $("computeApply").click();assert.equal($("imRun").disabled,false);
  assert.match($("imRun").textContent,/生成设定图（云端）/);
  const before=count("/api/cloud/confirm");
  const sheetReview=$("imRun").onclick();await tick();
  assert.equal(count("/api/cloud/confirm"),before);
  assert.equal($("computeReview").open,true);
  assert.match($("reviewJob").textContent,/4 个视角，最多 12 次生成/);
  $("reviewCancel").click();await sheetReview;assert.equal(count("/api/cloud/confirm"),before);
  const acceptSheet=$("imRun").onclick();await tick();$("reviewApprove").click();await acceptSheet;await tick();
  assert.equal(count("/api/cloud/confirm"),before+1);endMockJob();
  const latestSheet=calls.filter(c=>c.route==="/api/cloud/prepare").at(-1).body;
  assert.equal(latestSheet.params.character_sheet,true);assert.equal(latestSheet.params.seed,42);
  assert.equal(latestSheet.params.sources[0],ref);assert.equal(latestSheet.cloud.provider,"hyperstack");
  assert.equal(latestSheet.cloud.cache,true);assert.equal(ex.videoCloud.provider(),"local");
  ex.restoreImageSettings({...sheet,compute_provider:"hyperstack"});assert.equal($("imRun").disabled,false);
  assert.equal($("imCompute").value,"hyperstack");
  change("imBackend","h3");assert.equal($("imCompute").value,"hyperstack");
  assert.equal($("imCompute").querySelector('[value="hyperstack"]').disabled,false);
  assert.equal($("imCompute").querySelector('[value="deepinfra_ssh"]').disabled,false);
  for(const provider of ["colab","deepinfra"])assert.equal($("imCompute").querySelector('[value="'+provider+'"]').disabled,true);
  assert.equal($("imH3SheetLicense").hidden,false);
  assert.equal($("imRun").disabled,true);
  assert.match($("imBlockedReason").textContent,/许可/);
  change("imH3UserRegion","CA");change("imH3NodeRegion","US");$("imH3LicenseCheck").click();
  assert.equal($("imRun").disabled,true);
  change("imH3NodeRegion","CA");$("imH3LicenseCheck").click();
  assert.equal($("imRun").disabled,false);assert.match($("imCommand").textContent,/H3 Image · CUDA × 4/);
  const h3Before=count("/api/cloud/confirm"),h3Review=$("imRun").onclick();await tick();
  const h3body=calls.filter(c=>c.route==="/api/cloud/prepare").at(-1).body;
  assert.equal(h3body.params.image_engine,"h3");assert.equal(h3body.params.character_sheet,true);
  assert.equal(h3body.params.steps,6);assert.equal(h3body.params.license_node_region,"CA");
  assert.equal(h3body.cloud.provider,"hyperstack");
  assert.equal($("computeReview").open,true);assert.equal(count("/api/cloud/confirm"),h3Before);
  $("reviewCancel").click();await h3Review;
  assert.equal(count("/api/cloud/confirm"),h3Before);assert.equal($("imH3LicenseCheck").checked,false);
  ex.restoreImageSettings({...sheet,image_engine:"h3",steps:6,compute_provider:"hyperstack"});
  assert.equal($("imCompute").value,"hyperstack");assert.equal($("imH3LicenseCheck").checked,false);
  change("imCompute","local");assert.equal($("imH3SheetLicense").hidden,true);assert.equal($("imRun").disabled,false);
  im.h3.bytes=0;ex.imControls();assert.equal($("imRun").disabled,true);
  change("imCompute","hyperstack");assert.equal($("imH3SheetLicense").hidden,false);
  change("imH3UserRegion","CA");change("imH3NodeRegion","CA");$("imH3LicenseCheck").click();
  assert.equal($("imRun").disabled,false,"cloud H3 does not require local weights");
  const h3accept=$("imRun").onclick();await tick();$("reviewApprove").click();await h3accept;await tick();
  assert.equal(count("/api/cloud/confirm"),h3Before+1);endMockJob();
  im.h3.bytes=1;
  change("imBackend","qwen");assert.equal($("imCompute").value,"hyperstack");
  assert.equal($("imH3SheetLicense").hidden,true);
  // Actual named Ideogram cloud is a separate configuration, not a
  // silent H3 route. The local model remains text-only.
  ex.restoreImageSettings({...sheet,character_sheet:false,image_engine:"ideogram",sources:[],compute_provider:"local",steps:16});
  assert.equal($("imCompute").value,"local");
  assert.equal($("imCompute").querySelector('[value="hyperstack"]').disabled,false);
  assert.equal($("imCompute").querySelector('[value="deepinfra_ssh"]').disabled,false);
  assert.equal($("imCompute").querySelector('[value="colab"]').disabled,true);
  assert.equal($("imCompute").querySelector('[value="deepinfra"]').disabled,true);
  assert.equal($("imChoose").disabled,true);
  change("imCompute","hyperstack");assert.equal($("imRun").disabled,true);
  const nIdeogram=count("/api/cloud/confirm");
  $("imComputeConfigure").click();await tick();
  assert.equal($("nativeTela").checked,true);
  assert.equal($("tela-image").value,"ideogram");
  assert.equal($("tela-licensed").value,"no");
  $("computeApply").click();assert.equal($("computeDialog").open,true);
  change("tela-licensed","yes");change("tela-sm80","build");
  $("computeApply").click();await tick();
  assert.equal($("computeDialog").open,false);
  assert.equal($("imCompute").value,"hyperstack");
  assert.equal($("imRun").disabled,false);assert.equal($("imChoose").disabled,false);
  assert.match($("imCommand").textContent,/Ideogram 4.6 dev · CUDA/);
  ex.imReferences([{path:ref,url:"fixture"}]);ex.imControls();
  assert.match($("imRun").textContent,/按指令编辑/);
  const ideogramReview=$("imRun").onclick();await tick();
  const ideogramBody=calls.filter(c=>c.route==="/api/cloud/prepare").at(-1).body;
  assert.equal(ideogramBody.params.image_engine,"ideogram");
  assert.equal(ideogramBody.params.license_use_confirmed,true);
  assert.equal(ideogramBody.params.sources[0],ref);
  assert.equal(ideogramBody.cloud.tela.image,"ideogram");
  assert.equal(ideogramBody.cloud.cache,true);
  assert.equal(count("/api/cloud/confirm"),nIdeogram);
  $("reviewCancel").click();await ideogramReview;
  assert.equal(count("/api/cloud/confirm"),nIdeogram);
  ex.restoreImageSettings({...sheet,character_sheet:false,image_engine:"ideogram",compute_provider:"hyperstack"});
  assert.equal($("imCompute").value,"hyperstack");
  change("imCompute","local");assert.equal($("imRun").disabled,true,"do not silently convert cloud edits into text-only local");
  assert.equal(ex.videoCloud.provider(),"local");
  // Restore a normal cloud record without changing video settings; an old
  // unconfigured cloud provider needs explicit setup, not a stale target.
  ex.restoreImageSettings({...sheet,character_sheet:false,compute_provider:"hyperstack"});
  assert.equal($("imCompute").value,"hyperstack");assert.equal($("imRun").disabled,false);
  ex.restoreImageSettings({...sheet,character_sheet:false,compute_provider:"colab"});
  assert.equal($("imCompute").value,"colab");assert.equal($("imRun").disabled,true);
  assert.equal($("imComputeConfigure").hidden,false);assert.match($("imBlockedReason").textContent,/配置/);
  assert.equal(ex.videoCloud.provider(),"local");
  ex.restoreImageSettings({...sheet,character_sheet:false,compute_provider:"local"});
  assert.equal($("imCompute").value,"local");assert.equal($("imRun").disabled,false);
  // Missing assets or a missing local model stop submission, not silent fallback.
  ex.restoreImageSettings({...sheet,missing_sources:[ref]});
  assert.equal($("imRun").disabled,true);assert.match($("imBlockedReason").textContent,/参考图已不可用/);
  $("imRefs").querySelector("button").click();
  assert.equal($("imRun").disabled,false);assert.equal($("imPrompt").value,sheet.prompt);
  im.model.bytes=0;ex.imControls();assert.equal($("imRun").disabled,true);
  assert.equal($("imSettings").disabled,false);assert.match($("imBlockedReason").textContent,/模型/);
  im.model.bytes=1;ex.imControls();assert.equal($("imRun").disabled,false);
  ex.restoreImageSettings({...sheet,character_sheet:true,image_engine:"ideogram"});
  assert.equal($("imRun").disabled,true);assert.match($("imBlockedReason").textContent,/Ideogram/);
  change("imBackend","qwen");assert.equal($("imRun").disabled,false);
  ex.restoreImageSettings({...sheet,character_sheet:false,manual_mask:mask,missing_mask:true});
  assert.equal($("imRun").disabled,true);assert.match($("imBlockedReason").textContent,/蒙版/);
  $("imMaskRemove").click();assert.equal($("imRun").disabled,false);
  // Imported composite: select explicit regions, preserve source, and retain
  // the two selected roles without submitting a generation or a cloud ticket.
  ex.restoreImageSettings(sheet);
  const nGenerate=count("/api/generate"),nCloud=count("/api/cloud/prepare");
  $("imCropSheetRef").click();assert.equal($("imSheetCrop").open,true);
  $("imCropImage").onload();
  change("imCropPreset","equal1");
  assert.equal($("imCropW").valueAsNumber,25);
  change("imCropRole","identity");await $("imCropAdd").onclick();
  assert.deepEqual(cropDraws.at(-1).slice(0,4),[0,0,512,1152]);
  assert.equal($("imCropList").children.length,1);
  change("imCropPreset","equal2");change("imCropRole","front");await $("imCropAdd").onclick();
  assert.deepEqual(cropDraws.at(-1).slice(0,4),[512,0,512,1152]);
  assert.equal($("imCropList").children.length,2);
  $("imCropApply").click();assert.equal($("imSheetCrop").open,false);
  assert.deepEqual(Array.from(im.refs,r=>r.sheetRole),["identity","front"]);
  assert.deepEqual(Array.from(ex.imReadOptions().sheet_reference_roles),["identity","front"]);
  assert.ok(im.refs.every(r=>r.file&&!r.path));assert.equal($("imPrompt").value,sheet.prompt);
  assert.equal(count("/api/generate"),nGenerate);assert.equal(count("/api/cloud/prepare"),nCloud);
  assert.throws(()=>ex.imCropRectangle(2048,1152,[90,0,20,100]),/选择有效裁切区域/);
  // Restoring a saved selection keeps roles in the same order without recropping.
  ex.restoreImageSettings({...sheet,sources:[ref,mask],sheet_reference_roles:["identity","front"]});
  assert.deepEqual(Array.from(im.refs,r=>[r.path,r.sheetRole]),[[ref,"identity"],[mask,"front"]]);
  // A known generated sheet is split by the same exact geometry as previews.
  const pic={...sheet,name:"20261231-110000-aabbccdd.png",cover_version:"fixture"};
  ex.selectPicture(pic);assert.equal($("imUseSheetSource").hidden,false);
  const beforeDraws=cropDraws.length;
  await $("imUseSheetSource").onclick();
  assert.deepEqual(cropDraws.slice(beforeDraws,beforeDraws+4).map(x=>x.slice(0,4)),
    [[0,0,480,1088],[480,0,320,1088],[800,0,320,1088],[1120,0,320,1088]]);
  assert.deepEqual(Array.from(im.refs,r=>r.sheetRole),["identity","front","left","back"]);
  assert.equal($("imSheet").checked,true);assert.equal($("imPrompt").value,sheet.prompt);
  assert.equal(count("/api/generate"),nGenerate);assert.equal(count("/api/cloud/prepare"),nCloud);
  // Closing the crop dialog without applying leaves the draft unchanged.
  const prior=im.refs.slice();
  $("imCropSheetRef").click();$("imCropClose").click();
  assert.deepEqual(Array.from(im.refs),Array.from(prior));
  // Explicit local preview, resume only missing views and manual rear
  // assembly. No historical images are opened until review is clicked.
  const checkpoint={job_id:sheet.job_id,accepted:[0,1,2].map(i=>({index:i,file:"panel-"+i+"-"+"a".repeat(24)+".png"})),
    candidates:[{index:3,file:"candidate-3-"+"b".repeat(24)+".png",reason:"画面有多个人物",seed:49},
      {index:3,file:"candidate-3-"+"c".repeat(24)+".png",reason:"无法确认全身姿势",seed:53}],remaining:1,layout:[2048,864]};
  recoverable={...sheet,compute_provider:"hyperstack",sheet_recovery:checkpoint};
  unfinished=recoverable;
  await ex.refreshImages();
  assert.equal($("imRecovery").hidden,false);assert.equal($("imReviewRecovery").hidden,false);
  assert.equal($("imRecovery").parentElement.className,"im-footer");
  assert.equal($("imReviewRecovery").parentElement,$("imRecovery").parentElement);
  unfinished=null;
  await ex.refreshImages();assert.equal($("imRecovery").hidden,true);
  assert.equal($("imReviewRecovery").hidden,false);assert.equal($("imRecoveryDialog").open,false);
  $("imReviewRecovery").click();assert.equal($("imRecoveryDialog").open,true);
  const tiles=$("imRecoveryGrid").querySelectorAll("button");assert.equal(tiles.length,5);
  tiles[3].click();assert.equal($("imManualRearReview").hidden,true,"known multi-person failure not manually adoptable");
  tiles[4].click();assert.equal($("imManualRearReview").hidden,false);
  assert.equal($("imManualRearFinish").disabled,true);
  $("imRecoveryPreview").dispatchEvent(new w.Event("load"));
  assert.equal($("imManualRearCheck").disabled,false);
  $("imManualRearCheck").click();assert.equal($("imManualRearFinish").disabled,false);
  const paidBefore=count("/api/cloud/confirm"),genBefore=count("/api/generate");
  await $("imManualRearFinish").onclick();
  assert.equal(count("/api/sheet-recovery/manual-finish"),1);
  assert.equal(count("/api/cloud/confirm"),paidBefore);assert.equal(count("/api/generate"),genBefore);
  assert.equal(im.selected.sheet_manual_reviewed,true);assert.match($("imMeta").textContent,/人工核对/);
  // Old checkpoint remains explicitly accessible after a successful result.
  assert.equal($("imReviewRecovery").hidden,false);
  $("imReviewRecovery").click();$("imResumeRecovery").click();
  assert.equal(im.resume.job_id,sheet.job_id);assert.equal(ex.imReadOptions().sheet_resume,sheet.job_id);
  assert.equal($("imBatchCount").disabled,true);
  assert.match($("imRun").textContent,/续生成剩余视角/);
  const resumedReview=$("imRun").onclick();await tick();
  assert.equal($("computeReview").open,true);
  assert.match($("reviewJob").textContent,/3 栏已通过，剩余 1 栏，最多 3 次生成/);
  assert.equal(calls.filter(c=>c.route==="/api/cloud/prepare").at(-1).body.params.sheet_resume,sheet.job_id);
  assert.equal(count("/api/cloud/confirm"),paidBefore);
  $("reviewCancel").click();await resumedReview;
  assert.equal(count("/api/cloud/confirm"),paidBefore);
  $("imClearResume").click();assert.equal(im.resume,null);
  $("imReviewRecovery").click();await $("imDiscardRecovery").onclick();assert.equal(count("/api/sheet-recovery/discard"),1);
  assert.equal($("imReviewRecovery").hidden,true);
  recoverable={...sheet,sheet_recovery:{...checkpoint,accepted:checkpoint.accepted.slice(0,2),
    candidates:["躯干没有完全侧转","无法确认脚踝位置"].map((reason,i)=>({index:2,file:"candidate-2-"+String(i).repeat(24)+".png",seed:48+4*i,reason}))}};
  await ex.refreshImages();$("imReviewRecovery").click();
  const side=$("imRecoveryGrid").querySelectorAll("button");
  side[2].click();assert.ok($("imManualRearReview").hidden);
  side[3].click();assert.match($("imManualRearFinish").textContent,/采用左侧/);
  assert.ok($("imManualRearFinish").disabled);
  $("imRecoveryPreview").dispatchEvent(new w.Event("load"));$("imManualRearCheck").click();
  await $("imManualRearFinish").onclick();
  assert.equal(count("/api/sheet-recovery/manual-profile"),1);
  assert.equal(im.resume.accepted.length,3);assert.equal(im.resume.remaining,1);
  assert.equal(count("/api/cloud/confirm"),paidBefore);assert.equal(count("/api/generate"),genBefore);
  $("imClearResume").click();
  // Bilingual runtime controls, no prompt mutation.
  ex.restoreImageSettings(sheet);w.setInterfaceLanguage("en");await tick();
  assert.match($("imComputeStatus").textContent,/Qwen and H3 Image sheets support Local Mac or standard Hyperstack CUDA/);
  assert.equal($("imCompute").options[0].textContent,"Local Mac · Apple Silicon");
  assert.equal($("imRun").textContent,"Generate sheet");assert.equal($("imPrompt").value,sheet.prompt);
  w.setInterfaceLanguage("zh-Hans");await tick();
  assert.match($("imComputeStatus").textContent,/支持本机或 Hyperstack/);
  assert.equal($("imRun").textContent,"生成设定图");
  // Keep the selected node on model switches. No inferred uploads.
  $("imAuto").checked=true;ex.imControls();change("imCompute","hyperstack");
  ex.imReferences([{path:ref,url:"fixture"}]);
  change("imBackend","moss");await tick();
  assert.equal($("imCompute").value,"hyperstack");assert.equal($("imCompute").disabled,false);
  assert.ok($("imChoose").disabled&&$("imMedia").disabled&&$("imRun").disabled);
  assert.equal(im.refs.length,1);
  $("imClear").click();await tick();
  assert.equal($("imSteps").value,"50");assert.equal($("imGuidance").value,"3");
  assert.equal($("imSheet").checked,false);
  assert.ok($("imAuto").closest(".im-modes").hidden&&!$("imAdvanced").hidden);
  $("imPrompt").value="Text layout fixture";$("imNegative").value="noise";
  change("imFormat","512x512");$("imSeed").value=17;ex.imControls();
  const mossParams=ex.imReadOptions();
  assert.equal(mossParams.image_engine,"moss");assert.equal(mossParams.negative_prompt,"noise");
  assert.equal(mossParams.width,512);assert.equal(mossParams.seed,17);
  assert.ok(!("sources" in mossParams||"quantize" in mossParams||"lora_name" in mossParams));
  assert.equal($("imRun").disabled,false);
  const beforeLocal=count("/api/generate"),beforeRemote=count("/api/cloud/prepare");
  im.moss.bytes=0;im.moss.runtime=false;ex.imControls();
  assert.equal($("imRun").disabled,false);
  const attempt=$("imRun").onclick();await tick();
  assert.equal(count("/api/generate"),beforeLocal);
  assert.equal(count("/api/cloud/prepare"),beforeRemote+1);
  const plan=calls.filter(c=>c.route==="/api/cloud/prepare").at(-1).body;
  assert.equal(plan.params.image_engine,"moss");
  assert.equal(plan.cloud.provider,"hyperstack");
  assert.equal($("computeReview").open,true);
  $("reviewCancel").click();await attempt;
  change("imCompute","local");assert.ok($("imRun").disabled);
  im.moss.bytes=1;im.moss.runtime=true;ex.imControls();
  await $("imRun").onclick();await tick();
  assert.equal(count("/api/generate"),beforeLocal+1);assert.equal(count("/api/cloud/prepare"),beforeRemote+1);
  assert.equal(calls.filter(c=>c.route==="/api/generate").at(-1).body.params.image_engine,"moss");
  endMockJob();
  change("imCompute","hyperstack");change("imBackend","qwen");assert.equal($("imCompute").value,"hyperstack");
  assert.equal($("imLowRam").closest("label").hidden,false);
  ex.restoreImageSettings({...mossParams,sources:[],compute_provider:"local"});
  assert.equal($("imBackend").value,"moss");assert.equal($("imGuidance").value,"3");
  im.moss.runtime=false;ex.imControls();assert.ok($("imRun").disabled);
  assert.match($("imBlockedReason").textContent,/MLX/);
  change("imBackend","qwen");
  // Switching the model never changes the selected device. Incompatible
  // hosted APIs stay selected and are blocked, with no silent Mac run.
  const previousSubmissions=count("/api/generate")+count("/api/cloud/prepare");
  for(const provider of ["colab","runpod","modal","hyperstack","deepinfra_ssh","deepinfra"]){
    change("imBackend","qwen");change("imCompute",provider);
    for(const model of ["moss","ideogram","h3","qwen"]){
      change("imBackend",model);
      assert.equal($("imCompute").value,provider,model+" changed "+provider);
      if(model==="moss"&&provider==="deepinfra")assert.ok($("imRun").disabled);
    }
  }
  assert.equal(count("/api/generate")+count("/api/cloud/prepare"),previousSubmissions);
  change("imCompute","local");
  // MAGI idle/queued actions do not refer to reviewing an already completed job.
  $("computeButton").click();await tick();change("computeProvider","hyperstack");$("computeApply").click();
  const savedMagi=w.magiStudio;w.magiStudio={active:()=>true,blocked:()=>false};
  ex.state.serviceReady=true;ex.state.activeJobs=[];ex.state.submitting=false;ex.syncGenerateButton();
  assert.equal($("genLabel").textContent,"生成 MAGI-2 视频（云端）");
  ex.state.activeJobs=[{id:"fixture"}];ex.syncGenerateButton();assert.match($("genLabel").textContent,/加入队列/);
  ex.state.activeJobs=[];ex.state.submitting=true;ex.syncGenerateButton();assert.match($("genLabel").textContent,/正在准备/);
  w.magiStudio=savedMagi;w.close();
  console.log("PASS independent image compute, local and cloud sheet recovery, cloud review, separate configs, missing inputs, busy queue, bilingual CTA, explicit crop roles and exact sheet layout");
})().catch(e=>{console.error(e);w.close();process.exitCode=1});
