// Exercise the real director planner, queue adapter, and resume path with in-memory receipts.
const fs=require("node:fs"),assert=require("node:assert/strict"),path=require("node:path"),vm=require("node:vm");
const src=process.env.SG_TEST_RESOURCES||path.resolve(__dirname,"..");
const files=["storyboard","director_controls","director_generation","director_plan","director_series"];
const scripts=files.map(file=>fs.readFileSync(path.join(src,"ui",file+".js"),"utf8")).join("\n;\n");
let saved=null,admitted=[],events=[],partial=true;
const response=async(route,{body})=>{
  const b=JSON.parse(body);events.push([route,b.op]);
  if(route==="/api/director-series"){
    if(b.op==="list")return {items:saved?[{id:saved.id,title:saved.data.title}]:[]};
    if(b.op==="load")return structuredClone(saved);
    if(saved)assert.equal(saved.revision,b.revision);
    saved={id:"ab".repeat(16),revision:(saved?.revision||0)+1,data:b.data};
    return {id:saved.id,revision:saved.revision};
  }
  if(route==="/api/storyboard")return {name:"20270102-113000-aaaaaaaa.mp4"};
  assert.equal(route,"/api/storyboard-batch");
  const {id}=b;
  const rows=admitted.find(a=>a.id===id);
  assert.ok(rows);
  const fail=partial;partial=false;
  const shots=rows.shots.map((r,i)=>({title:r.title,index:i,status:fail&&i?"blocked":"done",output:"20270102-113000-"+String(admitted.length*10+i).padStart(8,"0")+".mp4",acting:"face unavailable"}));
  return {batch:{id,shots,merge:true,status:fail?"error":"done",output:shots.at(-1).output,message:fail?"interrupted":""}};
};
const env={api:response,structuredClone,console};
vm.createContext(env);
vm.runInContext(scripts+';globalThis.series=directorSeries;globalThis.board=stargateBoard;globalThis.planner=directorPlan;globalThis.document={documentElement:{lang:"zh-Hans"}};globalThis.state={mode:"t2v"};stargateBoard.recover=async()=>{};',env);
const series=env.series;
const directing={base:{model:"h3",params:{mode:"t2v",width:256,height:256}},
  async render(md,remember){const rows=env.board.parse(md).rows;
    assert.ok(rows.every(s=>s.prompt.includes("navy shirt")&&s.prompt.includes("eyelids")&&s.prompt.includes("left window")&&s.acting));
    assert.ok(rows.every(s=>!s.reframe&&!/<d>|[\p{Script=Han}]/u.test(s.prompt)));
    const id=String(admitted.length+1).padStart(32,"0");admitted.push({id,shots:rows});await remember(id);return id}
};
const scene={title:"暗房",setting:"左侧窗口",beat:"等候",handoff:"她望着相纸"};
const story="第一集 等待\n照片还没有显影。\n第二集 照片\n终于看清了照片。";
let calls=[];
const options={story,provider:"local",settings:{canContinue:true,production:true,mode:"t2v",dialogue:false,narration:false},directing,note(){},refresh(){},paused:()=>false,
  scope:{provider:"local"},view:()=>{},ask:async(kind,prompt)=>{
    calls.push([kind,prompt]);
    if(kind==="series")return JSON.stringify({title:"显影",bible:"深蓝衬衣",episodes:[{title:"等待",arc:"看向相纸"},{title:"重逢",arc:"认出照片"}]});
    if(kind==="episode")return JSON.stringify({scenes:[scene]});
    assert.match(prompt,/深蓝衬衣/);assert.match(prompt,/左侧窗口/);
    const capture={focus:"reaction",frame:"Woman in a navy shirt at the left window.",cue:"Her gaze stops.",
      move:"hold",pace:"normal",landing:"A clear close-up.",response:"Her eyelids relax.",ambience:"Rain.",lines:[]};
    return JSON.stringify({continuity:"同一房间",shots:[1,2].map((i)=>({title:"反应",action:i===1?"抬头":"认出面孔",performance:"先停一拍",details:"指尖沾水",micro:"眼睑轻颤",continuityOut:"低下头",camera:"固定特写",sound:"水声",seconds:i===1?38:41,link:"match",capture}))});
  }};
(async()=>{
  assert.equal(series.sourceEpisodes(story).length,2);
  assert.equal(series.chunks(story.repeat(600),4100).join(""),story.repeat(600));
  await assert.rejects(series.produce(options),/interrupted/);
  assert.equal(saved.data.episodes[0].done.length,1);
  assert.equal((await series.list())[0].title,"显影");
  const record=await series.load(saved.id);
  await assert.rejects(series.produce({...options,record,directing:{...directing,base:{model:"wrong",params:{}}}}),/请恢复/);
  const data=(await series.produce({...options,record})).data;
  assert.ok(data.complete);
  assert.equal(data.episodes.length,2);
  assert.ok(data.episodes.every(e=>e.done.length===2&&e.acting.length===2&&e.seconds===79));
  assert.deepEqual(admitted.map(a=>a.shots.length),[2,1,2]);
  assert.equal(calls.filter(([k])=>k==="series").length,1);
  assert.equal(calls.filter(([k])=>k==="auto").length,2);
  assert.ok(!calls.filter(([k])=>k==="auto").some(([,v])=>Object.hasOwn(JSON.parse(v.split("\n").at(-1)),"targetSeconds")));
  assert.ok(calls.at(-1)[1].includes("低下头"));
  assert.ok(events.some(([route,op])=>op==="merge"));
  console.log("PASS series, narrative handoff, acting cues, 79 s episodes, interruption and resume.");
})().catch(e=>{console.error(e);process.exitCode=1});
