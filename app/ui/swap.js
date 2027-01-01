// The swap form keeps its draft and media separate from the other video modes.
const swapStudio = (() => {
  Object.assign(studioEnglish, {
    "多人替换":"Group swap","多人换场景":"Group + scene","外观卡":"Appearance cards","发型":"Hair","发色":"Hair color",
    "上装":"Top","下装":"Bottom","配饰":"Accessories","其他特征":"Details","检测切点":"Detect cuts","重置强度":"Reset strength",
    "加速 LoRA 强度":"Speed LoRA strength","复制分窗模板":"Copy window template","按镜头拆分":"Split by shot",
    "人物按原片首次同框从左到右排列":"Order people left to right at their first appearance together",
    "人物从左到右，最后一张放场景":"People left to right, then a scene",
    "多人换场景需要至少两张人物图和一张场景图":"Add at least two people followed by one scene.",
    "请选择多人替换或手动指令":"Choose a group swap or manual prompt.",
    "请选择 1–9 张参考图":"Select 1–9 pictures.",
    "Viggle 最多 4 张参考图":"Viggle supports up to 4 pictures.",
    "请检查加速 LoRA 强度":"Check speed LoRA strength.",
    "每窗最多 8000 字，整条任务最多 10 万字":"Use up to 8,000 characters per window, 100,000 total.",
    "输入区只写各窗动作，外观卡随缩略图移动，六段式扩写时使用。":"Describe each window’s actions. Appearance cards move with their pictures and apply during six-section expansion.",
    "预览人脸预处理":"Preview face preprocessing",
    "仅处理选段并保留原声，预览存入作品库。未开模糊或裁切时以青色显示蒙版，默认检测人脸。无需人物图，不运行 H3。":"Preview the selected range with source sound in Gallery. Without blur or crop, teal shows the mask (faces by default). No reference image or H3 generation needed.",
    "请先选择源视频":"Choose a source video first.",
    "人脸预处理预览":"Face preprocessing preview",
    "预览已排队，请在作品库查看进度":"Preview queued. Track progress in Gallery.",
    "最近预览":"Last preview","未覆盖片段，点击定位原片":"Missing mask ranges. Click to seek the source.",
    "所有帧均有人脸蒙版":"A face mask was available for every frame.",
    "请稍候，预览仍在提交":"Submitting preview. Please wait.",
    "局部换脸每段最长 15 秒，长视频可使用分镜。":"Face detail is available for up to 15 seconds per shot. Split longer footage in Storyboard.",
    "局部换脸每段最长 15 秒，请缩短选区或分镜生成":"Face detail is limited to 15 seconds. Shorten the range or split it into shots.",
    "请等待源视频载入，或重新选择视频":"Wait for the source video to load or choose it again.",
    "请检查蒙版扩张、羽化及反选参数":"Check expansion and feathering. Use whole pixels.",
    "请检查附加 LoRA 强度":"Check the additional LoRA strength.",
    "提示词超过 8000 字，请缩短或关闭扩写":"The final prompt exceeds 8,000 characters. Shorten it or turn off expansion.",
    "原采样方案不可用，已回退到原生 20 步，请复核":"Previous sampler unavailable. Check the native 20-step fallback.",
    "强度 · 6 为纯深度":"Strength · 6 is depth only",
    "深度白模":"Depth guide",
    "未找到 Depth Anything V2，请在模型路径的加速与换人中指定目录。":"Depth Anything V2 missing. Choose its folder in Model Paths under acceleration and swap.",
    "人脸高清重绘":"Face detail pass","关闭裁切":"No crop","选用自动人脸或固定椭圆，最长 15 秒。放大局部重新生成，按蒙版贴回原片。":"Select an automatic face or a fixed ellipse. Redraws a crop and blends it back. Up to 15 s.",
    "合成羽化（像素）":"Feather (px)","蒙版扩展（像素）":"Expand mask (px)","反转合成蒙版":"Invert composite mask",
    "换人引擎":"Swap engine", "编辑目标":"Edit goal", "单人替换":"Replace person", "只换面部":"Face only",
    "双人替换":"Replace two people", "动作迁移":"Transfer motion", "人物和场景":"Subject & scene",
    "手动指令":"Manual prompt", "原生 Metal":"Native Metal", "开始（秒）":"In (seconds)", "结束（秒）":"Out (seconds)",
    "选段起点":"Trim start","选段终点":"Trim end","定位播放位置":"Seek source video",
    "拖动两端截取，点击画面条定位。":"Drag the ends to trim. Click the strip to seek.",
    "输出":"Output","帧":"frames","个窗口":"windows","单窗口":"Single window","每次衔接 5 帧":"5-frame overlap",
    "暂停选段":"Pause range","调整到有效区间后再生成":"Select a valid range before rendering",
    "设为起点":"Set in", "设为终点":"Set out", "预览选段":"Play range", "整段":"Full clip",
    "采样方案":"Sampler preset", "原生 20 步":"Native 20 steps", "标准 25 步":"Standard 25 steps",
    "窗口长度":"Window length", "来源与声音":"Source and audio", "原声同步":"Source sync",
    "生成新声音":"Generate audio", "静音":"Mute", "仅保留一段原声":"Keep source range",
    "保留起点（秒）":"Keep from (s)", "保留终点（秒）":"Keep to (s)",
    "按选段起点计时。仅指定区间使用原声，其余使用模型生成的声音。":"Relative to the selection. Mix the original track into the generated sound only within this range.",
    "参考图细节":"Reference sizing", "跟随画布":"Match canvas", "最大尺寸":"Maximum size",
    "附加 LoRA":"Additional LoRA",  "强度":"Strength", "随机种子":"Seed",
    "固定椭圆":"Fixed ellipse","中心 X (%)":"Center X (%)","中心 Y (%)":"Center Y (%)",
    "宽度 (%)":"Width (%)","高度 (%)":"Height (%)","在选段预览上点击定位。椭圆不会跟随移动。":"Click the preview to position the ellipse. The mask stays fixed.",
    "请检查椭圆中心点和大小":"Check the ellipse position and size.",
    "换人附加参考":"Extra swap references","附加视频与音频":"More video and audio",
    "附加视频":"Extra videos","参考音频":"Audio references","从参考生成导入":"Import from References",
    "视频和音频分别最多 3 条，请移除多余素材":"Up to 3 more videos and 3 audio tracks. Remove extras first.",
    "每个窗口从头参考这些片段。点击编号插入提示词。参考音频不替换原声。":"Each window references these clips from their start. Click a tag to insert it. Audio references do not replace the source track.",
    "请选择视频或音频":"Select a video or audio file.","请检查提示词中的视频编号":"Check the video numbers in the prompt.",
    "请等待附加参考上传完毕":"Wait for reference uploads to finish.","移除":"Remove",
    "人脸与局部合成":"Faces & local composite", "原脸模糊":"Blur source face", "替换区域":"Composite region",
    "全部画面":"Full frame", "自动人脸":"Auto face mask", "自定蒙版":"Custom mask", "目标人脸":"Face selection",
    "所有人脸":"All faces", "最左侧":"Leftmost", "最右侧":"Rightmost", "最大人脸":"Largest",
    "蒙版大小":"Mask scale", "垂直偏移":"Vertical offset", "图片或视频蒙版":"Image or video mask",
    "已选蒙版":"Mask selected", "源片保持原样，白色区域使用生成画面，黑色保留原片。视频蒙版从第 0 秒开始。":"White uses generated pixels. Black retains the source. Video masks start at 0 s.",
    "按画面位置逐帧检测，人物交叉或遮挡时可能选错。复核后再导出。":"Positions are detected frame by frame. Review occlusions and crossings before export.",
    "扩写为六段式":"Expand into six sections", "查看生成指令":"Preview final prompt", "预设与细节":"Preset & detail",
    "只写补充要求即可。用 || 分隔各窗口的指令。":"Optional details only. Separate window prompts with ||.",
    "每张图对应的关键帧（可选）":"Keyframe per image (optional)", "示例 0, 72":"e.g. 0, 72",
    "按选段从 0 开始，每张图一个帧号，用逗号分隔。":"One frame per image, zero-based from selection, comma-separated.",
    "人物图":"Subject", "场景图":"Scene", "头像":"Face", "服装与全身":"Outfit & body", "补充角度":"Another angle",
    "源视频选择或拖入":"Choose or drop a source video", "已选择源视频":"Source loaded", "选段最长 120 秒，长视频会自动分窗。":"Up to 120 s. Longer selections use linked windows.",
    "Viggle 支持 3.75–41.29 秒，需要本机 MPS 运行环境。":"Viggle requires local MPS and 3.75–41.29 s of footage.",
    "请先选择源视频与参考图":"Select a source video and reference image.", "请按顺序放入参考图，中间不要留空":"Fill reference slots in order without gaps.",
    "请先选择蒙版":"Choose a mask first.", "请检查截取区间":"Check the selected time range.",
    "请检查保留原声区间":"Check the audio range.", "视频过短（至少 0.21 秒）":"Video is too short (minimum 0.21 s).",
    "请使用双人参考图或一张人物图加一张场景图":"Add the second person or scene reference.",
    "请检查提示词中的图片编号":"Check picture numbers in the prompt.", "模型不可用":"Model unavailable",
    "单独参考角度或第二个人物":"Extra angle or second subject", "请选择可用的加速方案":"Choose an available sampler preset.",
    "源视频无法播放":"Cannot play this source.", "请填写有效种子":"Use a valid seed.",
    "替换当前换人草稿，原素材会保留。":"Replace the current swap draft? Original files are kept.",
    "源片另存为素材，以人脸局部合成重新生成，请检查参考图。":"Saved as source media. Check the references before rendering the face composite.",
    "提示词中每个窗口都需要内容":"Enter a prompt for every window.",
    "请检查关键帧数量和位置":"Check the keyframe positions and count.",
    "请选择 1–4 张参考图":"Choose 1–4 reference images."
  });
  const panel=$("vigglePanel");
  panel.querySelector(".vg-tip").remove();
  $("vgSource").querySelector(".vg-src-text").textContent="源视频选择或拖入";
  const type=(id,label,opts)=>'<label>'+label+'<select id="'+id+'">'+opts.map(([k,t])=>'<option value="'+k+'">'+t+'</option>').join("")+'</select></label>';
  const num=(id,label,v,min=0,max=86400,step=.01)=>'<label>'+label+'<input id="'+id+'" type="number" value="'+v+'" min="'+min+'" max="'+max+'" step="'+step+'"></label>';
  const add=(parent,where,html)=>parent.insertAdjacentHTML(where,'<div class="swControls">'+html+'</div>');
  add(panel,"afterbegin",'<div class="swGrid">'+
    type("swEngine","换人引擎",[["metal","原生 Metal"],["viggle","Viggle · MPS"]])+
    type("swGoal","编辑目标",[["replace","单人替换"],["face","只换面部"],["pair","双人替换"],["group","多人替换"],["stage","多人换场景"],["motion","动作迁移"],["scene","人物和场景"],["manual","手动指令"]])+
    '</div><div class="swHint" id="swHint"></div>');
  add($("vgSource"),"afterend",'<div class="swControls" id="swRange" hidden><div id="swStage"><video id="swPreview" preload="metadata" playsinline controls muted></video><div id="swRing" hidden></div></div>'+
    '<div id="swScrub">'+
      '<div id="swStrip" title="拖动两端截取，点击画面条定位。">'+
        '<canvas id="swThumbs" width="896" height="112" aria-hidden="true"></canvas>'+
        '<div id="swBand"><div id="swSegments"></div></div>'+
        '<div id="swCursor" class="swGrip" role="slider" tabindex="0" aria-label="定位播放位置" data-trim="seek"></div>'+
        '<div id="swLeft" class="swGrip" role="slider" tabindex="0" aria-label="选段起点" data-trim="in"></div>'+
        '<div id="swRight" class="swGrip" role="slider" tabindex="0" aria-label="选段终点" data-trim="out"></div></div>'+
      '<div class="swTicks"><span id="swInTime"></span><output id="swClock"></output><span id="swOutTime"></span></div></div>'+
    '<div class="swGrid">'+num("swStart","开始（秒）",0)+num("swEnd","结束（秒）",0)+'</div>'+
    '<div class="swButtons"><button type="button" id="swIn">设为起点</button><button type="button" id="swOut">设为终点</button>'+
    '<button type="button" id="swPlay">预览选段</button><button type="button" id="swAll">整段</button></div><div class="swButtons"><button type="button" id="swDetect">检测切点</button></div><div class="swButtons" id="swCuts"></div><div id="swStatus"><output id="swTiming"></output><span id="swChunks"></span></div></div>');
  add(panel,"beforeend",'<div class="swGrid">'+type("swAudio","来源与声音",[["source","原声同步"],["generate","生成新声音"],["mute","静音"],["part","仅保留一段原声"]])+
    num("swSeed","随机种子",-1,-1,2147483647,1)+'</div>'+
    '<div class="swControls" hidden id="swAudioRange"><div class="swGrid">'+num("swAudioStart","保留起点（秒）",0)+num("swAudioEnd","保留终点（秒）",1)+
    '</div><p class="swHint">按选段起点计时。仅指定区间使用原声，其余使用模型生成的声音。</p></div>'+
    '<div class="swControls" id="swNative"><div class="swGrid">'+type("swPreset","采样方案",[["pika","Pika · Euler · 6"],["lcm","Pika · LCM · 6"],["turbo4","Turbo · 4"],["turbo8","Turbo · 8"],["fusion8","Turbo Fusion · 8"],["20","原生 20 步"],["25","标准 25 步"]])+
    type("swWindow","窗口长度",[73,90,141,192,243,362].map(n=>[n,(n/24).toFixed(2)+" s · "+n+" f"]))+
    '</div><div class="swGrid" id="swWeightRow">'+num("swWeight","加速 LoRA 强度",1,-1,2,.05)+'<button type="button" id="swReset">重置强度</button></div><output id="swModel"></output><div class="swButtons"><button type="button" id="swRemix">Remix Animate v2 + Pika</button><button type="button" id="swBase">H3 · Ref2VA</button></div>'+
    '<details id="swOther"><summary>附加视频与音频</summary><div class="swControls">'+
    '<label>附加视频<input id="swVideos" type="file" accept="video/*" multiple></label><div id="swVideoList"></div>'+
    '<label>参考音频<input id="swAudios" type="file" accept="audio/*" multiple></label><div id="swAudioList"></div>'+
    '<button type="button" id="swImport">从参考生成导入</button><p class="swHint">每个窗口从头参考这些片段。点击编号插入提示词。参考音频不替换原声。</p></div></details>'+
    '<details><summary>预设与细节</summary><div class="swControls">'+type("swRefSize","参考图细节",[["match","跟随画布"],["max","最大尺寸"]])+
    type("swExtra","附加 LoRA",[["","关闭"]])+num("swStrength","强度",1,-3,3,.05)+'</div></details>'+
    '<details id="swFaceOptions"><summary>人脸与局部合成</summary><div class="swControls"><div class="swGrid">'+
    type("swMask","替换区域",[["off","全部画面"],["faces","自动人脸"],["ellipse","固定椭圆"],["file","自定蒙版"]])+
    type("swBlur","原脸模糊",[[0,"关闭"],...[1,2,3,4,5,6].map(n=>[n,n])])+'</div>'+
    '<label class="swCheck"><input id="swDepth" type="checkbox">深度白模</label>'+
    '<small id="swDepthHelp" class="swHint" hidden>未找到 Depth Anything V2，请在模型路径的加速与换人中指定目录。</small>'+
    '<div id="swCropGroup" hidden>'+type("swCrop","人脸高清重绘",[["","关闭裁切"],["384","384 × 384"],["512","512 × 512"],["640","640 × 640"]])+
    '<p class="swHint">选用自动人脸或固定椭圆，最长 15 秒。放大局部重新生成，按蒙版贴回原片。</p></div>'+
    '<div id="swBlend" hidden><div class="swGrid">'+num("swFeather","合成羽化（像素）",0,0,40,1)+num("swGrow","蒙版扩展（像素）",0,0,16,1)+
    '</div><label class="swCheck"><input type="checkbox" id="swInvert">反转合成蒙版</label></div>'+
    '<div id="swEllipse" class="swControls" hidden><div class="swGrid">'+
    num("swX","中心 X (%)",50,0,100,.1)+num("swY","中心 Y (%)",35,0,100,.1)+
    num("swW","宽度 (%)",25,2,150,.1)+num("swH","高度 (%)",40,2,150,.1)+
    '</div><p class="swHint">在选段预览上点击定位。椭圆不会跟随移动。</p></div>'+
    '<div id="swFileGroup" hidden><label>图片或视频蒙版<input type="file" accept="image/*,video/*" id="swFile"></label>'+
    '<output id="swFileName"></output><p class="swHint">源片保持原样，白色区域使用生成画面，黑色保留原片。视频蒙版从第 0 秒开始。</p></div>'+
    '<div class="swControls" id="swFaces" hidden>'+type("swTarget","目标人脸",[["all","所有人脸"],["largest","最大人脸"],["left","最左侧"],["right","最右侧"]])+
    '<div class="swGrid">'+type("swScale","蒙版大小",[1,1.3,1.6,2,2.5].map(n=>[n,n*100+"%"]))+
    type("swRise","垂直偏移",[0,.1,.2,-.1,-.2].map(n=>[n,n*100+"%"]))+'</div>'+
    '<p class="swHint">按画面位置逐帧检测，人物交叉或遮挡时可能选错。复核后再导出。</p></div>'+
    '<button type="button" id="swPreviewFace">预览人脸预处理</button>'+
    '<p class="swHint">仅处理选段并保留原声，预览存入作品库。未开模糊或裁切时以青色显示蒙版，默认检测人脸。无需人物图，不运行 H3。</p>'+
    '<div id="swGaps" aria-live="polite" hidden></div></div></details></div>'+
    '<div class="swControls" id="swViggle" hidden><label>每张图对应的关键帧（可选）<input type="text" id="swPins" placeholder="示例 0, 72"></label>'+
    '<p class="swHint">按选段从 0 开始，每张图一个帧号，用逗号分隔。</p></div>'+
    '<label class="swCheck"><input type="checkbox" id="swExpand" checked>扩写为六段式</label>'+
    '<span class="swHint" id="swAutoHint">只写补充要求即可。用 || 分隔各窗口的指令。</span>'+
    '<details id="swPromptBox"><summary>查看生成指令</summary><pre id="swPrompt"></pre></details>');
  add($("vgRefs"),"afterend",'<details id="swCards" hidden><summary>外观卡</summary><p class="swHint">输入区只写各窗动作，外观卡随缩略图移动，六段式扩写时使用。</p><div id="swLooks"></div></details>');
  add($("swPromptBox"),"beforebegin",'<div id="swPerWindow" hidden><div id="swWindows"></div><div class="swButtons"><button id="swCopy" type="button">复制分窗模板</button><button id="swSplit" type="button">按镜头拆分</button></div></div>');
  $("swWindow").value="141";
  $("swScale").value="1.3";
  const native=()=>$("swEngine").value==="metal";
  const preview=$("swPreview");
  const loaded=()=>state.viggle.refs.filter(Boolean);
  const label=(k)=>document.documentElement.lang==="en" ? studioEnglish[k]||k : k;
  const number=id=>$(id).valueAsNumber;
  const require=(ok,reason)=>{if(!ok) throw Error(label(reason))};
  const videoURL=id=>API+"/api/asset/"+encodeURIComponent(id);
  let maskVersion=0,automaticRange=true;
  let mask=null, prior=null, lastMode="", stopAtOut=false, memo="", ordinary="", lastPreset="";
  let other=[],pending=0;
  const more=kind=>other.filter(item=>item.kind===kind);
  function listOther(){
    for(const kind of ["video","audio"]){
      const isVideo=kind==="video",list=$(isVideo?"swVideoList":"swAudioList");
      list.replaceChildren();
      more(kind).forEach((item,i)=>{
        const row=document.createElement("div"),tag=document.createElement("button"),name=document.createElement("span"),remove=document.createElement("button");
        row.className="swAsset";tag.type=remove.type="button";
        tag.textContent=isVideo?"<Video "+(i+2)+">":"<Audio "+(i+1)+">";
        tag.onclick=()=>insertPrompt(tag.textContent);
        name.setAttribute("translate","no");name.textContent=item.name||item.path;name.title=name.textContent;
        remove.textContent="移除";remove.onclick=()=>{other=other.filter(x=>x!==item);listOther()};
        row.append(tag,name,remove);list.append(row);
      });
    }
    $("swOther").open=other.length>0;
  }
  function addOther(items){
    require(items.length&&items.every(i=>["video","audio"].includes(i.kind)),"请选择视频或音频");
    const combined=[...other,...items].filter((item,i,a)=>a.findIndex(t=>t.path===item.path)===i);
    for(const kind of ["audio","video"])
      require(combined.filter(i=>i.kind===kind).length<=3,"视频和音频分别最多 3 条，请移除多余素材");
    other=combined;listOther();
  }
  for(const kind of ["video","audio"]){
    $(kind==="video"?"swVideos":"swAudios").onchange=async e=>{
      const files=[...e.target.files];e.target.value="";
      if(!files.length)return;
      pending++;
      try{
        require(files.length+more(kind).length<=3,"视频和音频分别最多 3 条，请移除多余素材");
        const items=[];
        for(const f of files)items.push({kind,name:f.name,path:await uploadRefFile(f)});
        addOther(items);
      }catch(err){toast(err.message,"error")}finally{pending--}
    };
  }
  $("swImport").onclick=()=>{
    const refs=state.refAssets;
    try{
      addOther([...refs.videos.filter(x=>x.path!==state.viggle.source?.path).map(x=>({kind:"video",path:x.path,name:x.file?.name})),
        ...refs.audios.map(x=>({kind:"audio",path:x.path,name:x.file?.name}))]);
    }catch(err){toast(err.message,"error")}
  };
  function enter(mode) {
    if (mode===lastMode)return;
    if (lastMode==="viggle" || mode==="viggle") {
      preview.pause();
      const leaving=lastMode==="viggle";
      if (leaving) {
        releaseStrip();
        preview.removeAttribute("src");preview.load();
        memo=$("prompt").value;
        // Restoring a non-swap job selects its saved model directly. Re-enable
        // ordinary choices before that assignment, including FL2VA and Flash.
        if(state.mode===mode)selectModelForMode();
      } else {
        if(prior&&prior===state.viggle.source)preview.src=prior.url;
        ordinary=$("prompt").value;
      }
      $("prompt").value=leaving?ordinary:memo;
      $("charCount").textContent=$("prompt").value.length+" 字";
    }
    lastMode=mode;
  }
  const lookFields=[["hair","发型"],["color","发色"],["top","上装"],["bottom","下装"],["accessories","配饰"],["details","其他特征"]];
  const group=goal=>goal==="group"||goal==="stage";
  let shown=[];
  function appearance(goal){
    const people=loaded().filter((_,i)=>!(goal==="stage"&&i===loaded().length-1||goal==="scene"&&i===1));
    $("swCards").hidden=!people.length||goal==="manual";
    if(shown.length===people.length && shown.every((item,i)=>item===people[i]))return;
    shown=people;
    $("swLooks").replaceChildren(...people.map(item=>{
      const section=document.createElement("details"),title=document.createElement("summary"),grid=document.createElement("div");
      title.textContent="Picture "+(loaded().indexOf(item)+1);
      grid.className="swGrid";
      for(const [key,cn] of lookFields){
        const row=document.createElement("label"),input=document.createElement("input");
        input.type="text";input.maxLength=80;input.value=item.look?.[key]||"";input.dataset.look=key;
        input.oninput=()=>{
          item.look={...item.look,[key]:input.value.replace(/\|+/g," ").trim()};
          if($("swPromptBox").open)$("swPrompt").textContent=prompt();
        };
        row.append(cn,input);grid.append(row);
      }
      section.append(title,grid);return section;
    }));
  }
  function expanded(text) {
    const goal=$("swGoal").value, count=loaded().length;
    if (goal==="manual" || !$("swExpand").checked || /^(?:subject_definitions|summary)\b/im.test(text))return text;
    const pair=goal==="pair", scene=goal==="scene", motion=goal==="motion", face=goal==="face";
    const pic=n=>"<Picture "+n+">";
    const detail=count>=2&&!scene&&!face&&!pair;
    let subject=pair ? (count>=4
      ? "<Subject 1> takes face and hair from <Picture 1> and clothing from <Picture 2>. <Subject 2> takes face and hair from <Picture 3> and clothing from <Picture 4>."
      : "<Subject 1> is the person in <Picture 1>. <Subject 2> is the person in <Picture 2>."+ (count===3?" <Picture 3> provides additional detail for <Subject 2>.":""))
      : "<Subject 1> takes facial identity"+(face?"":" and hair")+" from <Picture 1>. "+(face?"Keep the performer's wardrobe and body from <Video 1>.":detail?"Use the complete costume and proportions from <Picture 2>.":"Use the same clothes and proportions as <Picture 1>.")+
        (scene?" Reconstruct the setting and lighting of <Picture 2>.":"")+
        Array.from({length:Math.max(0,count-(scene||detail?2:1))},(_,i)=>" "+pic(i+(scene||detail?3:2))+" is another view of <Subject 1>.").join("");
    let performance=pair ? "Replace the initially left performer with <Subject 1> and the initially right performer with <Subject 2>. Keep identities fixed when they cross or overlap." :
      motion ? "Animate <Subject 1> with the exact movement of the lead performer in <Video 1>." :
      face ? "Change only the lead performer's face to <Subject 1>. Keep the source hairstyle, body, wardrobe and pose." :
      "Replace the lead performer in <Video 1> with <Subject 1> from the first frame through the last.";
    const sound=$("swAudio").value,source=sound==="source", sync=source||sound==="part";
    // Metal forces the guide audio as a separate stream. <Audio N> labels
    // belong to explicit references, so the source must not steal their IDs.
    const track=native()?"the synchronized soundtrack of <Video 1>":"<Audio 1>";
    const roles=native()?more("audio").map((_,i)=>"<Audio "+(i+1)+"> is an independent sound reference.").join(" "):
      source?"<Audio 1> is the original soundtrack of <Video 1>.":"";
    const soundscape=source?"Reuse "+track+" at its original speed. Preserve voice timbre, pauses and ambience. Match every lip closure to the original syllable.":
      sound==="part"?"Match the original mouth movements. Preserve the selected passage of "+track+" and keep the surrounding ambience continuous.":
      sound==="mute"?"Silent. Follow the source mouth movements.":"Use natural location sound. Synchronize speech, breaths and impacts with the visible actions.";
    let retained=scene?"Light the subject from the same direction and with the color temperature of <Picture 2>.":
      motion?"Keep body mechanics and timing from <Video 1>. Adapt contact shadows and light to the requested setting.":
      "Retain the background, bystanders, props, light direction, exposure and color of <Video 1>.";
    let identity="<Subject 1>: fully_preserved facial identity from <Picture 1>. "+(pair?"<Subject 2>: fully_preserved identity from "+pic(count>=4?3:2)+". ":"");
    if(group(goal)){
      const n=count-(goal==="stage"?1:0);
      const ids=Array.from({length:Math.max(0,n)},(_,i)=>i+1);
      subject=ids.map(i=>"<Subject "+i+"> takes face, hair, build and wardrobe from "+pic(i)+".").join("\n");
      performance="Map the "+n+" performers from left to right at their first shared appearance in <Video 1> to "+ids.map(i=>"<Subject "+i+">").join(", ")+", once. Track each performer continuously across crossings, cuts and occlusion. Never reassign by current position.";
      identity=ids.map(i=>"<Subject "+i+">: fully_preserved identity from "+pic(i)+".").join(" ")+" ";
      if(goal==="stage"){
        subject+="\n"+pic(count)+" supplies the new stage and lighting only. Do not copy people from this reference.";
        retained="Replace the entire backdrop with the stage in "+pic(count)+". Match its light direction and floor contact shadows.";
      }
    }
    loaded().forEach((item,i)=>{
      if((goal==="stage"&&i===count-1)||(scene&&i===1))return;
      if(item.sheet)subject+="\n"+pic(i+1)+" shows one person from four angles. Use the left portrait for identity and the three full-length views for build and clothing. Do not reproduce the sheet layout or duplicate the performer.";
      const details=lookFields.filter(([key])=>item.look?.[key]).map(([key,cn])=>studioEnglish[cn]+" "+item.look[key]);
      if(details.length)subject+="\n"+pic(i+1)+" — "+details.join(", ")+".";
    });
    return ["subject_definitions:\n"+subject+"\n<Video 1> supplies the camera and performance. "+roles,
      "summary:\n["+(sync?"video editing + audio reuse":"video editing")+"] "+performance,
      "retention_analysis:\n"+identity+
      "<Video 1>: attribute_transfer of body motion, posture, expressions, gaze, blinks and mouth shapes.",
      "detailed_description:\n[Shot 1] "+text+"\nFollow the original cuts, framing, lens perspective and camera movement in real time. Keep hands in contact with props, feet planted and weight shifts timed to the source. Preserve facial structure through head turns. "+retained+
      " Skin texture, fabric and hair respond to the scene light and motion.",
      (native()?"overall_soundscape":"dialogue")+":\n"+soundscape,
      "non_diegetic_music:\nNone added."].join("\n\n");
  }
  function prompt(){return $("prompt").value.trim().split("||").map(s=>expanded(s.trim())).join(" || ")}
  const strip=$("swStrip"),playhead=$("swCursor"),left=$("swLeft"),right=$("swRight");
  const FPS=24, duration=()=>state.viggle.source?.dur||0;
  const cropEnabled=()=>native()&&["faces","ellipse"].includes($("swMask").value)&&!!$("swCrop").value;
  const frameLimit=()=>!native()?991:cropEnabled()?360:2880;
  function defaultRange(){
    setRange(0,Math.min(duration(),frameLimit()/FPS),true);
  }
  const clamp=(v,min,max)=>Math.max(min,Math.min(v,max));
  function clock(seconds){
    if(!Number.isFinite(seconds)||seconds<0)return "–:––";
    const ticks=Math.round(seconds*100),pad=v=>String(v).padStart(2,"0");
    return Math.floor(ticks/6000)+":"+pad(Math.floor(ticks/100)%60)+"."+pad(ticks%100);
  }
  function position(el,t,min=0,max=duration()){
    const time=clamp(t,min,max);
    el.style.left=100*time/duration()+"%";
    for(const [key,value] of [["min",min],["max",max],["now",time]])el.setAttribute("aria-value"+key,value.toFixed(4));
    el.setAttribute("aria-valuetext",clock(time));
  }
  function updateClock(){
    if(!duration())return;
    const t=preview.currentTime||0;
    position(playhead,t);
    $("swClock").textContent=clock(t)+" / "+clock(duration());
    if(stopAtOut&&t>=number("swEnd")){
      preview.pause();stopAtOut=false;
      if(t>number("swEnd"))preview.currentTime=number("swEnd");
    }
  }
  let tick=0;
  function playback(){
    updateClock();
    if(!preview.paused&&!preview.ended)tick=requestAnimationFrame(playback);
  }
  preview.onplay=()=>{
    cancelAnimationFrame(tick);
    $("swPlay").textContent="暂停选段";playback();
  };
  preview.onpause=()=>{cancelAnimationFrame(tick);$("swPlay").textContent="预览选段"};
  preview.ontimeupdate=updateClock;
  preview.onseeked=updateClock;
  function timing(){
    const a=number("swStart"),b=number("swEnd"),total=duration(),limit=Number($("swWindow").value);
    const frames=(Math.min(b,total)-a)*FPS;
    // Match Python's ties-to-even frame count at exact half-frame boundaries.
    const n=frames%2===.5?Math.floor(frames):Math.round(frames),chunks=native()?Math.max(1,Math.ceil((n-5)/(limit-5))):1;
    const valid=total&&a>=0&&b<=total+.045&&n>=(native()?5:90)&&n<=frameLimit();
    $("swInTime").textContent=clock(a);$("swOutTime").textContent=clock(b);
    $("swTiming").textContent=n>0?label("输出")+" "+clock(n/FPS)+" · "+FPS+" fps · "+n+" "+label("帧"):"—";
    $("swChunks").textContent=cropEnabled()&&n>360?label("局部换脸每段最长 15 秒，请缩短选区或分镜生成"):!valid?label("调整到有效区间后再生成"):!native()?(["colab","deepinfra_ssh","hyperstack"].includes(window.stargateCompute?.provider())?"Viggle · CUDA":"Viggle · MPS"):
      chunks===1?label("单窗口"):chunks+" "+label("个窗口")+" · "+label("每次衔接 5 帧");
    $("swStatus").classList.toggle("swInvalid",!valid);
    const ok=total>0&&Number.isFinite(a+b);
    strip.classList.toggle("swInvalid",!ok||a>=b);
    if(ok){
      const start=clamp(a,0,total),end=clamp(b,0,total);
      position(left,start,0,Math.max(0,end-5/FPS));
      position(right,end,Math.min(total,start+5/FPS),total);
      $("swBand").style.left=100*start/total+"%";
      $("swBand").style.width=100*Math.max(0,end-start)/total+"%";
      const segments=$("swSegments");
      segments.replaceChildren();
      if(valid&&chunks>1)for(let i=1;i<chunks;i++){
        const line=document.createElement("i");
        line.style.left=100*i*(limit-5)/n+"%";segments.append(line);
      }
      updateClock();
    }
    $("swPerWindow").hidden=!valid||chunks<2;
    $("swWindows").textContent=!valid||chunks<2?"":Array.from({length:chunks},(_,i)=>{
      const from=i*(limit-5);
      return "#"+(i+1)+"   "+(a+(from+(i?5:0))/FPS).toFixed(3)+" – "+(a+Math.min(n,from+limit)/FPS).toFixed(3)+" s";
    }).join("\n");
    return {n,chunks};
  }
  function setRange(start,end,automatic=false){
    automaticRange=automatic;
    $("swStart").value=Number(start).toFixed(4);
    $("swEnd").value=Number(end).toFixed(4);
    timing();
  }
  function move(which,t){
    if(!duration())return;
    const a=number("swStart")||0,b=number("swEnd")||duration();
    const v=t<=0?0:t>=duration()?duration():Math.round(t*FPS)/FPS;
    stopAtOut=false;preview.pause();
    let at=clamp(v,0,duration());
    if(which==="in"){
      at=clamp(at,0,Math.max(0,b-5/FPS));setRange(at,b);
    }else if(which==="out"){
      at=clamp(at,Math.min(duration(),a+5/FPS),duration());setRange(a,at);
    }
    preview.currentTime=which==="out"?Math.max(0,at-1/FPS):at;
    updateClock();
  }
  let drag=null;
  function scrub(e){
    if(!drag||drag.id!==e.pointerId)return;
    const rect=strip.getBoundingClientRect();
    if(rect.width>0)move(drag.which,(e.clientX-rect.left-drag.offset)/rect.width*duration());
  }
  strip.onpointerdown=e=>{
    if(e.button!==0||drag||!duration())return;
    const target=e.target.closest("[data-trim]")||playhead,which=target.dataset.trim;
    const offset=which==="seek"?0:e.clientX-target.getBoundingClientRect().left-target.getBoundingClientRect().width/2;
    e.preventDefault();target.focus({preventScroll:true});strip.setPointerCapture(e.pointerId);
    drag={id:e.pointerId,which,offset};scrub(e);
  };
  strip.onpointermove=scrub;
  strip.onpointerup=e=>{scrub(e);drag=null};
  strip.onpointercancel=strip.onlostpointercapture=()=>{drag=null};
  strip.onkeydown=e=>{
    const which=e.target.dataset.trim;
    if(!which||!duration())return;
    const value=which==="seek"?preview.currentTime:number(which==="in"?"swStart":"swEnd");
    const delta=e.shiftKey?1:1/FPS;
    const next={ArrowLeft:value-delta,ArrowRight:value+delta,Home:0,End:duration()}[e.key];
    if(next!==undefined){e.preventDefault();move(which,next)}
  };
  for(const id of ["swStart","swEnd"]){
    $(id).step="any";
    $(id).addEventListener("input",()=>{automaticRange=false;timing()});
  }
  new MutationObserver(timing).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  // Seek a separate, muted decoder sequentially. Drawing never moves the main
  // player and no frame data is serialized or sent to the backend.
  let releaseStrip=()=>{};
  function thumbnails(src){
    const canvas=$("swThumbs");
    canvas.width=canvas.width;
    const ctx=canvas.getContext("2d");
    if(!ctx)return;
    const video=document.createElement("video"),cells=9,step=canvas.width/cells;
    video.preload="auto";video.muted=true;video.playsInline=true;
    let i=0;
    function done(){
      video.onloadedmetadata=video.onerror=video.onseeked=null;
      clearTimeout(timeout);video.removeAttribute("src");video.load();
      releaseStrip=()=>{};
    }
    const timeout=setTimeout(done,20000);
    releaseStrip=done;
    function seek(){
      if(i>=cells||src!==prior||!Number.isFinite(video.duration)||!video.duration)return done();
      video.currentTime=(i+.5)*video.duration/cells;
    }
    video.onloadedmetadata=seek;
    video.onerror=done;
    video.onseeked=()=>{
      if(src!==prior||!video.videoWidth||!video.videoHeight)return done();
      const w=video.videoWidth,h=video.videoHeight,scale=Math.max(step/w,canvas.height/h);
      const sw=step/scale,sh=canvas.height/scale;
      try{ctx.drawImage(video,(w-sw)/2,(h-sh)/2,sw,sh,Math.floor(step*i),0,Math.ceil(step),canvas.height)}
      catch{return done()}
      i++;seek();
    };
    video.src=src.url;
  }
  function showSource(src){
    if(prior===src)return;
    $("swCuts").replaceChildren();
    releaseStrip();drag=null;prior=src;preview.pause();stopAtOut=false;$("swRange").hidden=!src;
    if(!src){
      preview.onloadedmetadata=preview.onerror=null;
      preview.removeAttribute("src");preview.load();
      $("vgSource").classList.remove("has");
      $("vgSource").querySelector(".vg-src-icon").textContent="🎬";
      $("vgSource").querySelector(".vg-src-text").textContent="源视频选择或拖入";
      $("vgSrcInfo").textContent="未选择";$("vgSrcTag").style.display="none";
      setRange(0,0,true);return;
    }
    $("vgSrcInfo").textContent=src.dur?clock(src.dur):"…";
    defaultRange();
    preview.onloadedmetadata=()=>{
      if(src!==prior||!Number.isFinite(preview.duration))return;
      src.dur=preview.duration;
      if(automaticRange)defaultRange();
      else timing();
      $("vgSrcInfo").textContent=clock(src.dur)+" · "+preview.videoWidth+" × "+preview.videoHeight;
      thumbnails(src);
    };
    preview.onerror=()=>{if(prior===src&&preview.hasAttribute("src")){
      src.dur=0;timing();$("vgSrcInfo").textContent="源视频无法播放";toast("源视频无法播放","error");
    }};
    preview.src=src.url;
  }
  function preset(code) {
    if(code==="pika" || code==="lcm")return state.loras.find(l=>l.pika&&l.available!==false);
    if(code==="fusion8"&&state.models.some(m=>m.fusion_base&&eligible(m)))
      return state.loras.find(l=>l.fusion&&l.available!==false);
    if(code.startsWith("turbo"))return state.loras.find(l=>l.variant==="ref2v"&&l.steps===Number(code.slice(5))&&!l.pika&&!l.fusion&&!l.extra&&l.available!==false);
  }
  function eligible(model) {
    if(model?.sulphur_bf16 && (!native()||!state.expertMode))return false;
    if(model && model.name===window.precisionStudio?.model && !window.precisionStudio.available())return false;
    return model?.family==="minimax-h3" && model.variant==="ref2va" && model.available!==false &&
      (native() || (!model.remix && model.format==="safetensors"));
  }
  function baseModel(){
    const options=state.models.filter(m=>!m.remix&&!m.sulphur&&m.name!==window.precisionStudio?.model&&eligible(m));
    return options.find(m=>!m.preferred&&!m.scanned&&!m.name.startsWith("library_"))||
      options.find(m=>m.preferred)||options[0];
  }
  function chooseModel(model) {
    if(!eligible(model))return;
    const option=[...$("modelSelect").options].find(o=>o.value===model.name);
    if(!option||option.disabled)return;
    $("modelSelect").value=model.name;
    updateModelMeta();showModel();
  }
  function showModel(){
    const model=state.currentModel;
    $("swModel").textContent=model?.variant==="ref2va"?model.label||model.name:"";
  }
  const ellipseIds=["swX","swY","swW","swH"];
  function bounds(){
    const w=preview.videoWidth,h=preview.videoHeight;
    if(!w||!h||!preview.clientWidth||!preview.clientHeight||!state.viggle.source)return;
    const scale=Math.min(preview.clientWidth/w,preview.clientHeight/h);
    return [w*scale,h*scale,(preview.clientWidth-w*scale)/2,(preview.clientHeight-h*scale)/2];
  }
  function ring(){
    const box=bounds(),el=$("swRing");
    el.hidden=!box||!native()||$("swMask").value!=="ellipse";
    if(el.hidden)return;
    const [w,h,x,y]=box,[cx,cy,rw,rh]=ellipseIds.map(number);
    Object.assign(el.style,{left:x+w*cx/100+"px",top:y+h*cy/100+"px",width:w*rw/100+"px",height:h*rh/100+"px"});
  }
  preview.addEventListener("loadedmetadata",ring);
  if(window.ResizeObserver)new ResizeObserver(ring).observe(preview);
  for(const id of ellipseIds)$(id).addEventListener("input",ring);
  preview.addEventListener("click",e=>{
    const box=bounds();
    if($("swRing").hidden||!box)return;
    const [w,h,x,y]=box,r=preview.getBoundingClientRect(),cx=(e.clientX-r.left-x)*100/w,cy=(e.clientY-r.top-y)*100/h;
    if(cx>=0&&cx<=100&&cy>=0&&cy<=100){
      e.preventDefault();$("swX").value=cx.toFixed(1);$("swY").value=cy.toFixed(1);ring();
    }
  });
  function refresh(){
    const active=native();
    $("swViggle").hidden=active;$("swNative").hidden=!active;
    const cuda=["colab","deepinfra_ssh","hyperstack","modal","runpod"].includes(window.stargateCompute?.provider());
    $("swEngine").options[0].textContent=cuda?"H3 · CUDA":"原生 Metal";
    $("swEngine").options[1].textContent=cuda?"Viggle · CUDA":"Viggle · MPS";
    $("swHint").textContent=cropEnabled()?"局部换脸每段最长 15 秒，长视频可使用分镜。":active?"选段最长 120 秒，长视频会自动分窗。":cuda?"Viggle · 3.75–41.29 s · CUDA":"Viggle 支持 3.75–41.29 秒，需要本机 MPS 运行环境。";
    for(const option of $("swAudio").options) option.disabled=!active&&["part","generate"].includes(option.value);
    if ($("swAudio").selectedOptions[0]?.disabled)$("swAudio").value="source";
    $("swAudioRange").hidden=$("swAudio").value!=="part";
    $("swExpand").disabled=$("swGoal").value==="manual";
    $("swAutoHint").hidden=$("swExpand").disabled||!$("swExpand").checked;
    $("swCropGroup").hidden=!["faces","ellipse"].includes($("swMask").value);
    $("swBlend").hidden=$("swMask").value==="off"||(!$("swCropGroup").hidden && !!$("swCrop").value);
    $("swEllipse").hidden=$("swMask").value!=="ellipse";ring();
    $("swFileGroup").hidden=$("swMask").value!=="file";
    const depth=$("swDepth").checked;
    const labelEl=$("swBlur").parentElement.firstChild;
    const caption=label(depth?"强度 · 6 为纯深度":"原脸模糊");
    if(labelEl.nodeValue!==caption)labelEl.nodeValue=caption;
    $("swDepthHelp").hidden=!depth||!!state.paths?.depth?.bytes;
    $("swBlur").options[0].disabled=depth;
    if(depth&&$("swBlur").value==="0")$("swBlur").value="4";
    $("swFaces").hidden=$("swMask").value!=="faces"&&($("swBlur").value==="0"||cropEnabled()||(depth&&$("swMask").value==="ellipse"));
    $("swBase").disabled=!baseModel();
    $("swRemix").disabled=!state.models.some(m=>m.remix && eligible(m))||!preset("pika");
    for(const option of $("swPreset").options)option.disabled=!Number(option.value)&&
      (window.precisionStudio?.active()||!preset(option.value));
    if(!$("swPreset").value||$("swPreset").selectedOptions[0]?.disabled){
      if($("swPreset").value && $("swPreset").value!=="pika")toast("原采样方案不可用，已回退到原生 20 步，请复核","error");
      $("swPreset").value="20";
    }
    const extras=state.loras.filter(l=>l.extra&&l.variant==="ref2v"&&l.available!==false);
    const list=JSON.stringify(extras.map(l=>l.name));
    if(lastPreset!==list){
      lastPreset=list;
      const chosen=$("swExtra").value;
      while($("swExtra").options.length>1)$("swExtra").remove(1);
      extras.forEach(l=>$("swExtra").add(new Option(l.label||l.name,l.name)));
      if(extras.some(l=>l.name===chosen))$("swExtra").value=chosen;
    }
    $("swStrength").disabled=!$("swExtra").value;
    const goal=$("swGoal").value;
    const labels=goal==="scene"?["人物图","场景图","补充角度","补充角度"]:
      goal==="pair"&&loaded().length<4?["A","B","B · 2","B · 3"]:
      goal==="pair"?VG_REF_LABELS:[goal==="face"?"头像":"人物图",goal==="face"?"补充角度":"服装与全身","补充角度","补充角度"];
    const count=loaded().length;
    $("vgRefs").querySelectorAll(".vg-ref-label").forEach((el,i)=>{
      el.closest(".vg-ref").hidden=i>=Math.max(4,count+(active?1:0));
      el.textContent=group(goal)?(goal==="stage"&&i===count-1?label("场景图"):"Picture "+(i+1)):label(labels[i]||"补充角度");
    });
    panel.querySelector(".vg-sub").textContent=group(goal)?label(goal==="stage"?"人物从左到右，最后一张放场景":"人物按原片首次同框从左到右排列"):labels.map(label).join(" · ");
    $("swWeightRow").hidden=!preset($("swPreset").value);
    appearance(goal);
    showSource(state.viggle.source);showModel();recentPreview();
    if(automaticRange && duration())defaultRange();else timing();
    if($("swPromptBox").open)$("swPrompt").textContent=prompt();
  }
  function prepare(r,model,forBoard=false){
    require(eligible(model),"模型不可用");
    const v=state.viggle, pics=loaded(), goal=$("swGoal").value, {n,chunks}=timing();
    require(!pending,"请等待附加参考上传完毕");
    require(v.source?.path&&pics.length,"请先选择源视频与参考图");
    require(duration()>0,"请等待源视频载入，或重新选择视频");
    require(pics.every((item,i)=>item===v.refs[i]),"请按顺序放入参考图，中间不要留空");
    require(pics.length<=9,"请选择 1–9 张参考图");
    require(native()||pics.length<=4,"Viggle 最多 4 张参考图");
    if(!forBoard){
      require(goal!=="stage"||pics.length>=3,"多人换场景需要至少两张人物图和一张场景图");
      require(goal!=="pair"||pics.length<=4,"请选择多人替换或手动指令");
    }
    require(!["pair","scene","group"].includes(goal)||pics.length>=2,"请使用双人参考图或一张人物图加一张场景图");
    const begin=number("swStart"),end=number("swEnd"),engine=$("swEngine").value;
    require(begin>=0&&end<=v.source.dur+.045&&n>=5&&n<=2880,"请检查截取区间");
    require(native()||(n>=90&&n<=991),"Viggle 支持 3.75–41.29 秒，需要本机 MPS 运行环境。");
    if(!forBoard&&cropEnabled())require(n<=360,"局部换脸每段最长 15 秒，请缩短选区或分镜生成");
    const raw=$("prompt").value.trim(), parts=raw.split("||");
    if(!forBoard)require(parts.length===1 || (parts.length===chunks&&parts.every(p=>p.trim())),"提示词中每个窗口都需要内容");
    if(!forBoard)require([...raw.matchAll(/<Picture\s*(\d+)>/gi)].every(m=>Number(m[1])>=1&&Number(m[1])<=pics.length),"请检查提示词中的图片编号");
    const seed=number("swSeed");
    require(Number.isInteger(seed)&&seed>=-1&&seed<2147483648,"请填写有效种子");
    const se=Number($("vgQuality").querySelector(".vq.active")?.dataset.se)||480;
    delete r.image_path;delete r.length;delete r.width;delete r.height;
    Object.assign(r,{prompt:prompt(),source_video:v.source.path,ref_images:pics.map(i=>i.path),short_edge:se,
      swap_start:begin,swap_end:end,swap_engine:engine,swap_goal:goal,swap_looks:pics.map(i=>({...i.look})),swap_draft:raw,swap_expand:$("swExpand").checked,
      swap_audio:$("swAudio").value,swap_window:Number($("swWindow").value),seconds:n/24,duration_mode:"manual",
      seed,sampler_name:"euler",steps:6,lora_name:null,lora_strength:1});
    const sheets=pics.flatMap((item,i)=>item.sheet?[i+1]:[]);
    if(sheets.length)r.swap_sheets=sheets;
    if(!forBoard){
      require(r.prompt,"请输入提示词");
      require([...r.prompt].length<=(native()?100000:8000)&&r.prompt.split("||").every(x=>[...x.trim()].length<=8000),"每窗最多 8000 字，整条任务最多 10 万字");
    }
    if(!native()){
      const pins=$("swPins").value.trim();
      r.swap_pins=pins?pins.split(/[,，\s]+/).map(Number):[];
      require(!pins||(r.swap_pins.length===pics.length&&r.swap_pins.every(i=>Number.isInteger(i)&&i>=0&&i<n)),"请检查关键帧数量和位置");
      return;
    }
    r.swap_videos=more("video").map(v=>v.path);
    r.swap_sounds=more("audio").map(v=>v.path);
    if(!forBoard)require([...raw.matchAll(/<Video\s*(\d+)>/gi)].every(m=>Number(m[1])>=1&&Number(m[1])<=1+r.swap_videos.length),"请检查提示词中的视频编号");
    const code=$("swPreset").value,adapter=preset(code);
    require(pics.length+1+r.swap_videos.length+r.swap_sounds.length<=12,"Metal 参考素材总量最多 12 份，请减少所选素材");
    if(adapter){
      r.lora_strength=number("swWeight");
      require(r.lora_strength>=-1&&r.lora_strength<=2,"请检查加速 LoRA 强度");
    }
    require(!adapter?.fusion||model?.fusion_base,"Turbo Fusion · 8 需要原版 H3 · Ref2VA");
    require(adapter||Number(code),"请选择可用的加速方案");
    if(r.swap_audio==="part"){
      r.audio_in=number("swAudioStart");r.audio_out=number("swAudioEnd");
      require(r.audio_in>=0&&r.audio_in<r.audio_out&&r.audio_out<=n/24+.02,"请检查保留原声区间");
    }
    Object.assign(r,{steps:adapter?.steps||Number(code),lora_name:adapter?.name||null,sampler_name:code==="lcm"?"lcm":"euler",
      swap_preset:code,ref_size:$("swRefSize").value});
    faceParams(r);
    if($("swExtra").value){
      const strength=number("swStrength");
      require(strength>=-3&&strength<=3,"请检查附加 LoRA 强度");
      r.extra_loras=[{name:$("swExtra").value,strength}];
    }
  }
  function faceParams(r){
    Object.assign(r,{swap_mask:$("swMask").value,face_target:$("swTarget").value,
      face_scale:Number($("swScale").value),face_rise:Number($("swRise").value),face_blur:Number($("swBlur").value)});
    if($("swDepth").checked){
      require(state.paths?.depth?.bytes,"未找到 Depth Anything V2，请在模型路径的加速与换人中指定目录。");
      r.face_depth=true;
    }
    if(["faces","ellipse"].includes(r.swap_mask)&&$("swCrop").value){
      r.face_crop=true;r.crop_size=Number($("swCrop").value);
    }else if(r.swap_mask!=="off"){
      require(["swFeather","swGrow"].every(id=>Number.isInteger(number(id))&&$(id).checkValidity()),"请检查蒙版扩张、羽化及反选参数");
      r.mask_feather=number("swFeather");r.mask_grow=number("swGrow");r.mask_invert=$("swInvert").checked;
    }
    if(r.swap_mask==="ellipse"){
      require(ellipseIds.every(id=>$(id).value!==""&&$(id).checkValidity()),"请检查椭圆中心点和大小");
      r.mask_ellipse=ellipseIds.map(number);
    }
    if(r.swap_mask==="file"){require(mask,"请先选择蒙版");r.mask_file=mask}
  }

  // Keep the preview independent from prompt, reference slots, models, and
  // generation settings. The usual video queue owns status, cancel and result.
  const previewButton=$("swPreviewFace"),gapList=$("swGaps");
  previewButton.onclick=async()=>{
    if(previewButton.disabled)return;
    previewButton.disabled=true;
    try{
      requireMediaReady();
      require(native()&&state.viggle.source?.path,"请先选择源视频");
      require(duration()>0,"请等待源视频载入，或重新选择视频");
      const {n}=timing(),a=number("swStart"),b=number("swEnd");
      require(a>=0&&b<=duration()+.045&&n>=5&&n<=2880,"请检查截取区间");
      require(!cropEnabled()||n<=360,"局部换脸每段最长 15 秒，请缩短选区或分镜生成");
      const params={mode:"face_preview",source_video:state.viggle.source.path,swap_start:a,swap_end:b,
        short_edge:Number($("vgQuality").querySelector(".vq.active")?.dataset.se)||576};
      faceParams(params);
      const result=await api("/api/generate",{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({params})});
      if(!result.job_id)throw Error(result.error||"ERROR");
      state.currentJob=result.job_id;
      state.activeJobs.push(result.job_id);
      addGenPlaceholder(result.job_id,label("人脸预处理预览"));
      syncGenerateButton();startJobPolling();
      toast(label("预览已排队，请在作品库查看进度"),"success");
    }catch(err){toast(err.message,"error")}
    finally{previewButton.disabled=false}
  };
  function recentPreview(){
    gapList.replaceChildren();gapList.hidden=true;
    const src=state.viggle.source?.path;
    if(!src||!native())return;
    const work=state.history.find(row=>row.settings?.mode==="face_preview"&&row.settings.source_video===src);
    if(!work)return;
    const p=work.settings,first=Number(p.swap_start);
    const button=document.createElement("button");
    button.type="button";button.textContent=label("最近预览")+" · "+clock(first)+"–"+clock(p.swap_end);
    button.onclick=()=>{
      const result=$("resultVideo");
      result.src=API+"/api/output/"+encodeURIComponent(work.name);
      result.style.display="block";$("emptyState").style.display="none";
    };
    gapList.hidden=false;gapList.append(button);
    if(!p.face_tracked||!Array.isArray(p.face_gaps))return;
    const info=document.createElement("p");
    info.className="swHint";
    info.textContent=label(p.face_gaps.length?"未覆盖片段，点击定位原片":"所有帧均有人脸蒙版");
    gapList.append(info);
    for(const [a,b] of p.face_gaps){
      const jump=document.createElement("button"),start=first+a/FPS,end=first+b/FPS;
      jump.type="button";jump.textContent=clock(start)+"–"+clock(end);
      jump.onclick=()=>{
        if(!duration()||state.viggle.source?.path!==src)return;
        preview.pause();stopAtOut=false;preview.currentTime=clamp(start,0,duration());
        updateClock();preview.scrollIntoView({block:"nearest"});
      };
      gapList.append(jump);
    }
  }
  new MutationObserver(recentPreview).observe($("historyStrip"),{childList:true});
  new MutationObserver(recentPreview).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});

  function restore(e){
    invalidateMediaImport("source");invalidateMediaImport("portraits");
    const v=state.viggle;
    const asset=id=>{
      require(typeof id==="string"&&/^[a-f0-9]{32}\.[a-z0-9]{2,6}$/.test(id),"请先选择源视频与参考图");
      return {path:id,url:videoURL(id)};
    };
    const source=e.source_video?asset(e.source_video):null, refs=(e.ref_images||[]).slice(0,9).map(asset);
    for(const i of [v.source,...v.refs])if(i?.url?.startsWith("blob:"))URL.revokeObjectURL(i.url);
    other=[...(e.swap_videos||[]).map(path=>({kind:"video",path:asset(path).path})),
      ...(e.swap_sounds||[]).map(path=>({kind:"audio",path:asset(path).path}))];
    listOther();
    v.source=source;v.refs=refs.concat(Array(9-refs.length).fill(null));
    v.refs.forEach((item,i)=>{if(item)item.promptOnly=!!e.prompt_only_images?.includes(i+1)});
    const shortEdge=[480,576,736].includes(+e.short_edge)?+e.short_edge:576;
    $("vgQuality").querySelectorAll(".vq").forEach(el=>el.classList.toggle("active",+el.dataset.se===shortEdge));
    if(source){
      $("vgSource").classList.add("has");
      $("vgSource").querySelector(".vg-src-icon").textContent="✓";
      $("vgSource").querySelector(".vg-src-text").textContent="已选择源视频";
      $("vgSrcTag").style.display="";
    }
    $("swEngine").value=e.swap_engine||(e.backend==="metal"?"metal":"viggle");
    refs.forEach((item,i)=>{
      item.look={...e.swap_looks?.[i]};
      item.sheet=!!e.swap_sheets?.includes(i+1);
    });
    $("swWeight").value=e.lora_strength??1;
    $("swGoal").value=e.swap_goal||"replace";
    $("swExpand").checked=e.swap_expand??false;
    $("swAudio").value=e.swap_audio||"source";
    $("swAudioStart").value=e.audio_in??0;$("swAudioEnd").value=e.audio_out??1;
    $("swWindow").value=e.swap_window||141;
    $("swSeed").value=e.seed??-1;
    const sampler=(state.loras.some(l=>l.fusion&&l.name===e.lora_name)?"fusion8":e.swap_preset)||(!e.lora_name&&[20,25].includes(e.steps)?String(e.steps):
      e.lora_name&&[4,8].includes(e.steps)?"turbo"+e.steps:e.sampler_name==="lcm"?"lcm":"pika");
    $("swPreset").value=sampler;
    $("swRefSize").value=e.ref_size||"match";
    ellipseIds.forEach((id,i)=>$(id).value=(e.mask_ellipse||[50,35,25,40])[i]);
    $("swCrop").value=e.face_crop?String(e.crop_size||512):"";
    $("swFeather").value=e.mask_feather||0;$("swGrow").value=e.mask_grow||0;$("swInvert").checked=!!e.mask_invert;
    $("swMask").value=e.swap_mask||"off";$("swFaceOptions").open=$("swMask").value!=="off";
    $("swDepth").checked=!!e.face_depth;
    if(e.face_depth)$("swFaceOptions").open=true;
    $("swTarget").value=e.face_target||"all";$("swBlur").value=e.face_blur||0;
    // Imported storyboard shots can have a scale or offset between presets.
    for(const [id,value,lo,hi,fallback] of [["swScale",e.face_scale,1,2.5,1.3],["swRise",e.face_rise,-.2,.2,0]]){
      const picker=$(id),v=Number.isFinite(value)&&value>=lo&&value<=hi?value:fallback;
      picker.querySelector("[data-custom]")?.remove();
      if(![...picker.options].some(opt=>Number(opt.value)===v)){
        const entry=new Option(Number((v*100).toFixed(3))+"%",String(v));
        entry.dataset.custom="";picker.add(entry);
      }
      picker.value=String(v);
    }
    $("swPins").value=(e.swap_pins||[]).join(", ");
    maskVersion++;mask=e.mask_file||null;$("swFile").value="";$("swFileName").textContent=mask?"已选蒙版":"";
    $("prompt").value=e.swap_draft??e.prompt??"";$("charCount").textContent=$("prompt").value.length+" 字";
    renderViggleRefs();
    $("swExtra").value=e.extra_loras?.[0]?.name||"";$("swStrength").value=e.extra_loras?.[0]?.strength??1;
    if(source&&e.swap_end)setRange(e.swap_start||0,e.swap_end);
    selectModelForMode();
    const found=state.models.find(m=>m.name===e.model);
    if(eligible(found))chooseModel(found);
    else if(!eligible(state.currentModel))chooseModel(baseModel());
    refresh();
    if(e.swap_preset&&$("swPreset").value!==e.swap_preset)toast("原采样方案不可用，已回退到原生 20 步，请复核","error");
  }
  async function fixFace(uploadId,refs=[]){
    if ((state.viggle.source||loaded().length||other.length||memo.trim()||(state.mode==="viggle"&&$("prompt").value.trim())) && !studioLocale.confirm("替换当前换人草稿，原素材会保留。"))return false;
    document.querySelector('.seg[data-mode="viggle"]').click();
    restore({source_video:uploadId,ref_images:refs.slice(0,1),swap_engine:"metal",swap_goal:"face",swap_mask:"faces",swap_expand:true,face_target:"largest",face_crop:true,crop_size:512});
    panel.scrollIntoView({block:"start"});
    toast("源片另存为素材，以人脸局部合成重新生成，请检查参考图。","success");return true;
  }
  $("swDepth").onchange=()=>{if(!$("swDepth").checked)$("swBlur").value="0";refresh()};
  $("swCrop").onchange=refresh;
  $("swEngine").onchange=()=>{selectModelForMode(false);refresh()};
  $("swPreset").addEventListener("change",()=>{
    if($("swPreset").value==="fusion8"){
      chooseModel(state.models.find(m=>m.fusion_base&&eligible(m)));
      refresh();
    }
  });
  $("swRemix").onclick=()=>{$("swPreset").value="pika";chooseModel(state.models.find(m=>m.remix&&eligible(m)));refresh()};
  $("swBase").onclick=()=>{chooseModel(baseModel());refresh()};
  $("swReset").onclick=()=>{$("swWeight").value="1"};
  $("swDetect").onclick=async()=>{
    const source=state.viggle.source;
    if(!source?.path)return;
    $("swDetect").disabled=true;
    try{
      const {cuts}=await api("/api/storyboard",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({op:"detect",path:source.path,threshold:.29})});
      if(source!==state.viggle.source)return;
      $("swCuts").replaceChildren(...cuts.slice(1).map((end,i)=>{
        const btn=document.createElement("button");btn.type="button";
        btn.textContent=clock(cuts[i])+" – "+clock(end);
        btn.onclick=()=>{setRange(cuts[i],end);preview.currentTime=cuts[i]};
        return btn;
      }));
    }catch(e){toast(e.message,"error")}
    finally{$("swDetect").disabled=false}
  };
  $("swCopy").onclick=async()=>{
    const content=label("按每窗新增时间逐段描述动作，保持同一人物和场景，用 || 分隔。")+"\n"+$("swWindows").textContent+"\n\n"+$("prompt").value;
    try{await navigator.clipboard.writeText(content);toast(label("已复制"),"success")}
    catch{
      const field=document.createElement("textarea");field.value=content;field.className="prompt";$("swWindows").after(field);field.select();
      if(document.execCommand("copy"))field.remove();
    }
  };
  $("swSplit").onclick=()=>{
    const {chunks}=timing(),parts=stargateBoard.splitPrompt($("prompt").value);
    if(chunks!==parts.length||parts.some(p=>!p.trim()))return toast("Shot "+parts.length+" ≠ "+chunks,"error");
    $("prompt").value=parts.join("\n||\n");$("prompt").dispatchEvent(new Event("input",{bubbles:true}));
  };
  $("swGoal").onchange=()=>{
    $("swMask").value=$("swGoal").value==="face"?"faces":"off";
    $("swFaceOptions").open=$("swMask").value==="faces";
    refresh();
  };
  $("swFile").onchange=async e=>{
    const f=e.target.files[0], version=++maskVersion;
    mask=null;$("swFileName").textContent="";
    if(!f)return;
    try {
      const path=await uploadRefFile(f);
      if(version===maskVersion){mask=path;$("swFileName").textContent="已选蒙版"}
    }
    catch(err){toast(err.message,"error")}
  };
  $("swIn").onclick=()=>move("in",preview.currentTime);
  $("swOut").onclick=()=>move("out",preview.currentTime);
  $("swAll").onclick=()=>{if(duration())setRange(0,duration())};
  $("swPlay").onclick=()=>{
    if(!preview.paused){preview.pause();stopAtOut=false;return}
    if(!(number("swStart")>=0&&number("swStart")<number("swEnd")&&number("swEnd")<=duration()+.045))return toast("请检查截取区间","error");
    stopAtOut=true;preview.currentTime=number("swStart");
    preview.play().catch(()=>toast("源视频无法播放","error"));
  };

  $("swPromptBox").ontoggle=()=>{$("swPrompt").textContent=prompt()};
  $("prompt").addEventListener("input",()=>{if($("swPromptBox").open)$("swPrompt").textContent=prompt()});
  $("modelSelect").addEventListener("change",()=>queueMicrotask(showModel));
  window.addEventListener("computechange",()=>{if(state.mode==="viggle")refresh()});
  panel.addEventListener("change",e=>{if(e.target.closest(".swControls"))refresh()});
  new MutationObserver(showModel).observe($("modelMeta"),{childList:true});
  new MutationObserver(()=>{if(state.mode==="viggle")refresh()}).observe($("loraSelect"),{childList:true});
  return {native,prepare,enter,prompt,restore,refresh,fixFace,addOther,preset,assetRefs:()=>other};
})();
