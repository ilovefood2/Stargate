// Pure text and mocked storyboard planning only. No services or media.
const fs=require("fs"),path=require("path"),assert=require("node:assert/strict");
const root=process.env.SG_TEST_RESOURCES||path.resolve(__dirname,"..");
const scripts=["storyboard","director_controls","director_generation","director_plan"].map(k=>
  fs.readFileSync(path.join(root,"ui",k+".js"),"utf8")).join("\n;\n");
const {directorPlan:director,directorGeneration:studio,stargateBoard:board}=eval(scripts+';({directorPlan,directorGeneration,stargateBoard})');
global.document={documentElement:{lang:"zh-Hans"}};
global.state={mode:"t2v"};
const opts={canTail:true,canContinue:true,mode:"t2v",pictures:0,motionVideos:0,audios:0,...studio.policy("暗房")};
const quiet={...opts,...studio.policy("相纸显影。台词、字幕和配乐都不要。")};
const supplied=studio.settings({base:{params:{mode:"t2v",soundtrack:"private.wav"}}},"她轻声发问。",false);
const capture={focus:"reaction",move:"push",pace:"slow",frame:"A young woman in a navy shirt watches the print, her jaw set.",
  cue:"A familiar face emerges in the tray.",landing:"Her eyes fill the upper third, just above the rim.",
  response:"The line between her brows smooths out.",ambience:"Rain taps the window.",lines:[]};
const shot={title:"认出",place:"room",take:"A",action:"看到相片",event:"认出故人",seconds:4,camera:"推近",
  sound:"旁白不要读",micro:"眉间放松",performance:"她急于看清照片",continuityOut:"她手指松开",capture};
const lead={...shot,title:"显影",action:"相纸上出现轮廓",event:"一枚银燕",capture:{...capture,focus:"action",move:"hold"}};
const line={id:"S1",speaker:"A photographer with a low voice",language:"Chinese",kind:"dialogue",text:"真的是你吗？",when:"response"};
const withLine=(n={})=>({...shot,capture:{...capture,lines:[{...line,...n}]}});
const plan=(shots,setup=opts)=>director.decode(JSON.stringify({continuity:"她在等待，不要念这句话",shots}),null,setup);
const rows=(shots,setup=opts)=>board.parse(director.markdown(plan(shots,setup),false,0,setup)).rows;
assert.equal(quiet.dialogue,false);
const silent=rows([lead,withLine()],quiet);
const sync=rows([withLine()],supplied)[0].prompt;
assert.match(sync,/supplied audio timing/);
assert.doesNotMatch(sync,/mouth stays quiet|private\.wav|<d>/);
assert.equal(silent[1].carry,22);
assert.ok(silent.every(s=>!s.reframe&&!/<d>|<Picture|[一-鿿]/.test(s.prompt)));
assert.match(silent[1].prompt,/familiar face.*pushes in.*settles.*both eyes.*beat.*brows smooths.*Hold on/);
assert.match(silent[1].prompt,/overall_soundscape: Rain taps the window.\n\nnon_diegetic_music: N\/A$/);
assert.equal(rows([withLine({kind:"voiceover"})])[0].prompt,silent[1].prompt.replace("Continue from the exact preceding posture, eyeline, hand positions and light. ",""));
const audible=rows([lead,withLine(),{...lead,event:"再等",action:"看窗外"}]);
assert.equal(audible[1].carry,"auto");
assert.equal(audible[2].carry,"auto");
assert.match(audible[1].prompt,/^For the target video.*<Picture 1>/);
assert.match(audible[1].prompt,/\(S1\) says: <d>\[Chinese\] 真的是你吗？<\/d>/);
assert.doesNotMatch(audible[1].prompt,/lips stay|overall_soundscape:[\s\S]*真的是/);
const vo=rows([withLine({kind:"voiceover"})],{...opts,...studio.policy("保留旁白")})[0];
assert.match(vo.prompt,/says in an off-screen voiceover: <d>.*<\/d> while their lips remain completely closed/);
assert.match(rows([shot],{...opts,...studio.policy("完全无声，全程固定机位")})[0].prompt,/static shot.*\n\noverall_soundscape: N\/A/);
assert.doesNotMatch(rows([shot],{...opts,mode:"diffusers_video"})[0].prompt,/<d>|overall_soundscape|integrated_multimodal/);
assert.match(rows([shot],{...opts,mode:"ref2v",pictures:1})[0].prompt,/^subject_definitions: <Picture 1>[\s\S]+detailed_description: \[Shot 1\]/);
assert.match(rows([shot],{...opts,mode:"flf2v"})[0].prompt,/Picture 2 .*4\.00-second/);
for(const bad of [{frame:"<d>leak</d>"},{id:"remote"},{move:"@carry"},{ambience:"Narration by the woman"},
    {response:"重复动作"},{lines:[{...line,text:"x</d>"}]},{lines:[{...line,id:"../1"}]}]){
  assert.throws(()=>rows([{...shot,capture:{...capture,...bad}}]));
}
assert.throws(()=>rows([{...shot,capture:undefined}]));
const long=plan([{...withLine(),seconds:33}]).shots[0],entry={params:{seconds:33,mode:"t2v"}};
director.nativeTake(entry,long,"不得念出的指导");
assert.equal(entry.params.prompt.split(" || ").length,4);
assert.equal(entry.params.prompt.match(/<d>/g).length,1);
assert.equal(entry.params.prompt.match(/pushes in/g).length,1);
assert.equal(entry.params.prompt.match(/familiar face/g).length,1);
assert.doesNotMatch(entry.params.prompt,/不得念出|急于看清/);
console.log("PASS prepared frames, motivated motion, isolated H3 dialogue, silent reaction, voiceover, reference and long takes");

