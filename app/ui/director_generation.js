// Typed shot -> conditioning text. No media, paths, model choice, render
// parameters or post-production commands come from the assistant.
const directorGeneration=(()=>{
  const tr=(cn,en)=>document.documentElement.lang==="en"?en:cn;
  const moves={hold:"holds a static shot",push:"pushes in",pull:"pulls back",pan_left:"pans left",
    pan_right:"pans right",truck_left:"trucks left",truck_right:"trucks right",tilt_up:"tilts up",
    tilt_down:"tilts down",track:"tracks alongside the subject",arc:"arcs around the subject",
    rise:"rises",descend:"descends",handheld:"follows with restrained handheld movement",
    zoom_in:"zooms in",zoom_out:"zooms out",rack_focus:"shifts focus"};
  const shape={focus:"…",frame:"…",cue:"…",move:"…",pace:"…",landing:"…",response:"…",ambience:"…",
    cast:[{look:"A1_v1",appearance:"…"}],light:"…",
    lines:[{id:"S1",speaker:"…",kind:"dialogue",language:"Chinese",text:"…",when:"cue"}]};
  const clean=s=>typeof s==="string"&&s.trim()&&!/[<>\u0000-\u001f\u2028\u2029]|\|\||\[\s*shot\b|(?:integrated_multimodal_description|overall_soundscape|non_diegetic_music|detailed_description)\s*:/i.test(s);
  const english=s=>clean(s)&&/[a-z]/i.test(s)&&!/[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]/u.test(s);
  const exact=(o,fields)=>o&&typeof o==="object"&&!Array.isArray(o)&&
    Object.keys(o).length===Object.keys(fields).length&&Object.keys(fields).every(k=>Object.hasOwn(o,k));

  // Read explicit global constraints separately from any instructions the
  // assistant may have inferred about an individual actor.
  function policy(story){
    const silence=/全程静音|全片无声|完全无声|不要任何声音|complete silence|fully silent/i.test(story);
    const noVoice=/无声短片|默片|(?:禁止|不要|不加|不含)(?:任何)?(?:人声|说话|台词|对白|对话)|(?:^|[，。\n,；！\s]|全片|全程|全剧|全场)(?:无|没有)(?:任何)?(?:人声|台词|对白|对话)|(?:台词|对白|对话|人声)[、字幕配乐旁白和，及 ]*都?不要|no (?:spoken (?:words|lines)|voices?|speech|dialogue|dialog)\b|dialogue[- ]free/i.test(story);
    const narration=/旁白|画外音|内心独白|voice[- ]?over|narrat(?:or|ion)/i.test(story)&&
      !/(?:无|不要|没有|不加|禁止)(?:任何)?(?:旁白|画外音|内心独白)|旁白[、字幕配乐对白和，及 ]*都?不要|no (?:voice[- ]?over|narrat(?:or|ion))/i.test(story);
    const locked=/(?:全程|全片|始终|要求|只用|必须)固定(?:机位|镜头)|禁止运镜|镜头不动|locked[- ]off throughout|no camera move/i.test(story);
    const specifiedMove=/推近|推镜|拉远|拉镜|变焦|摇镜|跟拍|横移|\b(?:zoom|dolly|push in|pull out|pan|track)\b/i.test(story);
    return {production:true,silence,dialogue:!silence&&!noVoice,specifiedMove,
      narration:!silence&&narration&&!/(?:无|不要|禁止|不含)(?:任何)?人声|no (?:voices?|speech)/i.test(story),locked};
  }

  // This object crosses the assistant boundary. Construct a small allowlist
  // from the frozen review snapshot. Never spread model, reference or job data.
  function settings(directing,story,useSource,dimensions){
    const {base,canContinue,canTail}=directing,p=base.params;
    const mode=p.mode,refs=p.refs||{},diff=mode==="diffusers_video",magi=mode==="magi2",swap=mode==="viggle";
    const modes=["t2v","i2v","flf2v","ref2v","viggle","magi2","diffusers_video"];
    if(!modes.includes(mode))throw Error(tr("无法识别当前生成模式。","Unrecognized workflow."));
    const models={wan21:"Wan 2.1",wan_vace_14b:"Wan VACE",wan22_ti2v_5b:"Wan 2.2",
      hunyuan:"HunyuanVideo",ltx:"LTX Video",ltx25_distilled_22b:"LTX 2.5"};
    const catalog=state.models?.find(m=>m.name===base.model);
    const family=magi?"MAGI-2":diff?(Object.hasOwn(models,base.model)?models[base.model]:"video-only"):
      catalog?.sulphur?"Sulphur-3":catalog?.family==="hyperflow"?"H3 HyperFlow":
      /^pi_h3_1_5_/i.test(p.lora_name||"")?"pi-H3 1.5":"MiniMax H3";
    const nativeFps=diff?catalog?.fps:magi?p.fps:24;
    const fps=Number.isFinite(nativeFps)&&nativeFps>0?nativeFps:undefined;
    const canvas=magi?dimensions:[p.width,p.height];
    const [w,h]=canvas?.length===2&&canvas.every(x=>Number.isSafeInteger(x)&&x>0)?canvas:[];
    const selected=p.magi_mode||p.ltx25_mode||p.vace_mode||(diff?(p.image_path?"i2v":"t2v"):mode);
    const input=modes.includes(selected)?selected:mode;
    const audio=diff?"video-only":p.mute||p.swap_audio==="mute"?"muted":
      p.soundtrack||p.force_audio||p.swap_audio==="source"?"provided":p.swap_audio==="part"?"mixed":"generated";
    const policyValues=policy(story);
    if(!["generated","mixed"].includes(audio))policyValues.dialogue=policyValues.narration=false;
    return {...policyValues,mode,canContinue:!!canContinue,canTail:!!canTail&&audio==="generated",
      canvas:w?[w,h]:undefined,language:document.documentElement.lang,
      pictures:refs.images?.length||0,motionVideos:swap?1:useSource?refs.videos?.length||0:0,audios:refs.audios?.length||0,
      capabilities:{family,input,fps,orientation:w?(w===h?"square":w>h?"landscape":"portrait"):undefined,
        firstFrame:!!p.image_path||input==="i2v"||input==="flf2v",lastFrame:!!p.last_image_path||input==="flf2v",
        anchoredFrames:p.guides?.length||0,audio,smallFrame:!!w&&Math.min(w,h)<480,
        fastPreview:/^pi_h3_1_5_2step/i.test(p.lora_name||"")}};
  }
  function disclosure(s){
    if(!s?.capabilities)return "";
    const c=s.capabilities;
    const sound=({"video-only":tr("无音轨","video only"),muted:tr("静音","muted"),provided:tr("指定音轨","supplied track"),
      mixed:tr("部分原声","partial source"),generated:tr("生成声音","generated audio")})[c.audio];
    const summary=[c.family,c.input,s.canvas?.join(" × "),c.fps&&c.fps+" fps",sound].filter(Boolean).join(" · ");
    return "\n"+summary+"\n"+tr("同时发送画幅、参考素材数量、首尾帧和续镜能力。不会附加素材、文件路径或设备信息。",
      "Also shares framing, reference counts, anchor and continuation capabilities. No media, paths or device details attached.");
  }

  function brief(){
    return [
      tr("先确定每场角色想从谁那里得到什么、阻碍是什么、哪条新信息改变了选择。独角戏也要有关系对象。让潜台词留在 performance。按观众先看什么、为何转移注意力、最后看谁的反应调度演员和镜头。优先拍刺激发生前的状态、刺激和一次可见变化，停稳看完余韵。对话也拍听者。遵守轴线、眼线、留白和前镜落幅，变景别要有理由。",
        "Identify want, obstacle, relationship (also in a solo scene), and the new fact changing a choice. Keep subtext in performance. Block for the viewer's attention. Establish baseline, show a trigger and one changed behavior, then stay with it. Show listeners. Preserve axis, eyelines, look room and the last frame. Motivate each change of scale."),
      tr("读脸的转折用 reaction。先让观众认出线索，利用人物走位、转焦或一次靠近把注意力交给表演，在人物反应前停稳。双眼、眉和嘴角都要看清，视线略偏镜头，眼平或略低，眼内有反光，避开长时间俯视头顶和低头挡眼。表演要有能看出区别的前后状态。眼神先停，稍后才松开眉或唇。已在特写时延长观察。场地、动作或物件镜按需要跟移、揭示或留住画面。尊重用户指定的静止、遮挡和风格。",
        "Use reaction to read a face. Show a clue, then move attention using blocking, focus or a push. Settle BEFORE the face changes. Show both eyes, brows and lips, near-axis eyeline, eye level or just below with catchlights. Avoid top views and buried chins. Contrast a readable baseline with delayed release of one feature. Stay when already close. Track, reveal or hold for action, geography and inserts. Honor explicit stillness, occlusion and style."),
      tr("只有 capture 送给视频模型。除 lines.text 保留原话，其余 capture 用简洁英文，不写姓名汉字。转折前先建立关系，等线索出现才转向反应；若确需改变摄影机距离，选择相符的运动。在 cast 里列出入画角色，其他字段只写角色称呼、道具与位置，不重复或改写外形。frame 写风格、起幅与起始状态，cue 写可见或可听的触发，landing 写落幅，response 写停稳后的具体变化和保留的姿势。各字段只写画面事实，禁止旁白、心理解说、引号、标签或重复写运镜。镜头动作只选一次，写入 move，pace 为 slow/normal/fast。保持本镜 camera 与 capture 一致。",
        "Only capture reaches the video model. Use concise English inside capture except verbatim lines.text. Choose the move matching any change in camera distance. Keep appearance and lighting in cast and light only, referring to visible actors by role elsewhere. frame is the opening look and state, cue the observable trigger, landing the final composition, response the visible change and resting pose once settled. No exposition, quoted speech, tags or camera movement in those fields. Select one move and slow/normal/fast pace matching camera."),
      tr("对白场先按两人的关系把整段话顺读一遍再落镜。人说话时有明确对象，重音只落在改变关系的字眼，听者的反应可以先于切镜。不要给每个字安排停顿，不用播音腔、朗诵腔或强行耳语。句中逗号不是剪辑点。若人脸已经占据画面，优先让演员完成反应，整句说完再改变机位。保持同一电话、持握手、窗外时间及光源。",
        "Read a whole exchange for the relationship before assigning shots. Address the listener with one natural emphasis. Let the listener react before a cut. Avoid syllable pauses, announcer cadence, declamation and forced whispers. Do not cut on every comma. When already close, stay for the answer. Preserve the phone, hand, time outside the window and light source."),
      "focus = space/action/insert/reaction. move = "+Object.keys(moves).join("/")+".",
      tr("每场比较两种拍法，选一种能让观众自己发现变化的方案。先决定视点、主次和明暗对照，再让表演、摄影和剪切相互配合。人物与物件间的距离、手上未完成的事、对视或避开都能表现关系。尽量让起因和后果同镜可读。声音和动作可跨切点，别把故事讲两遍。能用调度说清就不必推近。rack_focus 表示机位不动、只转焦一次，frame 和 landing 的前后景在同一构图里，分别点明起焦和落焦对象。禁止同时推镜。",
        "Consider two approaches and deliver the one that lets viewers discover a change. Choose POV, visual priority and tonal contrast. Coordinate blocking, camera and cut. Show relationships through distance, interrupted tasks and eye contact. Keep cause and effect together when legible. If blocking is enough, hold. For rack_focus specify two existing depth planes in one locked composition, the sharp subject in frame and the new one in landing. No push."),
      tr("capture.cast 只列当前可见角色，空镜为 []。每个角色固定 look 编号如 A1_v1，只在剧情明确改变造型时换版本。appearance 用英文写身份、脸、发型、服装和配饰，不写表情、动作或地点。light 英文简述实际光源、明暗关系、主色与材质，在同一地点时段以场内物体为参照，不用画面左右。人物和光源只在这里锁定，frame 主要写起幅与站位。不要给全片套同一色调或强行加推镜。",
        "capture.cast lists only visible people or []. Keep each look ID (A1_v1) until a scripted change. English appearance states role, face, hair, wardrobe and accessories without emotions, action or location. light specifies a practical source relative to a fixed object in the set, contrast, palette and texture for that place and time. In frame give opening composition and positions. Avoid formulaic color or moves."),
      tr("先在内部按剧本、摄影、表演、场记与声音复核，修正后只交最终方案。每场明确想得到什么、代价、转折与后果。按 capabilities 中的实际生成能力设计镜头。按画幅保护视线空间和手部落点，按 fps 留足动作和停顿，遵守指定首尾帧。小画幅或快速预览中简化背景，让关键表情占据画面，线索与眼神先后出现。没有图像内容时不要猜参考图里的人物。无音轨或指定音轨时用动作承载信息。不要按采样窗口给整片定时长。",
        "Before returning the final plan, check story, camera, acting, continuity and sound. Give each scene stakes, a turn and consequences. Follow the supplied capabilities. Protect eyelines and hand positions within the frame, time beats for native fps and honor anchors. On small frames or fast previews, simplify backgrounds and show clues and faces in turn. Never guess unseen reference content. Tell the story visually for video-only or supplied tracks. Sampling windows never set film duration."),
      tr("ambience 只用英文写实际环境和物件声音，不提人声，不写否定句。没人出声时 lines=[]。不用解说填空，不把心理活动、表演指令读出。dialogue=false 禁对白，narration=false 禁旁白，silence=true 完全静音，locked=true 摄影机固定，可用 hold 或同构图转焦。只在有台词时填 lines，按顺序逐字保留原文和标点。角色 id 全剧固定如 S1，speaker 用英文写人物和音色，language 写 Chinese 或 English 等原语言名，kind 为 dialogue、offscreen 或 voiceover，when 为 cue 或 response。给每句留足自然语速的时间，每句只出现一次。",
        "ambience contains English environmental and object sounds only, no negatives. Use lines=[] for no speech. Never narrate directions or thoughts. Honor dialogue=false, narration=false, silence=true and locked=true. Preserve exact scripted words and punctuation in lines. Stable id S1 etc, English speaker and timbre, language name e.g. Chinese, kind dialogue/offscreen/voiceover, when cue/response. Leave real speaking time and say each line just once.")
    ].join("\n");
  }

  function validate(s,settings,index){
    const c=s.capture;
    const check=(ok,zh,en)=>{if(!ok)throw Error(tr("第 "+(index+1)+" 镜","Shot "+(index+1)+" · ")+tr(zh,en))};
    // Accept scenes saved before the cast/light fields were added.
    const {cast,light,...previous}=shape;
    check((exact(c,shape)||exact(c,previous))&&["space","action","insert","reaction"].includes(c.focus)&&
      ["frame","cue","landing","response","ambience"].every(k=>english(c[k]))&&
      typeof c.move==="string"&&Object.hasOwn(moves,c.move)&&["slow","normal","fast"].includes(c.pace)&&Array.isArray(c.lines),
      "需要完整的英文拍摄描述、机位和声音分轨。","Needs a complete English capture plan, camera move and sound fields.");
    if(c.cast!==undefined)check(english(c.light)&&Array.isArray(c.cast)&&
      c.cast.every(a=>exact(a,cast[0])&&clean(a.look)&&english(a.appearance))&&
      new Set(c.cast.map(a=>a.look)).size===c.cast.length,
      "角色造型编号重复或灯光与造型不完整。","Invalid cast or lighting continuity.");
    check(!/["“”「」]|\b(?:dialogue|voices?|voice[- ]?over|narrat(?:es?|or|ion)|says?|speaks?|whispers?)\b/i.test(c.ambience)&&
      ![c.frame,c.cue,c.landing,c.response].some(v=>/["“”「」]|\b(?:says?|speaks?|whispers?|narrates?)\s*:/i.test(v)),
      "请把台词从画面和环境声中移出。","Move speech out of picture and ambience.");
    const lines=c.lines.map(l=>{
      check(exact(l,shape.lines[0])&&typeof l.id==="string"&&/^S[1-9]\d*$/.test(l.id)&&english(l.speaker)&&
        typeof l.language==="string"&&/^[A-Za-z]+(?:[ -][A-Za-z]+)*$/.test(l.language)&&clean(l.text)&&
        ["dialogue","offscreen","voiceover"].includes(l.kind)&&["cue","response"].includes(l.when),
        "缺少有效的角色、语言或原台词。","Invalid speaker, language or spoken line.");
      return {...l};
    }).filter(l=>!settings.silence&&(l.kind==="voiceover"?settings.narration:settings.dialogue));
    check(!lines.some((l,i)=>i&&l.when==="cue"&&lines[i-1].when==="response"),
      "对白与反应的顺序有冲突。","Speech cues are out of sequence.");
    const changeScale=c.focus==="reaction"&&c.move==="hold"&&/\b(?:wide|medium|waist[- ]up)\b/i.test(c.frame)&&
      !/\bclose[- ]?up\b/i.test(c.frame)&&/\bclose[- ]?up\b/i.test(c.landing);
    const close=/\b(?:close[- ]?up|tight portrait|facial close|close portrait)\b/i;
    const alreadyClose=c.focus==="reaction"&&close.test(c.frame)&&close.test(c.landing);
    const hold=alreadyClose&&!settings.specifiedMove&&["push","pull","zoom_in","zoom_out"].includes(c.move);
    const push=changeScale&&!settings.locked;
    return {...c,lines,move:hold||settings.locked&&c.move!=="rack_focus"?"hold":push?"push":c.move,pace:push?"slow":c.pace,
      ambience:settings.silence?"N/A":c.ambience};
  }

  function speech(l){
    const tag="<d>["+l.language+"] "+l.text+"</d>";
    const who=l.speaker+" ("+l.id+")";
    if(l.kind==="voiceover")return who+" says in an off-screen voiceover: "+tag+" while their lips remain completely closed.";
    return (l.kind==="offscreen"?"Off screen, ":"")+who+" says: "+tag;
  }
  const sentence=t=>/[.!?]$/.test(t.trim())?t.trim():t.trim()+".";
  function direction(c){
    if(c.move==="hold")return "The camera holds a static shot.";
    const speed=c.pace==="slow"?" at slow speed":c.pace==="fast"?" at fast speed":"";
    if(c.move==="rack_focus")return "The framing stays locked. Focus shifts once"+speed+" to the other depth plane and settles.";
    return "The camera "+moves[c.move]+speed+" and settles.";
  }

  // Cast and speaker identity can span episodes. Lighting belongs to a
  // location and time, and starts afresh at a new scripted scene.
  function continuity(shots,history=[]){
    const looks=new Map(),voices=new Map(),lights=new Map();
    function remember(map,key,value){
      if(!map.has(key))map.set(key,value);
      return map.get(key);
    }
    function apply(s,prior){
      const c=s.capture;
      if(!c)return s;
      if(s.breakBefore)lights.clear();
      const cast=c.cast?.map(a=>({...a,appearance:remember(looks,a.look,a.appearance)}));
      const lines=c.lines.map(l=>({...l,speaker:remember(voices,l.id,l.speaker)}));
      const light=c.light&&s.place&&!prior?remember(lights,s.place,c.light):c.light;
      return {...s,capture:{...c,...(cast?{cast,light}:{}),lines}};
    }
    for(const s of history)apply(s,true);
    return shots.map(s=>apply(s,false));
  }
  // A long take can span model windows. Keep each cue, move, line and
  // response in a single time interval, never restart a gesture on overlap.
  function prompt(s,setup,phase="all"){
    const c=s.capture,mode=setup.mode;
    const first=phase==="all"||phase==="open", last=phase==="all"||phase==="close";
    const read=when=>c.lines.filter(l=>l.when===when);
    const opening=first?read("cue"):[],ending=last?read("response"):[];
    const hasMouth=[...opening,...ending].some(l=>l.kind==="dialogue");
    const syncTrack=["provided","mixed"].includes(setup.capabilities?.audio);
    const spoken=l=>mode==="magi2"?l.speaker+(l.kind==="dialogue"?" says ":" speaks off screen ")+
      "in "+l.language+": “"+l.text+"”":speech(l);
    const subject=c.focus==="reaction";
    const head=s.control.carry||!first?"Continue from the exact preceding posture, eyeline, hand positions and light.":"";
    const actions=[head,first?sentence(c.frame):"The ongoing action continues with the same subject, styling and set.",
      ...(c.cast||[]).map(a=>sentence(a.appearance)),c.light?sentence(c.light):"",
      first?sentence(c.cue):"",...opening.map(spoken),
      first?direction(c):"The camera remains steady in the settled composition.",sentence(c.landing),
      subject?(/profile|side view/i.test(c.landing)?"Hold the profile. The near eye catches a reflection and stays sharp.":
        "Keep both eyes and the mouth readable in the settled composition. Hold the gaze for a beat."):"",
      hasMouth?"Natural conversational phrasing addressed to the listener, with no syllable-by-syllable pauses.":"",
      last?sentence(c.response):"Sustain the current posture with natural breathing.",
      ...ending.map(spoken),
      subject&&last?"Hold on the changed expression before cutting.":"",
      !hasMouth&&["action","reaction"].includes(c.focus)?
        syncTrack?"Follow the supplied audio timing for speech and pauses. Listeners remain silent.":
        "The mouth stays quiet, moving only with the expression.":""];
    const body=actions.filter(Boolean).join(" ");
    const sound="overall_soundscape: "+c.ambience+"\n\nnon_diegetic_music: N/A";
    if(mode==="ref2v"||mode==="viggle"){
      const refs=[];
      for(let i=1;i<=setup.pictures;i++)refs.push("<Picture "+i+"> provides visual reference "+i+".");
      for(let i=1;i<=setup.motionVideos;i++)refs.push("<Video "+i+"> provides action and timing.");
      for(let i=1;i<=setup.audios;i++)refs.push("<Audio "+i+"> provides sound reference.");
      return ["subject_definitions: "+(refs.join(" ")||"N/A"),
        "summary: "+sentence(c.frame),"retention_analysis: Preserve the referenced identities, timing and physical continuity.",
        "detailed_description: [Shot 1] "+body,sound].join("\n\n");
    }
    if(mode==="magi2")return body+" Ambient sound: "+c.ambience;
    if(!["t2v","i2v","flf2v"].includes(mode))return actions.filter(x=>x&&!x.includes("<d>")).join(" ");
    const anchor=mode==="flf2v"?"How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot 1) aligns with the "+s.seconds.toFixed(2)+"-second mark of the target video.":
      mode==="i2v"||(s.control.carry===1&&first)?"For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.":"";
    return [anchor,"integrated_multimodal_description: [Shot 1] "+body,sound].filter(Boolean).join("\n\n");
  }
  // Some jobs (including on cloud nodes) are split by the queue, not
  // Metal's latent-window planner. Both must deliver a line only once.
  function prepareWindows(entry,s){
    const p=entry.params;
    if(!s?.capture||!["t2v","i2v","flf2v","ref2v"].includes(p.mode)||p.prompt?.includes("||"))return;
    if(p.seconds<=(entry.carry===22?340/24:15))return;
    const setup={mode:p.mode,pictures:p.refs?.images?.length||0,motionVideos:p.refs?.videos?.length||0,
      audios:p.refs?.audios?.length||0};
    entry.directorWindows=["open","middle","close"].map(phase=>{
      const mode=p.mode==="flf2v"&&phase!=="close"?"i2v":p.mode;
      return prompt(s,{...setup,mode},phase);
    });
  }
  return {shape,policy,settings,disclosure,brief,validate,continuity,prompt,prepareWindows};
})();
