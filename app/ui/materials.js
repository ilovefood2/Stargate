// The library and the generation views exchange opaque upload IDs only.
(() => {
  const dialog = document.createElement("dialog");
  dialog.id = "mediaLibrary";
  dialog.setAttribute("aria-labelledby","mediaTitle");
  dialog.innerHTML = `
    <header><h2 id="mediaTitle">素材库</h2><span id="maTotal"></span>
      <input id="maQuery" type="search" placeholder="搜索名称、角色或项目" aria-label="搜索素材" />
      <button id="maRefresh" title="刷新素材库">刷新</button>
      <button id="maImport" class="maPrimary">＋ 导入素材</button>
      <input type="file" id="maFiles" multiple hidden accept="image/*,video/*,audio/*">
      <button id="maClose" aria-label="关闭素材库">关闭</button></header>
    <div class="maBody">
      <aside><div id="maGroups"></div><button id="maFolder" translate="no" hidden></button><button id="maNew">＋ 新建分组</button></aside>
      <section>
        <div class="maBar"><div id="maKinds"></div><span id="maShown"></span>
          <button id="maAll">全选</button><button id="maInvert" translate="no"></button><button id="maReset">清空选择</button></div>
        <div id="maGrid" aria-label="素材列表"></div>
      </section>
      <div class="maInspector">
        <div id="maPreview"></div><h3 id="maName"></h3><p id="maMeta"></p>
        <div id="maTags"></div>
        <button id="maRename">重命名</button>
        <div class="maLine"></div>
        <label for="maToGroup">分组管理</label>
        <div class="maRow"><select id="maToGroup"></select><button id="maAdd">加入</button></div>
        <button id="maUnlink">从当前分组移出</button>
        <button id="maHide">隐藏所选</button>
        <button id="maTrash" class="maDanger" type="button">移到废纸篓</button>
        <p>隐藏或移出分组会保留文件和作品引用。可在「已隐藏」恢复。</p>
        <p>仅移除无引用的项目素材副本。原始文件不受影响，可从废纸篓恢复。</p>
      </div>
    </div>
    <footer><span id="maStatus" role="status"></span><span id="maCount"></span>
      <select id="maTarget" aria-label="使用位置"></select>
      <button id="maUse" class="maPrimary">使用所选</button></footer>`;
  document.body.append(dialog);
  const editor = document.createElement("dialog");
  editor.id = "maEditor";
  editor.innerHTML = `<h3 id="maEditTitle"></h3>
    <select id="maCategory" aria-label="分组类型"><option value="character">角色</option><option value="project">项目</option></select>
    <input id="maEditName" placeholder="输入名称" aria-label="名称" maxlength="160">
    <div id="maEditError" role="alert"></div><div class="maRow"><button id="maEditCancel">取消</button><button id="maEditSave" class="maPrimary">保存</button></div>`;
  document.body.append(editor);
  const trashReview=document.createElement("dialog");
  trashReview.id="maTrashReview";
  trashReview.setAttribute("aria-labelledby","maTrashTitle");
  trashReview.innerHTML=`<h3 id="maTrashTitle">检查素材移除</h3>
    <p>已有作品、预设、灵感或草稿使用的素材会保留，不会破坏原有引用。其他项目窗口与任务完成后才能移除。</p>
    <strong id="maTrashSummary" role="status"></strong>
    <div id="maTrashRows" aria-label="素材检查结果"></div>
    <p id="maTrashError" role="alert"></p><div class="maRow maTrashActions">
      <button type="button" id="maTrashCancel">取消</button><button type="button" id="maTrashConfirm" class="maDanger" disabled>移到废纸篓</button>
    </div>`;
  document.body.append(trashReview);
  let trashPlan=null,trashRunning=false;
  const mediaURL = id => API + "/api/asset/" + encodeURIComponent(id);
  const send = (path, data) => api("/api/" + path, {
    method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)
  });
  const kinds = {all:"全部",image:"图片",video:"视频",audio:"音频"};
  const cats = {character:"角色",project:"项目"};
  const selected = new Set();
  let assistantPick=null;
  let list = [], groups = [], scope = "all", kind = "all", focus = null, imageMode = false, busy = false;
  const rows = () => [...selected].map(path=>list.find(i=>i.path===path)).filter(Boolean);
  const current = () => groups.find(g=>g.id===scope);
  const membership = item => groups.filter(g=>item.groups.includes(g.id));
  function make(type, text, css) {
    const el = document.createElement(type);
    if (text != null) el.textContent = text;
    if (css) el.className = css;
    return el;
  }
  function button(title, fn, css) {
    const b = make("button",title,css);
    b.type = "button";
    b.onclick = fn;
    return b;
  }
  function note(message, bad=false) {
    $("maStatus").textContent = message;
    $("maStatus").classList.toggle("bad",bad);
  }
  function matches(i, filter=scope) {
    if (filter === "hidden") return i.hidden;
    return !i.hidden && (filter==="all" || (filter==="none" ? !i.groups.length : i.groups.includes(filter)));
  }
  function shown() {
    const q = $("maQuery").value.trim().toLowerCase();
    return list.filter(i => (!assistantPick||i.kind!=="audio") && matches(i) && (kind==="all" || i.kind===kind)
      && [i.name, i.path, ...membership(i).map(g=>g.name)].join(" ").toLowerCase().includes(q));
  }
  function fileSize(n) {
    return n<1048576 ? Math.ceil(n/1024)+" KB" : (n/1048576).toFixed(1)+" MB";
  }
  function previewMedia(i) {
    const el=make(i.kind==="image"?"img":i.kind);
    if(i.kind==="image")el.alt=i.name;
    else { el.controls=true;el.preload="metadata";el.playsInline=true; }
    el.onerror=()=>el.replaceWith(make("span","此格式无法在播放器预览","maFallback"));
    el.src=mediaURL(i.path);
    return el;
  }
  const filteredCount=()=>selected.size-shown().filter(i=>selected.has(i.path)).length;
  function confirmFiltered(){
    const n=filteredCount();
    return !n || window.confirm(document.documentElement.lang==="en"?
      n+" selected items are outside this filter. Include them?":
      "有 "+n+" 个已选素材不在当前筛选结果内，确认一并使用或处理？");
  }
  function resetSelection() { selected.clear(); focus=null; }
  function drawNav() {
    const nav=$("maGroups");
    nav.replaceChildren();
    const add=(id,title)=>{
      const b=button(title,()=>{
        scope=id;resetSelection();$("maQuery").value="";draw();
      }, scope===id?"active":"");
      if (!["all", "none", "hidden"].includes(id)) b.translate = false;
      b.setAttribute("aria-pressed", String(scope===id));
      b.append(make("small",list.filter(i=>matches(i,id)).length));
      nav.append(b);
    };
    add("all","全部素材");add("none","未分组");add("hidden","已隐藏");
    for (const [category,title] of Object.entries(cats)){
      nav.append(make("h4",title));
      for(const g of groups.filter(g=>g.category===category)) add(g.id,g.name);
    }
    if(current()){
      const bar=make("div",null,"maRow");
      bar.append(button("改名",()=>edit("renameGroup")),button("解散",()=> {
        if(studioLocale.confirm("解散「"+current().name+"」？分组内的素材会保留。")) change({op:"drop",group:scope},"分组已解散");
      }));
      nav.append(bar);
    }
    const picker=$("maToGroup"), old=picker.value;
    picker.replaceChildren(new Option("选择分组",""), ...groups.map(g=>new Option(cats[g.category]+" · "+g.name,String(g.id))));
    if(groups.some(g=>String(g.id)===old))picker.value=old;
    $("maTotal").textContent = list.filter(i=>!i.hidden).length+" 份素材";
    $("maImport").title = current() ? "导入到「"+current().name+"」":"可多选或直接拖入文件";
  }
  function drawGrid() {
    const visible=shown();
    $("maKinds").replaceChildren(...Object.entries(kinds).map(([id,t])=>{
      const b=button(t,()=>{kind=id;drawGrid()},kind===id?"active":"");
      b.disabled=assistantPick?id==="audio":imageMode && id!=="image";
      return b;
    }));
    $("maShown").textContent=visible.length+" 项";
    const grid=$("maGrid");
    mediaViews.sync(grid,visible,i=>i.path+"@"+(i.cover_version||""),i=>{
      const b=button("",()=>{
        if(selected.has(i.path))selected.delete(i.path);
        else if(selected.size<500)selected.add(i.path);
        else return note("最多选择 500 项",true);
        focus=selected.has(i.path)?list.find(x=>x.path===i.path):(rows().at(-1)||null);
        update();
      },"maCard");
      b.dataset.id=i.path;
      const pic=make("div",null,"maThumb");
      const cover=make("span",i.kind==="audio"?"♫":i.kind==="video"?"▷":"▧","maCover");
      if(i.kind!=="audio"){
        cover.dataset.coverTarget="";
        b.dataset.coverUrl="/api/asset-cover/"+encodeURIComponent(i.path);
        b.dataset.version=i.cover_version||"";
      }
      pic.append(cover,make("span",kinds[i.kind],"maKind"),make("i"));
      b.append(pic,make("span",i.name,"maCaption"));
      return b;
    },(b,i)=>{
      if(b.title!==i.name){
        b.title=i.name;b.setAttribute("aria-label",i.name);
        b.lastElementChild.textContent=i.name;
      }
    });
    if(!visible.length)grid.append(make("p",$("maQuery").value?"没有匹配的素材":"暂无素材，可拖入照片、视频或音频","maBlank"));
    $("maInvert").disabled=$("maAll").disabled=!visible.length || visible.length>500;
    update();
  }
  function update() {
    const count=selected.size,order=new Map([...selected].map((path,i)=>[path,i+1]));
    for(const b of $("maGrid").querySelectorAll("button")){
      const pos=order.get(b.dataset.id);
      b.setAttribute("aria-pressed",String(!!pos));
      b.querySelector("i").textContent=pos||"";
    }
    const i=focus || rows().at(-1), preview=$("maPreview");
    const key=i?i.path+"@"+(i.cover_version||""):"";
    if(preview.dataset.source!==key){
      mediaViews.release(preview);
      preview.replaceChildren(i ? previewMedia(i) : make("p","点选素材预览，可多选"));
      preview.dataset.source=key;
    }
    $("maName").textContent=i?.name||"";
    $("maMeta").textContent=i ? [i.path.split(".").pop().toUpperCase(),fileSize(i.size),new Date(i.added).toLocaleDateString(),i.copies>1?("合并显示 "+i.copies+" 份"):""].filter(Boolean).join(" · "):"";
    $("maTags").replaceChildren(...(i?membership(i):[]).map(g=>make("span",g.name)));
    $("maRename").disabled=count!==1;
    $("maHide").disabled=$("maAdd").disabled=$("maUnlink").disabled=!count;
    $("maTrash").disabled=!count||!!assistantPick||imageMode;
    $("maTrash").title=assistantPick||imageMode?"请在主素材库中管理移除":"先检查作品和草稿引用，再移到废纸篓";
    $("maHide").textContent=scope==="hidden"?"恢复所选":"隐藏所选";
    $("maUnlink").hidden=!current();
    $("maReset").disabled=!count;
    $("maUse").disabled=!count || scope==="hidden";
    const hidden=filteredCount();
    $("maCount").textContent=count?(document.documentElement.lang==="en"?
      count+" selected"+(hidden?" · "+hidden+" filtered out":""):
      "已选 "+count+" 项"+(hidden?" · 筛选外 "+hidden+" 项":"")):"";
    note(current()?"导入文件将加入「"+current().name+"」":"拖入文件即可导入，选取顺序对应参考编号");
  }
  function draw(){drawNav();drawGrid()}
  async function refresh() {
    const data=await api("/api/materials");
    if(!dialog.open)return;
    list=data.items;groups=data.groups;
    if(typeof scope==="number"&&!current())scope="all";
    for(const path of selected)if(!list.some(i=>i.path===path&&matches(i)))selected.delete(path);
    focus=list.find(i=>i.path===focus?.path&&selected.has(i.path))||null;
    draw();
  }
  async function run(action) {
    if(busy)return;
    busy=true; dialog.classList.add("maBusy");
    try{await action()}catch(e){note(e.message,true)}
    finally{busy=false;dialog.classList.remove("maBusy")}
  }
  function change(body,msg){
    if(body.paths&&!confirmFiltered())return;
    return run(async()=>{await send("materials",body);await refresh();note(msg)});
  }
  // Collect opaque IDs only. Never send a prompt, media name, URL or draft
  // content to the trash API. Include inactive generation modes and native
  // autosaved drafts so a view switch cannot make their inputs disposable.
  function collectIds(values){
    const out=new Set(),seen=new Set(),todo=[values];
    const suffixes=new Set(["jpg","jpeg","heic","heif","png","bmp","tiff","webp","gif","mp4","m4v","mov","avi","webm","mkv","mp3","flac","ogg","wav","aac","m4a","aiff"]);
    while(todo.length){
      const value=todo.pop();
      if(typeof value==="string"){
        for(const match of value.matchAll(/(?:^|[^a-f0-9])([a-f0-9]{32}\.([a-z0-9]{2,6}))(?![a-z0-9])/g))if(suffixes.has(match[2]))out.add(match[1]);
      }else if(value&&typeof value==="object"&&!seen.has(value)){
        const proto=Object.getPrototypeOf(value);
        if(Array.isArray(value)||proto===Object.prototype||proto===null){seen.add(value);todo.push(...Object.values(value));}
      }
    }
    return [...out];
  }
  async function trashProtected(){
    const values=[state.refAssets,state.viggle,uploaded,
      typeof imState!=="undefined"?[imState.refs,imState.mask,imState.batch?.params]:null,
      typeof swapStudio!=="undefined"?swapStudio.assetRefs?.():null,
      typeof stargateBoard!=="undefined"?stargateBoard.assetRefs?.():null,
      typeof studioTools!=="undefined"?studioTools.assetRefs?.():null,
      typeof extraVideo!=="undefined"?extraVideo.assetRefs?.():null,
      window.magiStudio?.assetRefs?.()];
    for(const el of document.querySelectorAll("img[src],video[src],audio[src],source[src]"))
      if(!dialog.contains(el)&&!trashReview.contains(el)&&el.src.includes("/api/asset/"))values.push(el.src);
    const bridge=window.webkit?.messageHandlers?.videoDraft;
    let saved=[];
    if(bridge){
      try{const raw=await bridge.postMessage({action:"load",draft:""});if(raw)saved=collectIds(JSON.parse(raw))}
      catch{throw Error("无法读取已保存的视频草稿，已阻止移除。请重新打开应用。")}
    }
    return {current:collectIds(values),saved};
  }
  const en=()=>document.documentElement.lang==="en";
  function trashDetails(item){
    const labels=en()?{works:"Work records",presets:"Presets",inspiration:"Inspiration",draft:"Drafts"}:
      {works:"作品记录",presets:"预设",inspiration:"灵感",draft:"草稿"};
    const details=Object.entries(item.refs||{}).map(([k,v])=>(labels[k]||k)+" "+v);
    if(item.shared)details.push(en()?"Shared file / importing":"共享文件或导入中");
    return details.join(" · ");
  }
  function showTrashPlan(plan,paths){
    trashPlan={plan,paths};
    $("maTrashSummary").textContent=en()?`${plan.eligible_items} items (${plan.eligible_files} copies, ${fileSize(plan.eligible_bytes)}) can be moved; ${plan.protected_items} protected.`:
      `可移除 ${plan.eligible_items} 项（${plan.eligible_files} 份副本，${fileSize(plan.eligible_bytes)}），保留 ${plan.protected_items} 项。`;
    $("maTrashRows").replaceChildren(...plan.items.map(item=>{
      const row=make("div",null,item.blocked?"maTrashBlocked":"maTrashReady");
      row.append(make("strong",item.name),make("p",(item.blocked?(en()?"Keep · ":"保留 · ")+trashDetails(item):
        (en()?"Move · ":"移除 · ")+(en()?`${item.copies} copies`:`${item.copies} 份副本`)+" · "+fileSize(item.bytes))));
      return row;
    }));
    $("maTrashError").textContent="";
    $("maTrashConfirm").disabled=!plan.eligible_items;
    $("maTrashCancel").disabled=false;
    trashReview.showModal();$("maTrashCancel").focus();
  }
  $("maTrash").onclick=()=>{
    if(busy||assistantPick||imageMode||!selected.size||!confirmFiltered())return;
    const paths=[...selected];
    return run(async()=>{
      note("正在检查素材引用…");
      const plan=await send("materials/trash-plan",{paths,protected:await trashProtected()});
      if(dialog.open)showTrashPlan(plan,paths);
    });
  };
  $("maTrashCancel").onclick=()=>{if(!trashRunning)trashReview.close()};
  trashReview.oncancel=e=>{if(trashRunning)e.preventDefault()};
  trashReview.onclose=()=>{if(!trashRunning)trashPlan=null};
  $("maTrashConfirm").onclick=async()=>{
    if(trashRunning||!trashPlan?.plan.eligible_items)return;
    const {plan,paths}=trashPlan;
    trashRunning=true;dialog.classList.add("maBusy");$("maTrashConfirm").disabled=$("maTrashCancel").disabled=true;
    $("maTrashError").textContent="";
    try{
      const result=await send("materials/trash",{paths,token:plan.token,protected:await trashProtected()});
      trashReview.close();trashPlan=null;
      const summary=en()?`Moved ${result.moved_items} items (${result.moved_files} copies) · ${result.protected_items} protected · ${result.failed_items} incomplete.`:
        `已移到废纸篓 ${result.moved_items} 项（${result.moved_files} 份副本） · 保留 ${result.protected_items} 项 · 未完全移除 ${result.failed_items} 项。`;
      try{await refresh()}catch{note(summary+(en()?" Refresh failed; refresh manually.":" 刷新失败，请手动刷新。"),true);return}
      const failed=result.failed_items?(en()?" Check Trash/permissions and retry remaining copies: ":" 请检查废纸篓、磁盘或权限，再重试剩余副本：")+(result.errors||[]).slice(0,3).map(x=>x.name).join(", "):"";
      note(summary+failed,!!result.failed_items);
    }catch(e){$("maTrashError").textContent=e.message;note(e.message,true)}
    finally{trashRunning=false;dialog.classList.remove("maBusy");$("maTrashCancel").disabled=false;/* A new review is required after any failed or uncertain request. */}
  };
  function edit(op) {
    const field=$("maEditName");
    $("maEditTitle").textContent=({rename:"重命名素材",create:"新建分组",renameGroup:"分组改名"})[op];
    $("maCategory").hidden=op!=="create";
    field.maxLength=op==="rename"?160:40;
    field.value=op==="rename"?rows()[0].name:op==="renameGroup"?current().name:"";
    $("maEditError").textContent="";
    $("maEditSave").onclick=async()=>{
      if(!field.value.trim())return $("maEditError").textContent="请输入名称";
      $("maEditSave").disabled=true;
      try{
        const result=await send("materials",{op,name:field.value,category:$("maCategory").value,
          group:scope,paths:op==="rename"?[...selected]:[]});
        if(result.group){scope=result.group; $("maQuery").value="";}
        editor.close();await refresh();
      }catch(e){$("maEditError").textContent=e.message;note(e.message,true)}
      finally{$("maEditSave").disabled=false}
    };
    editor.showModal();field.focus();field.select();
  }
  async function addFiles(files) {
    if(!files.length)return;
    const target=current();
    let added=0,dup=0,errors=[];
    for (const [n,file] of files.entries()){
      note("导入 "+(n+1)+" / "+files.length+" · "+file.name);
      const body=new FormData();body.append("file",file);
      try{
        const r=await api("/api/upload"+(target?"?group="+target.id:""),{method:"POST",body});
        r.duplicate?dup++:added++;
      }catch(e){errors.push(file.name+" · "+e.message)}
    }
    if(scope==="hidden"||scope==="none")scope="all";
    $("maQuery").value="";if(!imageMode)kind="all";
    await refresh();
    note("新增 "+added+" · 已复用 "+dup+(errors.length?" · 失败 "+errors.length+"："+errors[0]:""),!!errors.length);
  }
  const fail = text=>{ throw Error(text) };
  function chooseMode(mode){
    if(state.mode!==mode)document.querySelector('.seg[data-mode="'+mode+'"]').click();
  }
  function putFrames(items, destination){
    if(items.length!==(destination==="pair"?2:1)||items.some(i=>i.kind!=="image"))
      fail(destination==="pair"?"按首帧、尾帧顺序选两张图片":"请选择一张图片");
    const last=destination==="last", first=destination!=="last";
    if((first && uploaded.first && uploaded.first!==items[0].path ||
        destination!=="first" && uploaded.last && uploaded.last!==items.at(-1).path)
        && !studioLocale.confirm("替换当前所选的帧图？原素材会保留。"))return false;
    const dual=destination!=="first"||state.mode==="flf2v";
    chooseMode(dual?"flf2v":"i2v");
    restoreVideoMedia({mode:state.mode,image_path:first?items[0].path:null,
      last_image_path:last||items.length===2?items.at(-1).path:null});
    return true;
  }
  async function applyMedia(items,target){
    if(!items.length)fail("请先选择素材");
    if(["first","last","pair"].includes(target))return putFrames(items,target);
    if(target==="image"){
      if(items.some(i=>!/[.](jpg|jpeg|png|webp)$/i.test(i.path)))fail("图片编辑只支持 JPEG、PNG 和 WebP");
      const limit=$("imGenerate").checked?1:$("imSheet")?.checked?8:10;
      if(imState.refs.length+items.length>limit)fail("该模式最多 "+limit+" 张图，请先移除多余的参考图");
      imReferences([...imState.refs,...items.map(i=>({path:i.path,url:mediaURL(i.path)}))]);return true;
    }
    if(target==="swapOther"){
      swapStudio.addOther(items);
      $("swEngine").value="metal";chooseMode("viggle");selectModelForMode();swapStudio.refresh();
      $("swOther").scrollIntoView({block:"center"});return true;
    }
    if(target==="swap"){
      const videos=items.filter(i=>i.kind==="video"), images=items.filter(i=>i.kind==="image");
      if(items.some(i=>i.kind==="audio")||videos.length>1||images.length+state.viggle.refs.filter(Boolean).length>(swapStudio.native()?9:4))
        fail("角色替换支持 1 条源视频，Metal 最多 9 张图片，Viggle 最多 4 张");
      const v=videos[0];
      if(v){
        if(state.viggle.source&&!studioLocale.confirm("替换当前源视频？"))return false;
        const ticket=beginMediaImport("source");
        try{
          const dur=await mediaViews.duration(mediaURL(v.path));
          if(!ticket.current())return false;
          if(dur<0.208)fail("视频过短（至少 0.21 秒）");
          setSwapSource(v.path,dur,v.name);
        }finally{ticket.end()}
      }
      for(const i of images)state.viggle.refs[state.viggle.refs.findIndex(i=>!i)]={path:i.path,url:mediaURL(i.path),sheet:!!i.sheet};
      chooseMode("viggle");renderViggleRefs();return true;
    }
    const refs=state.refAssets;
    let remap=null;
    const bound=refs.videos.filter(v=>v.audioPath).length;
    const magi=window.magiStudio?.active?.();
    if(magi&&target.startsWith("audio-"))fail("MAGI-2 不支持绑定音轨，请解绑并添加为独立音频。");
    if(target.startsWith("audio-")){
      const slot=refs.videos[Number(target.slice(6))];
      if(!slot||items.length!==1||items[0].kind!=="audio")fail("请选择一条要绑定的音频");
      if(!slot.audioPath && bound+refs.audios.length>=3)fail("最多使用三条音频（含绑定音轨）");
      if(slot.audioPath&&!studioLocale.confirm("替换视频的已绑定音轨？"))return false;
      const before=refIdentities();
      slot.audioFile={name:items[0].name};slot.audioPath=items[0].path;
      remap=remapReferencePrompt(before,refIdentities());
    }else{
      for(const [key,limit] of Object.entries(REF_LIMITS)){
        const count=items.filter(i=>i.kind+"s"===key).length;
        if(refs[key].length+count>limit)
          fail(magi?"多素材参考 · 最多 9 张图片、3 段视频、3 段独立音频。":"参考生成最多 9 张图片、4 条视频、3 条音频（含绑定音轨）");
      }
      if(!magi&&Object.values(refs).flat().length+items.length+bound>12)
        fail("Metal 参考素材总量最多 12 份，请减少所选素材");
      for(const i of items){
        const entry={path:i.path,file:{name:i.name}};
        if(i.kind==="image")entry.preview=mediaURL(i.path);
        if(i.kind==="video")Object.assign(entry,{vurl:mediaURL(i.path),audioFile:null,audioPath:null});
        refs[i.kind+"s"].push(entry);
      }
    }
    chooseMode("ref2v");renderRefs();applyRefRemap(remap);return true;
  }
  window.sgApplyMedia=applyMedia;
  window.browseMaterials=(pick)=>{
    if(dialog.open||editor.open||pathDialog.open)return;
    assistantPick=typeof pick==="function"?pick:null;
    imageMode=!assistantPick&&imageStudio.open;kind=imageMode?"image":"all";scope="all";$("maQuery").value="";
    const choices=imageMode ? [["图片编辑","image"]] : [
      ["参考生成","ref"],["用作首帧","first"],["用作尾帧","last"],["首尾帧（依次选两张）","pair"],
      ["角色替换","swap"],["换人附加参考","swapOther"],...state.refAssets.videos.map((v,n)=>["绑定到视频 "+(n+1),"audio-"+n])];
    const target=$("maTarget");
    target.replaceChildren(...choices.map(c=>new Option(...c)));
    target.hidden=!!assistantPick;
    target.value=imageMode?"image":({i2v:"first",flf2v:uploaded.first&&!uploaded.last?"last":"first",viggle:"swap"})[state.mode]||"ref";
    resetSelection();note("读取本机素材…");dialog.showModal();run(refresh);
  };
  for(const id of ["mediaBrowse","mediaPick","imMedia"])$(id).onclick=window.browseMaterials;
  $("maUse").onclick=()=>run(async()=>{
    if(assistantPick){
      if(confirmFiltered()&&assistantPick(rows()))dialog.close();
      return;
    }
    if(confirmFiltered()&&await applyMedia(rows(),$("maTarget").value)){
      dialog.close();if(imageMode)imNote("参考图已添加");else toast("已载入 "+selected.size+" 份素材","success");
    }
  });
  $("maClose").onclick=()=>dialog.close();
  dialog.onclose=()=>{
    if(trashReview.open&&!trashRunning)trashReview.close();
    assistantPick=null;
    mediaViews.release(dialog);
    delete $("maPreview").dataset.source;
    $("maPreview").replaceChildren();$("maGrid").replaceChildren();resetSelection();
  };
  dialog.oncancel=e=>{if(busy)e.preventDefault()};
  $("maImport").onclick=()=>$("maFiles").click();
  $("maFiles").onchange=e=>{const files=Array.from(e.target.files);e.target.value="";run(()=>addFiles(files))};
  dialog.ondragover=e=>{if(isFileDrag(e)){e.preventDefault();e.stopPropagation()}};
  dialog.ondrop=e=>{e.preventDefault();e.stopPropagation();const f=Array.from(e.dataTransfer.files);run(()=>addFiles(f))};
  $("maRefresh").onclick=()=>run(refresh);
  $("maQuery").oninput=()=>{
    $("maGrid").scrollTop=0;
    drawGrid();
  };
  $("maReset").onclick=()=>{resetSelection();update()};
  $("maAll").onclick=()=>{
    const merged=new Set([...selected,...shown().map(i=>i.path)]);
    if(merged.size>500)return note("最多选择 500 项",true);
    merged.forEach(id=>selected.add(id));update()
  };
  $("maInvert").onclick=()=>{
    const next=new Set(selected);
    for(const item of shown())if(next.has(item.path))next.delete(item.path);else next.add(item.path);
    if(next.size>500)return note("最多选择 500 项",true);
    resetSelection();next.forEach(id=>selected.add(id));update();
  };
  function localizeLibrary() {
    const en=document.documentElement.lang==="en";
    $("maInvert").textContent=en?"Invert":"反选";
    $("maFolder").textContent=en?"Open uploads":"打开素材文件夹";
  }
  localizeLibrary();
  new MutationObserver(localizeLibrary).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  $("maFolder").hidden=!window.webkit?.messageHandlers?.folders;
  $("maFolder").onclick=()=>window.webkit.messageHandlers.folders.postMessage("uploads");
  $("maNew").onclick=()=>edit("create");
  $("maRename").onclick=()=>edit("rename");
  $("maEditCancel").onclick=()=>editor.close();
  $("maEditName").onkeydown=e=>{if(e.key==="Enter"&&!e.isComposing)$("maEditSave").click()};
  $("maAdd").onclick=()=>{
    const group=Number($("maToGroup").value);
    if(!group)return note("请先选择或新建分组",true);
    change({op:"add",group,paths:[...selected]},"所选素材已加入分组");
  };
  $("maUnlink").onclick=()=>change({op:"remove",group:scope,paths:[...selected]},"已移出分组，素材仍保留");
  $("maHide").onclick=()=>change({op:scope==="hidden"?"restore":"hide",paths:[...selected]},"素材列表已更新");
  const player=$("resultVideo");
  function workName(src){
    if(!src || !src.startsWith(API+"/api/output/"))return "";
    const name=new URL(src).pathname.split("/").pop();
    return /^\d{8}-\d{6}-[0-9a-f]{8}\.mp4$/.test(name)?name:"";
  }
  function saveMovie(name){
    if(!name)return toast("请先选择作品","error");
    const bridge=window.webkit?.messageHandlers?.folders;
    if(bridge)return bridge.postMessage("saveVideo:"+name);
    const a=document.createElement("a");a.download=name;a.href=API+"/api/output/"+name;a.click();
  }
  function syncPreview(){
    $("continueMovie").disabled=$("exportMovie").disabled=!workName(player.src)||player.style.display==="none";
  }
  new MutationObserver(syncPreview).observe(player,{attributes:true,attributeFilter:["src","style"]});
  syncPreview();
  window.saveSelectedMovie=()=>saveMovie(workName(player.src));
  $("exportMovie").onclick=window.saveSelectedMovie;
  $("historyStrip").addEventListener("click",e=>{
    const b=e.target.closest(".save-movie");
    if(!b)return;
    e.stopPropagation();saveMovie(workName(b.closest(".hist-card").dataset.url));
  },true);
  async function continueMovie(name){
    if(!name)return;
    if((uploaded.first || uploaded.last)&&!studioLocale.confirm("用这件作品的最后一帧开始下一镜？会切到首帧生成，保留提示词和旧文件。"))return;
    try{
      const f=await send("last-frame",{name});
      chooseMode("i2v"); restoreVideoMedia({mode:"i2v",image_path:f.path});
      $("uploadRow").scrollIntoView({block:"nearest"});
      toast("尾帧已放入首帧并存进素材库，请填写下一镜的动作","success");
    }catch(e){toast("续拍失败 · "+e.message,"error")}
  }
  $("continueMovie").onclick=()=>continueMovie(workName(player.src));
  // The WebKit media menu cannot write an application-local URL to disk.
  // Keep the selected movie fixed even if a render finishes while the menu is open.
  const popup=make("div");popup.id="movieMenu";popup.hidden=true;popup.setAttribute("role","menu");
  document.body.append(popup);
  const dismiss=()=>{popup.hidden=true};
  document.addEventListener("contextmenu",e=>{
    dismiss();
    const card=e.target.closest(".hist-card"), main=e.target.closest("#resultVideo");
    const name=workName(card?.dataset.url || main?.src);
    if(!name)return;
    e.preventDefault();
    const action=(title,fn)=>{const b=button(title,()=>{dismiss();fn()});b.setAttribute("role","menuitem");return b};
    popup.replaceChildren(action("视频另存为…",()=>saveMovie(name)),action("用尾帧续拍",()=>continueMovie(name)),
      action("在访达中显示",()=>window.webkit?.messageHandlers.folders.postMessage("revealVideo:"+name)));
    if(typeof studioTools!=="undefined")for(const [title,op] of [
      ["续写并拼接","extend"],["按提示词重配音","dub"],["局部换脸","sfFace"],["视频超分","sxModel"],["查看参数","sfParams"]
    ])popup.append(action(title,()=>studioTools.openWork(name,op)));
    if(main){
      popup.append(action(main.paused?"播放":"暂停",()=>main.paused?main.play():main.pause()));
      if(main.webkitSupportsPresentationMode?.("picture-in-picture"))
        popup.append(action("画中画",()=>main.webkitSetPresentationMode("picture-in-picture")));
    }
    popup.hidden=false;
    popup.style.left=Math.max(6,Math.min(e.clientX,innerWidth-popup.offsetWidth-8))+"px";
    popup.style.top=Math.max(6,Math.min(e.clientY,innerHeight-popup.offsetHeight-8))+"px";
    popup.firstChild.focus({preventScroll:true});
  },true);
  document.addEventListener("pointerdown",e=>{if(!popup.contains(e.target))dismiss()},true);
  window.addEventListener("blur",dismiss);
  window.addEventListener("scroll",dismiss,true);
  document.addEventListener("keydown",e=>{
    if(popup.hidden)return;
    if(e.key==="Escape"||e.key==="Tab")dismiss();
    if(["ArrowUp","ArrowDown"].includes(e.key)){
      e.preventDefault();
      const items=Array.from(popup.children);
      items[(items.indexOf(document.activeElement)+(e.key==="ArrowUp"?-1:1)+items.length)%items.length].focus();
    }
  });
})();
