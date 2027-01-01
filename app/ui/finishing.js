// All editing operations work on catalog IDs. A new export never changes its source.
const studioTools = (() => {
  const tr = (zh,en) => document.documentElement.lang === "en" ? en : zh;
  const el = (tag,attrs={}) => Object.assign(document.createElement(tag),attrs);
  const post = (route,body) => api("/api/"+route,{method:"POST",headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)});
  const open = el("button",{className:"text-btn",id:"sgFinish",textContent:"成片工具"});
  $("exportMovie").before(open);
  const group=el("div",{className:"sgToolBox"});
  group.innerHTML = `
    <div class="sgLine"><label for="sgQuick">采样预设</label><select class="select sm" id="sgQuick">
      <option value="">选择预设…</option><option value="pika">Pika · Euler 6</option>
      <option value="turbo">Turbo · Euler 8</option><option value="fusion8">Turbo Fusion · 8</option><option value="25">Euler · 25</option>
      <option value="20">Euler · 20</option></select>
      <button id="sgFine" type="button" class="text-btn">精细画布</button></div>
    <details><summary>声音、参考精度与附加 LoRA</summary>
      <div class="sgLine"><label for="sgAudio">声音</label><select class="select sm" id="sgAudio">
      <option value="">生成声音</option><option value="mute">静音</option><option value="source">沿用首条视频声音</option>
      <option value="file">指定音轨…</option></select></div>
      <div id="sgTrackBox" hidden><button id="sgTrackBtn" class="text-btn">选择音频或视频</button>
        <input type="file" hidden id="sgTrackFile" accept="audio/*,video/*"><small id="sgTrackLabel" translate="no"></small></div>
      <div id="sgDetail" class="sgLine"><label for="sgSize">参考图</label>
      <select class="select sm" id="sgSize"><option value="match">匹配画布</option><option value="max">优先细节 · 较高内存</option></select></div>
      <div class="sgLine"><select class="select sm" id="sgAdapters" aria-label="附加 LoRA"></select>
        <button id="sgStack" class="text-btn">＋ 叠加</button></div>
      <div id="sgLayers"></div>
      <p class="sgMuted">附加 LoRA 只用于 Metal。使用动作视频时，参考图负责人物外观，视频负责动作和镜头。</p>
    </details>`;
  $("loraBlock").after(group);
  const stacks={ref2v:[],fl2v:[]};
  const key=()=>state.mode==="ref2v"?"ref2v":"fl2v";
  let track=null;
  function sync(){
    const ref=state.mode==="ref2v", stack=stacks[key()];
    const candidates=state.loras.filter(l=>l.extra && l.variant===key() && l.name!==$("loraSelect").value);
    $("sgDetail").hidden=!ref;
    $("sgAudio").querySelector('[value="source"]').disabled=!ref;
    if (!ref && $("sgAudio").value==="source") $("sgAudio").value="";
    $("sgQuick").querySelector('[value="pika"]').disabled=!ref;
    $("sgQuick").querySelector('[value="fusion8"]').disabled=!ref || !state.currentModel?.fusion_base ||
      !state.loras.some(l=>l.fusion && l.available!==false);
    $("sgQuick").disabled=state.currentModel?.family==="hyperflow" || !!window.precisionStudio?.active();
    $("sgAdapters").replaceChildren();
    for(const l of candidates) if(!stack.some(x=>x.name===l.name))
      $("sgAdapters").add(new Option(l.label||l.name,l.name));
    $("sgStack").disabled=!$("sgAdapters").value||stack.length>=7;
    if(!$("sgAdapters").length)$("sgAdapters").add(new Option(tr("没有其他兼容的 LoRA","No other compatible LoRA"),""));
    $("sgLayers").replaceChildren(...stack.map((item,i)=>{
      const found=candidates.find(l=>l.name===item.name);
      const line=el("div",{className:"sgLine"});
      const label=el("span",{textContent:found?.label || item.name,title:item.name});
      if(!found)label.style.color="var(--red)";
      const num=el("input",{className:"input sm",type:"number",min:-3,max:3,step:0.05,value:item.strength});
      num.onchange=()=>{item.strength=Number.isFinite(num.valueAsNumber)?Math.min(3,Math.max(-3,num.valueAsNumber)):1;num.value=item.strength};
      line.append(label,num,el("button",{className:"text-btn",textContent:"×",onclick:()=>{stack.splice(i,1);sync()}}));
      return line;
    }));
  }
  $("sgStack").onclick=()=>{if($("sgAdapters").value)stacks[key()].push({name:$("sgAdapters").value,strength:1});sync()};
  $("sgFine").onclick=()=>{
    for (const button of $("qualityGroup").querySelectorAll(".quality"))button.classList.toggle("active",button.dataset.mp==="0.9");
    setDims(calcDims(0.9,$("ratioGroup").querySelector(".active")?.dataset.ratio||"16:9"));
  };
  $("sgAudio").onchange=()=>{$("sgTrackBox").hidden=$("sgAudio").value!=="file"};
  $("sgTrackBtn").onclick=()=>$("sgTrackFile").click();
  $("sgTrackFile").onchange=async e=>{
    const f=e.target.files[0];e.target.value="";
    if(!f)return;
    try {track=await uploadRefFile(f);$("sgTrackLabel").textContent=f.name}
    catch(err){toast(err.message,"error")}
  };
  $("sgQuick").onchange=()=>{
    const v=$("sgQuick").value; $("sgQuick").value="";
    if (!v) return;
    const adapter=v==="pika"?state.loras.find(l=>l.pika):v==="turbo"?presetAdapter(key(),8):
      v==="fusion8"&&state.currentModel?.fusion_base?state.loras.find(l=>l.fusion&&l.available!==false):null;
    if (!adapter&&!Number(v))return toast(tr("未安装对应加速权重，请在模型路径中检查。","Missing accelerator. Check Model Paths."),"error");
    $("loraSelect").value=adapter?.name||"";
    $("sampler").value="euler";
    $("steps").value=$("stepsVal").textContent=adapter?.steps||v;
    $("loraStrength").value="1";$("loraStrengthVal").textContent="1.0";
    updateAdapters(true);
    workspaceTools.preset(v);
    toast("Euler · "+$("steps").value+" · "+(adapter?.label||adapter?.name||"H3"));
  };
  function addParams(p){
    extraVideo.apply(p);
    if(stacks[key()].length)p.extra_loras=stacks[key()].map(l=>({...l}));
    if(p.mode==="ref2v")p.ref_size=$("sgSize").value;
    const mode=$("sgAudio").value;
    if(mode==="mute")p.mute=true;
    if(mode==="file"||mode==="source"){
      p.soundtrack=mode==="file"?track:p.refs?.videos[0]?.video;
      if(!p.soundtrack)throw Error(tr("请先选择音轨或源视频","Choose an audio track or source video"));
    }
  }
  function restore(p){
    if (p.mode==="viggle")return;
    extraVideo.restore(p);
    stacks[key()]=(p.extra_loras||[]).map(x=>({...x}));
    $("sgSize").value=p.ref_size||"match";
    track=p.soundtrack||null;
    $("sgTrackLabel").textContent=track||"";
    $("sgAudio").value=track?"file":p.mute?"mute":"";
    $("sgAudio").onchange();
    updatePathLabel(state.currentModel);
    group.querySelector("details").open=!!(track||p.mute||p.extra_loras?.length||p.ref_size==="max");
    sync();
  }

  const dialog=el("dialog",{id:"sgFilm"});
  dialog.innerHTML=`
    <header><strong>成片工具</strong><select id="sfWork" translate="no"></select>
    <button id="sfMaster" disabled>保存母版…</button><button id="sfClose">关闭</button></header>
    <div class="sfBody"><div class="sfMain">
      <div class="sfViews"><video id="sfPlayer" controls playsinline></video><video id="sfOther" muted playsinline hidden></video></div>
      <div class="sgLine"><label for="sfCompare">同步对照</label><select id="sfCompare"></select>
        <button id="sfBack">−1f</button><button id="sfNext">+1f</button>
        <button type="button" id="sfPair" disabled title="选择源视频后在本机合成，左侧作品、右侧原片，优先保留原声">生成对比视频</button></div>
      <div class="sgLine" id="sfWipeBar" hidden><label><input type="checkbox" id="sfWipe"> 滑动对比</label>
        <input id="sfSplit" aria-label="对比位置" type="range" min="0" max="100" value="50" disabled></div>
      <section id="sfPairOptions" hidden>
        <div class="sfPairLine"><strong>对比导出</strong><output id="sfPairSummary" aria-live="polite"></output></div>
        <div class="sfPairLine sfPairChecks" id="sfMotionControls">
          <label><input type="checkbox" id="sfAlign">自动校准动作</label>
          <label><input type="checkbox" id="sfSmooth">平滑补帧</label>
          <button type="button" id="sfSolo">另存校准单片</button>
        </div>
        <p id="sfMotionHint"></p>
        <div class="sfPairLine sfPairChecks"><span>合成后</span>
          <label><input type="checkbox" id="sfPairAI"><span id="sfPairActionName">续写并拼接</span></label>
          <label><input type="checkbox" id="sfPairScale">视频超分</label>
        </div>
        <p id="sfPairHint"></p>
      </section>
      <div id="sfInfo" translate="no"></div>
      <div class="sgLine"><button id="sfMaterial">存为素材</button><button id="sfFrame">提取当前帧</button>
        <button id="sfSound">提取声音</button><button id="sfRef">用作动作参考</button><button id="sfFace">局部换脸</button></div>
      <details><summary>实际模型与生成参数</summary>
        <pre id="sfParams" translate="no"></pre><button id="sfCopy">复制参数</button></details>
    </div><div class="sfSide">
      <h3>剪辑</h3>
      <div class="sgLine"><input id="sfStart" type="number" min="0" step="0.01" value="0"><button id="sfIn">设置入点</button>
      <input id="sfEnd" type="number" min="0" step="0.01"><button id="sfOut">设置出点</button></div>
      <div class="sgLine"><button id="sfDetect">检测切镜</button><select id="sfCuts"><option>整段</option></select></div>
      <div class="sgLine"><button id="sfTrim">截取到作品库</button><button id="sfSlice">截取到素材库</button></div>
      <div class="sgLine"><input id="sfRate" type="number" min="0.5" max="2" step="0.05" value="1"><button id="sfSpeed">同步变速 ×</button></div>
      <h3>声音</h3>
      <div class="sgLine"><select id="sfTrack" aria-label="音轨"></select><button id="sfAdd">导入…</button>
        <input id="sfFile" hidden type="file" accept="audio/*,video/*"></div>
      <div class="sgLine"><label for="sfGain" id="sfGainLabel">音量 ×</label><input id="sfGain" type="number" min="0" max="3" step="0.05" value="1">
        <button id="sfOriginal" hidden>原声</button><button id="sfWorkSound" hidden>作品声音</button>
        <button id="sfReplace">替换</button><button id="sfMix">混合</button><button id="sfMute">静音</button></div>
      <p class="sgMuted" id="sfSoundHint" hidden>选中的声音模式用于对比导出。附加音轨从选段开头播放。</p>
      <h3>多帧续写与重新配音</h3>
      <div class="sgLine"><label for="sfAction">任务</label>
        <select id="sfAction"><option value="extend">续写并拼接</option><option value="dub">按提示词重配音</option></select></div>
      <div id="sfLength" class="sgLine"><select id="sfOverlap"><option value="22">22 帧</option><option value="39" selected>39 帧</option><option value="56">56 帧</option><option value="90">90 f · 3.75 s</option></select>
        <label for="sfSeconds">新增秒数</label><input id="sfSeconds" type="number" value="5" min="0.5" max="20" step="0.1"></div>
      <div id="sfCanvas">
        <div class="sgLine"><label for="sfResolution">续写画布</label>
          <select id="sfResolution">
            <option value="auto">自动 · 匹配原片</option>
            <option value="hd">高清 · 1080p 级（云端）</option>
            <option value="standard">标准 · 约 96 万像素</option>
          </select></div>
        <label class="sgLine"><input type="checkbox" id="sfKeepSize" checked>拼接保留原片尺寸</label>
        <div id="sfSizePreview" role="status"></div>
      </div>
      <label class="sgLine" id="sfRefLine" hidden><input type="checkbox" id="sfKeepRefs">沿用原参考图</label>
      <textarea id="sfPrompt" rows="3" maxlength="8000" placeholder="写下紧接着发生的动作，或描述声音"></textarea>
      <p class="sgMuted" id="sfCost"></p>
      <button class="sfGo" id="sfRun">加入生成队列</button>
    </div></div><footer id="sfMsg" role="status"></footer>`;
  document.body.append(dialog);
  const player=$("sfPlayer"), other=$("sfOther"), compare=$("sfCompare");
  const url=n=>API+"/api/output/"+encodeURIComponent(n), asset=n=>API+"/api/asset/"+encodeURIComponent(n);
  let name, settings, info, busy=false;
  function message(t,bad=false){$("sfMsg").textContent=t;$("sfMsg").style.color=bad?"var(--red)":"var(--muted)"}
  function run(fn){return async()=>{
    if(busy)return;
    busy=true;dialog.classList.add("sfBusy");message(tr("正在处理…","Working…"));
    try{await fn()}catch(e){message(e.message,true)}
    finally{busy=false;dialog.classList.remove("sfBusy")}
  }}
  const finish=(op,extra={})=>post("finish",{name,op,...extra});
  const title=x=>{
    const comparison=x.settings?.comparison;
    const label=comparison?.alignment?.applied?
      (comparison.solo?tr("动作校准","Aligned result"):tr("校准对比","Aligned comparison")):x.settings?.mode;
    return x.name.slice(0,-4)+"  ·  "+(label||"");
  };
  const views=player.parentElement;
  let pairAudio="source", previewRange=false;
  const pairActive=()=>!!compare.value&&compare.selectedOptions[0]?.dataset.start!==undefined;
  const modes={source:"sfOriginal",work:"sfWorkSound",replace:"sfReplace",mix:"sfMix",mute:"sfMute"};
  const pairLabels=()=>({source:tr("原声","Original"),work:tr("作品声音","Result audio"),
    replace:tr("替换","Replace"),mix:tr("混合","Mix"),mute:tr("静音","Mute")});
  const inputNumber=id=>$(id).valueAsNumber;
  function editPlan(){
    const start=inputNumber("sfStart"),end=inputNumber("sfEnd"),speed=inputNumber("sfRate");
    const volume=pairAudio==="mute"?1:inputNumber("sfGain");
    const track=["mix","replace"].includes(pairAudio)?$("sfTrack").value:"";
    if(!(start>=0&&end>start&&end<=info.seconds+.001))throw Error(tr("请检查入点和出点","Check the in and out points"));
    if(!(speed>=.5&&speed<=2))throw Error(tr("倍速应在 0.5 到 2 之间","Speed must be between 0.5 and 2"));
    if(!(volume>=0&&volume<=3))throw Error(tr("音量应在 0 到 3 之间","Volume must be between 0 and 3"));
    const frames=Math.round(end*info.fps)-Math.round(start*info.fps);
    if(frames<1)throw Error(tr("至少选择一帧","Select at least one frame"));
    const seconds=Math.max(1,Math.round(frames/speed))/info.fps;
    if(seconds>600)throw Error(tr("变速后的对比视频最长 10 分钟","Maximum retimed length is 10 minutes"));
    return {params:{start,end,speed,volume,audio:pairAudio,track},seconds,width:2*info.width,height:info.height};
  }
  function pairOptions(){
    if(!info||!pairActive())return;
    const ai=$("sfPairAI").checked,scale=$("sfPairScale").checked;
    const align=$("sfAlign").checked;
    $("sfSmooth").disabled=$("sfSolo").disabled=!align;
    $("sfMotionHint").textContent=align?
      tr("导出时在 Mac 分析姿态，以原片为基准调整左侧节奏。单片仅保存校准后的作品。","On export, this Mac matches body poses to retime the left side. Save aligned result exports it alone.")+
      ($("sfSmooth").checked?tr(" 补帧会增加耗时。"," Interpolation takes longer."):""):
      tr("按原时间轴导出，不调整动作节奏。","Use original timestamps without pose alignment.");
    const dub=$("sfAction").value==="dub";
    $("sfPairActionName").textContent=dub?tr("按提示词重配音","AI redub"):tr("续写并拼接","Extend and join");
    const hint=$("sfPairHint"),total=$("sfPairSummary");
    hint.classList.remove("sfWarning");
    total.textContent="";
    try {
      const plan=editPlan(),{start,end,speed,volume,audio,track}=plan.params;
      total.textContent=[start.toFixed(2)+"–"+end.toFixed(2)+" s",speed+"×",plan.seconds.toFixed(2)+" s",
        pairLabels()[audio]+(audio==="mute"?"":" ×"+volume)].join(" · ");
      if(["replace","mix"].includes(audio)&&!track)throw Error(tr("请先选择或导入音轨","Select or import a track first"));
      let note=tr("左右画面和声音同步剪辑，仅在本机合成。","Both sides and audio are edited together on this Mac.");
      if(ai||scale){
        const engine=window.stargateCompute?.engine?.()||"Mac";
        const next=[];
        let size=plan;
        if(ai){
          const task=aiRequest(plan).params;
          if(!dub)size=task.extend_source_size?plan:task;
          const extra=dub?"":" · "+task.overlap+tr(" 帧"," frames")+" · +"+task.seconds+" s · "+dimensions(task)+" → "+dimensions(size);
          next.push($("sfPairActionName").textContent+extra);
        }
        if(scale){
          const config=dialog.pairScale(size);
          next.push(config.label);
        }
        note=tr("先保存本地对比版，再处理副本。","Save the local comparison first, then process a copy. ")+engine+" · "+next.join(" → ");
        if(ai&&dub)note+=tr("。AI 配音会替换副本音轨。"," · AI redub replaces audio on the copy.");
        if(ai&&scale)note+=tr("。请保持工作台开启。"," · Keep the workbench open.");
      }
      hint.textContent=note;
    }catch(e){
      hint.textContent=e.message;hint.classList.add("sfWarning");
    }
  }
  function setAudio(mode){
    pairAudio=mode;
    const paired=pairActive();
    for(const [key,id] of Object.entries(modes)){
      if(paired)$(id).setAttribute("aria-pressed",String(mode===key));
      else $(id).removeAttribute("aria-pressed");
    }
    $("sfGain").disabled=paired&&mode==="mute";
    $("sfGainLabel").textContent=paired&&mode==="mix"?tr("附加音量 ×","Added volume ×"):tr("音量 ×","Volume ×");
    pairOptions();
  }
  function syncPair(){
    const paired=pairActive();
    $("sfPair").disabled=!paired;
    $("sfPairOptions").hidden=$("sfOriginal").hidden=$("sfWorkSound").hidden=!paired;
    $("sfSoundHint").hidden=!paired;
    $("sfSpeed").textContent=paired?tr("预览选段 ×","Preview range ×"):tr("同步变速 ×","Playback speed ×");
    $("sfMix").disabled=$("sfMute").disabled=!paired&&!info?.audio;
    $("sfWorkSound").disabled=!info?.audio;
    setAudio(pairAudio);
  }
  function changeRange(){
    previewRange=false;
    $("sfCuts").value="manual";
    pairOptions();
  }
  for(const id of ["sfStart","sfEnd"])$(id).oninput=changeRange;
  for(const id of ["sfGain","sfRate","sfSeconds","sfPrompt"])$(id).addEventListener("input",pairOptions);
  for(const id of ["sfPairAI","sfPairScale","sfAction","sfOverlap","sfAlign","sfSmooth"])$(id).addEventListener("change",pairOptions);
  dialog.addEventListener("scalechange",pairOptions);
  $("sfOriginal").onclick=()=>setAudio("source");
  $("sfWorkSound").onclick=()=>setAudio("work");
  $("sfTrack").onchange=()=>{
    if(pairActive())setAudio(!$("sfTrack").value?"source":pairAudio==="mix"?"mix":"replace");
  };
  function wipe(){
    const active=$("sfWipe").checked && !other.hidden;
    views.classList.toggle("wipe",active);$("sfSplit").disabled=!active;
    views.style.setProperty("--split",$("sfSplit").value+"%");
  }
  $("sfWipe").onchange=$("sfSplit").oninput=wipe;
  function resetOther(){
    other.pause();other.removeAttribute("src");other.load();other.hidden=true;
    $("sfWipeBar").hidden=true;$("sfPair").disabled=true;wipe();
  }
  function align(force=false){
    if(other.hidden || other.readyState<1)return;
    const t=player.currentTime+Number(compare.selectedOptions[0]?.dataset.start||0);
    if(force || Math.abs(other.currentTime-t)>.11)other.currentTime=Math.min(t,other.duration);
    if(!player.paused && other.paused && t<other.duration)other.play().catch(()=>{});
  }
  compare.onchange=()=>{
    resetOther();syncPair();if(!compare.value)return;
    other.hidden=false;other.src=compare.value;other.playbackRate=player.playbackRate;
    $("sfWipeBar").hidden=false;
    wipe();
  };
  player.onplay=()=>align(true);
  player.onpause=()=>{other.pause();align(true)};
  player.onseeked=()=>align(true);
  player.ontimeupdate=()=>{
    if(previewRange&&player.currentTime>=inputNumber("sfEnd")){previewRange=false;player.pause()}
    align();
  };
  player.onratechange=()=>{other.playbackRate=player.playbackRate};
  other.onloadedmetadata=()=>align(true);
  $("sfBack").onclick=()=>{player.pause();player.currentTime=Math.max(0,player.currentTime-1/info.fps)};
  $("sfNext").onclick=()=>{player.pause();player.currentTime=Math.min(info.seconds,player.currentTime+1/info.fps)};
  function cost(){
    const dub=$("sfAction").value==="dub";
    $("sfLength").hidden=dub;
    $("sfCanvas").hidden=dub;
    const picker=$("sfResolution");
    picker.querySelector('[value="hd"]').disabled=!hdAvailable();
    if(!hdAvailable()&&picker.value==="hd")picker.value="auto";
    if(!dub&&info){
      const canvas=aiSize(info,false);
      const match=keepSize(info);
      $("sfKeepSize").disabled=!canKeepSize(info);
      const joined=match?info:canvas;
      const messages=[tr("生成 ","Generate ")+dimensions(canvas)+tr("　拼接 ","　Join ")+dimensions(joined)];
      if(canvas.width*canvas.height>1344*768)
        messages.push(tr("高清生成需要更多显存和算力。","HD generation uses more VRAM and compute."));
      if(joined.width>canvas.width+16||joined.height>canvas.height+16)
        messages.push(tr("新增画面放大到原片尺寸。","The new footage is scaled up to the source size."));
      if(joined.width+16<canvas.width||joined.height+16<canvas.height)
        messages.push(tr("新增画面会缩小。取消保留原片尺寸可按生成画布输出。","New footage will be downscaled. Uncheck source size to output at render size."));
      if(!canKeepSize(info))messages.push(tr("原片尺寸超出拼接范围，将使用生成画布。","Source dimensions unsupported. Joining at the render size."));
      $("sfSizePreview").textContent=messages.join("\n");
    }
    $("sfRefLine").hidden=dub||!originalPictures().length;
    const refs=$("sfKeepRefs").checked&&!$("sfRefLine").hidden;
    $("sfCost").textContent=dub?tr("生成一条参考视频的声音，保留原片画面。需要完整视频推理，最长 15 秒。","Renders H3 audio from a video reference. Keeps original frames. Full inference, up to 15 s."):
      refs?tr("Ref2VA · 使用原参考图续写，衔接帧只保留一次。","Ref2VA · Continue with original pictures and remove duplicate frames."):
      tr("FL2VA · Euler 20 步。衔接帧参与推理，输出只保留一次，按原片比例适配生成画布。","FL2VA · Euler 20. The overlapping frames appear once. Canvas follows source aspect.");
  }
  function originalPictures(){return settings?.ref_images||settings?.refs?.images||[]}
  $("sfResolution").onchange=$("sfKeepSize").onchange=()=>{cost();pairOptions()};
  $("sfKeepRefs").onchange=$("sfAction").onchange=cost;
  async function choose(selected){
    name=selected;
    settings=state.history.find(x=>x.name===name)?.settings||{};
    $("sfWork").value=name;
    $("sfKeepRefs").checked=false;
    player.pause();resetOther();player.src=url(name);
    $("sfMaster").disabled=true;
    info=await finish("info");
    const saveCopy=!info.master&&settings.mode==="finish";
    $("sfMaster").textContent=saveCopy?tr("另存为…","Save As…"):tr("保存母版…","Save master…");
    $("sfMaster").disabled=!info.master&&!saveCopy;
    $("sfStart").value=0;$("sfEnd").value=info.seconds;
    $("sfRate").value=1;$("sfGain").value=1;$("sfTrack").value="";
    $("sfPairAI").checked=$("sfPairScale").checked=$("sfSmooth").checked=false;
    $("sfAlign").checked=settings.mode==="viggle";
    pairAudio="source";previewRange=false;player.playbackRate=1;
    setCuts([0,info.seconds]);
    const base=String(settings.encoder_path||settings.clip_name||"").split("/").pop();
    const model=[settings.model,settings.model_file].filter((m,i,a)=>m && a.indexOf(m)===i).join(" / ")||settings.mode;
    $("sfInfo").textContent=[info.width+" × "+info.height,info.fps+" fps",info.seconds.toFixed(2)+" s",
      (info.bytes*8/info.seconds/1e6).toFixed(2)+" Mb/s",model,base].filter(Boolean).join("  ·  ");
    $("sfParams").textContent=JSON.stringify(settings,null,2);
    $("sfSound").disabled=$("sfMix").disabled=$("sfMute").disabled=!info.audio;
    compare.replaceChildren(new Option(tr("关闭","Off"),""));
    const source=settings.source_video || settings.refs?.videos?.[0]?.video;
    if(/^[a-f0-9]{32}\.[a-z0-9]+$/.test(source)){
      const opt=new Option(tr("源视频","Source clip"),asset(source));
      opt.dataset.start=Number(settings.swap_start || 0);compare.add(opt);
    }
    for(const row of state.history)if(row.name!==name)compare.add(new Option(title(row),url(row.name)));
    if(compare.options[1]?.dataset.start!==undefined)compare.selectedIndex=1;
    compare.onchange();
    cost();
    const alignment=settings.comparison?.alignment;
    const result=alignment?.applied?tr("动作已校准 · 最大调整 ","Motion aligned · peak shift ")+alignment.max_shift_ms+" ms":
      alignment?tr("未检测到可靠偏移，已保留原时间轴。","No reliable shift detected. Timing preserved."):"";
    message(result||tr("所有剪辑均另存，原片保留。","Edits create a new copy. Your original is preserved."));
  }
  async function sounds(id){
    const items=(await api("/api/materials")).items;
    $("sfTrack").replaceChildren(new Option(tr("从素材库选择音频或视频","Audio or video from Media"),""));
    for (const i of items)if(i.kind!=="image"&&!i.hidden)$("sfTrack").add(new Option(i.name,i.path));
    $("sfTrack").value=id||"";
    $("sfTrack").onchange();
  }
  const openWork=(work,action,parent)=>run(async()=>{
    await loadHistory();
    if(!state.history.length)return toast(tr("请先选择一件视频作品","Select a video first"));
    const selected=state.history.find(x=>work?x.name===work:url(x.name)===$("resultVideo").src.split("?")[0]);
    if(work&&!selected)return toast(tr("作品已移除","Work unavailable"),"error");
    $("sfWork").replaceChildren(...state.history.map(x=>new Option(title(x),x.name)));
    $("resultVideo").pause();dialog.showModal();
    await choose((selected||state.history[0]).name);await sounds();
    if(parent && state.history.some(x=>x.name===parent)){
      compare.value=url(parent);$("sfWipe").checked=true;compare.onchange();
    }
    if(selected&&!work)player.currentTime=$("resultVideo").currentTime;
    if(action){
      const ai=["extend","dub"].includes(action);
      if(ai){
        $("sfAction").value=action;
        $("sfPrompt").value=action==="extend"?(settings.swap_draft||settings.prompt||"").split("||").at(-1).trim():"";
        $("sfKeepRefs").checked=action==="extend"&&!!originalPictures().length;
        cost();
      }
      const target=$(ai?"sfPrompt":action);
      if(target){
        if(action==="sfParams")target.closest("details").open=true;
        target.scrollIntoView({block:"center"});target.focus();
      }
    }
  })();
  open.onclick=()=>openWork();
  $("sfWork").onchange=run(()=>choose($("sfWork").value));
  $("sfClose").onclick=()=>dialog.close();
  dialog.onclose=()=>{player.pause();player.removeAttribute("src");player.load();resetOther()};
  dialog.oncancel=e=>{if(busy)e.preventDefault()};
  $("sfIn").onclick=()=>{$("sfStart").value=player.currentTime.toFixed(4);changeRange()};
  $("sfOut").onclick=()=>{$("sfEnd").value=player.currentTime.toFixed(4);changeRange()};
  function setCuts(cuts){
    const sel=$("sfCuts"),manual=new Option(tr("自定义选段","Custom range"),"manual");
    manual.disabled=true;
    sel.replaceChildren(new Option(tr("整段","Entire clip"),"all"),manual);
    if(cuts.length>2)cuts.slice(1).forEach((end,i)=>sel.add(new Option(cuts[i].toFixed(2)+" – "+end.toFixed(2)+" s",String(i))));
    sel.value=Number($("sfStart").value)===0&&Number($("sfEnd").value)===info.seconds?"all":"manual";
    sel.onchange=()=>{
      const all=sel.value==="all",i=Number(sel.value);
      if(!all&&!Number.isInteger(i))return;
      $("sfStart").value=all?0:cuts[i];$("sfEnd").value=all?info.seconds:cuts[i+1];
      player.currentTime=inputNumber("sfStart");previewRange=false;pairOptions();
    };
  }
  $("sfDetect").onclick=run(async()=>{
    const {cuts}=await finish("scenes");
    setCuts(cuts);message(tr("检测到的镜头数","Detected shots")+" · "+(cuts.length-1));
  });
  async function publish(result){
    if(result.name){await loadHistory();$("sfWork").add(new Option(title({name:result.name,settings:result}),result.name),0);await choose(result.name)}
    const summary=result.comparison?.alignment;
    const note=summary?(summary.applied?tr("动作已校准 · 最大调整 ","Motion aligned · peak shift ")+summary.max_shift_ms+" ms":
      tr("未检测到可靠偏移，保留原时间轴","No reliable shift detected. Timing preserved"))+" · ":"";
    message(note+(result.name?tr("已另存到作品库","Saved in gallery"):tr("已存到素材库","Added to Media"))+" · "+(result.name||result.path));
  }
  for(const [id,op] of [["sfTrim","excerpt"],["sfSlice","slice"]]){
    $(id).onclick=run(async()=>publish(await post("storyboard",{op,name,start:+$("sfStart").value,end:+$("sfEnd").value})));
  }
  for(const [id,op] of [["sfFrame","frame"],["sfMaterial","material"],["sfSound","audio"],["sfMute","mute"],["sfSpeed","speed"],["sfReplace","replace"],["sfMix","mix"]]){
    $(id).onclick=run(async()=>{
      if(pairActive()){
        if(["replace","mix","mute"].includes(op)){setAudio(op);message(tr("已更新对比音轨设置","Comparison audio updated"));return}
        if(op==="speed"){
          const {params}=editPlan();
          previewRange=true;player.currentTime=params.start;player.playbackRate=params.speed;
          other.playbackRate=params.speed;align(true);await player.play();
          message(tr("正在预览选段和倍速，音轨设置在导出时生效","Previewing range and speed. Audio changes apply on export."));return;
        }
      }
      const result=await finish(op,{time:player.currentTime,speed:+$("sfRate").value,track:$("sfTrack").value,volume:+$("sfGain").value});
      await publish(result);if(op==="audio")await sounds(result.path);
    });
  }
  $("sfAdd").onclick=()=>$("sfFile").click();
  $("sfFile").onchange=run(async()=>{const f=$("sfFile").files[0];if(!f)return;$("sfFile").value="";await sounds(await uploadRefFile(f));message(tr("已导入音轨","Track imported"))});
  const exportComparison=solo=>run(async()=>{
    if(!pairActive())return;
    const plan=editPlan(),edit=plan.params;
    if($("sfAlign").checked){
      edit.align=true;
      edit.smooth=$("sfSmooth").checked;
      edit.solo=solo;
    }else if(solo)return;
    if(["mix","replace"].includes(edit.audio)&&!edit.track)
      throw Error(tr("请先选择或导入音轨","Select or import a track first"));
    const ai=!solo&&$("sfPairAI").checked?aiRequest(plan):null;
    const size=ai?.params.finish_op==="extend"&&!ai.params.extend_source_size?ai.params:plan;
    const scale=!solo&&$("sfPairScale").checked?dialog.pairScale(size):null;
    const version=computeVersion;
    player.pause();
    message(edit.align?tr("正在本机匹配人体动作并导出…","Matching body motion and exporting on this Mac…"):
      tr("正在本机合成左右同屏…","Exporting side by side on this Mac…"));
    const result=await finish("pair",edit);
    await publish(result);
    if(!ai&&!scale)return;
    try{
      if(version!==computeVersion)throw Error(tr("计算资源已变化，请重新确认","Compute settings changed. Review them first."));
      const first=ai||scale.body;
      const id=await enqueue(result.name,first,ai?ai.params.prompt:scale.label);
      if(ai&&scale)pendingScale.set(id,{...scale,version});
      dialog.close();
      toast(tr("本地对比版已保存，后续处理已排队","Comparison saved locally. Follow-up queued."),"success");
    }catch(e){throw Error(tr("本地对比版已保存，未启动后续处理 · ","Comparison saved locally. Follow-up skipped · ")+e.message)}
  });
  $("sfPair").onclick=exportComparison(false);
  $("sfSolo").onclick=exportComparison(true);
  $("sfMaster").onclick=()=>window.webkit.messageHandlers.folders.postMessage((info.master?"saveMaster:":"saveVideo:")+name);
  $("sfCopy").onclick=async()=>{
    try{await navigator.clipboard.writeText($("sfParams").textContent);message(tr("已复制","Copied"))}
    catch{const r=document.createRange();r.selectNodeContents($("sfParams"));getSelection().removeAllRanges();getSelection().addRange(r);message(tr("已选中参数，按 ⌘C 复制","Press ⌘C to copy"))}
  };
  $("sfRef").onclick=run(async()=>{
    if(state.refAssets.videos.length>=REF_LIMITS.videos)throw Error(tr("参考视频已满","Video slots full"));
    const {path}=await finish("material");
    state.refAssets.videos.push({path,vurl:asset(path),file:{name}});
    dialog.close();document.querySelector('.seg[data-mode="ref2v"]').click();renderRefs();
  });
  $("sfFace").onclick=run(async()=>{
    const {path}=await finish("material");
    await swapStudio.fixFace(path,settings.ref_images||settings.refs?.images||[]);
    dialog.close();
  });
  function dimensions(v){return v.width+" × "+v.height}
  function hdAvailable(){
    return ["colab","deepinfra_ssh","hyperstack"].includes(window.stargateCompute?.provider?.());
  }
  function canKeepSize({width:w,height:h}){
    return w%2===0&&h%2===0&&Math.max(w,h)<=4096&&w*h<=4096*2160;
  }
  function keepSize(video){return $("sfKeepSize").checked&&canKeepSize(video)}
  function aiSize({width:w,height:h},dub){
    if(dub){
      const scale=Math.min(1,Math.sqrt(500000/(w*h)));
      const dim=v=>Math.max(256,Math.min(2048,Math.round(v*scale/32)*32));
      return {width:dim(w),height:dim(h)};
    }
    const mode=$("sfResolution").value;
    const hd=hdAvailable()&&mode!=="standard";
    const limit=hd?2100000:1344*768;
    const scale=Math.min(hd&&mode==="hd"?Infinity:1,2048/Math.max(w,h),
      Math.sqrt((hd?limit:960000)/(w*h)));
    const dim=v=>Math.max(128,Math.round(v*scale/32)*32);
    let width=dim(w),height=dim(h);
    // Independently rounding both sides up can exceed the planner's area cap.
    while(width*height>limit){
      if(width/w>=height/h)width-=32;
      else height-=32;
    }
    return {width,height};
  }
  function aiRequest(video){
    const prompt=$("sfPrompt").value.trim(), dub=$("sfAction").value==="dub";
    if(!prompt)throw Error(tr("请填写动作或声音提示词","Describe the action or sound"));
    const keep=!dub&&video===info&&$("sfKeepRefs").checked&&originalPictures().length;
    const variant=dub||keep?"ref2va":"fl2va";
    const options=state.models.filter(m=>m.available && m.family==="minimax-h3" && m.variant===variant && (!m.remix||keep));
    const m=(keep&&options.find(m=>m.name===settings.model))||options.find(m=>m.preferred)||options[0];
    if(!m)throw Error(tr("缺少对应的 H3 模型","H3 model unavailable"));
    if(["deepinfra","runpod","modal"].includes(window.stargateCompute?.provider?.()))
      throw Error(tr("续写和重配音请选择 Mac、Colab、Hyperstack 或 DeepInfra SSH","Select Mac, Colab, Hyperstack or DeepInfra SSH for extension or AI redub."));
    const seconds=dub?video.seconds:inputNumber("sfSeconds"),overlap=Number($("sfOverlap").value);
    if(dub&&!(seconds>=.2&&seconds<=15.05))throw Error(tr("重配音需要 0.2–15 秒的视频，请调整选段或倍速","Redubbing requires 0.2–15 s. Adjust the range or speed."));
    if(!dub&&(overlap===90||Math.round(seconds*24)+overlap>362)&&window.stargateCompute?.usesWorkbench())
      throw Error(tr("90 帧衔接和分窗续写仅支持本机 Metal","90-frame overlap and multi-window extensions require local Metal."));
    if(!dub&&(!(seconds>=.5&&seconds<=20)||video.seconds*24<overlap+1))
      throw Error(tr("请检查新增秒数和衔接帧数，衔接时长须短于选段","Check the added duration and overlap. The overlap must fit the retimed selection."));
    const p={mode:dub?"ref2v":"t2v",finish_op:dub?"dub":"extend",prompt,...aiSize(video,dub),
      seconds,quality:"native",steps:20,sampler_name:"euler",seed:-1,duration_mode:"manual",overlap};
    if(!dub&&keepSize(video))p.extend_source_size=true;
    if(keep){
      p.mode="ref2v";p.refs={images:originalPictures().slice(),videos:[],audios:[]};
      const adapter=state.loras.find(l=>l.name===settings.lora_name&&l.pika&&l.available!==false);
      if(adapter){p.lora_name=adapter.name;p.lora_strength=settings.lora_strength??1;p.steps=6}
      if(/<(Video|Audio)\s*\d+>/i.test(prompt))throw Error(tr("续写只沿用参考图，请移除旧视频和音频标签","Remove old video and audio tags. Only pictures carry over."));
    }
    if(dub){
      p.prompt="<Video 1> "+prompt;
      const acc=state.loras.find(l=>l.pika);
      if(acc){p.lora_name=acc.name;p.steps=6}
    }
    return {params:p,model:m.name};
  }
  const pendingScale=new Map();
  let computeVersion=0;
  window.addEventListener("computechange",()=>{computeVersion++;cost();pairOptions()});
  async function enqueue(source,body,label){
    const p=body.params;
    if(p.mode==="metal_scale"||p.mode==="viggle_2x")p.source_video=source;
    else{
      p.finish_source=source;
      if(p.finish_op==="dub"){
        const {path}=await post("finish",{name:source,op:"material"});
        p.refs={images:[],videos:[{video:path}],audios:[]};
        p.lora_strength=1;
      }
    }
    const job=await window.stargateCompute.submit(body);
    if(!job.job_id)throw Error(job.error||tr("提交失败","Could not queue"));
    state.currentJob=job.job_id;state.activeJobs.push(job.job_id);
    addGenPlaceholder(job.job_id,label);
    startJobPolling();syncGenerateButton();
    return job.job_id;
  }
  async function onJobSettled(id,status){
    const next=pendingScale.get(id);
    if(!next)return;
    pendingScale.delete(id);
    if(status?.status!=="done")return;
    try{
      if(next.version!==computeVersion)throw Error(tr("计算资源已变化，请手动超分","Compute settings changed. Upscale manually."));
      const file=status.result?.videos?.[0]?.filename;
      if(!file)throw Error(tr("找不到前一步生成的视频","Previous output unavailable"));
      await enqueue(file,next.body,next.label);
      toast(tr("对比视频已加入超分队列","Comparison queued for upscaling"),"success");
    }catch(e){toast(tr("前一步已保留，未启动超分 · ","Previous output kept. Upscale skipped · ")+e.message,"error")}
  }
  $("sfRun").onclick=run(async()=>{
    const ai=aiRequest(info);
    await enqueue(name,ai,ai.params.prompt);
    dialog.close();
    toast(tr("已加入生成队列","Queued"),"success");
  });
  // Presets only carry the current adapter stack, never attached audio or guide files.
  const adapters=()=>stacks[key()].map(({name,strength})=>({name,strength}));
  function setAdapters(items){stacks[key()]=items.map(({name,strength})=>({name,strength}));sync()}
  return {sync,restore,addParams,onJobSettled,openWork,adapters,setAdapters,assetRefs:()=>track};
})();
