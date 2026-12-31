// Real bundled DOM, temporary mock catalog and transport. No client access.
const {JSDOM}=require("jsdom"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const base=path.join(__dirname,".."),read=f=>fs.readFileSync(path.join(base,f),"utf8");
const items=JSON.parse(read("skills/catalog.json")).map(s=>({...s,state:"missing"}));
const tick=()=>new Promise(r=>setImmediate(r));
const dom=new JSDOM(read("ui/index.html"),{url:"http://localhost/mock/",runScripts:"outside-only",pretendToBeVisual:true});
const w=dom.window,$=id=>w.document.getElementById(id);
w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
w.HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new w.Event("close"))};
w.HTMLMediaElement.prototype.pause=()=>{};w.HTMLMediaElement.prototype.load=()=>{};
w.HTMLElement.prototype.scrollIntoView=()=>{};w.confirm=()=>true;
const writes=[],queue=[],replies=[];
w.fetch=async(url,r)=>{
  if(url.includes("/api/still/"))return {ok:true,blob:async()=>new w.Blob(["png"],{type:"image/png"})};
  if(url.includes("/api/upload?"))return {ok:true,json:async()=>({path:"b".repeat(32)+".png"})};
  const a=JSON.parse(r?.body||"{}");
  let value={};
  if(url.endsWith("/skills")){
    if(a.action==="read"){
      value={text:read("skills/"+a.id+"/SKILL.md"),example:read("skills/"+a.id+"/example.md")};
    }else{
      if(a.action==="install"){writes.push(a);items.find(s=>s.id===a.id).state="current"}
      value={clients:[{id:"codex",label:"Codex",detected:true},{id:"opencode",label:"OpenCode",detected:true}],items,path:"mock"};
    }
  }else if(url.endsWith("/assistant")){
    if(a.action==="config")value={enabled:true,config:{mcpServers:{stargate:{command:"/usr/bin/python3",args:["-ISBu","/Test App/mcp_local.py"],env:{STARGATE_SESSION:"test"}}}}};
    if(a.action==="take")value={command:queue.shift()};
    if(a.action==="reply")replies.push(a.response);
  }else if(url.endsWith("/storyboard"))value={presets:[],stars:[]};
  else if(url.endsWith("/images"))value={model:{bytes:1,label:"Qwen"},items:[]};
  else if(url.endsWith("/generate")){writes.push(a);value={job_id:"mock-job"}}
  else if(url.endsWith("/refmods"))value={items:[],skipped:[]};
  return {ok:true,json:async()=>value};
};
(async()=>{
  const scripts=read("webui.py").split("SCRIPTS = (")[1].split(")")[0].match(/[a-z_]+\.js/g).filter(n=>n!=="start.js");
  w.eval("const studioEnglish="+read("ui/en.json")+";\n"+scripts.map(f=>read("ui/"+f)).join("\n;\n")+
    ";\nwindow.ex={state,stargateBoard,bindEvents,extraVideo,imReadOptions,imApplyOptions,imReferences,imState,renderRefs,renderViggleRefs,swapStudio,videoDraft,imBatchPlan,imProgress,selectPicture,imSheetBounds};");
  const {state,stargateBoard:board,extraVideo}=w.ex;
  state.models=[{name:"base",variant:"ref2va",family:"minimax-h3",format:"safetensors",available:true}];
  $("modelSelect").add(new w.Option("base","base"));
  state.currentModel=state.models[0];state.mode="ref2v";state.serviceReady=true;
  w.ex.bindEvents();await tick();
  $("sgAssistant").click();await tick();$("sgMcpConfig").click();await tick();
  const type=$("sgMcpType"),field=$("sgMcpJson");
  assert.equal(JSON.parse(field.value).mcpServers.stargate.env.STARGATE_SESSION,"test");
  type.value="codex";type.onchange();assert.match(field.value,/\[mcp_servers\.stargate\.env\]\nSTARGATE_SESSION = "test"/);
  type.value="claude";type.onchange();assert.ok(field.value.startsWith("claude mcp add-json stargate '"));
  for(const format of ["opencode","servers"]){
    type.value=format;type.onchange();
    const data=JSON.parse(field.value).mcp,local=(data.servers||data).stargate;
    assert.deepEqual(local.command,["/usr/bin/python3","-ISBu","/Test App/mcp_local.py"]);
    assert.equal(local.environment.STARGATE_SESSION,"test");
  }
  $("sgMcpClose").click();type.onchange();assert.equal(field.value,"");
  $("sgPreferences").click();$("sgSkillsPref").click();await tick();
  assert.equal($("skList").children.length,6);
  $("skClient").value="opencode";$("skClient").dispatchEvent(new w.Event("change"));await tick();
  $("skAll").click();await tick();
  assert.equal(writes.length,6);assert.ok(writes.every(c=>c.client==="opencode"));
  for(const item of items){
    const parsed=board.parse(read("skills/"+item.id+"/example.md"));
    assert.equal(parsed.warnings.length,0);
    for(const r of parsed.rows){
      const job=board.plan(r,{model:"base",params:{mode:item.mode,seed:0,refs:item.mode==="viggle"?undefined:{images:["img"],videos:[],audios:[]},
          ref_images:["img","img2"],source_video:item.mode==="viggle"?"video":null,swap_engine:"metal"}});
      assert.ok(job.params.seconds>=4 && job.params.seconds<=5);
    }
  }
  $("skBrief").click();assert.match($("skText").value,/stargate-drama/);
  $("skDemo").click();await tick();assert.match($("skText").value,/^## 01/);
  $("skLoad").click();await tick();assert.ok(board.status().open);assert.equal(board.status().shots.length,2);
  board.configure({on:[2],join:false});assert.equal(board.status().shots[0].checked,false);board.exit();
  const p={cfg:2,guidance_mode:"apg",slg:{layers:[7,8],start:0,end:.3,strength:1},lora_mount:"merge"};
  extraVideo.restore(p);const result={};extraVideo.apply(result);assert.deepEqual(JSON.parse(JSON.stringify(result)),p);
  extraVideo.restore({});
  async function run(name,args){
    queue.push({name,args,id:name});w.sgControlPolling(true);await tick();w.sgControlPolling(false);
    assert.ok(replies.length,name);const reply=replies.shift();assert.ok(!reply.error,reply.error);return reply.value;
  }
  const form=await run("set_form",{prompt:"A red umbrella",seconds:4,seed:45});
  assert.equal(form.prompt,"A red umbrella");
  assert.equal(form.seed,45);
  const media="a".repeat(32)+".png";
  await run("add_asset",{slot:"images",kind:"image",id:media});
  assert.equal((await run("preview_generation",{})).params.refs.images[0],media);
  assert.equal(writes.length,6);
  assert.equal((await run("generate",{})).job_id,"mock-job");
  assert.equal(writes[6].params.seconds,4);
  await run("remove_asset",{slot:"images"});
  assert.equal(state.refAssets.images.length,0);
  const {imReferences,imReadOptions,imApplyOptions,imState,imProgress,renderRefs,renderViggleRefs,swapStudio,videoDraft}=w.ex;
  w.URL.revokeObjectURL=()=>{};
  const files=Array.from({length:6},(_,i)=>({path:String(i+1).repeat(32)+".png",url:"file"+i,preview:"file"+i,file:{name:"image"+i}}));
  function drag(id,sel,a,b){
    const cards=$(id).querySelectorAll(sel),dt={setData(){}};
    for(const [type,idx] of [["dragstart",a],["dragover",b],["drop",b]]){
      const e=new w.Event(type,{bubbles:true,cancelable:true});Object.defineProperty(e,"dataTransfer",{value:dt});
      (cards[idx].querySelector("img")||cards[idx]).dispatchEvent(e);
    }
  }
  $("vgCreateSheet").click();await tick();
  assert.ok($("imageStudio").open&&$("imSheet").checked);
  const sheetForm=await run("set_form",{prompt:"角色",character_sheet:true,sheet_size:"1440x1088"});
  assert.ok(sheetForm.character_sheet);
  assert.equal((await run("preview_generation",{})).width,1440);
  imState.selected={name:"sheet.png",character_sheet:true};
  await $("imToSwap").onclick();
  assert.ok(!$("imageStudio").open&&state.viggle.refs[0]?.sheet,$("imStatus").textContent);
  assert.equal(state.mode,"viggle");
  assert.match(swapStudio.prompt(),/one person from four angles/);
  state.mode="ref2v";
  $("imPrompt").value="角色";
  const plain=imReadOptions();
  assert.equal(plain.character_sheet,true);assert.equal(plain.image_engine,"generate");assert.equal(plain.width,1440);
  assert.equal(w.ex.imBatchPlan(42,12,"increment").length,12);
  imProgress({status:"running",sheet_view:"人物设定图 2/4 · 正面全身",note:"图片采样",step:1,total:4,elapsed:5});
  assert.match($("imTiming").textContent,/2\/4/);
  imReferences(files.slice(0,3));$("imSheetSize").value="1152x864";$("imMask").value="old";
  $("imPrompt").value="";
  const sheet=imReadOptions();
  assert.ok(sheet.prompt.length>10);
  assert.equal(sheet.image_engine,"edit");assert.equal(sheet.auto_mask,"");assert.equal(sheet.width,1152);
  drag("imRefs","button",2,0);assert.equal(imState.refs[0].path,files[2].path);
  $("imGenerate").click();imApplyOptions(sheet);assert.ok($("imSheet").checked);
  $("imBackend").value="h3";assert.equal(imReadOptions().character_sheet,true);
  imReferences([]);$("imPrompt").value="角色";imApplyOptions({image_engine:"generate"});assert.ok(!imReadOptions().character_sheet);
  // Four auto-generated views are not selectors and must not submit a job.
  $("imSheet").click();
  assert.equal($("imSheetOptions").querySelectorAll(".sheetLayout li").length,4);
  assert.equal($("imSheetOptions").querySelectorAll(".sheetLayout button, .sheetLayout [tabindex]").length,0);
  $("imSheetOptions").querySelector("li:last-child").click();assert.ok($("imSheet").checked);
  const buttons=Array.from($("imSheetPreview").querySelectorAll("button"));
  const image=$("imOutput"),canvas=$("imSheetPanel"),draws=[];
  let loaded=false,naturalWidth=1440,naturalHeight=1088;
  Object.defineProperties(image,{complete:{get:()=>loaded},naturalWidth:{get:()=>loaded?naturalWidth:0},naturalHeight:{get:()=>loaded?naturalHeight:0}});
  canvas.getContext=()=>({drawImage:(img,...args)=>{assert.equal(img,image);draws.push(args)}});
  $("imageStudio").showModal();
  const stored={name:"fixture-sheet.png",character_sheet:true,width:1440,height:1088,steps:40,seed:42};
  const jobsBefore=writes.length;
  const selected=()=>buttons.findIndex(b=>b.getAttribute("aria-pressed")==="true");
  w.ex.selectPicture(stored);
  assert.ok(!$("imSheetPreview").hidden);assert.ok(buttons.slice(1).every(b=>b.disabled));
  loaded=true;image.dispatchEvent(new w.Event("load"));assert.ok(buttons.every(b=>!b.disabled));
  for (const [i,x,width] of [[1,0,480],[2,480,320],[3,800,320],[4,1120,320]]){
    buttons[i].click();assert.equal(selected(),i);
    assert.deepEqual(draws.at(-1),[x,0,width,1088,0,0,width,1088]);
    assert.equal(canvas.width,width);assert.equal(canvas.height,1088);
    assert.ok(!canvas.hidden&&image.hidden);assert.equal(imState.selected,stored);
  }
  w.ex.selectPicture({...stored});assert.equal(selected(),4,"refreshing the same result preserves preview");
  buttons[0].click();assert.ok(canvas.hidden&&!image.hidden);assert.equal(selected(),0);
  for(const [w0,h0,c] of [[1152,864,256],[1728,1280,384],[2048,864,512],[2048,640,512]]){
    assert.deepEqual(Array.from(w.ex.imSheetBounds(w0,h0,4)),[w0-c,0,c,h0]);
  }
  buttons[2].click();w.ex.selectPicture({...stored,name:"next-sheet.png"});assert.equal(selected(),0);
  naturalWidth=1024;naturalHeight=1024;image.dispatchEvent(new w.Event("load"));
  assert.ok(buttons.slice(1).every(b=>b.disabled),"unrecognized sheet dimensions cannot be cropped");
  w.ex.selectPicture({name:"normal.png",width:1024,height:1024});assert.ok($("imSheetPreview").hidden);
  w.ex.selectPicture(null);assert.ok(image.hidden&&canvas.hidden);
  $("imageStudio").close();assert.equal(writes.length,jobsBefore);
  imApplyOptions({image_engine:"generate"});
  state.refAssets.images=files.slice(0,3);renderRefs();
  $("prompt").value="<Picture 3> <Picture 1> <Picture 2> <Picture 10> <Subject 2>";
  drag("refImages",".filled",2,0);
  assert.equal($("prompt").value,"<Picture 1> <Picture 2> <Picture 3> <Picture 10> <Subject 2>");
  assert.equal(videoDraft().params.refs.images[0],files[2].path);
  state.refAssets.videos=["one","two"].map(name=>({path:name+".mp4",file:{name},audioFile:{name},audioPath:name+".wav"}));
  state.refAssets.audios=[{path:"three.wav",file:{name:"three.wav"}}];
  renderRefs();$("prompt").value="<Video 2> <Audio 2> <Audio 3> @视频1 @音频1 <Picture 1>";
  drag("refVideos",".filled",1,0);
  assert.equal($("prompt").value,"<Video 1> <Audio 1> <Audio 3> @视频2 @音频2 <Picture 1>");
  assert.equal(videoDraft().params.refs.videos[0].audio,"two.wav");
  state.refAssets.videos=[];state.refAssets.audios=[];
  state.mode="viggle";
  const ids=files.map(x=>x.path);
  swapStudio.restore({source_video:"a".repeat(32)+".mp4",ref_images:ids,swap_sheets:[3],swap_goal:"stage",swap_window:243,
    swap_engine:"metal",swap_expand:true,swap_preset:"20",short_edge:736,swap_start:0,swap_end:41});
  state.viggle.source.dur=41;$("swEnd").value=41;swapStudio.refresh();
  const hair=$("swLooks").querySelector("input");hair.value="auburn";hair.dispatchEvent(new w.Event("input",{bubbles:true}));
  assert.equal($("swLooks").children.length,5);
  $("prompt").value="<Picture 1> 走近 || 转身 || 抬手 || 站定 || 后退";
  drag("vgRefs",".vg-ref.has",2,0);
  assert.equal($("swWindows").textContent.split("\n").length,5);
  const params=videoDraft().params;
  assert.equal(params.ref_images.length,6);assert.equal(params.ref_images[0],ids[2]);
  assert.deepEqual(Array.from(params.swap_sheets),[1]);assert.match(params.prompt,/<Picture 1> shows one person/);
  assert.equal(params.swap_looks[1].hair,"auburn");assert.match(params.swap_draft,/<Picture 2>/);
  assert.equal(params.prompt.split("||").length,5);
  for(const p of params.prompt.split("||")){
    assert.match(p,/<Picture 6> supplies the new stage/);assert.match(p,/<Picture 2> .*auburn/);assert.doesNotMatch(p,/<Subject 6>/);
  }
  assert.ok(params.prompt.length>8000);
  $("prompt").value="[Shot 1] A\n[Shot 2] B";$("swSplit").click();assert.ok(!$("prompt").value.includes("||"));
  $("prompt").value+="\n[Shot 3] C\n[Shot 4] D\n[Shot 5] E";$("swSplit").click();
  assert.equal($("prompt").value.split("||").length,5);
  w.setInterfaceLanguage("en");await tick();$("sgSkillsButton").click();await tick();
  assert.equal($("skHeading").textContent,"Companion Skills");
  console.log("PASS: six storyboards, install, language, advanced controls, MCP preview and mock queue");
})().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>dom.window.close());
