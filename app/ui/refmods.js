// RefMod latents are not exposed to the text encoder and take no prompt tags.
const refModUI=(()=>{
  Object.assign(studioEnglish,{
    "RefMod 参考特征":"RefMod reference latents","提取新特征":"Extract reference","使用下方文件":"Use selected files",
    "RefMod 不占用提示词编号。请同时保留至少一张普通图片或一段视频。":"RefMods have no prompt tags. Keep at least one regular image or video.",
    "特征名称":"Reference name","完整精度":"Full latent","压缩特征":"Compressed","提取来源":"Extract from",
    "上传图片、视频或音频":"Choose images, video or audio","当前人物图或参考图":"Current subject or reference images",
    "首条视频":"First video","首条音频":"First audio","源图短边上限":"Short edge limit","视频采样帧上限":"Max video frames",
    "音频时长上限（秒）":"Max audio duration (s)","池化长边":"Pooling grid","优化步数":"Refinement steps",
    "选择参考特征":"Choose a RefMod","添加特征":"Add RefMod","提取并保存":"Extract and save",
    "停止提取":"Stop extraction","扫描目录":"Rescan folder","正在提取":"Extracting","已保存":"Saved",
    "请选择一份参考特征":"Choose a RefMod first","请填写特征名称":"Enter a reference name",
    "请选择源素材":"Choose source material","参考特征重复或超出上限":"Duplicate or too many references",
    "请检查 RefMod 强度":"Check RefMod strength","还没有参考特征":"No RefMods yet",
    "可加入 1–32 张图、一条完整视频或一条音频。音频须为 2–15 秒，使用完整精度。":"Choose 1–32 images, one whole video or one audio clip. Audio supports 2–15 s and uses full latents.",
    "RefMod 强度":"RefMod strength","RefMod 份数":"RefMod copies","跳过无效文件":"Skipped invalid files","正在读取素材":"Reading source files",
    "本机特征目录":"Local RefMod folder","参考生成与 Metal 人物替换共用此目录。":"Used by References and Metal Character Swap.",
    "提取后添加到当前任务":"Add to this draft when ready","已停止":"Stopped","提取参数":"Extraction options"
  });
  const post=(action,extra={})=>api("/api/refmods",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action,...extra})});
  const host=document.createElement("div");
  host.className="swControls";
  host.style.display="none";
  host.innerHTML=`
    <details id="rmBox">
      <summary>RefMod 参考特征 <span id="rmCount"></span></summary>
      <div class="swControls">
        <div class="swHint">RefMod 不占用提示词编号。请同时保留至少一张普通图片或一段视频。</div>
        <label>选择参考特征<select id="rmCatalog" translate="no"></select></label>
        <div class="swButtons"><button type="button" id="rmAdd">添加特征</button>
          <button type="button" id="rmScan">扫描目录</button></div>
        <div id="rmLayers" class="swControls"></div>
        <span id="rmSkip" class="swHint"></span>
        <details id="rmNew">
          <summary>提取新特征</summary>
          <div class="swControls">
            <label>特征名称<input type="text" id="rmName" maxlength="36" autocomplete="off"></label>
            <label>提取来源<select id="rmSource">
              <option value="file">上传图片、视频或音频</option><option value="picture">当前人物图或参考图</option>
              <option value="video">首条视频</option><option value="audio">首条音频</option></select></label>
            <input type="file" id="rmFiles" multiple accept="video/*,audio/*,image/*">
            <div class="swHint">可加入 1–32 张图、一条完整视频或一条音频。音频须为 2–15 秒，使用完整精度。</div>
            <label class="swCheck"><input type="checkbox" id="rmCompact">压缩特征</label>
            <details><summary>提取参数</summary><div class="swGrid">
              <label>源图短边上限<select id="rmCap"><option>384</option><option selected>576</option><option>768</option><option>1024</option></select></label>
              <label>视频采样帧上限<select id="rmFrames"><option>5</option><option selected>22</option><option>39</option><option>56</option></select></label>
              <label>音频时长上限（秒）<input type="number" id="rmSeconds" min="2" max="15" value="15"></label>
              <label>池化长边<select id="rmPool" disabled><option>8</option><option selected>16</option><option>24</option><option>32</option></select></label>
              <label>优化步数<input type="number" id="rmSteps" value="20" min="0" max="200" disabled></label>
            </div></details>
            <label class="swCheck"><input type="checkbox" id="rmAuto" checked>提取后添加到当前任务</label>
            <div class="swButtons"><button id="rmStart" type="button">提取并保存</button>
              <button type="button" id="rmStop" hidden>停止提取</button></div>
          </div>
        </details>
        <output id="rmStatus" aria-live="polite"></output>
        <details><summary>本机特征目录</summary><div class="swHint">参考生成与 Metal 人物替换共用此目录。</div>
          <output translate="no" id="rmFolder" style="user-select:text;-webkit-user-select:text"></output></details>
      </div>
    </details>`;
  $("vigglePanel").after(host);
  const records={ref2v:[],viggle:[]};
  const current=()=>records[state.mode]||[];
  let items=[],timer=0,bound=false,applyTarget=null;
  const key=r=>JSON.stringify([r.file,r.member]);
  const describe=r=>r.name+" · "+r.kind+" · "+(r.compressed?"C":"F")+" · "+r.tokens+" tok"+(r.member>=0?" · #"+(r.member+1):"");
  const hint=text=>$("rmStatus").textContent=text;
  function render(){
    const layers=$("rmLayers");
    layers.replaceChildren();
    $("rmCount").textContent=current().length?" · "+current().length:"";
    for(const row of current()){
      const cell=document.createElement("div"),name=document.createElement("span");
      cell.className="swAsset";
      cell.style.gridTemplateColumns="minmax(0,1fr) 68px 54px auto";
      const found=items.find(item=>key(item)===key(row));
      name.textContent=found?describe(found):row.file;
      name.title=row.file;
      name.setAttribute("translate","no");
      const weight=document.createElement("input");
      Object.assign(weight,{type:"number",min:".01",max:"1",step:".01",value:row.strength});
      weight.setAttribute("aria-label","RefMod 强度");
      weight.oninput=()=>{row.strength=weight.valueAsNumber};
      weight.title="RefMod 强度";
      const copies=document.createElement("select");
      copies.title="RefMod 份数";copies.setAttribute("aria-label",copies.title);
      for(let n=1;n<=4;n++)copies.add(new Option(n+"×",n));
      copies.value=row.copies||1;copies.onchange=()=>row.copies=+copies.value;
      const remove=document.createElement("button");
      remove.type="button";remove.textContent="移除";
      remove.onclick=()=>{records[state.mode]=current().filter(r=>row!==r);render()};
      cell.append(name,weight,copies,remove);layers.append(cell);
    }
  }
  async function scan(select){
    const data=await post("list");
    items=data.items;
    $("rmFolder").textContent=data.folder;
    $("rmSkip").textContent=data.skipped.length?"⚠ "+data.skipped.join(", "):"";
    const picker=$("rmCatalog"),prior=picker.value;
    picker.replaceChildren(...items.map(row=>new Option(describe(row),key(row))));
    const chosen=items.find(row=>row.file===select||(!select&&key(row)===prior));
    if(chosen)picker.value=key(chosen);
    $("rmAdd").disabled=!items.length;
    if(!items.length)picker.add(new Option("—","",false,true));
    render();
  }
  const fail=err=>hint(err.message||String(err));
  function schedule(){
    clearTimeout(timer);
    timer=setTimeout(()=>check().catch(err=>{fail(err);if(bound)schedule()}),1100);
  }
  async function check(info){
    const status=info||await post("status");
    $("rmStart").disabled=status.running;
    $("rmStop").hidden=!status.running;
    const completed=bound&&!status.running;
    bound=status.running;
    if(bound){
      $("rmNew").open=true;schedule();
    }else clearTimeout(timer);
    if(completed&&status.saved){
      await scan(status.saved);
      const row=items.find(i=>i.file===status.saved);
      if(row&&applyTarget?.length<12&&!applyTarget.some(x=>key(x)===key(row))){
        applyTarget.push({file:row.file,member:row.member,strength:1});render();
      }
    }
    if(!bound)applyTarget=null;
    hint(status.error||status.message||(items.length?"":"还没有参考特征"));
  }
  function mode(){
    const visible=state.mode==="ref2v"||(state.mode==="viggle"&&swapStudio.native());
    host.style.display=visible?"flex":"none";
    if(visible){
      $("rmSource").querySelector('[value="audio"]').disabled=state.mode==="viggle";
      if($("rmSource").selectedOptions[0]?.disabled)$("rmSource").value="file";
      $("rmFiles").style.display=$("rmSource").value==="file"?"block":"none";
      render();
    }
  }
  $("swEngine").addEventListener("change",mode);
  new MutationObserver(mode).observe($("swNative"),{attributes:true,attributeFilter:["hidden"]});
  $("rmBox").ontoggle=async()=>{
    if(!$("rmBox").open)return;
    try{await scan();await check()}catch(err){fail(err)}
  };
  $("rmSource").onchange=mode;
  $("rmCompact").onchange=()=>{$("rmPool").disabled=$("rmSteps").disabled=!$("rmCompact").checked};
  $("rmScan").onclick=()=>scan().catch(fail);
  $("rmAdd").onclick=()=>{
    const row=items.find(i=>key(i)===$("rmCatalog").value);
    if(!row)return hint("请选择一份参考特征");
    if(current().length>=12||current().some(i=>key(i)===key(row)))return hint("参考特征重复或超出上限");
    current().push({file:row.file,member:row.member,strength:1});hint("");render();
  };
  $("rmStart").onclick=async()=>{
    const name=$("rmName").value.trim();
    if(!name)return hint("请填写特征名称");
    const params={name,compressed:$("rmCompact").checked,cap:+$("rmCap").value,frames:+$("rmFrames").value,
      seconds:+$("rmSeconds").value,pool:+$("rmPool").value,steps:+$("rmSteps").value};
    const source=$("rmSource").value,swap=state.mode==="viggle";
    let inputs=[];
    $("rmStart").disabled=true;
    try{
      if(source==="file"){
        const files=[...$("rmFiles").files];
        if(files.length>32||(files.length>1&&files.some(f=>!f.type.startsWith("image/"))))
          return hint("可加入 1–32 张图、一条完整视频或一条音频。音频须为 2–15 秒，使用完整精度。");
        hint("正在读取素材");
        for(const f of files)inputs.push(await uploadRefFile(f));
      }else if(source==="picture"){
        inputs=(swap?state.viggle.refs:state.refAssets.images).filter(Boolean).map(v=>v.path);
      }else if(source==="video"){
        inputs=[(swap?state.viggle.source:state.refAssets.videos[0])?.path].filter(Boolean);
      }else inputs=state.refAssets.audios.slice(0,1).map(v=>v.path);
      if(!inputs.length)return hint("请选择源素材");
      const target=$("rmAuto").checked?records[swap?"viggle":"ref2v"]:null;
      const status=await post("extract",{...params,inputs});
      bound=true;applyTarget=target;
      await check(status);
    }catch(err){fail(err)}
    finally{$("rmStart").disabled=bound}
  };
  $("rmStop").onclick=()=>post("stop").then(check).catch(fail);
  function apply(params){
    if(!current().length||(state.mode==="viggle"&&!swapStudio.native()))return;
    params.refmods=current().map(row=>{
      if(!(row.strength>=.01&&row.strength<=1))throw Error("请检查 RefMod 强度");
      return {...row};
    });
  }
  function restore(settings){
    if(!records[settings.mode])return;
    records[settings.mode]=(settings.refmods||[]).map(row=>({...row}));
    mode();queueMicrotask(mode);$("rmBox").open=!!current().length;
  }
  return {apply,restore,mode};
})();
