// Shot files are plain text. No script, command or external path is executed.
const stargateBoard = (() => {
  const tr = (zh, en) => typeof document !== "undefined" && document.documentElement.lang === "en" ? en : zh;
  const fail = (zh, en) => { throw Error(tr(zh, en)); };
  const tail = v => [22,39,56].includes(v);
  const hasCarry = v => v==="auto"||tail(v);
  const autoModes=["t2v","ref2v","i2v","flf2v"];
  const supportsFrame=base=>autoModes.includes(base?.params?.mode)||base?.params?.mode==="magi2"||
    (base?.params?.mode==="diffusers_video"&&(["ltx","wan_vace_14b","wan22_ti2v_5b"].includes(base.model)||base.model==="ltx25_distilled_22b"&&base.params.ltx25_mode!=="ref2v"));
  const firstVideo=p=>{
    const item=p?.refs?.videos?.[0];
    return p?.source_video||(typeof item==="string"?item:item?.video);
  };
  const off = v => /^(?:off|false|0|no|none|-|无|关|不|不用|不送|否)$/i.test(v);
  const aliases = new Map(Object.entries({
    时间:"range", 时段:"range", 图片:"pictures", 参考图:"pictures", 视频:"video", 参考视频:"video",
    原片:"passthrough", 原片直出:"passthrough", 直出:"passthrough", 声音:"sound", 音频输出:"sound",
    首帧:"first", 首帧图:"first", 种子:"seed", 定格:"hold", 开头定格:"hold", 画幅:"aspect", 画幅比例:"aspect", 比例:"aspect",
    aspect_ratio:"aspect", 分段:"segment", 分段方式:"segment", segmentation:"segment", 关键帧:"keyframes", 衔接帧:"carry",
    脸部模糊:"face_blur", 原片人脸:"face_mode", 人脸:"face_mode", 白模:"face_mode", 遮罩:"face_mask"
  }));
  const normalize = text => text
    .replace(/(?:@\s*|<\s*)(图片|图像|picture|image|视频|video|音频|音乐|audio)\s*(\d+)(?:>|(?=\D|$))/gi,
      (_, kind, num) => "<" + (/^(video|视频)$/i.test(kind) ? "Video" : /^(audio|音频|音乐)$/i.test(kind) ? "Audio" : "Picture") + " " + num + ">");
  function seconds(value) {
    const s = value.trim().replaceAll("：",":").replace(/(?:秒|s)$/i,"");
    if (!/^(?:\d+:){0,2}\d+(?:\.\d+)?$/.test(s)) return NaN;
    return s.split(":").reduce((t,n) => t*60 + Number(n), 0);
  }
  function shot(prompt = "") {
    return {prompt, checked:true, duration:"", seed:"", title:"", start:null, video:null, pass:false, sound:""};
  }
  // Calculate in frame numbers so adjacent cuts share an exact boundary,
  // even after dozens of fractional timestamps on a 24 fps timeline.
  function segments(start,end,cuts,maxSeconds=15,minFrames=12) {
    const a=Math.round(start*24), b=Math.round(end*24), limit=Math.floor(maxSeconds*24);
    if (![a,b,limit].every(Number.isFinite) || a<0 || b<=a || !Number.isSafeInteger(b) || b-a<minFrames ||
        limit<minFrames || !Number.isSafeInteger(limit))
      fail("请检查起止点和分段长度","Check in/out points and segment length.");
    const marks=[a];
    for (const n of cuts.map(t=>Math.round(t*24)).sort((l,r)=>l-r))
      if (n-marks.at(-1)>=minFrames && b-n>=minFrames) marks.push(n);
    marks.push(b);
    const result=[];
    for (let i=1;i<marks.length;i++) {
      const from=marks[i-1], span=marks[i]-from, count=Math.ceil(span/limit);
      if (span<count*minFrames) fail("请增大分段上限","Increase the maximum shot length");
      for (let k=0;k<count;k++) {
        const left=from+Math.round(k*span/count), right=from+Math.round((k+1)*span/count);
        result.push({start:+(left/24).toFixed(5),duration:+((right-left)/24).toFixed(5)});
      }
    }
    return result;
  }
  function splitPrompt(text) {
    if (text.includes("||")) return text.split("||").map(s=>s.trim());
    const tags=[...text.matchAll(/^\s*\[(?:Shot|镜头)\s*\d+\]/gim)];
    if (tags.length<2) return [text.trim()];
    // Keep shared subject and environment descriptions in each generated shot.
    const header=text.slice(0,tags[0].index).trim();
    const last=text.slice(tags.at(-1).index);
    const where=last.search(/^\s*(?:dialogue|overall_soundscape|non_diegetic_music)\s*:/im);
    const end=where<0?text.length:tags.at(-1).index+where;
    const footer=text.slice(end).trim();
    return tags.map((tag,i)=>[header,text.slice(tag.index,tags[i+1]?.index??end).trim(),footer]
      .filter(Boolean).join("\n"));
  }
  function sourceShots(cuts,text,source) {
    const parts=splitPrompt(text);
    if (parts.length!==1 && parts.length!==cuts.length)
      fail("提示词分段数 "+parts.length+" 与镜头数 "+cuts.length+" 不同，请使用单条提示词或逐镜对应",
           parts.length+" prompts for "+cuts.length+" shots. Use a single prompt or one per shot.");
    return cuts.map((range,i)=>({...shot(parts[parts.length===1?0:i]),...range,video:true,source}));
  }
  function anchors(text) {
    if (!text || off(text)) return [];
    const pairs=text.split(/[,，、]/).map(x=>{
      const match=/^\s*(\d+)\s*[=＝]\s*([1-9])\s*$/.exec(x);
      if(!match)fail("关键帧请填写 帧号=图号，如 0=1,24=2","Use frame=picture pairs, e.g. 0=1,24=2");
      return {frame:+match[1],picture:+match[2]};
    });
    if(pairs.length>9 || new Set(pairs.map(x=>x.frame)).size!==pairs.length)
      fail("最多 9 个关键帧，帧号不可重复","Use up to nine distinct frame numbers");
    return pairs.sort((a,b)=>a.frame-b.frame);
  }
  function cameraPath(v){
    const min=[100,0,0,100,0,0,0,1,0],max=[200,100,100,200,100,100,99,100,1];
    if(!Array.isArray(v)||v.length!==9||v.some((x,i)=>!Number.isInteger(x)||x<min[i]||x>max[i])||v[6]>=v[7])
      fail("无效的数字构图轨迹","Invalid reframe path");
    return v.slice();
  }
  const cameraLabel=v=>tr("本机数字构图 ","Local reframe ")+v[0]+"% ("+v[1]+", "+v[2]+") → "+v[3]+"% ("+v[4]+", "+v[5]+") · "+v[6]+"–"+v[7]+"% · "+(v[8]?tr("缓入缓出","Ease"):tr("匀速","Linear"));
  function parse(text) {
    const defaults = new Map(), warnings = new Set(), rows = [];
    let part, body = [], options;
    function finish() {
      if (!part) return;
      const row = shot(normalize(body.join("\n").trim()));
      row.title = part.name;
      const get = key => options.get(key);
      if (get("range")) {
        const range = get("range").split(/[-–—~～至]/).map(seconds);
        const hold = Number(get("hold") || 0);
        if (range.length !== 2 || !range.every(Number.isFinite) || range[1] <= range[0] || !(hold >= 0))
          fail("时间段无效 · " + row.title, "Invalid range · " + row.title);
        row.start = Math.max(0, range[0] - hold);
        row.duration = +(range[1]-range[0]).toFixed(4);
        row.cutDuration = +(range[1]-hold-row.start).toFixed(4);
      }
      if (get("pictures") !== undefined) {
        const list = get("pictures").trim();
        row.pics = !list || off(list) ? [] : [...new Set(list.split(/[，,、；;\s]+/).map(Number))];
        if (row.pics.some(n => !Number.isInteger(n) || n < 1 || n > 9))
          fail("参考图编号无效 · " + row.title, "Invalid picture number · " + row.title);
      }
      row.video = options.has("video") ? !off(get("video")) :
        (get("keyframes")||get("carry")) ? false : null;
      row.pass = options.has("passthrough") && !off(get("passthrough"));
      row.seed = get("seed") ?? "";
      if(options.has("acting")&&!off(get("acting")))row.acting=true;
      if(options.has("reframe")){
        const raw=get("reframe");
        if(!/^\d+(,\d+){8}$/.test(raw)||row.pass)fail("请检查 @reframe，原片直出不支持数字构图","Check @reframe. Passthrough shots cannot be reframed.");
        row.reframe=cameraPath(raw.split(",").map(Number));
      }
      if(get("keyframes")) {anchors(get("keyframes"));row.keys=get("keyframes");}
      if(options.has("carry")) {
        const carry=get("carry");
        row.carry=off(carry)?"off":/^(auto|last|自动|末帧|自动末帧)$/i.test(carry)?"auto":Number(carry);
        if(row.carry!=="auto"&&row.carry!=="off"&&!tail(row.carry))fail("承接可选 auto、off、22、39、56","Use auto, off, or 22, 39, 56 tail frames");
      }
      if (get("first") && !off(get("first"))) {
        row.first=Number(get("first"));
        if (!Number.isInteger(row.first) || row.first<1 || row.first>9)
          fail("无效首帧编号", "Invalid first picture number");
      }
      row.aspect = get("aspect");
      row.sound = (get("sound") || "").toLowerCase();
      if (row.sound && !["source","forced","原声","原声音频","generate","generated","生成","生成音频"].includes(row.sound)) {
        warnings.add("@sound " + row.sound); row.sound = "";
      }
      if (get("face_mode") || get("face_blur")) {
        const face = get("face_mode") || get("face_blur");
        const match = /^(?:(?:white|白模)[:：]?)?([1-6])?$/i.exec(face);
        if (off(face)) row.blur = 0;
        else if (match) row.blur = Number(match[1] || 3);
        else warnings.add("@face_mode " + face);
      }
      if (get("face_mask")) {
        const mask = get("face_mask").split(/[,，]/).map(v=>Number(v.replace("%",""))/100);
        if (mask[0]>=1 && mask[0]<=2.5 && (mask.length===1 || Math.abs(mask[1])<=.2)) row.mask = mask;
        else warnings.add("@face_mask " + get("face_mask"));
      }
      if (get("segment") && !off(get("segment")) && !/^(whole|不分段|整段|关闭)$/i.test(get("segment"))) {
        const window = /(?:window|length|窗口|长度)\s*[:：=]\s*(\d+)/i.exec(get("segment"));
        if (window && [73,90,141,192,243,362].includes(+window[1])) row.window = +window[1];
        else warnings.add("@segment " + get("segment"));
        if (/overlap|重叠/i.test(get("segment"))) warnings.add("@overlap");
      }
      if (row.start !== null && (row.video !== false || row.pass)) row.duration = row.cutDuration;
      rows.push(row);
    }
    const source = text.replace(/^\uFEFF/, "").split(/\r?\n/);
    const numberedHeading=/^(?:#{1,5}\s*)?(?:(?:镜头|分镜|Shot)\s*)?\d+(?:[.、：:\s]|$)/i;
    const hasShotHeadings=source.some(l=>numberedHeading.test(l.trim())&&/^#{1,5}\s+/.test(l.trim())||/^(?:#+\s*)?\d+[^|｜]*[|｜]\s*[\d:.：]+\s*[-–—~～至]/.test(l.trim()));
    const context=[];let sharedSection=false;

    const md = source.some(s => /^=+\s*FEIHOU_SHOT\s+\d+\s*=+$/i.test(s.trim()));
    for (const line of source) {
      const bare = line.trim();
      const block = /^=+\s*FEIHOU_SHOT\s+(\d+)\s*=+$/i.exec(bare);
      // Also accept the app's human-readable shooting plan: 01 Title ｜ 00:00 – 00:03 ｜ 3 秒.
      const heading = !md && /^(?:#+\s*)?(\d+[^|｜]*?)[|｜]\s*([\d:.：]+\s*[-–—~～至]\s*[\d:.：]+)(?:\s*[|｜].*)?$/.exec(bare);
      if(md&&!part&&/^#{1,5}\s+.*(?:角色锁定|人物锁定|全局设置|character lock|global settings)/i.test(bare)){sharedSection=true;context.push(line);continue;}
      let section = !md && /^#{1,5}\s+(.+)$/.exec(bare);
      if(section&&hasShotHeadings&&!heading&&(!numberedHeading.test(section[1])||/角色锁定|人物锁定|全局设置|character lock|global settings/i.test(section[1]))){
        if(!part){sharedSection=true;context.push(line);continue;}
        body.push(line);continue;
      }
      if (block || heading || section) {
        finish();
        part = {name:(block || heading || section)[1].trim(), md:!!block};
        body = [];
        options = new Map(defaults);
        if (heading) options.set("range", heading[2]);
        continue;
      }
      if (!body.length && !bare) continue;
      const field = !body.length && /^@([a-z_\u4e00-\u9fff]+)(?:\s*[:：=＝]\s*|\s+|$)(.*)$/i.exec(bare);
      if (field && !/^(picture|image|音乐|图像)$/i.test(field[1]) &&
          !/^@(audio|音频|video|视频|图片)\s+\d+\s*[^\s,，;；、\d]/i.test(bare)) {
        const key = aliases.get(field[1]) || field[1].toLowerCase(), value = field[2].trim();
        if (["range","pictures","video","sound","passthrough","seed","first","keyframes","carry","hold","aspect","face_mode","face_blur","face_mask","segment","reframe","acting"].includes(key)) {
          (part ? options : defaults).set(key, value);
        } else if (!(key === "continue" && off(value)) && !(key === "segment" && /^(whole|off|不分段|整段|关|关闭)$/i.test(value))) {
          warnings.add("@" + field[1]);
        }
      } else if (part && !/^检查点[\s：:]/.test(bare)) body.push(line);
      else if(!part&&sharedSection&&bare)context.push(line);
    }
    finish();
    if(context.length&&rows.length){const shared=normalize(context.join("\n").trim());for(const row of rows)if(!row.pass)row.prompt=shared+"\n\n"+row.prompt;}
    if (!rows.length) {
      if (/FEIHOU_SHOT/i.test(text)) fail("分隔行格式不正确", "Malformed shot header");
      for (const paragraph of text.split(/^\s*---+\s*$/m)) {
        if (paragraph.trim()) rows.push(shot(normalize(paragraph.trim())));
      }
    }
    if (!rows.length) fail("请选择分镜", "Select a shot.");
    return {rows, warnings:[...warnings],sharedContext:!!context.length};
  }

  function bundleRows(manifest,assets){
    let position=0;
    return manifest.shots.map(s=>{
      const r={...shot(s.prompt),title:s.title,start:position/manifest.fps,duration:s.frames/manifest.fps,
        seed:String(s.seed),video:false,carry:"off",exact:{frames:s.frames,fps:manifest.fps},
        bundleModel:manifest.preset.model,bundleFamily:manifest.preset.family,
        anchorFrames:s.keyframes.map(k=>({frame:k.frame,path:assets[k.file],name:k.file}))};
      position+=s.frames;
      if(r.anchorFrames.some(k=>!(/^[a-f0-9]{32}\.png$/.test(k.path))))fail("关键帧导入失败","Keyframe import failed");
      return r;
    });
  }
  function anchoredPlan(row,base,p){
    const x=row.exact,keys=row.anchorFrames;
    const kind=row.bundleFamily,ltx=kind==="ltx25",vace=kind==="vace",h3=kind==="h3";
    if(row.bundleModel!==base.model||
       !(ltx&&base.model==="ltx25_distilled_22b"&&p.mode==="diffusers_video"&&p.ltx25_mode==="flf2v"||
         vace&&base.model==="wan_vace_14b"&&p.mode==="diffusers_video"&&p.vace_mode==="flf2v"||
         h3&&p.mode==="flf2v"))
      fail("便携分镜需要原导入的模型与首尾帧模式，请恢复参数","Restore the imported model and first/last frame mode for portable shots");
    if(!x||!Number.isSafeInteger(x.frames)||x.frames<(h3?5:2)||x.fps!==(vace?16:24)||
       Math.abs(Number(row.duration)*x.fps-x.frames)>1e-6||row.carry!=="off"||row.pass||row.video!==false||
       !Array.isArray(keys)||keys.length<2||keys.length>(ltx?5:2)||keys[0].frame!==0||keys.at(-1).frame!==x.frames-1||
       keys.some((k,i)=>!Number.isSafeInteger(k.frame)||i&&k.frame<=keys[i-1].frame||!(/^[a-f0-9]{32}\.png$/.test(k.path)))||
       new Set(keys.map(k=>k.path)).size!==keys.length)
      fail("便携分镜的时长、首尾帧或时间轴无效，请重新导入","Portable shot timing or anchors are invalid. Reimport the package.");
    p.seconds=x.frames/x.fps;p.duration_mode="manual";delete p.duration_plan;
    for(const k of ["image_path","last_image_path","refs","ltx25_keyframe_indices"])delete p[k];
    if(h3){
      if(p.longform||p.guides?.length||p.soundtrack||p.force_audio||p.auto_relay||p.refine||["60","4k","fit60"].includes(p.quality))
        fail("精确首尾帧分镜不能叠加全局音轨、长视频、额外关键帧、二采或60fps导出","Exact anchored shots cannot combine global audio, longform, extra keyframes, refinement or 60fps export");
      p.length=x.frames+(22-(x.frames%17))%17;
    }
    if(ltx&&keys.length>2){
      p.ltx25_mode="ref2v";p.refs={images:keys.map(k=>k.path),videos:[],audios:[]};
      p.ltx25_keyframe_indices=keys.map(k=>k.frame);
    }else {p.image_path=keys[0].path;p.last_image_path=keys.at(-1).path;}
    return {params:p,model:base.model,source:null,carry:"off",slice:false,range:{start:row.start,end:row.start+p.seconds},
      pass:false,sound:"",exact:{...x}};
  }
  // Work on a snapshot. The global controls, references and draft remain untouched.
  function plan(row,base,seedOffset=0){
    const job=planShot(row,base,seedOffset);
    if(row.acting&&!row.pass)job.acting=true;
    if(row.reframe){
      if(row.exact||row.pass)fail("原片直出和精确锚点分镜不能叠加数字构图","Exact or passthrough shots cannot be reframed.");
      job.reframe=cameraPath(row.reframe);
    }
    return job;
  }
  function planShot(row, base, seedOffset) {
    const params = JSON.parse(JSON.stringify(base.params));
    const p = params, mode = p.mode;
    const time = row.duration === "" ? null : Number(row.duration);
    const seed = row.seed === "" ? p.seed : Number(row.seed);
    if (!Number.isInteger(seed) || seed < -1 || seed > 2147483647)
      fail("种子超出范围", "Seed must be between -1 and 2147483647");
    p.seed = row.seed === "" && seed >= 0 ? (seed + seedOffset) % 2147483648 : seed;
    p.prompt = row.prompt.trim();
    if (mode === "viggle") {
      p.swap_draft=p.prompt;
      p.swap_expand=false;
    }
    const linked=mode==="viggle"&&p.swap_engine==="metal";
    if (!row.pass && (!p.prompt || p.prompt.length>(linked?100000:8000) || p.prompt.split("||").some(x=>x.trim().length>8000)))
      fail("每个分镜需要 1–8000 字提示词", "Each shot needs a prompt of 1–8000 characters");
    if(row.anchorFrames||row.exact)return anchoredPlan(row,base,p);
    const source = firstVideo(p);
    if (row.source && source!==row.source)
      fail("源视频已更换，请恢复原素材或重新拆分","Source video changed. Restore the original or split again.");
    if (row.start!==null && (!Number.isFinite(row.start) || row.start<0))
      fail("请填写有效入点","Invalid in point");
    const cut = row.start !== null && (row.video ?? !!source);
    if (!source && (row.pass || row.video || /^(source|forced|原声|原声音频)$/.test(row.sound)))
      fail("先在工作台添加源视频，或在分镜里写 @video off", "Add a source video or use @video off");
    if (!row.video && row.video !== null && mode === "viggle" && !row.pass)
      fail("角色替换需要源视频", "Character swap needs a source video");
    if (!row.pass && time !== null && (!Number.isFinite(time)||time<=0))
      fail("请填写大于零的时长", "Enter a positive duration.");
    if (row.start!==null && time===null)
      fail("指定时间范围的分镜需要时长", "Timed shots require a duration");
    if (row.pass && (row.start === null || !time || time <= 0))
      fail("原片直出需要时间段", "A passthrough shot needs a time range");
    if (mode==="magi2"||mode==="diffusers_video"){
      if(row.carry!=null&&row.carry!==0&&row.carry!==""&&row.carry!=="off"&&!hasCarry(row.carry))fail("无效承接设置","Invalid continuation setting");
      if(!base.model&&!row.pass)fail("请先选择模型","Select a model");
      const magi=mode==="magi2",refs=p.refs;
      if (!row.pass&&!magi&&p.prompt.length>4000)fail("独立视频模型提示词最多 4000 字","Use up to 4000 characters per prompt");
      if (time!==null)p.seconds=time;
      if(!row.pass&&(tail(row.carry)||anchors(row.keys).length||row.blur!=null||row.mask||row.window||/^(source|forced|原声|原声音频)$/.test(row.sound)))
        fail("此模型不支持 H3 专用衔接、关键帧、声音或换人指令","H3-specific tail, keyframe, sound or swap directives are unsupported");
      if(row.carry==="auto"&&(row.pass||row.first||!supportsFrame(base)))
        fail("该模型不能使用上一镜尾帧，请改为无衔接","Choose no continuation for a text-only model");
      if (!row.pass&&row.aspect){
        const m=/^(\d+)\s*[:：xX×/]\s*(\d+)$/.exec(row.aspect);
        if(!m||!(+m[1]&&+m[2]))fail("画幅无效","Invalid aspect");
        if(magi)p.aspect=m[1]+":"+m[2];
        else p.portrait=+m[1]<+m[2];
      }
      if(!row.pass&&row.pics&&(refs||row.pics.length)){
        if(!refs||row.pics.some(i=>i>refs.images.length))fail("缺少指定的参考图","Missing requested pictures");
        refs.images=refs.images.filter((_,i)=>row.pics.includes(i+1));
      }
      if(!row.pass&&row.first){
        const frame=base.params.refs?.images?.[row.first-1];
        if(!frame||!supportsFrame(base))fail("缺少可用的首帧图","No applicable first frame");
        if(magi){p.magi_mode="i2v";p.refs={images:[frame],videos:[],audios:[]};p.video_audio=false}
        else{p.vace_mode="i2v";p.image_path=frame;delete p.refs}
      }else if(!row.pass&&refs&&(row.video===false||row.pics)){
        if(row.video===false){
          refs.videos=[];
          if(magi)p.video_audio=false;
        }
        if(!refs.images.length&&!refs.audios.length){
          if(magi)p.magi_mode="t2v";
          else {p.vace_mode="t2v";delete p.refs}
        }
      }
      const slice=!!row.pass||!!(cut&&p.refs?.videos?.length);
      return {params:p,model:base.model,source:slice?source:null,carry:row.carry,slice,
        range:{start:row.start,end:row.start+time},pass:row.pass,sound:row.sound};
    }
    if (time !== null) {
      const frames = Math.round(time * 24);
      p.seconds = time;
      p.length = frames + (22 - (frames % 17)) % 17;
      p.duration_mode = "manual";
      delete p.duration_plan;
    }
    if (row.aspect && !row.pass) {
      const m = /^(\d+)\s*[:：xX×/]\s*(\d+)$/.exec(row.aspect);
      if (!m || !Number(m[1]) || !Number(m[2]) || mode === "viggle")
        fail("画幅无效或换人模式不支持指定画幅", "Invalid aspect ratio or unsupported for swap");
      [p.width,p.height] = calcDims(p.width*p.height/1e6, m[1]+":"+m[2]);
    }
    if (mode === "ref2v" && row.video === false) {
      if (p.refs.videos.some(v=>v.video===p.soundtrack)) delete p.soundtrack;
      p.refs.videos = [];
    }
    const points=anchors(row.keys);
    if(points.length) {
      if(row.pass || row.first || !(mode==="ref2v"||mode==="t2v"&&row.frameMedia) || /remix|hyperflow/i.test(base.model) || /pika/i.test(p.lora_name))
        fail("逐镜关键帧需普通 H3 参考生成或导演模式文生视频，不能与 @first 或直出叠加","Use H3 References or Director text mode without pass-through or @first");
      p.guides=points.map(({frame,picture})=>{
        const path=(mode==="t2v"?row.frameMedia:p.refs?.images)?.[picture-1];
        if(!path || !(frame<Math.round(p.seconds*24))) fail("关键帧超过时长或找不到参考图","Keyframe outside shot or picture missing");
        return {frame,path};
      });
    }
    if(tail(row.carry) && ( !["ref2v","t2v"].includes(mode) || row.pass || row.first ||
          p.guides?.length || p.longform || p.mute || p.soundtrack || /^(source|forced|原声|原声音频)$/.test(row.sound)))
      fail("多帧衔接需普通 H3 文生或参考生成、生成音轨、无指定帧","Use H3 Text or References with generated audio and no keyframes");
    if(row.carry==="auto"&&(row.pass||!autoModes.includes(mode)||row.first||p.guides?.some(x=>x.frame===0)))
      fail("自动末帧需要生成镜头且不能覆盖已指定的第 0 帧","Auto last-frame needs a generation shot and cannot override an explicit frame 0");
    if (!row.pass && row.first) {
      const path=p.refs?.images?.[row.first-1];
      if (mode!=="ref2v" || !path || /remix|hyperflow/i.test(base.model) || /pika/i.test(p.lora_name))
        fail("@first 需使用普通 H3 参考生成、对应的参考图", "@first requires standard H3 References, the designated picture");
      p.guides=[{frame:0,path},...(p.guides||[]).filter(item=>item.frame!==0)];
    }
    if (!row.pass && row.pics) {
      const images = p.refs?.images || p.ref_images || [];
      if (!["ref2v","viggle"].includes(mode) || row.pics.some(i=>i>images.length))
        fail("缺少指定的参考图", "Missing requested pictures");
      const selected = images.filter((_,i)=>row.pics.includes(i+1));
      if (mode==="viggle" && !selected.length)
        fail("角色替换至少需要一张参考图", "Character swap requires at least one picture");
      if (p.prompt_only_images || p.swap_sheets) {
        const kept=images.map((_,i)=>i+1).filter(n=>row.pics.includes(n));
        for(const field of ["prompt_only_images","swap_sheets"]){
          if(p[field])p[field]=kept.flatMap((n,i)=>p[field].includes(n)?[i+1]:[]);
        }
      }
      if (mode === "ref2v") p.refs.images = selected;
      else {
        p.ref_images=selected;
        if(p.swap_looks)p.swap_looks=p.swap_looks.filter((_,i)=>row.pics.includes(i+1));
      }
    }
    if (mode === "ref2v" && !row.pass) {
      const r = p.refs;
      if(row.carry==="auto"&&r.images.length>=9)fail("自动末帧需要留一个参考图位置","Auto last-frame needs one free picture slot");
      if (!r.images.length && !r.videos.length && !r.audios.length)
        fail("缺少参考素材", "No reference media");
      const counts = {Picture:r.images.length, Video:r.videos.length, Audio:r.audios.length+r.videos.filter(v=>v.audio).length};
      for (const mod of p.refmods||[]) {
        const kind={image:"Picture",video:"Video",audio:"Audio"}[mod.kind];
        if (kind) counts[kind]++;
      }
      for (const tag of p.prompt.matchAll(/<(Picture|Video|Audio)\s+(\d+)>/g)) {
        if (+tag[2] < 1 || +tag[2] > counts[tag[1]])
          fail("分镜内的素材编号越界 " + tag[0], "Unknown tag within this shot " + tag[0]);
      }
    }
    if (!row.pass && (row.blur!=null || row.mask || row.window)) {
      if (mode!=="viggle" || p.swap_engine!=="metal") fail("人脸或窗口指令需要 Metal 角色替换", "Face or window directives require Metal swap");
      if (row.blur!=null) p.face_blur=row.blur;
      if (row.mask) [p.face_scale,p.face_rise=0]=row.mask;
      if (row.window) p.swap_window=row.window;
    }
    if (!row.pass && mode === "viggle") {
      const original=p.swap_start||0;
      p.swap_start = row.start ?? original;
      p.swap_end = p.swap_start + (time??p.seconds);
      if (p.swap_mask==="file" && row.start!==null && /\.(mp4|m4v|mov|webm|mkv|avi)$/i.test(p.mask_file)) {
        const offset=row.start-original;
        if (offset<0) fail("蒙版视频起点不能早于换人选区","A video mask starts at the swap trim point");
        params.segment_mask={start:offset,end:offset+time};
      }
      if (p.swap_audio==="part" && row.start!==null && !row.sound) {
        p.audio_in=Math.max(0,original+Number(p.audio_in)-p.swap_start);
        p.audio_out=Math.min(time,original+Number(p.audio_out)-p.swap_start);
        if (p.audio_in>=p.audio_out) p.swap_audio="generate";
      }
      const videoCount=1+(p.swap_videos||[]).length+(p.refmods||[]).filter(m=>m.kind==="video").length;
      if ([...p.prompt.matchAll(/<Video\s+(\d+)>/gi)].some(m=>Number(m[1])<1 || Number(m[1])>videoCount))
        fail("请检查视频编号","Check video reference numbers");
      if (!p.ref_images?.length || [...p.prompt.matchAll(/<Picture\s+(\d+)>/gi)]
          .some(m=>Number(m[1])<1 || Number(m[1])>p.ref_images.length+(p.refmods||[]).filter(r=>r.kind==="image").length))
        fail("缺少指定的角色参考图","Missing picture for character swap");
      const chunks=p.swap_engine==="metal"?Math.max(1,Math.ceil((Math.round((time??p.seconds)*24)-5)/((p.swap_window||141)-5))):1;
      const parts=p.prompt.split("||");
      if (parts.length>1 && (parts.length!==chunks || parts.some(x=>!x.trim())))
        fail("请为每个换人窗口填写一段提示词","Use one prompt for each swap window");
    }
    if(row.carry!=null&&row.carry!==0&&row.carry!==""&&row.carry!=="off"&&!hasCarry(row.carry))fail("无效承接设置","Invalid continuation setting");
    if (!row.pass && !base.model) fail("请先选择模型", "Select a model");
    return {params, model:base.model, source, carry:row.carry, slice:row.pass || (cut && mode==="ref2v"),
            range:{start:row.start, end:row.start + time}, pass:row.pass, sound:row.sound};
  }
  function bulkSettings(input,options,base){
    const durationMode=options.durationMode||"keep",seedMode=options.seedMode||"keep",carryMode=options.carryMode||"keep";
    if(!["keep","fixed","follow"].includes(durationMode)||!["keep","fixed","increment","random","follow"].includes(seedMode)||!["keep","auto","off","follow","22","39","56"].includes(carryMode))
      fail("无效批量设置","Invalid bulk settings");
    const p=base?.params||{},mode=p.mode;
    const seconds=Number(options.durationValue),seed=Number(options.seedValue);
    if(durationMode==="fixed"&&(!String(options.durationValue??"").trim()||!Number.isFinite(seconds)||seconds<=0))
      fail("请填写大于零的时长","Enter a positive duration.");
    if(["fixed","increment"].includes(seedMode)&&(!String(options.seedValue??"").trim()||!Number.isInteger(seed)||seed<0||seed>=2**31))
      fail("种子必须为 0–2147483647 的整数","Seed must be an integer from 0 to 2147483647");
    const out=input.map(r=>({...r})),chosen=out.filter(r=>r.checked);
    if(!chosen.length)fail("请先勾选分镜","Select shots first");
    if(chosen.some(r=>r.exact)&&(durationMode!=="keep"||carryMode!=="keep"))fail("固定时序分镜的时长和衔接不能批量改动；可以修改种子或重新导入","Timed anchor shots have fixed duration and continuation; change seeds or reimport");
    const counts={duration:0,seed:0,carry:0,manual:0,pass:0,timed:0,first:0,unsupported:0};
    const manual=(value,key)=>key==="carry"?hasCarry(value)||value==="off":value!==undefined&&value!==null&&value!=="";
    const can=(row,key)=>{if(manual(row[key],key)&&!options.replace){counts.manual++;return false;}return true;};
    let ordinal=0;
    for(let i=0;i<chosen.length;i++){
      const r=chosen[i];
      if(r.pass){counts.pass++;continue;}
      const order=ordinal++;
      if(durationMode!=="keep"&&can(r,"duration")){
        if(durationMode==="follow"&&r.start!=null){counts.timed++}
        else{r.duration=durationMode==="follow"?"":String(seconds);counts.duration++}
      }
      if(seedMode!=="keep"&&can(r,"seed")){
        r.seed=seedMode==="follow"?"":seedMode==="random"?"-1":String(seedMode==="increment"?(seed+order)%2**31:seed);
        counts.seed++;
      }
      if(carryMode!=="keep"){
        // The first selected shot cannot depend on a previous clip. Clear an
        // invalid inherited/explicit dependency when this field is requested.
        if(i===0&&(carryMode==="auto"||tail(Number(carryMode))||hasCarry(r.carry))){
          r.carry="off";counts.first++;counts.carry++;continue;
        }
        if(!can(r,"carry"))continue;
        const value=carryMode==="follow"?0:carryMode==="auto"||carryMode==="off"?carryMode:Number(carryMode);
        if(hasCarry(value)&&(!supportsFrame(base)||tail(value)&&!["t2v","ref2v"].includes(mode))){counts.unsupported++;continue;}
        if(value==="auto"){
          const refs=(r.pics?r.pics.length:(p.refs?.images||[]).length);
          if(r.first||p.guides?.some(x=>x.frame===0)||anchors(r.keys).some(x=>x.frame===0)||mode==="ref2v"&&refs>=9){counts.unsupported++;continue;}
        }
        r.carry=value;counts.carry++;
      }
    }
    return {rows:out,counts,selected:chosen.length};
  }
  function exportMd(rows,base={}) {
    if(rows.some(r=>r.exact))fail("普通 MD 不包含独立关键帧；请保留原 ZIP 或保存本机分镜项目","Plain MD cannot carry per-shot anchors. Keep the original ZIP or save a local storyboard project.");
    const source=base.source_video || base.refs?.videos?.length;
    let cursor=0;
    return rows.map((r,i)=>{
      const span=Number(r.duration || base.seconds);
      if (!(span>0)) fail("自动时长请先为每镜填写秒数","Enter a duration for every automatic shot before exporting");
      const start=r.start??cursor;
      cursor=+(start+span).toFixed(4);
      const lines=["===== FEIHOU_SHOT "+(i+1)+" =====","@range "+start+"-"+cursor];
      if (!(r.video??source)) lines.push("@video off");
      if (r.pass) lines.push("@passthrough on");
      if (r.acting&&!r.pass) lines.push("@acting on");
      if (r.reframe) lines.push("@reframe "+cameraPath(r.reframe).join(","));
      if (r.pics) lines.push("@pictures "+(r.pics.join(",") || "none"));
      if (r.first) lines.push("@first "+r.first);
      if (r.keys) {anchors(r.keys);lines.push("@keyframes "+r.keys);}
      if (r.carry) lines.push("@carry "+r.carry);
      if (r.sound) lines.push("@sound "+r.sound);
      if (r.seed!=="") lines.push("@seed "+r.seed);
      if (r.aspect) lines.push("@aspect "+r.aspect);
      if (r.blur!=null) lines.push("@face_blur "+r.blur);
      if (r.mask) lines.push("@face_mask "+r.mask.map(v=>Math.round(v*100)).join(","));
      if (r.window) lines.push("@segment window="+r.window);
      return [...lines,r.prompt].join("\n");
    }).join("\n\n");
  }
  // Use median throughput from comparable completed clips. Do not guess
  // during automatic timing or for dimensions determined by a source video.
  function estimate(rows,base,history,timings) {
    const p=base.params;
    const total=rows.reduce((t,r)=>r.pass?t:t+Number(r.duration || p.seconds || NaN),0);
    if (!(total>0 && p.width>0 && p.height>0 && p.steps>0)) return 0;
    const rates=[];
    for (const {name,settings:q} of history) {
      if (!timings[name] || q.model!==base.model || q.mode!==p.mode || q.sampler_name!==p.sampler_name ||
          (q.lora_name||"")!==(p.lora_name||"") || !(q.steps*q.seconds*q.width*q.height>0)) continue;
      rates.push(timings[name]/(q.steps*q.seconds*q.width*q.height));
    }
    rates.sort((a,b)=>a-b);
    if (!rates.length) return 0;
    const median=(rates[Math.floor(rates.length/2)] + rates[Math.floor((rates.length-1)/2)])/2;
    return Math.ceil(total*p.width*p.height*p.steps*median/60);
  }
  if (typeof document === "undefined") return {parse, shot, bundleRows, plan, exportMd, estimate, segments, splitPrompt, sourceShots};

  const dialog = document.createElement("dialog");
  dialog.id = "sgBoard";
  dialog.setAttribute("translate", "no");
  dialog.setAttribute("aria-labelledby", "sbTitle");
  document.body.append(dialog);
  const board = document.createElement("button"), gallery = document.createElement("button");
  board.type = gallery.type = "button";
  board.id = "sgBoardOpen"; gallery.id = "sgHistoryOpen";
  board.className = "inspiration-btn"; gallery.className = "text-btn";
  $("charCount").before(board);
  $("histCount").after(gallery);
  function localize() {
    board.textContent = tr("分镜与预设","Shots & presets");
    gallery.textContent = tr("查找与合并","Browse & join");
  }
  localize();
  new MutationObserver(localize).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});

  const json = data => ({method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
  const post = data => api("/api/storyboard",json(data));
  const batchPost=data=>api("/api/storyboard-batch",json(data));
  const views = {shots:["分镜批量","Storyboard"], presets:["我的预设","Presets"], gallery:["作品管理","Gallery"]};
  let timings = {}, draft, rows = [], selected = [], tab, stars = new Set(), presets = [], warning = "", query = "", filter = "", starred = false;
  let folders={}, folder="", checking=false;
  let merge = true, relay = false, vary = false, batch = null, working = false, result = "";
  let lastBatch=null,viewingBatch=false,batchTimer=0,pollingBatch=false,boardRows=null;
  let foreignBatches=[],scopeConflict="",batchRevision=0,unresolved=null;
  let portablePreset=null; // Exact approved imported settings, independent of workbench drift.
  const live=b=>b&&["queued","running","stopping"].includes(b.status);
  const message = (text,bad=false) => {
    const status = $("sbNote");
    if (status) {status.textContent = text; status.classList.toggle("bad", bad);}
    if (!dialog.open && bad) toast(text,"error");
  };
  const safe = fn => async (...args) => {
    try { await fn(...args); }
    catch (error) { message(error.message,true); }
  };
  const button = (id,zh,en,primary=false) =>
    '<button type="button" id="'+id+'"'+(primary?' class="sbPrimary"':'')+'>'+tr(zh,en)+'</button>';
  const check = (id,on,zh,en) =>
    '<label><input id="'+id+'" type="checkbox" '+(on?'checked':'')+'>'+tr(zh,en)+'</label>';
  const itemName = p => [p.mode?.toUpperCase(), p.width && p.height ? p.width+" × "+p.height : "",
    p.seconds && Number(p.seconds).toFixed(2)+"s", p.steps && p.steps+tr(" 步"," steps"), p.sampler_name,
    p.seed != null ? "Seed " + p.seed : ""].filter(Boolean).join(" · ");
  const preview = name => {
    const player = $("resultVideo");
    player.src = API+"/api/output/"+encodeURIComponent(name);
    player.style.display="block"; $("emptyState").style.display="none";
  };
  const hasPortable=()=>rows.some(r=>r.exact);
  const hasSelectedPortable=()=>rows.some(r=>r.checked&&r.exact);
  const perShotFields=new Set(["prompt","seed","vmSeed","duration","vmSec"]);
  const canonical=x=>Array.isArray(x)?x.map(canonical):x&&typeof x==="object"?Object.fromEntries(Object.keys(x).sort().map(k=>[k,canonical(x[k])])):x;
  function portableDifference(selectedOnly=true){
    if(selectedOnly?!hasSelectedPortable():!hasPortable())return "";
    if(!portablePreset)return tr("旧版分镜缺少原始完整参数。请重新导入原 ZIP；已导入关键帧保留在本机素材库。","This older project has no original full preset. Reimport its ZIP; existing anchors remain in the local library.");
    if(state.catalogLoading)return tr("正在同步模型目录，请稍候。","Synchronizing the model catalog.");
    if(rows.some(r=>r.exact&&(r.bundleModel!==portablePreset.model||r.bundleFamily!==portablePreset.family)))
      return tr("分镜模型与保存的原始参数不一致，请重新导入。","Shot model differs from its saved preset. Reimport the package.");
    let current;
    try{current=window.stargatePreset.capture("video")}catch{}
    if(!current||current.model!==portablePreset.model||current.mode!==portablePreset.mode||current.family!==portablePreset.family)
      return tr("当前工作台模型或模式已改变。点击「恢复分镜导入参数」，不会替换或重新导入关键帧。","The workbench model or mode changed. Restore imported shot settings; the anchors stay unchanged.");
    const changed=Object.keys(portablePreset.controls).filter(k=>!perShotFields.has(k)&&current.controls[k]!==portablePreset.controls[k]);
    if(changed.length||JSON.stringify(canonical(current.extensions))!==JSON.stringify(canonical(portablePreset.extensions)))
      return tr("当前采样参数与导入参数不一致。请恢复分镜导入参数。","Sampling settings differ from the imported preset. Restore imported shot settings.");
    return "";
  }
  function conversionChoices(selected,base){
    if(selected.some(r=>!r.exact))fail("便携时间轴和普通分镜请选择分开核对批次。","Review portable timelines and ordinary shots as separate batches.");
    const compute={...videoCloud.publicTarget(),mode:state.mode,vary,modelInfo:state.models.find(m=>m.name===base.model)};
    const desc=stargateRetarget.describe(base,portablePreset,compute);
    const options=[],errors=[];
    for(const strategy of desc.options){
      try{options.push(stargateRetarget.build(selected,base,portablePreset,compute,strategy,selected.some(r=>r.exact.fps!==desc.fps)));}
      catch(e){errors.push(e.message);}
    }
    if(!options.length)throw Error(errors[0]||tr("当前模型不支持转换","Current model cannot retarget"));
    return options;
  }
  function portableIssue(selectedOnly=true){
    if(selectedOnly?!hasSelectedPortable():!hasPortable())return "";
    if(state.catalogLoading)return tr("正在同步模型目录，请稍候。","Synchronizing the model catalog.");
    if(!portableDifference(selectedOnly))return "";
    try{conversionChoices(rows.filter(r=>!selectedOnly||r.checked),videoDraft(true));return "";}
    catch(e){return e.message;}
  }
  function approveConversion(options){
    const modal=document.createElement("dialog");modal.id="sbRetargetReview";modal.setAttribute("aria-labelledby","sbRetargetTitle");
    modal.innerHTML='<header><h2 id="sbRetargetTitle"></h2><button type="button" id="sbRetargetNo">×</button></header>'+
      '<p id="sbRetargetModel"></p><label id="sbRetargetLabel"><select id="sbRetargetChoice"></select></label>'+
      '<p id="sbRetargetSummary"></p><p id="sbRetargetWarn"></p><div id="sbRetargetRows"></div>'+
      '<label id="sbRetargetAckRow" hidden><input type="checkbox" id="sbRetargetAck"><span></span></label>'+
      '<footer><button type="button" id="sbRetargetCancel"></button><button class="sbPrimary" type="button" id="sbRetargetYes"></button></footer>';
    const f=id=>modal.querySelector("#"+id),d=options[0].description;
    const labels={timed:tr("定时关键帧（全部保留）","Timed anchors (all retained)"),split:tr("相邻首尾帧分段（全部保留）","Adjacent endpoint segments (all retained)"),start:tr("只使用每镜首帧 · 会丢失后续时序控制","First frame only · loses later timing"),text:tr("仅提示词 · 不使用关键帧","Text only · no anchors"),refs:tr("仅外观参考 · 不锁定时序","Appearance references · no timed anchors")};
    f("sbRetargetTitle").textContent=tr("核对当前模型的分镜转换","Review storyboard retargeting");
    f("sbRetargetModel").textContent=d.model+" · "+d.mode+" · "+d.native.join("×")+" → "+d.output.join("×")+" · "+d.fps+" fps";
    f("sbRetargetLabel").prepend(document.createTextNode(tr("关键帧转换方式 ","Anchor conversion ")));
    for(const [i,o] of options.entries())f("sbRetargetChoice").add(new Option(labels[o.strategy]+(o.fpsChanged?" · "+o.sourceFPS+" → "+d.fps+" fps":""),String(i)));
    f("sbRetargetCancel").textContent=tr("取消","Cancel");
    f("sbRetargetYes").textContent=tr("确认转换 · 下一步核对任务","Use conversion · review jobs next");
    f("sbRetargetAckRow").querySelector("span").textContent=tr("理解此策略会改变原始帧率/时间或失去时序、图像约束。","I understand this strategy changes original FPS/timing or loses timed/image constraints.");
    let active=options[0];
    function refresh(){
      active=options[Number(f("sbRetargetChoice").value)];
      const total=active.total,sampled=active.entries.reduce((n,x)=>n+x.entry.exact.sample_frames,0);
      f("sbRetargetSummary").textContent=active.entries.length+tr(" 次生成 · "," renders · ")+total+tr(" 成片帧 / "," final frames / ")+
        (total/d.fps).toFixed(3)+"s · "+sampled+(active.fpsChanged?tr(" 导出前帧 · 原镜头硬切按目标帧率对齐 · 无音轨"," sampled export frames · original cuts aligned to target FPS · silent"):tr(" 导出前帧 · 原始镜头硬切保留 · 无音轨"," sampled export frames · original hard cuts preserved · silent"));
      f("sbRetargetWarn").textContent=(active.loss?tr("此转换不保留全部时间锚点。","This conversion does not preserve all timed anchors."):active.entries.some(x=>x.parts>1)?
        tr("相邻段共享锚点：每个后续段删除一帧重复边界。独立生成可能产生接缝；短段效果不保证。","Adjacent segments share an anchor: each later segment drops one overlap frame. Independent renders may show seams; short-segment quality is not guaranteed."):
        tr("原关键帧作为模型条件，生成效果不保证像素完全相同。","Original anchors condition the model; pixel-exact reproduction is not guaranteed."))+
        (d.magi?tr(" MAGI-2 原生生成音轨会在本机导出时移除。本批不会将新音轨合入最终无声时间轴。"," MAGI-2 native audio will be removed locally; no generated audio enters the final silent timeline."):"")+
        (active.strategy==="timed"&&d.h3?tr(" H3 中间帧使用原生引导强度（无独立数值）。"," H3 uses the model's native guide strength (no individual slider)."):
        active.strategy==="timed"&&d.strength!=null?" · "+tr("LTX 时序强度 ","LTX timeline strength ")+d.strength:"")+
        (active.fpsChanged?tr(" 帧率转换：不再是原始 "," FPS conversion: no longer original ")+active.originalTotal+" frames @ "+active.sourceFPS+"fps / "+(active.originalTotal/active.sourceFPS).toFixed(3)+"s → "+active.total+" frames @ "+d.fps+"fps / "+(active.total/d.fps).toFixed(3)+"s. "+tr("按目标帧率就近映射锚点及镜头边界，需要主动确认。要保留原音轨精确时长，请使用原帧率。","Anchors and cuts map to the nearest target timeline frames; explicit approval required. Use the original FPS for exact original audio length."):"")+
        tr(" 转换会使用当前参数、替换本批参考图并保持原导入包不变；原声可合并后本地恢复。"," Uses current settings and replaces this batch's references only; original import stays unchanged. Original sound can be muxed locally afterward.");
      const list=f("sbRetargetRows");list.replaceChildren();
      for(const item of active.entries){
        const card=document.createElement("article");card.className="sbShot";
        const title=document.createElement("strong");title.textContent=item.entry.title;
        const info=document.createElement("p"),x=item.entry.exact;
        info.textContent=(active.fpsChanged?tr("目标镜帧 ","Target shot frames "):tr("原镜帧 ","Source frames "))+item.from+"–"+item.to+" · "+tr("使用锚点 ","Anchors ")+(item.keys.join(", ")||"—")+
          (item.dropped.length?" · "+tr("不使用 ","Omitted ")+item.dropped.join(", "):"")+
          (active.fpsChanged?" · "+tr("锚点映射 ","Anchor mapping ")+item.mapping.map(([a,b])=>a+"→"+b).join(", "):"")+
          " · "+x.sample_frames+" → "+x.frames+tr(" 帧"," frames")+(x.trim_head?tr(" · 去掉共享首帧"," · trim shared first frame"):"");
        const field=document.createElement("textarea");field.value=item.entry.params.prompt;
        field.setAttribute("aria-label",item.entry.title+" "+tr("本段提示词","Segment prompt"));field.rows=3;field.maxLength=d.h3?8000:4000;
        const refWarning=document.createElement("p");refWarning.textContent=tr("若提示词引用图片/视频/音频编号，请依据本段实际素材核对并调整。","If the prompt uses numbered media tags, verify them against this segment's actual references.");
        refWarning.hidden=!/(?:<|@)\s*(?:Picture|Image|Video|Audio|图片|图像|视频|音频)\s*\d+/i.test(field.value);
        field.oninput=()=>{item.entry.params.prompt=field.value;refWarning.hidden=!/(?:<|@)\s*(?:Picture|Image|Video|Audio|图片|图像|视频|音频)\s*\d+/i.test(field.value);sync()};
        card.append(title,info,field,refWarning);
        if(item.parts>1){const details=document.createElement("details"),summary=document.createElement("summary"),text=document.createElement("p");summary.textContent=tr("原整镜提示词（参考）","Original full-shot prompt (reference)");text.textContent=item.originalPrompt;details.append(summary,text);card.append(details);}
        list.append(card);
      }
      f("sbRetargetAck").checked=false;f("sbRetargetAckRow").hidden=!(active.loss||active.fpsChanged);sync();
    }
    function sync(){f("sbRetargetYes").disabled=(active.loss||active.fpsChanged)&&!f("sbRetargetAck").checked||active.entries.some(x=>!x.entry.params.prompt.trim()||x.entry.params.prompt.length>(d.h3?8000:4000));}
    f("sbRetargetAck").onchange=sync;f("sbRetargetChoice").onchange=refresh;
    document.body.append(modal);refresh();
    return new Promise(resolve=>{
      modal.onclose=()=>{const result=modal.returnValue==="yes"?active:null;modal.remove();resolve(result)};
      f("sbRetargetNo").onclick=f("sbRetargetCancel").onclick=()=>modal.close("no");
      f("sbRetargetYes").onclick=()=>modal.close("yes");modal.showModal();f("sbRetargetCancel").focus();
    });
  }
  function updatePortableNotice(){
    const card=$("sbPortableCard");
    if(!card)return;
    card.hidden=!hasPortable();
    if(card.hidden)return;
    const model=portablePreset?.model||rows.find(r=>r.exact)?.bundleModel||"";
    $("sbPortableExpected").textContent=portablePreset
      ?window.stargatePreset.summary(portablePreset)
      :model+" · "+tr("缺少原始完整参数","Original full settings missing");
    const issue=portableIssue(false);
    $("sbPortableState").textContent=issue||(portableDifference(false)?tr("可自由切换当前模型和采样参数。加入队列时先核对当前模型的转换方案，原始设置可选恢复。","Change model and sampling freely. Queue opens a conversion review for the current model. Restoring original settings is optional."):tr("当前模型与导入参数匹配。也可以自由切换模型和参数。","Current settings match the import. You can also change model and parameters freely."));
    if($("sbSubmit")&&hasSelectedPortable())$("sbSubmit").textContent=portableDifference()?tr("核对当前模型并入队","Review current model & queue"):tr("加入队列","Queue shots");
    $("sbPortableState").classList.toggle("bad",!!issue);
    if($("sbRestorePortable"))$("sbRestorePortable").disabled=!portablePreset||!!batch||checking||!!state.catalogLoading;
  }
  function restorePortable(){
    if(!portablePreset||batch||checking)return;
    if(window.videoPresetPreview?.pending?.())throw Error(window.videoPresetPreview.reason());
    if(!confirm(tr("恢复此分镜包原来的模型、模式和采样参数？当前工作台提示词、逐镜提示词、种子、关键帧和云端连接保持不变。需要重新核对模型许可；不会生成。","Restore this storyboard's original model, mode and sampling settings? Current and per-shot prompts, shot seeds, anchors and cloud connection stay unchanged. Review license again; no render.")))return;
    const restored=JSON.parse(JSON.stringify(portablePreset));
    // Global prompt is unrelated to timed shots (each has its own). A
    // settings-only restore must not discard later edits to that draft.
    restored.controls.prompt=$("prompt").value;
    window.stargatePreset.apply(restored);
    relay=false;edit();
    message(tr("已恢复导入参数，关键帧与云端连接未改动。请核对模型许可及运行环境。","Imported settings restored; anchors and cloud connection unchanged. Review model licence and runtime."));
  }
  function pick(data) {
    const selectable=window.magiStudio?.isModel?.(data.model)||state.models.some(m=>m.name===data.model &&
      (m.available||m.family==="video-diffusers"||m.sulphur_bf16));
    const portable=data.board?.rows?.some(r=>r.exact);
    if (!portable&&(!selectable ||
        data.lora_name && !state.loras.some(l=>l.name===data.lora_name)))
      fail("原来的模型或 LoRA 不可用，请先检查模型路径", "Check the original model and LoRA paths first");
    if (data.board && (batch || checking)) fail("请等待当前分镜结束","Wait for the active storyboard");
    if (data.board && !confirm(tr("加载此项目并替换当前分镜和参数？","Load this project and replace the current shots and settings?"))) return;
    if(!portable)reuseSettings(data);
    if (!portable&&data.mode === "ref2v") renderRefs();
    if (!portable&&data.duration_mode === "auto" && !data.seconds) {
      $("duration").value = "auto"; scheduleTiming();
    }
    if (data.board) {
      const copy=JSON.parse(JSON.stringify(data.board));
      rows=copy.rows.map(r=>({...r,prompt:copy.prompts[r.prompt]}));relay=!!copy.relay;merge=!!copy.merge;vary=!!copy.vary;
      portablePreset=portable&&copy.portable_preset?window.stargatePreset.parse(copy.portable_preset):null;
      result="";warning=copy.warning||"";
      if(portable){
        relay=false;
        // A saved project preserves its selected workbench, independently
        // of the immutable original-import preset. Restore is optional.
        try{
          if(selectable)reuseSettings(data);
          else if(portablePreset&&data.model===portablePreset.model)window.stargatePreset.apply(portablePreset);
          else throw Error(tr("保存的模型不可用，请选择兼容模型。","Saved model unavailable; select a compatible model."));
        }
        catch(e){warning=tr("已加载分镜与关键帧，可选择兼容模型或恢复原始参数。","Shots and anchors loaded. Select a compatible model or restore the import.")+" "+e.message}
      }
      show("shots");
    } else dialog.close();
  }
  function show(view) {
    cameraStop();
    mediaViews.release(dialog);
    tab = view;
    // Every normal reopen starts in the editor unless a batch is live.
    // Terminal status is only shown on explicit history navigation.
    viewingBatch=view==="shots"&&!!batch;
    dialog.innerHTML = '<header><h2 id="sbTitle">'+tr("分镜工作台","Storyboard studio")+'</h2><nav>'+
      Object.entries(views).map(([k,t])=>'<button data-tab="'+k+'" aria-pressed="'+(k===tab)+'">'+tr(...t)+'</button>').join("")+
      '</nav>'+(view==="shots"?'<div id="sbImportTools"><input hidden type="file" id="sbFile" accept=".md,.markdown,.txt,.zip,application/zip">'+
        button("sbDirector","导演模式","Director")+button("sbRead","导入分镜…","Import shots…",true)+'<small id="sbImportHint"></small>'+
        button("sbBatchHistory","查看上次批次","View last batch")+'</div><p id="sbForeignNotice" hidden role="status"></p>':"")+
      button("sbClose","关闭","Close")+'</header><div id="sbTools"></div><div id="sbList"></div>'+
      '<footer><span id="sbNote" role="status"></span><div id="sbActions"></div></footer>';
    $("sbClose").onclick = ()=>dialog.close();
    for (const b of dialog.querySelectorAll("[data-tab]")) b.onclick = ()=>show(b.dataset.tab);
    if(view==="shots"){
      $("sbDirector").onclick=()=>window.openDirector();
      $("sbRead").onclick=()=>$("sbFile").click();
      $("sbFile").onchange=safe(async e=>{
        const file=e.target.files[0];e.target.value="";
        if(file)await readFile(file);
      });
      $("sbBatchHistory").onclick=()=>{if(lastBatch&&!batch&&!checking)drawBatch()};
      syncImport();
    }
    if (view === "shots") {if(batch)drawBatch();else edit();}
    if (view === "gallery") browse();
    if (view === "presets") saved();
  }
  async function open(view="shots") {
    if (!rows.length) rows.push(shot(currentPrompt()));
    if(view==="shots")await recoverBatch();
    show(view);
    if (!dialog.open) dialog.showModal();
    if(view==="shots"){clearTimeout(batchTimer);batchTimer=setTimeout(recoverBatch,1800)}
    if(view==="gallery")drawGallery();
    const [list,stats,groups] = await Promise.all([post({op:"list"}),post({op:"timings"}),post({op:"folders"})]);
    folders=groups.folders||{};
    timings=stats.timings || {};
    presets=list.presets; stars=new Set(list.stars);
    if (!dialog.open)return;
    if (tab==="gallery") {
      await loadHistory();
      if (dialog.open && tab==="gallery") {fillFolders();drawGallery();}
    } else if (tab==="presets") drawPresets();
    else if (!batch&&!viewingBatch) updateCount();
  }
  board.onclick = safe(()=>open());
  gallery.onclick = safe(()=>open("gallery"));
  window.openStoryboard = safe(open);
  function saved() {
    $("sbTools").innerHTML = '<input type="text" id="sbTitleField" maxlength="60" placeholder="'+tr("预设名称","Preset name")+'">'+
      button("sbSave","保存工作台","Save setup")+button("sbSaveBoard","保存分镜项目","Save project",true)+
      '<p>'+tr("分镜项目会额外保存镜头顺序、选区和逐镜提示词，按原编号引用本机素材。","Projects also save shot order, selection, prompts and local media references.")+'</p>';
    $("sbSaveBoard").disabled=!!batch;
    $("sbSaveBoard").onclick = $("sbSave").onclick = safe(async e=>{
      const saveProject=e.currentTarget.id==="sbSaveBoard";
      const title = $("sbTitleField").value.trim();
      if (!title) return message(tr("请输入名称","Enter a name"),true);
      if (presets.some(p=>p.title===title) && !confirm(tr("替换同名预设？","Replace this preset?"))) return;
      const {model,params} = videoDraft(saveProject);
      if (!model) fail("请选择模型","Select a model");
      if (params.mode==="ref2v" && !params.refs) params.refs={images:[],videos:[],audios:[]};
      const data={...params,model};
      for(const name of Object.keys(data))if(name.startsWith("license_"))delete data[name];
      if (saveProject) {
        if (rows.some(r=>r.start!==null && !Number.isFinite(r.start))) fail("请先修正入点","Correct invalid in points first");
        // Keep repeated long prompts once on disk and on the wire.
        const prompts=[...new Set(rows.map(r=>r.prompt))];
        data.board={merge,relay:hasPortable()?false:relay,vary,warning,prompts,rows:rows.map(({prompt,note,...r})=>({...r,prompt:prompts.indexOf(prompt)})),...(hasPortable()?{portable_preset:portablePreset}:{})};
      }
      const payload={op:"save",title,data};
      if (new Blob([JSON.stringify(payload)]).size>=120*1024) fail("分镜项目超过 120 KiB，请拆分保存","Project exceeds 120 KiB. Save smaller groups.");
      presets=(await post(payload)).presets;
      if (tab==="presets") { $("sbTitleField").value=""; drawPresets(); }
      message(tr("已保存","Saved"));
    });
    drawPresets();
  }
  function drawPresets() {
    const list=$("sbList");
    list.innerHTML = presets.map(({title,data:p},i) =>
      '<article><section><b>'+escapeHtml(title)+'</b><small>'+(p.board?p.board.rows.length+tr(" 个分镜 · "," shots · "):"")+escapeHtml(itemName(p))+'</small><small>'+
      escapeHtml([p.model,p.lora_name].filter(Boolean).join(" · "))+'</small><p>'+escapeHtml(p.prompt)+'</p></section>'+
      '<button data-use="'+i+'">'+tr("载入","Load")+'</button><button data-remove="'+i+'">'+tr("移除","Remove")+'</button></article>'
    ).join("") || '<p>'+tr("把常用的生成设置保存在这里。","Save your favorite setups here.")+'</p>';
    for (const b of list.querySelectorAll("[data-use]")) b.onclick=safe(()=>pick(presets[b.dataset.use].data));
    for (const b of list.querySelectorAll("[data-remove]")) b.onclick=safe(async()=>{
      const title=presets[b.dataset.remove].title;
      if (!confirm(tr("删除预设？素材和作品将保留。","Remove preset? Your media and videos stay intact."))) return;
      presets=(await post({op:"remove",title})).presets;
      if (tab==="presets") drawPresets();
    });
  }

  function fillFolders(){
    const sel=$("sbFolder"), list=$("sbGroups");
    if (!sel || !list) return;
    sel.replaceChildren(new Option(tr("全部项目","All projects"),""));
    list.replaceChildren();
    const names=[...new Set(state.history.map(i=>folders[i.name]).filter(Boolean))].sort();
    if (!names.includes(folder))folder="";
    for (const name of names){
      sel.add(new Option(name,name));list.append(new Option(name,name));
    }
    sel.value=folder;
  }
  function reviewTrash() {
    if (batch || working || !selected.length) return;
    const names=selected.slice();
    if (names.some(n=>!/^\d{8}-\d{6}-[0-9a-f]{8}\.mp4$/.test(n)))
      fail("无效作品名称，请刷新作品库","Invalid work name. Refresh the gallery.");
    const review=document.createElement("dialog");
    review.id="sbReview";review.translate=false;review.setAttribute("aria-labelledby","sbTrashTitle");
    review.innerHTML='<h3 id="sbTrashTitle">'+tr("移到废纸篓","Move to Trash")+" · "+names.length+'</h3><p>'+
      tr("请核对全部已选作品，包括筛选后隐藏的条目。每件作品的整个文件夹（成片、中间文件和参数）都会移到访达废纸篓，可在其中放回。上传素材和模型会保留。",
         "Review all selected works, including filtered items. Each folder with its video, intermediate files and settings will move to Finder Trash. Use Put Back there to restore. Uploads and models stay in place.")+
      '</p><ol>'+names.map(n=>'<li>'+escapeHtml(n)+'</li>').join("")+'</ol><footer>'+
      button("sbKeep","取消","Cancel")+button("sbConfirmTrash","确认移到废纸篓","Move to Trash")+'</footer>';
    document.body.append(review);
    review.onclose=()=>review.remove();
    review.oncancel=e=>{if(working)e.preventDefault();};
    $("sbKeep").onclick=()=>review.close();
    $("sbConfirmTrash").onclick=safe(async()=>{
      if (working || batch) return;
      working=true;review.inert=true;
      const moved=new Set(), failures=[];
      try {
        for (const name of names) {
          try {await api("/api/history/trash",json({name}));moved.add(name);}
          catch(error) {failures.push(name+" · "+error.message);}
        }
        selected=selected.filter(n=>!moved.has(n));
        state.history=state.history.filter(r=>!moved.has(r.name));
        const player=$("resultVideo");
        if (player.src && moved.has(player.src.split("/").pop().split(/[?#]/)[0])) {
          player.pause();player.removeAttribute("src");player.load();player.style.display="none";
          if (!state.activeJobs.length) $("emptyState").style.display="flex";
        }
        await loadHistory();
      } finally {
        working=false;review.close();
        if (tab==="gallery") {fillFolders();drawGallery();}
      }
      message(tr("已移到废纸篓 ","Moved to Trash ")+moved.size+" / "+names.length+
        (failures.length?tr(" · 未移走的作品仍选中 · "," · Failed works remain selected · ")+failures[0]:""),!!failures.length);
    });
    review.showModal();$("sbKeep").focus();
  }
  function browse() {
    $("sbTools").innerHTML = '<input type="search" id="sbSearch" placeholder="'+tr("提示词、模型、种子或文件名","Prompt, model, seed or file")+'">'+
      '<select id="sbType"><option value="">'+tr("全部模式","All modes")+'</option></select>'+
      '<select id="sbFolder"></select>'+
      check("sbStarred",starred,"只看收藏","Favorites") + button("sbReset","清除选择","Clear selection")+
      '<div class="sbLine"><input type="text" id="sbAssignName" list="sbGroups" maxlength="60" placeholder="'+tr("新建或选择作品分组","Create or choose a group")+'"><datalist id="sbGroups"></datalist>'+
      button("sbAssign","移入分组","Assign selection")+ button("sbUnassign","移出分组","Ungroup")+'</div>';
    fillFolders();
    $("sbFolder").onchange=e=>{folder=e.target.value;drawGallery();};
    $("sbAssign").onclick=$("sbUnassign").onclick=safe(async e=>{
      if (!selected.length) return;
      const remove=e.currentTarget.id==="sbUnassign";
      const title=$("sbAssignName").value.trim();
      if (!remove && !title) fail("请输入或选择分组名称","Enter a group name");
      const assigned=remove?"":title;
      folders=(await post({op:"assign",names:selected.slice(),folder:assigned})).folders;
      folder=assigned;selected=[];
      if (tab==="gallery") {fillFolders();drawGallery();}
    });
    $("sbSearch").value=query;
    const modes=[...new Set(state.history.map(r=>r.settings?.mode).filter(Boolean))];
    for (const mode of modes) $("sbType").add(new Option(mode.toUpperCase(), mode));
    if (!modes.includes(filter)) filter="";
    $("sbType").value=filter;
    $("sbSearch").oninput=e=>{query=e.target.value;drawGallery();};
    $("sbType").onchange=e=>{filter=e.target.value;drawGallery();};
    $("sbStarred").onchange=e=>{starred=e.target.checked;drawGallery();};
    $("sbReset").onclick=()=>{selected=[];drawGallery();};
    $("sbActions").innerHTML=button("sbTrash","移到废纸篓…","Trash…")+button("sbMerge","按选择顺序合并","Join in selection order",true);
    $("sbTrash").onclick=safe(reviewTrash);
    $("sbMerge").onclick=safe(async()=>{
      if (working || selected.length < 2) return;
      working=true; $("sbTrash").disabled=$("sbMerge").disabled=true;
      message(tr("合并中，原片保留…","Joining clips. Originals will be kept…"));
      try {
        const {name}=await post({op:"merge",names:selected.slice()});
        selected=[]; await loadHistory(); preview(name);
        if (tab==="gallery") drawGallery();
        message(tr("已合并到作品库","Joined video in gallery")+" · "+name);
      } finally {
        working=false;
        if ($("sbMerge")) $("sbMerge").disabled=selected.length<2;
        if ($("sbTrash")) $("sbTrash").disabled=!!batch || !selected.length;
      }
    });
    if(dialog.open)drawGallery();
  }
  function drawGallery() {
    if(!dialog.open||tab!=="gallery")return;
    const list=$("sbList"), history=state.history;
    selected=selected.filter(n=>history.some(r=>r.name===n));
    const names=history.filter(({name,settings:p})=>
      (!starred || stars.has(name)) && (!filter || p.mode===filter) && (!folder || folders[name]===folder) &&
      [name,folders[name],p.prompt,p.model,p.seed,p.lora_name,p.sampler_name].join(" ").toLowerCase().includes(query.trim().toLowerCase()));
    const reuse=p=>!p.finish_op&&p.model&&["t2v","i2v","flf2v","ref2v","viggle","diffusers_video","magi2"].includes(p.mode);
    mediaViews.sync(list,names,row=>row.name+"@"+(row.cover_version||"")+"-"+!!reuse(row.settings),
      ({name,settings:p,cover_version})=>{
        const article=document.createElement("article");
        article.dataset.coverUrl="/api/history/cover/"+encodeURIComponent(name);
        article.dataset.version=cover_version||"";
        article.innerHTML='<button data-act="pick" aria-label="'+tr("选择","Select")+'"></button>'+
          '<button class="sbCover" data-act="play" aria-label="'+tr("播放","Play")+'"><span data-cover-target>▷</span></button>'+
          '<section><b></b><small></small><small></small><p></p></section><aside>'+
          '<button data-act="star"></button><button data-act="preview">'+tr("预览","View")+'</button>'+
          (reuse(p)?'<button data-act="reuse">'+tr("复用参数","Reuse")+'</button><button data-act="again">'+tr("换种子生成","New seed")+'</button>':"")+
          '</aside>';
        return article;
      },(article,{name,settings:p},i)=>{
        article.dataset.i=i;
        const selectedAt=selected.indexOf(name),pick=article.querySelector('[data-act="pick"]'),star=article.querySelector('[data-act="star"]');
        pick.setAttribute("aria-pressed",String(selectedAt!==-1));
        pick.textContent=selectedAt===-1?"+":selectedAt+1;
        star.setAttribute("aria-pressed",String(stars.has(name)));
        star.textContent=(stars.has(name)?"★ ":"☆ ")+tr("收藏","Favorite");
        const fields=article.querySelector("section").children;
        const values=[[folders[name],name].filter(Boolean).join(" · "),
          itemName(p)+(timings[name]?tr(" · 渲染 "," · Render ")+timings[name]+"s":""),
          [p.model,p.lora_name,p.backend].filter(Boolean).join(" · "),p.prompt||p.sources?.join(" · ")||""];
        values.forEach((v,n)=>{if(fields[n].textContent!==v)fields[n].textContent=v});
      });
    if(!names.length)list.innerHTML='<p>'+tr("没有匹配的作品","No matching videos")+'</p>';
    function count() {
      $("sbTrash").disabled=working || !!batch || !selected.length;
      $("sbAssign").disabled=$("sbUnassign").disabled=!selected.length;
      $("sbMerge").disabled=working || selected.length<2;
      message(names.length+" / "+history.length+" · "+tr("已选 ","Selected ")+selected.length+" · "+
        tr("沿用首条作品画幅与帧率，保留原件","First clip sets size and rate. Originals are kept."));
    }
    count();
    for (const b of list.querySelectorAll("[data-act]")) b.onclick=safe(async()=>{
      const {name,settings:p}=names[b.closest("article").dataset.i];
      switch (b.dataset.act) {
        case "play": {
          const previous=list.querySelector("video");
          if(previous){
            mediaViews.release(previous.parentElement);
            previous.previousElementSibling.hidden=false;
            previous.remove();
          }
          const player=document.createElement("video");
          player.src=API+"/api/output/"+encodeURIComponent(name);
          player.controls=player.muted=player.playsInline=true;
          b.hidden=true;b.after(player);
          player.play().catch(()=>{});
          break;
        }
        case "pick":
          if (selected.includes(name)) selected=selected.filter(v=>v!==name);
          else selected.push(name);
          for (const btn of list.querySelectorAll('[data-act="pick"]')) {
            const rank=selected.indexOf(names[btn.closest("article").dataset.i].name);
            btn.textContent=rank===-1?"+":rank+1;
            btn.setAttribute("aria-pressed",String(rank!==-1));
          }
          count(); break;
        case "star": {
          const on=!stars.has(name); b.disabled=true;
          try {
            await post({op:"star",name,on});
            if (on) stars.add(name); else stars.delete(name);
            if (tab==="gallery") drawGallery();
          } finally {b.disabled=false;}
          break;
        }
        case "preview": preview(name); dialog.close(); break;
        case "reuse": pick(p); break;
        case "again": {
          if (!confirm(tr("按原参数和素材，用随机种子加入队列？","Queue this setup with a random seed?"))) return;
          const {model,...params}=p;
          params.seed=-1;
          if (params.seconds) params.duration_mode="manual";
          b.disabled=true;
          try {await submit({model,params});message(tr("已排队","Queued"));}
          finally {b.disabled=false;}
          break;
        }
      }
    });
  }
  dialog.addEventListener("close",()=>{
    cameraStop();
    mediaViews.release(dialog);
    if(tab==="gallery")$("sbList").replaceChildren();
  });

  function currentPrompt() {
    return state.mode==="viggle" ? swapStudio.prompt() : $("prompt").value;
  }
  function sourceTools() {
    const source=state.mode==="viggle"?state.viggle?.source?.path:
      state.mode==="ref2v"?state.refAssets?.videos?.[0]?.path:null;
    if (!source) return;
    const legacy=state.mode==="viggle" && $("swEngine")?.value==="viggle";
    const from=Number($("swStart")?.value||0), to=Number($("swEnd")?.value||0);
    const tools=document.createElement("details");
    tools.id="sbScene";
    tools.innerHTML='<summary>'+tr("从源视频拆分","Split source video")+'</summary>'+
      '<div class="sbLine"><label>'+tr("入点 (秒)","In (s)")+'<input type="number" min="0" step="any" id="sbFrom" value="0"></label>'+
      '<label>'+tr("出点","Out")+'<input type="number" min="0" step="any" id="sbTo" placeholder="'+tr("到片尾","End")+'"></label>'+
      '<label>'+tr("每段上限","Max (s)")+'<input type="number" id="sbMax" value="15" step=".5" min="'+(legacy?7.5:1)+'"></label>'+
      '<select id="sbDetect"><option value=".29">'+tr("按镜头 · 标准","Scene cuts")+'</option><option value=".17">'+tr("按镜头 · 灵敏","Sensitive cuts")+
      '</option><option value=".46">'+tr("按镜头 · 保守","Hard cuts")+'</option><option value="0">'+tr("平均分段","Even split")+'</option></select>'+
      (state.mode==="viggle"?button("sbTrim","使用换人选区","Swap range"):"")+
      button("sbFull","全片","Full video")+button("sbGuess","拆成分镜","Create shots",true)+'</div><p>'+
      tr("时间基准 24 fps。短镜头自动归并，超长镜头均分。采用工作台的提示词和素材，使用 || 或 [Shot 1] 分隔时需与镜头数量一致。仅生成列表，确认后才排队。",
         "24 fps timeline. Short cuts merge and long takes split evenly. Uses current prompt and media. Separate one prompt per shot with || or [Shot 1]. Review before queueing.")+'</p>';
    $("sbTools").insertBefore(tools,$("sbTools").querySelector("details"));
    if ($("sbTrim")) {
      $("sbTrim").onclick=()=>{$("sbFrom").value=from;$("sbTo").value=to;};
      $("sbTrim").onclick();
    }
    $("sbFull").onclick=()=>{$("sbFrom").value=0;$("sbTo").value="";};
    const detect=$("sbGuess");
    detect.onclick=safe(async()=>{
      const start=+$("sbFrom").value, stop=$("sbTo").value, limit=+$("sbMax").value, threshold=+$("sbDetect").value;
      if (!$("sbMax").checkValidity() || !limit) fail("请检查每段时长","Check maximum length");
      const prompt=currentPrompt();
      detect.disabled=true; message(tr("本机分析镜头中…","Analyzing the video locally…"));
      try {
        const response=await post({op:threshold?"detect":"probe",path:source,threshold});
        if (!tools.isConnected || batch || !dialog.open) return;
        const end=stop===""?(response.seconds || response.cuts.at(-1)):+stop;
        if (end>(response.seconds || response.cuts.at(-1))+.045)
          fail("出点超出视频长度","Out point exceeds video length");
        const cuts=segments(start,end,response.cuts||[],limit,legacy?90:12);
        const shots=sourceShots(cuts,prompt,source);
        if ((rows.length>1 || rows[0]?.prompt && rows[0].prompt!==prompt) &&
            !confirm(tr("用 "+shots.length+" 镜替换当前分镜？","Replace this storyboard with "+shots.length+" shots?"))) return;
        result="";warning="";rows=shots;portablePreset=null;relay=false;merge=true;
        edit();$("sbList").scrollTop=0;
      } finally {detect.disabled=false;}
    });
  }
  function showRange(row,source) {
    const player=$("sbWatch");
    if (!player || !/^[a-f0-9]{32}\.[a-z0-9]{2,6}$/.test(source)) return;
    const url=API+"/api/asset/"+encodeURIComponent(source);
    cameraStop();
    player.hidden=false;
    const play=()=>{
      player.currentTime=row.start;
      player.ontimeupdate=()=>{if(player.currentTime>=row.start+Number(row.duration))player.pause();};
      player.play().catch(()=>{});
    };
    player.onloadedmetadata=play;
    player.src=url;
    player.parentNode.scrollTop=player.offsetTop;
  }
  function cameraStop(){
    const player=$("sbWatch");
    if (!player || player.hidden) return;
    player.pause();player.onloadedmetadata=player.ontimeupdate=null;
    player.removeAttribute("src");player.hidden=true;
  }
  function scopeRequest(id=null){
    return typeof videoCloud.storyboardScope==="function"?{op:"status",cloud:videoCloud.storyboardScope(),...(id?{id}:{})}:{op:"status"};
  }
  function blockedByScope(){
    return !!unresolved||!!scopeConflict&&!rows.filter(r=>r.checked).every(r=>r.pass);
  }
  function updateForeignNotice(){
    const note=$("sbForeignNotice");
    if(!note)return;
    const others=foreignBatches.filter(b=>b.id!==batch?.id);
    const text=others.map(b=>[b.provider,b.gpu,b.shots.filter(s=>s.status==="done").length+"/"+b.count].filter(Boolean).join(" · ")).join(" | ");
    const reason=scopeConflict==="same_node"?tr("所选物理节点忙，等待其完成再提交；仍可导入、编辑。","Selected physical node is busy. Import/edit now, queue after it finishes."):
      scopeConflict==="legacy_unknown"?tr("旧版批次的节点尚未核实。仍可导入编辑，核实后才能提交。","Legacy batch node is not verified. Import/edit now; verify the node before submitting."):
      scopeConflict==="unverified_node"?tr("请先选择并验证独立计算节点。","Select and verify a separate compute node first."):"";
    note.textContent=(text?tr("其他工作台独立批次：","Other workbench batches: ")+text+" · "+tr("不影响本机编辑。","Local editing remains available."):"")+(reason?" "+reason:"")+
      (unresolved?" "+tr("上一次提交回执尚未确认。正在仅查询原批次，勿重复生成。","Previous submission receipt is uncertain. Checking the exact batch only; do not submit again."):"");
    note.hidden=!note.textContent;
  }
  function syncImport(){
    const read=$("sbRead"),hint=$("sbImportHint");
    if(!read||!hint)return;
    const busy=!!batch||checking;
    read.disabled=busy;
    read.setAttribute("aria-describedby","sbImportHint");
    hint.textContent=busy?tr("当前批次已锁定，结束后可导入。","Batch locked. Import after it ends."):tr("MD / TXT / ZIP","MD / TXT / ZIP");
    const history=$("sbBatchHistory");
    if(history)history.hidden=!lastBatch||busy||viewingBatch;
    updateForeignNotice();updatePortableNotice();
    const submit=$("sbSubmit");if(submit)submit.disabled=!draft||!rows.some(r=>r.checked)||busy||blockedByScope()||!!portableIssue();
  }
  function edit() {
    if(batch){drawBatch();return;}
    viewingBatch=false;
    if(hasPortable())relay=false;else portablePreset=null;
    syncImport();
    let summary; draft=null;
    try {
      const base=draft=videoDraft(true);
      summary=[itemName(base.params),base.model,tr("长镜头自动分段，按原速合并。提交前可核对每一段。","Long shots split and rejoin at native speed. Review all segments before submitting.")].filter(Boolean).join(" · ");
    } catch(e) { summary=tr("可继续编辑或导入分镜，请检查工作台设置。","You can edit or import shots. Check the workbench settings before queueing.")+" "+e.message; }
    $("sbTools").innerHTML=button("sbCopy","复制 MD","Copy MD")+ button("sbAdd","＋ 新分镜","＋ New")+
      button("sbCapture","＋ 当前提示词","＋ Current prompt")+button("sbParts","拆提示词","Split prompt")+
      button("sbAll","全选","All")+button("sbInvert","反选","Invert")+button("sbBulk","批量设置","Bulk settings")+
      '<details><summary>'+tr("格式与用法","Format & tips")+'</summary><p>'+
      tr("可导入带关键帧的 ZIP 便携分镜，或拖入 MD / TXT。支持时间轴标题、分镜块和用独占一行的 --- 分隔的多段提示词。分镜默认共用当前工作台的模型和素材，时长、种子可逐镜更改。@range 从第一条参考视频截取，@video off 仅用图和独立音频。@pictures 按原顺序选择图片，提示词内从 1 重新编号。@passthrough on 直接截取原片。", "Import a portable ZIP with shot anchors, or drop MD / TXT and use timed headings, shot blocks or separate prompts by a line containing ---. Shots share the current model and media. @range trims the first reference video. @video off uses images and standalone audio. @pictures selects images in original order. Tags in each prompt start at 1. @passthrough on copies the source range.")+
      '</p><p>'+tr("按 24 fps 从第 0 帧计数。@keyframes 0=1,24=2 使用工作台第 1、2 张图，覆盖全局指定帧。下一镜可用 @carry auto 自动承接实际上一镜末帧，@carry off 关闭；@carry 39 使用约 1.63 秒的固定尾段画面与声音，仅保存新增部分。","Use @keyframes 0=1,24=2 for initial and one-second poses at 24 fps using original picture numbers. @carry auto uses the actual last frame of the prior shot, @carry off disables it; @carry 39 conditions on a fixed 1.63 s video/audio tail. Only new footage is saved.")+
      '</p><pre>===== FEIHOU_SHOT 1 =====\n@range 00:00–00:03\n@pictures 1,2\n@video off\n'+
      tr("让 @图片1 的人物走进 @图片2 的场景。","Move the actor in @Picture1 into the setting of @Picture2.")+'</pre></details>'+
      '<p>'+escapeHtml(tr("当前工作台 · ","Current workbench · ")+summary)+'</p>'+
      '<section id="sbPortableCard" hidden aria-labelledby="sbPortableLabel"><div><strong id="sbPortableLabel">'+tr("分镜包原始参数","Imported shot settings")+'</strong>'+
      button("sbRestorePortable","恢复分镜导入参数","Restore imported settings",true)+'</div><p id="sbPortableExpected"></p><p id="sbPortableState" role="status"></p></section>'+
      '<video id="sbWatch" hidden controls playsinline></video><strong id="sbWarning"></strong>';
    sourceTools();
    $("sbRestorePortable").onclick=safe(restorePortable);updatePortableNotice();
    $("sbWarning").textContent=warning;
    $("sbActions").innerHTML=button("sbBulkFooter","批量改参数","Edit selected")+
      check("sbVary",vary,"种子递增","Increment seeds")+
      (hasPortable()?'<span class="sb-anchor-chain" id="sbAnchorChain">'+tr("独立关键帧 · 不跨镜接尾","Independent anchors · no cross-shot chaining")+'</span>':
      supportsFrame(draft)&&["ref2v","i2v","flf2v"].includes(state.mode)?check("sbRelay",relay,"接上镜尾帧","Chain last frame"):"") +
      check("sbJoin",merge,"自动合并","Auto-join")+
      button("sbSubmit","加入队列","Queue shots",true);
    $("sbVary").onchange=e=>vary=e.target.checked;
    if ($("sbRelay")) {
      $("sbRelay").onchange=e=>relay=e.target.checked;
      $("sbRelay").parentElement.title=tr("参考模式会把上一镜尾帧追加到最后一张参考图，首帧模式会替换起始图。","Append the previous frame as the last picture in References, or replace the start frame in frame modes.");
    } else relay=false;
    $("sbJoin").onchange=e=>merge=e.target.checked;
    $("sbSubmit").onclick=safe(async()=>{
      if (batch || checking || blockedByScope() || portableIssue()) return;
      checking=true;syncImport();$("sbSubmit").disabled=true;
      try { await run(); } finally {
        checking=false;syncImport();
        if(tab==="shots"&&$("sbSubmit"))$("sbSubmit").disabled=!draft||!rows.some(r=>r.checked)||!!batch||blockedByScope()||!!portableIssue();
      }
    });
    $("sbCopy").onclick=safe(async()=>{
      const chosen=rows.filter(r=>r.checked);
      if (!chosen.length) fail("请选择分镜","Select shots");
      const text=exportMd(chosen,draft?.params);
      try { await navigator.clipboard.writeText(text); }
      catch {
        const field=document.createElement("textarea");
        field.rows=4;field.value=text;field.readOnly=true;
        $("sbTools").append(field);field.select();
        if (!document.execCommand("copy")) return message(tr("请按 ⌘C 复制","Press ⌘C to copy"));
        field.remove();
      }
      message(tr("已复制分镜 MD","Shot list copied"));
    });
    $("sbAdd").onclick=()=>append(shot());
    $("sbParts").onclick=safe(()=>{
      const parts=splitPrompt(currentPrompt());
      if (parts.length<2 || parts.some(s=>!s))
        fail("用 || 或 [Shot 1] 和 [Shot 2] 分隔工作台提示词","Separate workbench prompts with || or [Shot 1] and [Shot 2]");
      if (!confirm(tr("按提示词拆成 "+parts.length+" 镜，替换当前列表？","Replace the list with "+parts.length+" prompts?"))) return;
      rows=parts.map(shot);portablePreset=null;warning="";result="";edit();
    });
    $("sbCapture").onclick=()=>append(shot(currentPrompt()));
    for(const id of ["sbBulk","sbBulkFooter"]){
      const trigger=$(id);
      trigger.title=tr("批量修改勾选镜头的时长、种子和承接上镜","Edit duration, seed and continuation for selected shots");
      trigger.setAttribute("aria-haspopup","dialog");
      trigger.onclick=safe(()=>openBulkSettings(trigger));
    }
    $("sbAll").onclick=()=>{rows.forEach(r=>r.checked=true);drawRows();};
    $("sbInvert").onclick=()=>{rows.forEach(r=>r.checked=!r.checked);drawRows();};
    drawRows();
  }
  function openBulkSettings(trigger){
    if(batch||checking)fail("请先等待当前任务","Wait for the current task");
    if(!rows.some(r=>r.checked))fail("请先勾选分镜","Select shots first");
    const base=videoDraft(true),bulk=document.createElement("dialog");
    bulk.id="sbBulkDialog";bulk.setAttribute("aria-labelledby","sbBulkTitle");
    const label=(zh,en)=>escapeHtml(tr(zh,en));
    const option=(value,zh,en)=>'<option value="'+value+'">'+label(zh,en)+'</option>';
    bulk.innerHTML='<header><h2 id="sbBulkTitle">'+label("批量设置选中镜头","Bulk settings for selected shots")+'</h2><button id="sbBulkClose" type="button">×</button></header>'+
      '<p>'+label("只填写勾选的生成镜头，不提交任务；逐项选择要修改的字段，未选择保持不变。","Edits selected generation shots only. No submission. Choose which fields to change.")+'</p>'+
      '<section><label for="sbBulkDuration">'+label("时长","Duration")+'</label><select id="sbBulkDuration">'+option("keep","不修改","Leave unchanged")+option("fixed","指定秒数","Set seconds")+option("follow","跟随工作台","Follow workbench")+'</select><input id="sbBulkSeconds" type="number" min="0" step="any" aria-label="'+label("秒数","Seconds")+'" disabled></section>'+
      '<section><label for="sbBulkSeed">'+label("种子","Seed")+'</label><select id="sbBulkSeed">'+option("keep","不修改","Leave unchanged")+option("fixed","统一种子","Same seed")+option("increment","按已选顺序递增","Increment by selected order")+option("random","随机（审核显示实际值）","Random (actual seed shown in review)")+option("follow","跟随工作台","Follow workbench")+'</select><input id="sbBulkSeedValue" type="number" min="0" max="2147483647" aria-label="'+label("起始种子","Starting seed")+'" disabled></section>'+
      '<section><label for="sbBulkCarry">'+label("承接上镜","Continue previous")+'</label><select id="sbBulkCarry">'+option("keep","不修改","Leave unchanged")+(supportsFrame(base)?option("auto","自动 · 上一镜末帧","Auto · previous last frame"):"")+option("off","无衔接","No continuation")+option("follow","跟随全局设置","Follow global setting")+(["t2v","ref2v"].includes(base.params.mode)?option("22","固定尾段 22 帧 · 0.92s","Fixed tail 22 frames · 0.92s")+option("39","固定尾段 39 帧 · 1.63s","Fixed tail 39 frames · 1.63s")+option("56","固定尾段 56 帧 · 2.33s","Fixed tail 56 frames · 2.33s"):"")+'</select><p>'+label("自动读取实际上一镜最后解码的可用画面；参考模式作为构图参考，文生模式改为首帧生视频。不等同于固定重叠帧。首个已选镜头无前镜。","Auto decodes the actual previous clip's last frame. Reference mode uses it for composition; Text mode becomes First frame. Unlike fixed tail overlap. The first selected shot has no predecessor.")+'</p></section>'+
      '<label class="sbBulkReplace"><input id="sbBulkReplace" type="checkbox">'+label("覆盖已有逐镜设置（默认只填写空白字段）","Replace existing per-shot settings (default: fill blanks only)")+'</label>'+
      '<p id="sbBulkSummary" role="status"></p><footer><button type="button" id="sbBulkCancel">'+label("取消","Cancel")+'</button><button type="button" class="sbPrimary" id="sbBulkApply">'+label("应用到选中镜头","Apply to selected shots")+'</button></footer>';
    document.body.append(bulk);
    const field=id=>bulk.querySelector("#"+id);
    const duration=Number(base.params.seconds);field("sbBulkSeconds").value=Number.isFinite(duration)&&duration>0?duration:10;
    const seed=Number(base.params.seed);field("sbBulkSeedValue").value=Number.isInteger(seed)&&seed>=0?seed:42;
    const options=()=>({durationMode:field("sbBulkDuration").value,durationValue:field("sbBulkSeconds").value,seedMode:field("sbBulkSeed").value,seedValue:field("sbBulkSeedValue").value,carryMode:field("sbBulkCarry").value,replace:field("sbBulkReplace").checked});
    const summary=()=>{
      const data=options(),apply=field("sbBulkApply");field("sbBulkSeconds").disabled=data.durationMode!=="fixed";field("sbBulkSeedValue").disabled=!["fixed","increment"].includes(data.seedMode);
      try {
        const {counts:c,selected:n}=bulkSettings(rows,data,base);
        field("sbBulkSummary").textContent=tr("已选 ","Selected ")+n+" · "+tr("时长 ","Duration ")+c.duration+" · "+tr("种子 ","Seed ")+c.seed+" · "+tr("承接 ","Continuation ")+c.carry+
          (c.manual?tr(" · 保留手动设置 "," · Existing fields kept ")+c.manual:"")+(c.pass?tr(" · 直出跳过 "," · Excerpts skipped ")+c.pass:"")+
          (c.timed?tr(" · 定时范围保留 "," · Timed ranges kept ")+c.timed:"")+(c.first?tr(" · 首镜已清空衔接"," · First shot has no predecessor"):"")+
          (c.unsupported?tr(" · 冲突/不支持跳过 "," · Conflicts or unsupported skipped ")+c.unsupported:"");
        apply.disabled=!(c.duration+c.seed+c.carry);
      }catch(err){field("sbBulkSummary").textContent=err.message;apply.disabled=true}
    };
    for(const id of ["sbBulkDuration","sbBulkSeconds","sbBulkSeed","sbBulkSeedValue","sbBulkCarry","sbBulkReplace"]){
      field(id).addEventListener("input",summary);field(id).addEventListener("change",summary);
    }
    bulk.onclose=()=>{bulk.remove();trigger.focus({preventScroll:true})};
    field("sbBulkClose").onclick=field("sbBulkCancel").onclick=()=>bulk.close("no");
    field("sbBulkApply").onclick=safe(()=>{
      if(batch||checking)fail("已有任务，未修改","A batch is active; no settings changed");
      const edited=bulkSettings(rows,options(),base),note=field("sbBulkSummary").textContent;
      rows=edited.rows;bulk.close("yes");drawRows();message(note);
    });
    summary();bulk.showModal();field("sbBulkDuration").focus();
  }
  function append(row) {
    rows.push(row); drawRows(); $("sbList").lastElementChild.querySelector("textarea").focus();
  }
  function approveBundle(p){
    const m=p.manifest,review=document.createElement("dialog");review.id="sbBundleReview";
    review.setAttribute("aria-labelledby","sbBundleTitle");
    review.innerHTML='<header><h2 id="sbBundleTitle"></h2><button id="sbBundleNo" type="button" aria-label="Close">×</button></header>'+
      '<p id="sbBundleScope"></p><p id="sbBundlePreset"></p><p id="sbBundleNotice"></p><div id="sbBundleRows"></div>'+
      '<footer><button id="sbBundleCancel" type="button"></button><button id="sbBundleYes" class="sbPrimary" type="button"></button></footer>';
    const f=id=>review.querySelector("#"+id);
    f("sbBundleTitle").textContent=tr("预览便携分镜包 · ","Preview portable storyboard · ")+m.title;
    f("sbBundleScope").textContent=m.shots.length+tr(" 镜 · "," shots · ")+p.total_frames+" frames / "+m.fps+" fps · "+
      (p.total_frames/m.fps).toFixed(3)+"s · "+p.anchors.length+tr(" 张本机关键帧 · "," local anchors · ")+(p.total_bytes/1048576).toFixed(1)+" MiB";
    f("sbBundlePreset").textContent=window.stargatePreset.summary(m.preset);
    f("sbBundleNotice").textContent=tr("仅导入本机素材库并替换当前分镜草稿、应用所列视频参数。云端连接不变，不上传、不下载权重、不生成。请之后核对节点和许可，再一次确认整个批次。成片时长按帧锁定；关键帧是生成条件，不保证像素完全相同。","Imports to the local library, replaces storyboard draft and applies listed video settings only. No upload, model download or render; cloud connection is unchanged. Review the node and licence, then confirm the whole batch once. Exact frame counts are locked; anchors guide generation, not pixel-perfect matches.");
    for(const s of m.shots){
      const card=document.createElement("article"),h=document.createElement("h3"),meta=document.createElement("p"),prompt=document.createElement("pre"),thumbs=document.createElement("div");
      h.textContent=s.title;meta.textContent=s.frames+" frames · "+(s.frames/m.fps).toFixed(3)+"s · Seed "+s.seed;
      prompt.textContent=s.prompt;thumbs.className="sbBundleAnchors";
      for(const k of s.keyframes){
        const a=p.anchors.find(a=>a.file===k.file),figure=document.createElement("figure"),img=document.createElement("img"),caption=document.createElement("figcaption");
        if(!a||typeof a.thumbnail!=="string"||a.thumbnail.length>350000||!(/^[A-Za-z0-9+/=]+$/.test(a.thumbnail)))fail("无法核对关键帧预览","Unable to verify anchor previews");
        img.src="data:image/jpeg;base64,"+a.thumbnail;img.alt=tr("关键帧 ","Anchor ")+k.frame;caption.textContent="#"+k.frame+" · "+a.width+"×"+a.height;
        figure.append(img,caption);thumbs.append(figure);
      }
      card.append(h,meta,prompt,thumbs);f("sbBundleRows").append(card);
    }
    f("sbBundleCancel").textContent=tr("取消","Cancel");
    f("sbBundleYes").textContent=tr("导入分镜与关键帧，并应用参数","Import shots and anchors, apply settings");
    document.body.append(review);
    return new Promise(resolve=>{
      review.onclose=()=>{const yes=review.returnValue==="yes";review.remove();resolve(yes)};
      f("sbBundleNo").onclick=f("sbBundleCancel").onclick=()=>review.close("no");
      f("sbBundleYes").onclick=()=>review.close("yes");review.showModal();f("sbBundleCancel").focus();
    });
  }
  async function readBundle(file){
    if(file.size<=0||file.size>256*1024*1024)fail("请选择 256 MiB 以内的 ZIP 分镜包","Choose a portable ZIP up to 256 MiB");
    if(batch||checking)fail("当前批次已锁定","Batch is locked");
    if(window.videoPresetPreview?.pending?.())throw Error(window.videoPresetPreview.reason());
    checking=true;syncImport();
    const tools=$("sbTools"),list=$("sbList"),opts={method:"POST",headers:{"Content-Type":"application/zip"},body:file};
    tools.inert=list.inert=true;if($("sbSubmit"))$("sbSubmit").disabled=true;
    try{
      message(tr("本机验证分镜包…","Validating portable storyboard locally…"));
      const p=await api("/api/storyboard-bundle-preview",opts);
      if(!dialog.open||tab!=="shots"||batch||!tools.isConnected)return;
      if(!window.stargatePreset.parse(p.manifest.preset))fail("分镜包完整参数无效","Invalid portable full settings");
      if(!await approveBundle(p)){message(tr("已取消，分镜与素材未改动","Cancelled. Shots and media unchanged."));return}
      if(!dialog.open||tab!=="shots"||batch||!tools.isConnected)return;
      const data=await api("/api/storyboard-bundle-import?digest="+encodeURIComponent(p.digest),opts);
      if(data.digest!==p.digest||JSON.stringify(data.manifest)!==JSON.stringify(p.manifest))fail("导入内容与预览不一致","Imported manifest does not match preview");
      const imported=bundleRows(data.manifest,data.assets);
      if(!dialog.open||tab!=="shots"||batch||!tools.isConnected)return;
      const preset=window.stargatePreset.parse(data.manifest.preset);
      if(!preset)fail("分镜包完整参数无效","Invalid portable full settings");
      // The confirmed local import owns its rows and independent full
      // preset even if a model catalog refresh prevents immediate apply.
      // Never silently discard the imported anchors or select a substitute.
      rows=imported;portablePreset=preset;merge=true;relay=false;vary=false;result="";viewingBatch=false;
      try{
        window.stargatePreset.apply(portablePreset);
        warning=tr("已导入独立时序锚点，时长按帧锁定。请核对运行环境与模型许可，再一次确认批量生成。未提交任务。","Imported timed shot anchors. Duration is frame-locked. Review runtime and model licence, then confirm the batch once. Nothing submitted.");
      }catch(e){
        warning=tr("分镜和关键帧已经导入本机，但原始参数尚未应用。可选兼容模型转换，或恢复原始设置。未提交任务。","Shots and anchors were imported locally; original settings have not been applied. Choose a compatible current model or restore original settings. Nothing submitted.")+" "+e.message;
      }
      edit();$("sbList").scrollTop=0;
    }finally{
      checking=false;tools.inert=list.inert=false;syncImport();
      if(dialog.open&&tab==="shots"&&$("sbSubmit"))$("sbSubmit").disabled=!draft||!rows.some(r=>r.checked)||!!batch||blockedByScope()||!!portableIssue();
    }
  }
  // H3 text mode has no reference list in videoDraft. Bind the director
  // shelf by ID once on import so later slot changes cannot retarget anchors.
  function bindFrames(data){
    if(state.mode==="t2v"&&state.refAssets?.images?.length){
      for(const r of data.rows)if(r.keys)r.frameMedia=state.refAssets.images.map(x=>x.path);
    }
    return data.rows;
  }
  async function readFile(file) {
    if(/\.zip$/i.test(file.name))return readBundle(file);
    if (!/\.(md|markdown|txt)$/i.test(file.name) || file.size>1024*1024)
      fail("请选择不超过 1 MiB 的 MD 或 TXT","Choose a .md or .txt up to 1 MiB");
    const data=parse(await file.text());
    if (tab!=="shots" || !dialog.open) return;
    if(batch||checking)fail("当前批次已锁定，结束后可导入。","Batch locked. Import after it ends.");
    const completed=viewingBatch&&lastBatch;
    if ((completed||rows.length>1||rows[0]?.prompt.trim()) &&
        !confirm(tr("导入并替换当前分镜草稿？原工作台、已生成作品和批量任务记录会保留。","Import and replace the current storyboard draft? Workbench, rendered media and batch record stay intact."))) return;
    rows=bindFrames(data);portablePreset=null;result="";relay=false;vary=false;
    // Return to the new draft and preserve the persisted last batch.
    viewingBatch=false;
    warning=[data.sharedContext?tr("公共说明已加入每个生成分镜，不另作为镜头排队。","Shared context is included in each generated shot, not queued separately."):"",data.warnings.length?tr("将忽略未支持的指令 · ","Unsupported directives ignored · ")+data.warnings.join(", "):""].filter(Boolean).join(" ");
    edit(); $("sbList").scrollTop=0;
  }
  dialog.ondragover=e=>e.preventDefault();
  dialog.ondrop=safe(async e=>{
    e.preventDefault();
    if (tab==="shots" && e.dataTransfer.files.length) await readFile(e.dataTransfer.files[0]);
  });
  function updateCount() {
    const picked=rows.filter(r=>r.checked);
    const total=picked.every(r=>Number(r.duration)>0) ? " · "+(+picked.reduce((n,r)=>n+Number(r.duration),0).toFixed(2))+"s" : "";
    const issue=portableIssue(),eta=!issue&&!portableDifference()&&draft&&estimate(picked,draft,state.history,timings);
    message(issue||tr("已选 ","Selected ")+picked.length+" / "+rows.length+total+
      (eta?tr(" · 按历史估算约 "+eta+" 分钟"," · Est. "+eta+" min based on history"):"")+
      (result?" · "+result:hasPortable()?" · "+tr("独立时序关键帧，按帧锁定","Independent frame-locked anchors"):" · "+tr("留空沿用工作台设置","Leave fields blank to inherit current settings")),!!issue);
    updatePortableNotice();
    $("sbSubmit").disabled=!draft||!picked.length||!!batch||checking||blockedByScope()||!!portableIssue();
    const bulkDisabled=!draft||!picked.length||!!batch||checking;
    if($("sbBulk"))$("sbBulk").disabled=bulkDisabled;
    const footer=$("sbBulkFooter");
    if(!footer)return;
    footer.disabled=bulkDisabled;
    footer.textContent=tr("批量改参数","Edit selected")+" ("+picked.length+")";
  }
  function drawRows() {
    const list=$("sbList");
    const source=firstVideo(draft?.params);
    list.innerHTML=rows.map((r,i)=>{
      const info=[r.title || tr("分镜 ","Shot ")+(i+1),r.start!==null?tr("起点 ","Start ")+r.start+"s":"",
        r.pass?tr("原片直出","Source excerpt"):r.video===false?tr("无视频","No video"):"",
        r.reframe?cameraLabel(cameraPath(r.reframe)):"",r.pics?tr("参考图 ","Pictures ")+r.pics.join(","):"",r.first?tr("首帧图 ","First picture ")+r.first+" · MPS":"",r.exact?r.exact.frames+" frames · "+r.exact.fps+" fps":"",r.sound||""].filter(Boolean).join(" · ");
      return '<article class="sbShot"><section><div class="sbLine">'+check("sbCheck"+i,r.checked,escapeHtml(info),escapeHtml(info))+
        '<span class="sbStage"></span></div>'+
        (source && r.start!==null && (r.pass || r.video!==false)?
        '<div class="sbLine"><label>'+tr("入点","In")+'<input class="sbIn" type="number" step="any" min="0"></label>'+
        check("sbPass"+i,r.pass,"原片直出","Use original")+button("sbWatch"+i,"预览原片","View source")+'</div>':"")+
        (r.exact?'<div class="sbBundleAnchors sbImportedAnchors"></div>':"")+
        '<textarea rows="3" maxlength="100000" placeholder="'+tr("描述这一镜的动作和画面…","Describe the action in this shot…")+'"></textarea></section>'+
        '<aside><label>'+tr("时长 (秒)","Seconds")+'<input type="number" step="any" min="0" class="sbDuration"></label>'+
        '<label>'+tr("种子","Seed")+'<input type="number" min="-1" max="2147483647" class="sbSeed"></label>'+
        ((draft?.params.mode==="ref2v"||r.frameMedia)&&!r.pass&&!r.exact?'<label>'+tr("帧号=图号","Frame=picture")+'<input class="sbKeys" placeholder="0=1,24=2"></label>':'')+
        (supportsFrame(draft)&&!r.pass&&!r.exact?'<label>'+tr("承接上镜","Continue previous")+'<select class="sbCarry"><option value="">'+tr("默认 / 跟随全局","Default / global")+'</option><option value="auto">'+tr("自动 · 上一镜末帧","Auto · last frame")+'</option><option value="off">'+tr("无衔接","No continuation")+'</option>'+(["t2v","ref2v"].includes(draft?.params.mode)?'<option value="22">22 · 0.92s</option><option value="39">39 · 1.63s</option><option value="56">56 · 2.33s</option>':"")+'</select></label>':'')+
        '<div class="sbLine"><button data-up title="'+tr("上移","Move up")+'">↑</button><button data-copy title="'+tr("复制分镜","Duplicate")+'">＋</button><button data-down title="'+tr("下移","Move down")+'">↓</button>'+
        '<button data-drop title="'+tr("移除分镜","Remove shot")+'">×</button></div></aside></article>';
    }).join("");
    Array.from(list.children).forEach((article,i)=>{
      const r=rows[i], field=q=>article.querySelector(q);
      if(field(".sbKeys")){
        field(".sbKeys").value=r.keys||"";
        field(".sbKeys").oninput=e=>{r.keys=e.target.value.trim();};
      }
      if(field(".sbCarry")){
        field(".sbCarry").value=r.carry||"";
        field(".sbCarry").onchange=e=>{
          const value=e.target.value;
          r.carry=value==="auto"||value==="off"?value:Number(value)||0;
          if(r.checked&&hasCarry(r.carry)&&rows.find(x=>x.checked)===r){
            r.carry="off";field(".sbCarry").value="off";
            message(tr("首个已选镜头没有上一镜，已设为无衔接","First selected shot has no predecessor; continuation cleared."));return;
          }
          updateCount();
        };
      }
      field(".sbStage").textContent=r.note || "";
      if(r.exact){
        const host=field(".sbImportedAnchors");
        for(const k of r.anchorFrames||[]){
          if(!(/^[a-f0-9]{32}\.png$/.test(k.path)))continue;
          const figure=document.createElement("figure"),img=document.createElement("img"),caption=document.createElement("figcaption");
          img.src=API+"/api/asset/"+encodeURIComponent(k.path);img.alt=tr("关键帧 ","Anchor ")+k.frame;
          caption.textContent="#"+k.frame;figure.append(img,caption);host.append(figure);
        }
      }
      const start=field(".sbIn");
      if (start) {
        start.value=r.start;
        start.oninput=()=>{r.start=start.value===""?NaN:Number(start.value);};
        $("sbPass"+i).onchange=e=>{r.pass=e.target.checked;drawRows();};
        $("sbWatch"+i).onclick=()=>{if (Number.isFinite(r.start)) showRange(r,r.source||source);};
      }
      const area=field("textarea");
      area.value=r.prompt; area.disabled=r.pass;
      area.oninput=e=>r.prompt=e.target.value;
      field("input[type=checkbox]").onchange=e=>{r.checked=e.target.checked; updateCount();};
      for (const [key,cls] of [["duration",".sbDuration"],["seed",".sbSeed"]]) {
        const input=field(cls);input.value=r[key];input.placeholder=tr("跟随工作台","Use current");
        input.readOnly=key==="duration"&&!!r.exact;
        input.oninput=e=>{r[key]=e.target.value;updateCount();};
      }
      const move=delta=>{rows.splice(i,1); rows.splice(i+delta,0,r); drawRows();};
      field("[data-up]").disabled=!i;
      field("[data-down]").disabled=i===rows.length-1;
      field("[data-up]").onclick=()=>move(-1); field("[data-down]").onclick=()=>move(1);
      field("[data-drop]").onclick=()=>{rows.splice(i,1); if (!rows.length) rows.push(shot());if(r.exact&&!hasPortable())edit();else drawRows();};
      field("[data-copy]").onclick=()=>{rows.splice(i+1,0,{...r,title:"",note:""});drawRows();};
    });
    $("sbList").inert=$("sbTools").inert=!!batch;
    if (batch) drawBatch(); else updateCount();
  }
  async function submit(body) {
    if (!state.serviceReady) fail("本机服务未就绪","Local renderer is offline");
    const response=await videoCloud.submit(body);
    if (!response.job_id) throw Error(response.error || tr("提交失败","Submit failed"));
    state.currentJob=response.job_id;
    state.activeJobs.push(response.job_id);
    addGenPlaceholder(response.job_id,body.params.prompt);
    startJobPolling(); syncGenerateButton();
    return response.job_id;
  }
  async function run() {
    if (batch||blockedByScope()) return;
    const issue=portableIssue();if(issue)throw Error(issue);
    if(window.videoPresetPreview?.pending?.())throw Error(window.videoPresetPreview.reason());
    const chosen=rows.filter(r=>r.checked);
    if (!chosen.length) return;
    const base=videoDraft(true);
    if(hasSelectedPortable()&&portableDifference()){
      const scope=JSON.stringify(videoCloud.storyboardScope()),snapshot=JSON.stringify(base),selected=JSON.stringify(chosen.map(r=>({...r}))),join=merge;
      const converted=await approveConversion(conversionChoices(chosen,base));
      if(!converted){message(tr("已取消转换，未提交任务","Conversion cancelled. Nothing submitted."));return;}
      if(!dialog.open||tab!=="shots"||batch||JSON.stringify(videoCloud.storyboardScope())!==scope||
         JSON.stringify(videoDraft(true))!==snapshot||JSON.stringify(rows.filter(r=>r.checked))!==selected||join!==merge)
        fail("核对期间模型、节点或分镜已改变，请重新核对。","Model, node or shots changed during review. Review again.");
      const entries=converted.entries.map((x,index)=>({...x.entry,index}));
      const owners=converted.entries.map(x=>chosen[x.owner]);
      return reviewEntries(entries,chosen,join,false,owners);
    }
    const jobs=chosen.map((r,i)=>{
      try {
        const job=plan(r,base,vary?i:0);
        if(hasCarry(job.carry)&&!i)fail("首个已选镜头没有上一镜，请选择无衔接","The first selected shot has no predecessor; choose no continuation");
        if(tail(job.carry) && i && Math.round(24*Number(chosen[i-1].duration||base.params.seconds))<=job.carry)
          fail("请先勾选足够长的上一镜，或缩短衔接帧数","Select a longer preceding shot or reduce overlap");
        if ((job.carry==="auto"||relay&&!job.carry) && i && job.params.refs?.images.length>=9 && !job.pass)
          fail("接上镜尾帧需要留一个参考图位置","Reserve an image slot for the previous frame");
        return job;
      } catch(e) {throw Error("#"+(rows.indexOf(r)+1)+" · "+e.message);}
    });
    const ranges=jobs.filter(j=>j.source && (j.slice || j.params.mode==="viggle"));
    if (ranges.length) {
      const view=$("sbTools"),shots=$("sbList");
      view.inert=shots.inert=true;
      let seconds;
      try {({seconds}=await post({op:"probe",path:ranges[0].source}));}
      finally {view.inert=shots.inert=false;}
      if (!view.isConnected) return;
      if (ranges.some(j=>(j.slice?j.range.end:j.params.swap_end)>seconds+.045))
        fail("分镜超出原片时长，请调整起止时间","A shot extends beyond the source. Check in/out times.");
      if (!dialog.open || tab!=="shots") return;
    }
    cameraStop();
    const entries=jobs.map((j,i)=>({...j,index:rows.indexOf(chosen[i]),title:chosen[i].title||tr("分镜 ","Shot ")+(rows.indexOf(chosen[i])+1),carry:j.carry||0}));
    message(tr("核对全部分镜、素材及计算资源…","Reviewing all shots, references and compute…"));
    return reviewEntries(entries,chosen,merge,relay&&!entries.some(e=>e.exact));
  }
  async function queueLong(body){
    if(batch||checking||unresolved)fail("已有分镜批次正在运行或核对","A batch is running or under review");
    checking=true;
    try{
      const entry={model:body.model,params:body.params,index:0,title:tr("长镜头","Long shot"),
        source:firstVideo(body.params)||null,carry:"off",slice:false,pass:false,sound:""};
      const id=await reviewEntries([entry],null,false,false);
      if(id)toast(tr("长镜头已排队，可在分镜工作台查看进度","Queued. See Storyboard for progress."),"success");
      return id;
    }finally{checking=false}
  }
  // The user's initial click authorizes only the displayed local setup.
  // Keep the hand-edited list independent. No plan text can specify a model,
  // a provider, a path, passthrough, paid work, or license approval.
  function directorSetup(){
    if(batch||checking||unresolved||state.catalogLoading||state.submitting)
      fail("请等待当前任务核对或分镜完成","Wait for the active review or storyboard");
    if(window.videoPresetPreview?.pending?.())throw Error(window.videoPresetPreview.reason());
    const base=videoDraft(true);
    if(!base.model)fail("请先选择可用的视频模型","Select an available video model.");
    const scope=videoCloud.storyboardScope();
    if(!scope)fail("分镜生成需要本机或已验证的固定节点","Choose local compute or a verified fixed node for storyboards.");
    return {base,scope,selection:videoCloud.selectionKey?.()};
  }
  function beginDirection(click,series=false){
    const setup=directorSetup(),key=JSON.stringify(setup);
    const {base,scope}=setup;
    const local=scope.provider==="local"&&click?.isTrusted===true&&click.currentTarget===$("dirAuto");
    let used=false;
    const ready=()=>(series||!used)&&JSON.stringify(directorSetup())===key;
    const canContinue=supportsFrame(base)&&!base.params.guides?.some(g=>g.frame===0)&&
      (base.params.refs?.images?.length||0)<(base.params.vace_mode?3:9);
    const p=base.params;
    const canTail=canContinue&&scope.provider==="local"&&["t2v","ref2v"].includes(p.mode)&&
      p.sampler_name==="euler"&&!p.mute&&!p.soundtrack&&!p.guides?.length&&!p.control&&!p.refine&&!p.longform&&
      p.local_render!=="mps"&&!p.reuse&&!p.save_steps&&!p.dials?.length&&!(p.cfg>1)&&!p.lora_mount&&!p.guidance_mode&&
      p.width*p.height<=1344*768&&!/pika|hyperflow|remix/i.test(base.model+" "+(p.lora_name||""));
    return {base,canContinue,canTail,async render(md,onAdmit,film){
      if(!ready())fail("导演编排期间工作台有变化，未提交。","Studio settings changed during planning. Nothing submitted.");
      used=true;
      const data=parse(md);
      if(data.warnings.length||data.rows.some(r=>r.pass||r.pics||r.first||r.keys||r.seed!==""||r.aspect||r.sound||!r.duration))
        fail("自动分镜包含不支持的参数。","Unexpected parameters in the automatic storyboard.");
      const chosen=data.rows;
      const entries=chosen.map((r,i)=>({...plan(r,base,i),index:i,title:r.title,carry:r.carry||0}));
      if(film?.shots?.length===entries.length){
        entries.forEach((e,i)=>{
          directorPlan.matchReturn(e,film.shots,i,canContinue);
          if(canTail)directorPlan.nativeTake(e,film.shots[i],film.continuity);
          directorGeneration.prepareWindows(e,film.shots[i]);
        });
      }
      const ranges=entries.filter(e=>e.source&&(e.slice||e.params.mode==="viggle"));
      checking=true;syncImport();
      try{
        if(ranges.length){
          const {seconds}=await post({op:"probe",path:ranges[0].source});
          if(ranges.some(j=>(j.slice?j.range.end:j.params.swap_end)>seconds+.045))
            fail("原片不足以覆盖目标时长。","The source does not cover the target duration.");
        }
        const unchanged=()=>!batch&&!unresolved&&!state.submitting&&!state.catalogLoading&&!window.videoPresetPreview?.pending?.()&&
          JSON.stringify({base:videoDraft(true),scope:videoCloud.storyboardScope(),selection:videoCloud.selectionKey?.()})===key;
        if(!unchanged())fail("模型或节点已改变，未提交。","Model or node changed. Nothing submitted.");
        return await reviewEntries(entries,chosen,true,false,null,{local,unchanged,onAdmit});
      }finally{checking=false;syncImport()}
    }};
  }
  async function reviewEntries(entries,chosen,join,chain,owners=null,director=null){
    const request=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
    const report=await videoCloud.prepareStoryboard({op:"prepare",request,shots:entries,merge:join,relay:chain});
    if(report.batch){viewingBatch=true;++batchRevision;applyBatch(report.batch);if(tab==="shots"&&dialog.open)drawBatch();return;}
    const authorized=director?.local&&report.cloud==null&&report.paid_count===0&&
      report.count===entries.length&&report.shots.length>0&&
      report.shots.every(s=>!s.needs_license&&!s.pass_through&&!s.uploads?.length&&!s.download)&&
      videoCloud.storyboardScope()?.provider==="local";
    const approvals=authorized?[]:await approveBatch(report);
    if(director&&approvals!==null){
      let unchanged=false;
      try{unchanged=director.unchanged()}finally{
        if(!unchanged)await batchPost({op:"discard",ticket:report.ticket});
      }
      if(!unchanged)fail("工作台已变化，已取消本次生成。","Setup changed. This render was cancelled.");
    }
    if(approvals===null){
      await batchPost({op:"discard",ticket:report.ticket});message(tr("已取消，未提交任务","Cancelled. Nothing submitted."));return;
    }
    if(director?.onAdmit){
      try{
        await director.onAdmit(request);
        if(!director.unchanged())fail("工作台已变化，未提交","Studio configuration changed.");
      }catch(e){
        await batchPost({op:"discard",ticket:report.ticket});throw e;
      }
    }
    // A failed review/transport must not uncheck unrelated later drafts.
    boardRows=chosen?{id:request,chosen,owners}:null;
    let submitted;
    try{
      const scope=typeof videoCloud.storyboardScope==="function"?(entries.every(x=>x.pass)?{provider:"local"}:videoCloud.storyboardScope()):undefined;
      ({batch:submitted}=await batchPost({op:"confirm",ticket:report.ticket,...(approvals.length?{licenses:approvals}:{}),...(scope!==undefined?{scope}:{})}));
      if(!submitted?.id||submitted.id!==request)throw Error("Missing exact batch receipt");
    }catch(e){
      // Even an error response may arrive after admission. Reconcile the
      // exact original ticket; the backend can only look up or abandon an
      // unsubmitted review, never submit compute.
      unresolved={id:request,ticket:report.ticket,error:e.message};++batchRevision;
      syncImport();clearTimeout(batchTimer);batchTimer=setTimeout(recoverBatch,1000);
      throw Error(tr("提交回执未确认，正在查询原批次。不会重复提交。","Submission receipt uncertain. Checking the exact batch; nothing is resubmitted."));
    }
    window.videoModelStudio?.afterSubmit?.();
    viewingBatch=true;
    ++batchRevision;applyBatch(submitted);
    if(tab==="shots"&&dialog.open)drawBatch();
    return submitted.id;
  }
  function approveBatch(plan){
    const review=document.createElement("dialog");review.id="sbBatchReview";review.setAttribute("aria-labelledby","sbBatchReviewTitle");
    const paid=plan.paid_count>0, c=plan.cloud;
    review.innerHTML='<header><h2 id="sbBatchReviewTitle"></h2><button id="sbBatchNo" type="button">×</button></header>'+
      '<div id="sbBatchScroll"><p id="sbBatchScope"></p><p id="sbBatchCost"></p><p id="sbBatchNotice"></p><div id="sbBatchReviewRows"></div></div>'+
      '<footer><button id="sbBatchCancel" type="button"></button><button id="sbBatchYes" class="sbPrimary" type="button"></button></footer>';
    review.querySelector("#sbBatchReviewTitle").textContent=paid?tr("确认云端批量生成","Confirm cloud storyboard batch"):tr("确认批量生成","Confirm storyboard batch");
    review.querySelector("#sbBatchScope").textContent=tr("按顺序排队：","Queue in order: ")+plan.count+tr(" 镜"," shots")+
      (paid?" · "+c.provider+" · "+c.gpu+" #"+c.index+" · "+plan.target:" · Mac");
    review.querySelector("#sbBatchCost").textContent=paid?
      tr("付费任务 ","Paid jobs ")+plan.paid_count+" · "+tr("单段时限 ","Timeout/job ")+c.minutes+" min · "+
      tr("合计任务时限 ","Total render timeout ")+plan.timeout_minutes+" min · "+
      (plan.estimate==null?tr("费用未知","Rate unknown"):"USD $"+plan.estimate.toFixed(2)+tr(" 按时限估算"," timeout estimate"))+
      " · "+tr("模型全集最多约 ","Distinct model weights ~")+plan.download_gb+" GB · "+tr("若无缓存累计最多 ","Up to ")+(plan.max_download_gb??plan.download_gb)+" GB "+tr("（独立模型缓存"+(c.cache?"开":"关")+"）",c.cache?"(cache enabled)":"(cache disabled)"):
      tr("全部本机执行，不上传云端，不使用付费算力。","Local only; no cloud uploads or paid compute.");
    review.querySelector("#sbBatchNotice").textContent=tr("仅本次冻结的分镜及所列素材；失败或取消即停止剩余镜头。","Only these frozen shots and listed references; any failure or cancellation stops remaining shots.")+
      (plan.continuation?tr(" 已确认上一镜成功后生成的尾帧或指定衔接片段可用于下一镜。"," Approval includes generated prior-shot frames/tail segments for the next shot. "):"")+
      (paid?tr(" 节点租赁持续计费，等待及安装/下载可能增加实际费用；不自动换节点或扩展范围。"," Node rental continues while waiting; setup/download can add cost. No automatic node changes or expanded scope. "):"");
    if(plan.shots.some(shot=>shot.silent&&shot.requested_audio)){
      review.querySelector("#sbBatchNotice").textContent+=tr(" 分镜要求生成声音，但选定的无声模型不生成音轨。继续将导出无声视频。"," The board requests audio. This model is silent. Continuing will export video without audio.");
    }
    const licenseBoxes=new Map();
    if(plan.executions>plan.count)review.querySelector("#sbBatchScope").textContent+=tr(" · 自动拆为 "+plan.executions+" 段，按镜头合并"," · "+plan.executions+" segments, joined per shot");
    for(const shot of plan.shots){
      const card=document.createElement("article"),heading=document.createElement("h3"),meta=document.createElement("p"),prompt=document.createElement("pre"),assets=document.createElement("p");
      heading.textContent=(shot.index+1)+". "+shot.title+(shot.pieces>1?" · "+shot.piece+"/"+shot.pieces:"");
      meta.textContent=[shot.model,Number(shot.seconds?.toFixed?.(3))+" s",shot.seed!=null?"Seed "+shot.seed:"",shot.canvas?.join(" × "),shot.steps?shot.steps+tr(" 步"," steps"):"",shot.sampler,shot.windows>1?shot.windows+tr(" 窗"," windows"):"",shot.quality,shot.source_range?shot.source_range.start+"–"+shot.source_range.end+" s":"",shot.render_seconds?tr("实际采样后裁剪 · ","Sample then trim · ")+shot.render_seconds+" s":"",shot.continuation?(shot.continuation==="auto_frame"?tr("自动末帧","Auto last frame"):shot.continuation==="tail"?tr("固定尾段","Fixed tail"):tr("上一镜末帧","Previous last frame"))+(shot.predecessor_index!=null?" #"+(shot.predecessor_index+1):"")+(tail(shot.carry)?" · "+shot.carry+" frames":"")+(shot.continuation==="auto_frame"&&shot.result_mode==="i2v"?tr(" · 首帧生视频"," · First frame"):""):""].filter(Boolean).join(" · ");
      prompt.textContent=shot.prompt||tr("原片直出","Source excerpt");
      assets.textContent=tr("已冻结素材：","Frozen references: ")+(shot.assets?.join(", ")||"—");
      if(shot.exact){
        meta.textContent+=" · "+shot.exact.frames+" frames / "+shot.exact.fps+" fps";
        if(shot.exact.output)meta.textContent+=" · "+tr("成片 ","Export ")+shot.exact.output.join("×")+
          (shot.exact.trim_head?tr(" · 去掉共享首帧"," · trim shared first frame"):"");
      }
      if(shot.guides?.length)meta.textContent+=tr(" · 指定帧 "," · Guide frames ")+shot.guides.join(", ");
      if(shot.acting)meta.textContent+=tr(" · 本机抽帧检查表演"," · Local performance sampling");
      if(shot.reframe)meta.textContent+=" · "+cameraLabel(shot.reframe)+tr(" · 原片也保留"," · original retained");
      if(shot.silent)meta.textContent+=tr(" · 此模型仅输出无声视频"," · Silent video only");
      if(shot.negative)prompt.textContent+=tr("\n负面提示词 · ","\nNegative prompt · ")+shot.negative;
      card.append(heading,meta,prompt,assets);
      if(shot.needs_license&&!licenseBoxes.has(shot.index)){
        const label=document.createElement("label"),box=document.createElement("input");box.type="checkbox";
        licenseBoxes.set(shot.index,box);
        label.append(box,tr(" 已核对本镜及全部分段的模型许可、用途和适用地区"," I confirm the model licence, purpose and eligible locations for this shot and all its segments"));
        card.append(label);
        label.className="sbShotLicense";
      }
      if(shot.uploads?.length||shot.notes?.length){
        const detail=document.createElement("details"),label=document.createElement("summary"),info=document.createElement("p");
        label.textContent=tr("上传范围与模型说明","Uploads and model notes");
        info.textContent=[...(shot.uploads||[]),...(shot.notes||[])].join(" · ");detail.append(label,info);card.append(detail);
      }
      review.querySelector("#sbBatchReviewRows").append(card);
    }
    // One acknowledgement per original shot, even if the sampler split it.
    // Everything lives in this dialog and starts unchecked on every review.
    const submit=review.querySelector("#sbBatchYes");
    const boxes=[...licenseBoxes.values()];
    let all,count;
    function syncLicenses(){
      const checked=boxes.filter(box=>box.checked).length;
      submit.disabled=checked!==boxes.length;
      if(!all)return;
      all.checked=checked===boxes.length;
      all.indeterminate=checked>0&&!all.checked;
      count.textContent=tr("已核对 "+checked+" / "+boxes.length+" 镜",checked+" / "+boxes.length+" reviewed");
    }
    if(boxes.length>1){
      const label=document.createElement("label");
      label.id="sbBatchLicenses";
      label.innerHTML='<input id="sbBatchLicenseAll" type="checkbox"><span><strong></strong><small></small></span>'+
        '<span id="sbBatchLicenseCount" role="status"></span>';
      all=label.querySelector("input");
      count=label.querySelector("#sbBatchLicenseCount");
      label.querySelector("strong").textContent=tr("已核对本批全部镜头","I have reviewed all shots in this batch");
      label.querySelector("small").textContent=tr("包括各镜及其分段的模型许可、用途和适用地区","Covers model licences, purpose and eligible locations for each shot and its segments.");
      all.onchange=()=>{
        for(const box of boxes)box.checked=all.checked;
        syncLicenses();
      };
      review.querySelector("footer").prepend(label);
    }
    for(const box of boxes)box.onchange=syncLicenses;
    syncLicenses();
    review.querySelector("#sbBatchCancel").textContent=tr("取消","Cancel");
    submit.textContent=paid?tr("同意上传并使用付费算力（全部 "+plan.count+" 镜）","Upload and use paid compute (all "+plan.count+" shots)"):tr("加入队列（全部 "+plan.count+" 镜）","Queue all "+plan.count+" shots");
    document.body.append(review);
    return new Promise(resolve=>{
      let accepted=null;
      review.onclose=()=>{review.remove();resolve(accepted)};
      review.querySelector("#sbBatchNo").onclick=review.querySelector("#sbBatchCancel").onclick=()=>review.close("no");
      submit.onclick=()=>{
        syncLicenses();
        if(submit.disabled)return;
        accepted=[...licenseBoxes.keys()];
        review.close("yes");
      };
      review.showModal();review.querySelector("#sbBatchCancel").focus();
    });
  }
  function drawBatch(){
    if(tab!=="shots"||!$("sbList"))return;
    const item=batch||lastBatch;if(!item)return;
    viewingBatch=true;
    syncImport();
    $("sbTools").inert=false;$("sbList").inert=false;
    $("sbTools").replaceChildren();
    const header=document.createElement("p");
    header.textContent=(live(item)?tr("当前批次 · 已一次提交 ","Current batch · Submitted together: "):tr("上次批次 · ","Last batch · "))+item.count+
      (live(item)?tr(" 镜 · 后端独立排队，可关闭分镜窗口。"," shots. The backend queue runs with this window closed."):tr(" 镜 · 仅查看记录，不会自动重投。"," shots. Record only; nothing is resubmitted."))+" · "+item.provider;
    $("sbTools").append(header);
    if(live(item)&&item.owner_local===false){
      const note=document.createElement("p");
      note.textContent=tr("此批次由另一工作台窗口执行。任务仍按原队列运行，实时采样请查看原窗口；本窗口仍可查看批量状态。","This batch is running in another Stargate window. The original queue continues; view live sampling in that window. Batch status remains available here.");
      $("sbTools").append(note);
    }
    const scroll=$("sbList").scrollTop;
    const focused=document.activeElement?.id;
    $("sbList").replaceChildren();
    const labels={queued:["排队中","Queued"],preparing:["准备素材","Preparing"],running:["生成中","Generating"],done:["完成","Done"],error:["失败","Failed"],blocked:["后续已阻止","Blocked"],stopped:["已停止","Stopped"],interrupted:["中断，未重投","Interrupted; not replayed"]};
    for(const shot of item.shots){
      const card=document.createElement("article");card.className="sbBatchRow";
      const title=document.createElement("strong"),status=document.createElement("span"),bar=document.createElement("progress");
      title.textContent=(shot.index+1)+". "+shot.title+(shot.segments>1?" · "+(shot.segment||0)+"/"+shot.segments:"");
      status.textContent=tr(...(labels[shot.status]||[shot.status,shot.status]))+(shot.message?" · "+shot.message:"")+(shot.continuation_info?(" · "+tr("实际末帧","Actual last frame")+(shot.continuation_info.frame_index!=null?" #"+shot.continuation_info.frame_index+tr("（从0计）"," (0-based)")+(shot.continuation_info.count_basis==="container"?tr(" · 容器帧数"," · container count"):""):"")+(shot.continuation_info.fps?" · "+shot.continuation_info.fps+" fps":"")):"");
      if(shot.acting)status.textContent+=" · "+shot.acting;
      if(shot.status==="running"&&shot.job_local!==true)status.textContent+=" · "+tr("其他工作台 · 实时采样未连接","Other window · live sampling not connected");
      bar.max=100;
      if(shot.status==="running"&&shot.job_local!==true)bar.removeAttribute("value");
      else bar.value=shot.progress||0;
      bar.setAttribute("aria-label",status.textContent);
      card.append(title,status,bar);
      if(shot.output){const view=document.createElement("button");view.textContent=tr("预览","Preview");view.onclick=()=>preview(shot.output);card.append(view)}
      $("sbList").append(card);
    }
    if(live(item)&&item.owner_local!==false){
      $("sbActions").innerHTML=button("sbPause","停止后续分镜","Stop after current shot")+button("sbCancelBatch","取消当前及后续","Cancel current & remaining");
      $("sbPause").disabled=item.status==="stopping";
      $("sbPause").onclick=safe(async()=>{await batchPost({op:"stop",id:item.id,mode:"after"});message(tr("本镜结束后停止","Stopping after current shot"));$("sbPause").disabled=true});
      $("sbCancelBatch").onclick=safe(async()=>{if(!confirm(tr("取消正在执行的任务并停止全部后续分镜？","Cancel the current render and stop all remaining shots?")))return;
        await batchPost({op:"stop",id:item.id,mode:"now"});message(tr("取消中…","Cancelling…"))});
    }else if(live(item)){
      $("sbActions").textContent=tr("此批次由原工作台管理。","This batch is controlled by its original workbench.");
    }else{
      $("sbActions").innerHTML=button("sbBatchBack","返回分镜编辑","Back to editing",true);
      $("sbBatchBack").onclick=()=>edit();
    }
    $("sbList").scrollTop=scroll;
    if(focused&&["sbPause","sbCancelBatch","sbBatchBack"].includes(focused)&&$(focused)&&!$(focused).disabled)$(focused).focus({preventScroll:true});
    message(tr("完成 ","Completed ")+item.shots.filter(s=>s.status==="done").length+" / "+item.count+(item.message?" · "+item.message:""),item.status==="error"||item.status==="interrupted");
  }
  function applyBatch(item){
    const old=batch;
    if(!item){
      const hadView=viewingBatch;
      batch=null;lastBatch=null;viewingBatch=false;board.dataset.count="";clearTimeout(batchTimer);
      if(hadView&&tab==="shots"&&dialog.open)edit();else syncImport();
      return;
    }
    const changed=JSON.stringify(lastBatch)!==JSON.stringify(item);
    batch=live(item)?item:null;lastBatch=item;
    board.dataset.count=batch?String(item.shots.filter(s=>s.status!=="done").length):"";
    window.dispatchEvent(new Event("storyboardbatchchange"));
    for(const shot of item.shots){
      if(shot.job&&shot.job_local===true&&["running","preparing"].includes(shot.status)&&!state.activeJobs.includes(shot.job)){
        state.activeJobs.push(shot.job);addGenPlaceholder(shot.job,shot.title);startJobPolling();syncGenerateButton();
      }
    }
    if(changed&&tab==="shots"&&dialog.open&&(batch||viewingBatch))drawBatch();else syncImport();
    clearTimeout(batchTimer);
    if(batch){batchTimer=setTimeout(recoverBatch,1800)}
    else if(old||boardRows?.id===item.id){
      const own=old?.owner_local===true||boardRows?.id===item.id;
      if(boardRows?.id===item.id){
        if(boardRows.owners){
          for(const row of new Set(boardRows.owners)){
            const indices=boardRows.owners.flatMap((owner,index)=>owner===row?[index]:[]);
            if(rows.includes(row)&&indices.every(index=>item.shots.some(shot=>shot.index===index&&shot.status==="done")))row.checked=false;
          }
        }else for(const shot of item.shots)if(shot.status==="done"&&boardRows.chosen.includes(rows[shot.index]))rows[shot.index].checked=false;
        boardRows=null;
      }
      const outcome=tr("完成 ","Completed ")+item.shots.filter(s=>s.status==="done").length+" / "+item.count;
      // A foreign batch may finish while this user is editing another
      // movie. Refresh the gallery without forcing a historical preview.
      if(item.output&&own)preview(item.output);
      loadHistory();toast(outcome,item.status==="error"?"error":"success");
    }
  }
  async function recoverBatch(){
    if(pollingBatch)return;pollingBatch=true;
    const revision=batchRevision,requested=unresolved?.id||batch?.id||null,selection=JSON.stringify(scopeRequest());
    try{
      if(unresolved){
        const pending=unresolved,answer=await batchPost({op:"receipt",id:pending.id,ticket:pending.ticket});
        if(revision!==batchRevision||unresolved!==pending)return;
        if(answer.batch?.id===pending.id){
          unresolved=null;++batchRevision;window.videoModelStudio?.afterSubmit?.();viewingBatch=true;applyBatch(answer.batch);
        }else if(answer.not_submitted===true){
          unresolved=null;++batchRevision;boardRows=null;
          message(tr("已核实原批次未提交；未产生新任务。","Confirmed the original batch was not submitted; no new jobs.")+" "+(pending.error||""),true);
        }
        syncImport();return;
      }
      const response=await batchPost(scopeRequest(requested));
      if(revision!==batchRevision||selection!==JSON.stringify(scopeRequest()))return;
      if(response&&"batch" in response){
        if("other_batches" in response){
          foreignBatches=response.other_batches||[];scopeConflict=response.conflict||"";
          const item=response.batch;
          if(unresolved&&item?.id===unresolved.id){
            unresolved=null;window.videoModelStudio?.afterSubmit?.();viewingBatch=true;applyBatch(item);
          }else if(!unresolved){
            // An exact live pointer survives a late empty/unrelated reply.
            // Never unlock it based on another node's completion.
            if(!batch&&!item&&response.history_batch){
              // Explicit history remains available after reopening a new
              // session; never render it automatically over the new draft.
              lastBatch=response.history_batch;syncImport();
            }else if(!batch||item?.id===batch.id)applyBatch(item);
          }
        }else applyBatch(response.batch); // old fixture/client compatibility
        syncImport();
      }
    }catch(e){if(batch||unresolved){message(tr("暂时无法读取原批量状态，后台队列未重投","Exact batch status unavailable; nothing resubmitted."),true)}}
    finally{
      pollingBatch=false;clearTimeout(batchTimer);batchTimer=0;
      if(batch||unresolved||foreignBatches.length||scopeConflict||dialog.open&&tab==="shots")batchTimer=setTimeout(recoverBatch,1800);
    }
  }
  window.addEventListener("computechange",()=>{scopeConflict="";syncImport();recoverBatch()});
  window.addEventListener("catalogchange",()=>{if(dialog.open&&tab==="shots"&&!batch&&!checking&&!viewingBatch)edit()});
  async function loadText(text) {
    if(batch || checking) fail("请等待当前分镜结束","Wait for the active storyboard");
    const data=parse(text);
    if(rows.some(r=>r.prompt.trim()) && !confirm(tr("替换当前分镜列表？","Replace current shots?"))) return false;
    rows=bindFrames(data);portablePreset=null; result=""; relay=false; vary=false;
    warning=[data.sharedContext?tr("公共说明已加入每个生成分镜，不另作为镜头排队。","Shared context is included in each generated shot, not queued separately."):"",data.warnings.length?tr("未支持的指令 · ","Unsupported · ")+data.warnings.join(", "):""].filter(Boolean).join(" ");
    viewingBatch=false;
    await open("shots");
    return true;
  }
  function configure({on,join,chain}) {
    if(batch || checking || !dialog.open || tab!=="shots") fail("请先打开分镜","Open the storyboard first");
    if(chain===true&&hasPortable())fail("独立关键帧分镜不允许全局接尾跨镜","Portable anchored shots do not allow global chaining across cuts");
    if(on!==undefined){
      if(!Array.isArray(on)||!on.every(i=>Number.isInteger(i)&&i>=1&&i<=rows.length))
        fail("无效的分镜编号","Invalid shot number");
      rows.forEach((r,i)=>r.checked=on.includes(i+1));
    }
    if(typeof join==="boolean") merge=join;
    if(typeof chain==="boolean")relay=chain;
    edit();
  }
  function status(){
    return {open:dialog.open&&tab==="shots",running:!!batch,merge,relay,
      shots:rows.map((r,i)=>({index:i+1,checked:r.checked,seconds:r.duration,note:r.note}))};
  }
  function previewShots(){
    if(!dialog.open||tab!=="shots")fail("请先打开分镜","Open the storyboard first");
    const issue=portableIssue();if(issue)throw Error(issue);
    const base=videoDraft(true);
    if(hasSelectedPortable()&&portableDifference())return conversionChoices(rows.filter(r=>r.checked),base).map(p=>({
      model:base.model,strategy:p.strategy,requires_conversion_review:true,frames:p.total,fps:p.description.fps,original_fps:p.sourceFPS,original_frames:p.originalTotal,changed_fps:p.fpsChanged,
      shots:p.entries.map(s=>({title:s.entry.title,exact:s.entry.exact,anchors:s.keys,omitted:s.dropped}))
    }));
    return rows.filter(r=>r.checked).map((r,i)=>{
      const j=plan(r,base,vary?i:0);
      return {model:j.model,mode:j.params.mode,seconds:j.params.seconds,seed:j.params.seed,
        pass:j.pass,range:j.range,pictures:r.pics,source:j.source,...(j.reframe?{reframe:j.reframe}:{}),...(r.exact?{exact:r.exact,anchor_frames:r.anchorFrames.map(k=>k.frame),model_mode:j.params.ltx25_mode||j.params.vace_mode||j.params.mode}:{})};
    });
  }
  // Picture numbers inside a shot with @pictures are local to the selected subset.
  function reorder(maps,rewrite){
    if(batch||checking)return;
    for(const row of rows){
      let indices=maps;
      if(maps.picture){
        const remap=n=>maps.picture[n-1]||n;
        if(row.first)row.first=remap(row.first);
        if(row.keys&&!row.frameMedia)row.keys=row.keys.replace(/([=＝]\s*)([1-9])(?=\s*[,，、]|\s*$)/g,(_,eq,n)=>eq+remap(+n));
        if(row.pics){
          const selected=[...row.pics].sort((a,b)=>a-b).map(remap);
          row.pics=[...selected].sort((a,b)=>a-b);
          indices={picture:selected.map(n=>row.pics.indexOf(n)+1)};
        }
      }
      if(row.prompt&&!row.exact)row.prompt=rewrite(row.prompt,indices);
    }
  }
  document.addEventListener("drop",async e=>{
    if(document.querySelector("dialog[open]"))return;
    const file=e.dataTransfer?.files?.[0];
    if(!file||!/\.(md|markdown|txt)$/i.test(file.name))return;
    e.preventDefault();e.stopPropagation();
    try{
      if(file.size>1024*1024)fail("分镜文件超过 1 MiB","Storyboard exceeds 1 MiB");
      await loadText(await file.text());
    }catch(err){toast(err.message,"error")}
  },true);
  return {bulkSettings,queueLong,recover:recoverBatch,liveSummary:()=>batch?{remaining:batch.shots.filter(s=>s.status!=="done").length,total:batch.count}:null,assetRefs:()=>[rows,draft],reorder,previewShots,beginDirection,parse, shot, plan, loadText, configure, status, preview, splitPrompt,
    exit(){if(batch||checking) fail("请等待当前分镜结束","Wait for the active storyboard");dialog.close()},
    review(){if(!dialog.open||tab!=="shots"||batch||checking)fail("请先打开分镜","Open the storyboard first");
      $("sbSubmit").click()}};

})();
