// Save an allowlist of workbench controls. Never restore source files, credentials,
// compute providers or job state from imported JSON.
const inspirationPresets = (() => {
  const magi = {miAspect:"aspect",miRes:"resolution",miFps:"fps",miSec:"seconds",
    miSteps:"steps",miSeed:"seed",miPower:"magi_lora"};
  const swap = {swEngine:"swEngine",swGoal:"swGoal",swSeed:"seed",swPreset:"swPreset",
    swExtra:"swExtra",swStrength:"swStrength",swWeight:"swWeight",swWindow:"swWindow",swRefSize:"ref_size",swMask:"swMask",swBlur:"swBlur"};
  const h3 = {width:"width",height:"height",steps:"steps",seed:"seed",sampler:"sampler_name",
    loraSelect:"lora_name",loraStrength:"lora_strength",xaCFG:"cfg",xaNegative:"negative_prompt",xaCurve:"curve",sgSize:"ref_size"};
  const controls = s => window.magiStudio.isModel(s.model) ? magi : s.mode==="viggle" ? swap : h3;
  function capture(){
    const s={mode:state.mode,model:$("modelSelect").value};
    if(!s.model || state.catalogLoading)return null;
    const fields=controls(s);
    for(const [id,key] of Object.entries(fields)){
      const input=$(id);
      if(!input)continue;
      const numeric=["number","range"].includes(input.type)||["miRes","miFps","miSteps","swWindow"].includes(id);
      s[key]=numeric ? (input.value===""&&key==="seed"?-1:Number(input.value)) : input.value;
    }
    if(fields===magi)s.magi_second=$("miSecond").checked;
    else {
      s.quality=$("macExport").value;
      if(fields===swap){
        s.short_edge=Number(document.querySelector("#vgQuality .active")?.dataset.se || 576);
        if(s.swMask==="file")delete s.swMask;
        if(s.swEngine==="metal"){
          const adapter=swapStudio.preset(s.swPreset);
          s.steps=adapter?.steps||Number(s.swPreset);
          s.lora_name=adapter?.name||"";
          s.sampler_name=s.swPreset==="lcm"?"lcm":"euler";
        }else{
          for(const k of ["swPreset","swExtra","swStrength","swWeight","swWindow","swMask","swBlur","ref_size"])delete s[k];
        }
      } else {
        s.extra_loras=studioTools.adapters();
        s.tela_curve=workspaceTools.samplingCurve();
        const d=$("duration").value;
        s.duration_mode=["auto","frames"].includes(d)?d:"manual";
        if(d==="frames")s.frames=Number($("woCount").value);
        if(s.duration_mode==="manual")s.seconds=Number(d);
      }
    }
    if(fields!==magi){
      for(const [id,key] of Object.entries({clipSelect:"clip_name",vaeVideo:"vae_video",vaeAudio:"vae_audio"}))
        if($(id)?.value)s[key]=$(id).value;
    }
    return s;
  }
  function valid(s){
    const has=(id,value)=>value===undefined || [...$(id).options].some(o=>o.value===String(value));
    if(state.catalogLoading||!has("modelSelect",s.model)||!has("macExport",s.quality))return false;
    const fields=controls(s);
    for(const [id,key] of Object.entries(fields)){
      if(s[key]!==undefined && id!=="swExtra" && $(id)?.options && !has(id,s[key]))return false;
    }
    if(fields===magi)return window.magiStudio.supports(s.mode) &&
      (s.seconds===undefined || s.seconds>=1 && s.seconds<=15 && Number.isInteger(2*s.seconds));
    if(!has("clipSelect",s.clip_name)||!has("vaeVideo",s.vae_video)||!has("vaeAudio",s.vae_audio))return false;
    const model=state.models.find(m=>m.name===s.model && m.available!==false && m.variant===variantForMode(s.mode));
    if(!model)return false;
    const bf=s.model===window.precisionStudio?.model;
    if(bf && (window.stargateCompute?.provider?.()!=="hyperstack" || window.stargateCompute?.tela?.() ||
       !(s.mode==="ref2v"||s.mode==="viggle"&&s.swEngine==="metal")))return false;
    const available=l=>l.available!==false;
    if(fields===swap){
      if(s.short_edge!==undefined && ![...document.querySelectorAll("#vgQuality .vq")].some(b=>+b.dataset.se===s.short_edge))return false;
      if(model.family!=="minimax-h3" || (s.swEngine==="viggle"&&(model.remix||model.format!=="safetensors")))return false;
      if(s.swExtra&&!state.loras.some(l=>available(l)&&l.name===s.swExtra&&l.extra&&l.variant==="ref2v"))return false;
      if(s.lora_name && swapStudio.preset(s.swPreset||"")?.name!==s.lora_name)return false;
      return !s.swPreset || !!Number(s.swPreset) || (!bf&&!!swapStudio.preset(s.swPreset)&&
        (s.swPreset!=="fusion8" || model.fusion_base));
    }
    if(s.steps>8 && model.family==="hyperflow")return false;
    if(s.clip_name===window.precisionStudio?.clip && !bf)return false;
    if(s.duration_mode==="frames"&&!s.frames || s.duration_mode==="manual"&&!s.seconds)return false;
    const variant=s.mode==="ref2v"?"ref2v":"fl2v";
    if(s.extra_loras?.some(x=>!state.loras.some(l=>available(l)&&l.extra&&l.variant===variant&&l.name===x.name)))return false;
    if(!s.lora_name)return true;
    const l=state.loras.find(l=>available(l)&&l.name===s.lora_name);
    return !!(l && !bf && model.family!=="hyperflow" && (l.variant==="ref2v")===(s.mode==="ref2v")
      && (!l.fusion||model.fusion_base));
  }
  function restore(s){
    const fields=controls(s);
    if(!state.expertMode){
      $("expertToggle").checked=true;
      $("expertToggle").dispatchEvent(new Event("change",{bubbles:true}));
    }
    if(fields===swap && s.swEngine)$("swEngine").value=s.swEngine;
    state.mode=s.mode;
    document.querySelectorAll(".seg").forEach(b=>b.classList.toggle("active",b.dataset.mode===s.mode));
    updateModeUI();
    selectModelForMode(false,s.model);
    if(fields===swap)swapStudio.refresh();
    for(const [id,key] of Object.entries(fields)){
      if($(id) && s[key]!==undefined)$(id).value=String(s[key]);
    }
    if(fields===magi){
      $("miSecond").checked=!!s.magi_second;
      window.magiStudio.refresh();
      return;
    }
    if(s.quality)$("macExport").value=s.quality;
    for(const [id,key] of Object.entries({clipSelect:"clip_name",vaeVideo:"vae_video",vaeAudio:"vae_audio"}))
      if(s[key])$(id).value=s[key];
    updatePathLabel(state.currentModel);
    if(fields===swap){
      if(s.short_edge)document.querySelectorAll("#vgQuality .vq").forEach(b=>b.classList.toggle("active",Number(b.dataset.se)===s.short_edge));
      swapStudio.refresh();
      return;
    }
    if(s.width && s.height){
      setDims([s.width,s.height]);
      document.querySelectorAll(".quality").forEach(b=>b.classList.toggle("active",Math.abs(+b.dataset.mp-s.width*s.height/1e6)<.025));
      document.querySelectorAll(".ratio").forEach(b=>{
        const [w,h]=b.dataset.ratio.split(":").map(Number);
        b.classList.toggle("active",Math.abs(s.width/s.height*h/w-1)<.04);
      });
    }
    if(s.duration_mode==="frames"||s.duration_mode==="auto"){
      if(s.frames)$("woCount").value=s.frames;
      $("duration").value=s.duration_mode;
    }else if(s.seconds)restoreTiming(s);
    studioTools.setAdapters(s.extra_loras||[]);
    workspaceTools.preset(s.tela_curve==="turbo8"?"turbo":s.tela_curve||"");
    $("duration").dispatchEvent(new Event("change",{bubbles:true}));
    $("stepsVal").textContent=$("steps").value;
    $("loraStrengthVal").textContent=Number($("loraStrength").value).toFixed(2);
    updateAdapters();
  }
  return {capture,valid,restore};
})();