// The technical brief has no account, filename, prompt or machine identifiers.
const make=(params,name="secret-model")=>({base:{model:name,params},canContinue:true,canTail:true});
const draft=make({mode:"ref2v",width:256,height:256,lora_name:"pi_h3_1_5_2step_private",
  clip_name:"secret-clip",prompt:"secret prompt",seed:7911137,source_video:"secret source",
  endpoint:"secret endpoint",refs:{images:["secret.png"],videos:[{video:"secret.mov"}],audios:[]}});
const spec=studio.settings(draft,"只听雨声，无对白",false);
assert.equal(spec.capabilities.family,"pi-H3 1.5");
assert.equal(spec.capabilities.fps,24);
assert.equal(spec.capabilities.orientation,"square");
assert.ok(spec.capabilities.fastPreview&&spec.capabilities.smallFrame);
assert.equal(spec.pictures,1);assert.equal(spec.motionVideos,0);
assert.doesNotMatch(JSON.stringify(spec),/secret|private|7911137/);
assert.match(studio.disclosure(spec),/256 × 256.*24 fps/);
state.models=[{name:"wan21",fps:16}];
const wan=studio.settings(make({mode:"diffusers_video",width:480,height:832},"wan21"),"聊起旧事");
assert.equal(wan.capabilities.fps,16);
assert.equal(wan.capabilities.orientation,"portrait");
assert.equal(wan.capabilities.audio,"video-only");
assert.ok(!wan.dialogue);
const magi=studio.settings(make({mode:"magi2",magi_mode:"i2v",fps:12.5}),"走出门",false,[640,352]);
assert.equal(magi.capabilities.family,"MAGI-2");
assert.ok(magi.capabilities.firstFrame);
assert.equal(magi.capabilities.fps,12.5);
assert.deepEqual(magi.canvas,[640,352]);

const around=(look,appearance,light,overrides={})=>({...capture,cast:[{look,appearance}],light,...overrides});
const first={...lead,capture:around("A1_v1","A woman with a low ponytail.","Amber lamp by the sink.")};
const next={...shot,capture:around("A1_v1","A woman with short hair.","Blue overhead lamp.",
  {move:"rack_focus",frame:"The print is sharp in the foreground; her eyes fill the background."})};
const part=rows([first,next],{...quiet,locked:true})[1].prompt;
assert.match(part,/ponytail.*Amber lamp.*framing stays locked.*Focus shifts once.*both eyes/i);
assert.doesNotMatch(part,/short hair|Blue overhead|pushes in/);
const change=rows([first,{...next,place:"street",take:"B",capture:around("A1_v2","A woman with short hair.","Blue overhead lamp.")}])[1];
assert.match(change.prompt,/short hair.*Blue overhead/);
assert.doesNotMatch(change.prompt,/ponytail/);
const episode2=studio.continuity([next],[first])[0];
assert.match(episode2.capture.cast[0].appearance,/ponytail/);
assert.match(episode2.capture.light,/Blue/);
const timed=plan([lead,{...withLine({text:"这张照片，我一直以为再也找不到了。"}),seconds:.5}]);
assert.ok(timed.shots[1].seconds>3);
const fit=director.distribute(timed,6);
assert.equal(director.timeline(fit.shots).total,6);
assert.ok(fit.shots[1].seconds>=3);
const freeze=plan([{...withLine(),seconds:.5}],{...opts,motionVideos:1});
assert.equal(freeze.shots[0].seconds,.5);
const segment={params:{mode:"t2v",seconds:33},carry:"off"};
studio.prepareWindows(segment,long);
assert.equal(segment.directorWindows.length,3);
assert.equal(segment.directorWindows.join(" ").match(/<d>/g).length,1);
console.log("PASS capability allowlist, lens focus, cast, practical light, dialogue pacing, source timing, queue split");
const returned=plan([first,{...lead,event:'detail',take:'prop',action:'key',capture:{...capture,cast:[],light:'An amber lamp.',focus:'insert'}},{...next,link:'match'}],opts);
const entry3={params:{mode:'t2v',prompt:'Face in focus.'}};
assert.equal(returned.shots[2].control.carry,0);
director.matchReturn(entry3,returned.shots,2,true);
assert.equal(entry3.frameSource,0);
assert.equal(entry3.carry,'auto');
const noReuse={params:{mode:'t2v',prompt:'new angle'}};
director.matchReturn(noReuse,[{...first,take:'other'},...returned.shots.slice(1)],2,true);
assert.ok(!('frameSource' in noReuse));
director.matchReturn(noReuse,returned.shots.slice(1),1,true);
assert.ok(!('frameSource' in noReuse));
console.log('PASS actor after insert, no stale references on resume or new camera');
const tight={...shot,capture:{...capture,frame:"Tight portrait by the switchboard.",landing:"Close portrait in profile next to the phone."}};
const stable=rows([tight])[0].prompt;
assert.match(stable,/holds a static shot.*near eye/);
assert.doesNotMatch(stable,/both eyes|pushes in/);
assert.match(rows([tight],{...opts,...studio.policy("推近")})[0].prompt,/pushes in/);
assert.match(rows([withLine()])[0].prompt,/conversational phrasing/);