const inspirationLibrary=(()=>{
  const dialog=$("inspOverlay"),page=$("inspPage"),list=$("inspList"),query=$("inspQuery");
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  const make=(tag,text="",cls="")=>{
    const node=document.createElement(tag);
    if(cls)node.className=cls;
    if(text)node.textContent=text;
    return node;
  };
  const user=(tag,text,cls)=>{
    const node=make(tag,text,cls);
    node.setAttribute("translate","no");
    return node;
  };
  function button(text,action,cls="",id=""){
    const b=make("button",text,cls);
    b.type="button";if(id)b.id=id;
    b.onclick=action;
    return b;
  }
  const row=(...nodes)=>{const r=make("div","","ip-row");r.append(...nodes);return r};
  const video=name=>/\.(mp4|mov|m4v|webm|mkv|avi)$/i.test(name);
  const endpoint="/api/inspiration";
  let data,loading,busy=false,category="",favorites=false,dirty=false,objectURL;
  let displayed=80;
  const cats=()=>data.library.categories;
  function notice(text="",error=false){
    const bar=$("inspNotice");
    bar.hidden=!text;bar.textContent=text;bar.classList.toggle("error",error);
  }
  function status(){
    for(const id of ["inspExport","inspImport","inspAdd","inspManage","inspCurrent"])$(id).disabled=!data||busy;
    $("inspCurrent").disabled ||= !$("prompt").value.trim();
    for(const el of [page,$("inspBrowse")])el.inert=busy;
    $("btnInspClose").disabled=busy;
  }
  async function load(){
    if(loading)return loading;
    loading=api(endpoint).then(result=>{
      if(!Array.isArray(result.library?.categories))throw Error(tr("无法读取灵感库","Unable to read the library"));
      data=result;
    }).catch(e=>{data=null;notice(e.message,true)}).finally(()=>{loading=null;status()});
    return loading;
  }
  async function run(fn){
    if(busy)return;
    busy=true;status();notice();
    try{await fn()}catch(e){notice(e.message||String(e),true)}
    finally{busy=false;status()}
  }
  async function change(body){
    const result=await api(endpoint,{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({revision:data.revision,...body})});
    data=result;
    if(result.conflict){
      if(body.action==="save"){
        const title=$("inspName").value, text=$("inspText").value;
        // Keep the edits on screen as a new draft. Never overwrite the other window's changes.
        editor(null,null,false);
        $("inspName").value=title;$("inspText").value=text;dirty=true;
        throw Error(tr("其他窗口已更新灵感库。已保留文字作为新草稿，请重新选择分类、参数和预览。",
          "Library changed. Text kept as a new draft. Choose the category, settings and preview again."));
      }
      browse();
      throw Error(tr("其他窗口已修改灵感库，已重新加载。请核对后重试。","The library changed in another window. Review the refreshed list and retry."));
    }
    return result;
  }
  function release(){
    mediaViews.release(page);
    if(objectURL)URL.revokeObjectURL(objectURL);
    objectURL=null;
  }
  function resetPage(){
    release();page.replaceChildren();page.hidden=true;dirty=false;
    $("inspBrowse").hidden=false;$("inspExport").hidden=$("inspImport").hidden=false;
    notice();
  }
  function discard(){
    return !dirty||window.confirm(tr("放弃尚未保存的修改？","Discard unsaved changes?"));
  }
  function close(){
    if(busy||!discard())return;
    resetPage();list.replaceChildren();dialog.style.display="none";
    if(dialog.open)dialog.close();
  }
  function subpage(title,...buttons){
    resetPage();page.hidden=false;$("inspBrowse").hidden=true;
    $("inspExport").hidden=$("inspImport").hidden=true;
    page.append(row(make("h4",title),button(tr("返回","Back"),()=>{if(discard())browse()},"","inspBack"),...buttons));
    summary();
    $("inspFoot").textContent=tr("仅保存在本机 · 预览使用素材库中的文件，JSON 不包含媒体文件。",
      "Stored locally · Previews use local media. JSON does not include media files.");
  }
  function summary(){
    const total=cats().reduce((n,c)=>n+c.items.length,0);
    $("inspCount").textContent=total+" 条 · "+cats().length+" 个分类";
  }
  function browse(preserve=false){
    if(!preserve)displayed=80;
    resetPage();
    if(!data)return;
    if(!cats().some(c=>c.id===category))category="";
    summary();
    const nav=$("inspCats");
    const position=nav.scrollTop;
    const tab=(label,cat,fav,n)=>{
      const active=category===cat&&favorites===fav;
      const b=button("",()=>{category=cat;favorites=fav;notice();browse()},"insp-cat"+(active?" active":""));
      b.append(make("span",label),make("small",String(n)));
      b.title=label;b.setAttribute("aria-pressed",String(active));
      return b;
    };
    const all=cats().flatMap(c=>c.items);
    nav.replaceChildren(tab(tr("全部灵感","All prompts"),"",false,all.length),
      tab(tr("★ 我的收藏","★ Favorites"),"",true,all.filter(i=>i.favorite).length),make("hr"),
      ...cats().map(c=>tab(c.name,c.id,false,c.items.length)));
    nav.scrollTop=position;
    const credit=(data.library.sources||[]).map(s=>s.name+(s.license?" ("+s.license+")":"")).join(" / ");
    $("inspFoot").replaceChildren(make("span",tr("点击正文插入文字 · 应用会替换提示词并恢复已存参数","Click text to insert · Apply replaces the prompt and restores saved settings")));
    if(credit)$("inspFoot").append(make("br"),user("span",credit));
    render();
  }
  function describe(s){
    if(!s)return "";
    const mode={t2v:tr("文生视频","Text"),i2v:tr("首帧","Image"),flf2v:tr("首尾帧","Keyframes"),
      ref2v:tr("参考生成","Reference"),viggle:tr("人物替换","Swap")}[s.mode];
    const label=state.models.find(m=>m.name===s.model)?.label||s.model;
    const adapter=state.loras.find(l=>l.name===s.lora_name)?.label||s.lora_name;
    return [mode,label,adapter,...(s.extra_loras||[]).map(l=>l.name),s.swPreset,s.swExtra,s.steps&&s.steps+tr(" 步"," steps"),s.sampler_name,
      s.width&&s.width+"×"+s.height,s.resolution&&s.resolution+"p",s.seconds&&s.seconds+"s",
      s.frames&&s.frames+"f",s.seed!==undefined&&tr("种子 ","Seed ")+s.seed].filter(Boolean).join(" · ");
  }
  function apply(item,insert){
    if(!insert && item.settings){
      if(!inspirationPresets.valid(item.settings)){
        notice(tr("当前模式、模型、编码器或 LoRA 不可用。请检查计算资源，或点击正文只插入提示词。",
          "Unavailable mode, model, encoder or LoRA. Check compute settings or click the text to insert just the prompt."),true);
        return;
      }
      inspirationPresets.restore(item.settings);
    }
    close();
    if(insert)insertPrompt(item.prompt);
    else{
      $("prompt").value=item.prompt;
      toast(item.settings?tr("已应用提示词与参数，请核对参考素材","Applied prompt and settings. Review reference media."):tr("已应用提示词","Prompt applied"),"success");
    }
    $("prompt").dispatchEvent(new Event("input",{bubbles:true}));
    $("prompt").focus();
  }
  function preview(frame,name,url){
    mediaViews.release(frame);
    frame.replaceChildren();
    if(!name){frame.textContent=tr("可添加图片或视频","Optional image or video");return}
    const player=make(video(name)?"video":"img");
    if(video(name)){player.controls=true;player.playsInline=true;player.preload="metadata"}
    player.onerror=()=>{
      if(frame.contains(player))frame.textContent=tr("预览不可用，请更换素材","Preview unavailable. Choose different media.");
    };
    player.src=url||localMediaURL(name);
    frame.append(player);
  }
  function showPreview(item){
    subpage(tr("效果预览","Preview"));
    const frame=make("div","","ip-view");
    page.append(frame);
    preview(frame,item.preview);
  }
  function card(c,item){
    const box=make("article","","insp-item"),main=make("div","","ip-main");
    if(item.preview){
      const cover=button("",()=>showPreview(item),"ip-cover");
      cover.dataset.coverUrl="/api/asset-cover/"+encodeURIComponent(item.preview);
      cover.setAttribute("aria-label",tr("查看效果预览","View preview"));
      const target=make("span","▧");target.dataset.coverTarget="";cover.append(target);
      if(video(item.preview))cover.append(make("b","▶"));
      main.append(cover);
    }
    const body=button("",()=>apply(item,true),"ip-body");
    body.title=tr("在光标处插入提示词","Insert prompt at cursor");
    body.append(user("span",item.title,"it-title"),user("span",item.prompt,"it-prompt"));
    const favorite=button(item.favorite?"★":"☆",()=>run(async()=>{
      const top=list.scrollTop;
      await change({action:"favorite",from:c.id,id:item.id});browse(true);list.scrollTop=top;
    }),"ip-star");
    favorite.title=item.favorite?tr("取消收藏","Unfavorite"):tr("收藏","Favorite");
    favorite.setAttribute("aria-label",favorite.title);favorite.setAttribute("aria-pressed",String(!!item.favorite));
    main.append(body,favorite);
    const actions=make("div","","ip-actions");
    const info=[c.name,item.source,describe(item.settings)].filter(Boolean).join(" · ");
    const meta=user("span",info,"it-src");meta.title=info;
    actions.append(meta,button(tr("编辑","Edit"),()=>editor(c,item),"ip-edit"),
      button(tr("删除","Delete"),()=>{
        if(window.confirm(tr("删除这条灵感？素材文件会保留。","Delete this inspiration? Media will be kept.")+"\n"+item.title))
          run(async()=>{
            const top=list.scrollTop;
            await change({action:"delete",from:c.id,id:item.id});browse(true);list.scrollTop=top;
          });
      },"ip-danger"),
      button(item.settings?tr("应用提示词和参数","Apply with settings"):tr("应用提示词","Apply prompt"),()=>apply(item,false),"ip-use"));
    box.append(main,actions);return box;
  }
  function render(){
    if(!data)return;
    const terms=query.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const matches=[];
    for(const c of cats()){
      if(category&&category!==c.id)continue;
      for(const i of c.items){
        if(favorites&&!i.favorite)continue;
        if(terms.length){
          const text=[c.name,i.title,i.prompt,i.desc,i.source,describe(i.settings),i.settings?.model,i.settings?.lora_name].join(" ").toLowerCase();
          if(!terms.every(t=>text.includes(t)))continue;
        }
        matches.push([c,i]);
      }
    }
    list.replaceChildren();list.scrollTop=0;
    if(!matches.length)list.append(make("p",terms.length?tr("没有匹配的灵感","No matches"):
      favorites?tr("点 ☆ 收藏常用提示词","Click ☆ to save favorites"):tr("还没有灵感，点击「＋ 添加灵感」开始","Choose Add inspiration to get started"),"ip-empty"));
    let n=0;
    function more(){
      const chunk=matches.slice(n,n+(n?80:displayed));n+=chunk.length;displayed=Math.max(displayed,n);
      list.append(...chunk.map(([c,i])=>card(c,i)));
      if(n<matches.length){
        const next=button(tr("显示更多","Show more")+" ("+(matches.length-n)+")",()=>{next.remove();more()},"ip-more");
        list.append(next);
      }
      mediaViews.watch(list);
    }
    more();
  }
  function field(type,id,value="",max=0){
    const el=make(type);el.id=id;el.value=value;
    if(max)el.maxLength=max;
    return el;
  }
  function label(text,el){
    const l=make("label",text);
    l.append(el);
    return l;
  }
  function picker(exclude){
    const select=make("select");
    for(const c of cats())if(c!==exclude)select.append(new Option(c.name,c.id));
    select.setAttribute("translate","no");
    return select;
  }
  function manage(){
    subpage(tr("管理分类","Manage categories"));
    const scroll=make("div","","ip-scroll");
    const name=field("input","inspNewCategory","",80);
    name.placeholder=tr("新分类名称","New category name");
    function saveCategory(input,c){
      const text=input.value.trim();
      if(!text){notice(tr("请填写分类名称","Enter a category name"),true);input.focus();return}
      run(async()=>{
        const result=await change({action:"category",name:text,id:c?.id});
        category=result.category;favorites=false;query.value="";manage();
        notice(tr("分类已保存","Category saved"));
      });
    }
    const create=button(tr("新建分类","Create category"),()=>saveCategory(name),"ip-primary","inspCreate");
    name.onkeydown=e=>{if(!e.isComposing&&e.key==="Enter")create.click()};
    scroll.append(row(name,create));
    for(const c of cats()){
      const group=make("div","","ip-group"),input=field("input","",c.name,80);
      input.setAttribute("aria-label",tr("分类名称","Category name"));
      const del=button(tr("删除分类","Delete category"),()=>{
        if(!c.items.length){
          if(window.confirm(tr("删除空分类？","Delete empty category?")+"\n"+c.name))remove();
          return;
        }
        if(cats().length<2){
          notice(tr("请先新建一个分类，用来接收这些灵感。","Create a destination category first."),true);return;
        }
        destRow.hidden=false;
      },"ip-danger");
      const destination=picker(c);
      function remove(){
        run(async()=>{
          const result=await change({action:"removeCategory",id:c.id,destination:c.items.length?destination.value:null});
          category=result.category||"";favorites=false;manage();
          notice(tr("已删除分类，保留所有灵感","Category removed. All prompts kept."));
        });
      }
      const destRow=row(make("span",tr("全部移至","Move all to")),destination,button(tr("移动并删除分类","Move and delete category"),remove,"ip-danger"),
        button(tr("取消","Cancel"),()=>{destRow.hidden=true}));
      destRow.hidden=true;
      group.append(row(input,make("small",String(c.items.length)),button(tr("重命名","Rename"),()=>saveCategory(input,c),"ip-rename"),del),destRow);
      scroll.append(group);
    }
    page.append(scroll);name.focus();
  }
  function editor(c,item,current=false){
    const save=button(tr("保存灵感","Save inspiration"),()=>run(commit),"ip-primary","inspSave");
    subpage(item?tr("编辑灵感","Edit inspiration"):tr("添加灵感","Add inspiration"),save);
    const form=make("div","","ip-scroll ip-form"),left=make("div"),right=make("div");
    const text=item?.prompt??(current?$("prompt").value:"");
    const title=field("input","inspName",item?.title??Array.from(text.trim().split("\n")[0]).slice(0,28).join(""),200);
    title.placeholder=tr("例如：灯市挥剑","e.g. Lantern market");
    const prompt=field("textarea","inspText",text,32000);
    prompt.placeholder=tr("输入或粘贴提示词…","Type or paste a prompt…");
    const select=picker();select.id="inspCategory";
    if(c||category)select.value=c?.id||category;
    select.append(new Option(tr("＋ 新建分类","＋ New category"),""));
    const newName=field("input","inspNewName","",80);
    newName.placeholder=tr("新分类名称","New category name");newName.hidden=!!select.value;
    select.onchange=()=>newName.hidden=!!select.value;
    const catField=label(tr("分类","Category"),select);
    catField.append(newName);
    left.append(label(tr("标题","Title"),title),label(tr("提示词","Prompt"),prompt));
    if(item?.desc)left.append(user("small",item.desc));
    const settings=make("select");settings.id="inspSettings";
    const captured=inspirationPresets.capture();
    settings.add(new Option(tr("仅保存提示词","Prompt only"),"none"));
    if(item?.settings)settings.add(new Option(tr("保留原参数","Keep saved settings"),"keep"));
    if(captured)settings.add(new Option(tr("保存当前生成参数","Save current settings"),"current"));
    settings.value=item?.settings?"keep":current&&captured?"current":"none";
    const chosen=()=>settings.value==="current"?captured:settings.value==="keep"?item.settings:null;
    const detail=user("p","","ip-meta");
    settings.onchange=()=>detail.textContent=describe(chosen())||tr("应用时保留工作台参数","Apply leaves generation settings unchanged.");
    settings.onchange();
    left.append(label(tr("生成参数","Generation settings"),settings),detail);
    const holder=make("div","","ip-frame"),file=field("input","inspFile");
    file.type="file";file.hidden=true;file.accept="image/*,video/*";
    let ref=item?.preview||"",pending=null;
    const remove=button(tr("移除预览","Remove preview"),()=>choose(""),"ip-danger","inspClear");
    function choose(path,upload=null){
      release();
      ref=path;pending=upload;
      if(upload)objectURL=URL.createObjectURL(upload);
      preview(holder,upload?.name||ref,objectURL);
      remove.hidden=!ref&&!pending;
      dirty=true;
    }
    file.onchange=()=>{
      const f=file.files[0];file.value="";
      if(!f)return;
      if(!/\.(jpe?g|png|webp|gif|bmp|heic|heif|tiff|mp4|mov|m4v|webm|mkv|avi)$/i.test(f.name)||!f.size||f.size>2*1024**3)
        return notice(tr("请选择 2 GiB 以内的图片或视频","Choose an image or video up to 2 GiB."),true);
      notice();choose("",f);
    };
    const local=make("select");local.hidden=true;local.id="inspMedia";
    local.setAttribute("translate","no");
    local.onchange=()=>{if(local.value)choose(local.value);local.hidden=true;local.value=""};
    const pick=button(tr("从素材库选","Choose from library"),()=>run(async()=>{
      const {items}=await api("/api/materials");
      const media=items.filter(i=>!i.hidden&&["image","video"].includes(i.kind));
      if(!media.length)throw Error(tr("素材库中还没有图片或视频","No images or videos in the media library."));
      local.replaceChildren(new Option(tr("选择本机素材…","Select local media…"),""),
        ...media.map(i=>new Option((i.kind==="video"?"▶ ":"▧ ")+i.name,i.path)));
      local.hidden=false;
    }),"","inspPick");
    right.append(catField,make("span",tr("效果预览 · 可选","Preview · optional")),holder,file,
      row(button(tr("选择文件…","Choose file…"),()=>file.click()),pick),local,remove);
    choose(ref);dirty=false;
    form.append(left,right);page.append(form);
    form.oninput=form.onchange=()=>dirty=true;
    title.focus();
    async function commit(){
      if(!title.value.trim()||!prompt.value.trim()||(!select.value&&!newName.value.trim()))
        throw Error(tr("请填写标题、分类和提示词","Enter a title, category and prompt."));
      if(pending){
        notice(tr("正在存入素材库…","Saving to media library…"));
        ref=await uploadRefFile(pending);pending=null;
      }
      const result=await change({action:"save",category:select.value,newName:newName.value.trim(),
        from:c?.id,id:item?.id,item:{...item,title:title.value.trim(),prompt:prompt.value,
          preview:ref,settings:chosen()}});
      category=result.category;favorites=false;query.value="";
      browse();notice(tr("灵感已保存在本机","Saved locally."));
    }
  }
  async function importFiles(files){
    if(files.reduce((n,f)=>n+f.size,0)>8*1024**2)throw Error(tr("JSON 文件总计不能超过 8 MiB","JSON files may total up to 8 MiB."));
    const documents=[];
    for(const file of files){
      try{documents.push(JSON.parse((await file.text()).replace(/^\uFEFF/,"")))}
      catch{throw Error(tr("无法读取 JSON 文件 ","Could not read JSON file ")+file.name)}
    }
    const r=await change({action:"import",documents});
    category="";favorites=false;query.value="";browse();
    notice(tr("新增 "+r.added+" 条，跳过 "+r.skipped+" 条重复内容，缺少 "+r.missing+" 份预览素材。",
      "Added "+r.added+", skipped "+r.skipped+" duplicates, missing previews "+r.missing+"."));
  }
  async function exportAll(){
    const json=JSON.stringify(data.library);
    const handler=window.webkit?.messageHandlers?.inspirationExport;
    if(handler){
      if(!await handler.postMessage(json))return;
    }else{
      const link=make("a");
      link.href=URL.createObjectURL(new Blob([json],{type:"application/json"}));
      link.download="Stargate-Inspirations.json";link.click();
      setTimeout(()=>URL.revokeObjectURL(link.href),30000);
    }
    notice(tr("已导出全部灵感。JSON 只含本机预览编号，不包含媒体文件。","All prompts exported. JSON only references local previews."));
  }
  async function open(){
    if(document.querySelector("dialog[open]"))return;
    if(!data)await load();
    if(document.querySelector("dialog[open]"))return;
    if(!data){toast($("inspNotice").textContent,"error");return}
    browse();status();dialog.style.display="flex";dialog.showModal();query.focus();mediaViews.watch(list);
  }
  function bind(){
    $("btnInspiration").onclick=open;
    $("btnInspClose").onclick=close;
    dialog.oncancel=e=>{e.preventDefault();if(busy)return;if(page.hidden)close();else if(discard())browse()};
    dialog.onclick=e=>{if(e.target===dialog)close()};
    $("inspAdd").onclick=()=>editor();
    $("inspCurrent").onclick=()=>editor(null,null,true);
    $("inspManage").onclick=manage;
    query.oninput=()=>{displayed=80;notice();render()};
    $("inspImport").onclick=()=>$("inspFiles").click();
    $("inspFiles").onchange=e=>{
      const files=Array.from(e.target.files);e.target.value="";
      if(files.length)run(()=>importFiles(files));
    };
    $("inspExport").onclick=()=>run(exportAll);
  }
  return {load,bind};
})();
function bindInspiration(){inspirationLibrary.bind()}
function loadPromptLibrary(){return inspirationLibrary.load()}
