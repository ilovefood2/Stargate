// Session-only attachment tray. Only the selected, resized JPEGs go to /api/glimmer.
function assistantMedia(panel,text,tr,note){
  const list=$("glItems"),suggestions=$("glMentions"),file=$("glFile");
  const items=[],removed=new Set(),maxItems=12,maxVideos=4,maxFrames=16;
  let locked=true,vision=false,serial=0,session=0,choice=0,options=[],mentionStart=-1;
  let covers=Promise.resolve();
  const active=()=>items.filter(item=>item.checked);
  const normalized=s=>s.normalize("NFKC").toLowerCase();
  const valid=/^[\p{L}\p{N}_-]{1,32}$/u;
  const asset=id=>API+"/api/asset/"+encodeURIComponent(id);
  const buttons=["glChoose","glLibrary","glAll"];
  const preview=document.createElement("dialog");
  preview.id="glViewer";
  document.body.append(preview);
  function closePreview(){
    mediaViews.release(preview);
    preview.replaceChildren();
    if(preview.open)preview.close();
  }
  preview.onclose=()=>{if(!preview.open)closePreview()};
  function view(item){
    closePreview();
    const video=item.kind==="video",el=document.createElement(video?"video":"img");
    if(video){el.controls=true;el.playsInline=true}
    else el.alt=item.name;
    const title=document.createElement("strong"),close=document.createElement("button");
    title.textContent="@"+item.name;close.textContent=tr("关闭","Close");close.onclick=closePreview;
    preview.append(title,close,el);preview.showModal();
    el.src=item.url;
  }
  const named=(name)=>new RegExp("@"+name+"(?![\\p{L}\\p{N}_-])","gu");
  function hideMenu(){
    suggestions.hidden=true;
    suggestions.replaceChildren();
    text.setAttribute("aria-expanded","false");
    options=[];mentionStart=-1;
  }
  function controls(busy,canSee){
    locked=busy;vision=canSee;
    const count=active().length;
    for(const id of buttons)$(id).disabled=locked||!vision;
    $("glAll").hidden=$("glClear").hidden=!items.length;
    $("glClear").disabled=locked;
    $("glAll").textContent=count===items.length?tr("全不选","Select none"):tr("全选","Select all");
    $("glCount").textContent=tr("已附上 ","Included ")+count+" / "+maxItems;
    for(const item of items){
      item.box.checked=item.checked;item.row.classList.toggle("included",item.checked);
      item.box.disabled=item.insert.disabled=locked||!vision;
      item.field.disabled=item.remove.disabled=locked;
    }
    if(!canSee||busy)hideMenu();
  }
  function insert(item,fromMenu=false){
    if(!vision||locked)return;
    const start=fromMenu?mentionStart:text.selectionStart,end=text.selectionEnd;
    const prefix=start>0&&!/\s/.test(text.value[start-1])?" ":"";
    const token=prefix+"@"+item.name+" ";
    if(text.value.length-end+start+token.length>text.maxLength)return note(tr("文字过长，请缩短后再试","Text too long. Shorten it and retry."),true);
    text.setRangeText(token,start,end,"end");
    item.checked=true;
    hideMenu();controls(locked,vision);text.focus();
  }
  function suggest(){
    if(locked||!vision||text.selectionStart!==text.selectionEnd)return hideMenu();
    const match=text.value.slice(0,text.selectionStart).match(/@([\p{L}\p{N}_-]*)$/u);
    if(!match)return hideMenu();
    options=items.filter(i=>normalized(i.name).includes(normalized(match[1])));
    if(!options.length)return hideMenu();
    mentionStart=match.index;choice=0;
    suggestions.replaceChildren(...options.map(item=>{
      const b=document.createElement("button");
      b.type="button";b.textContent="@"+item.name;
      b.onmousedown=e=>e.preventDefault();
      b.onclick=()=>insert(item,true);
      return b;
    }));
    suggestions.hidden=false;
    text.setAttribute("aria-expanded","true");
    suggestions.firstChild.classList.add("active");
  }
  text.oninput=text.onclick=text.oncompositionend=suggest;
  text.onkeyup=e=>{if(["ArrowLeft","ArrowRight","Home","End"].includes(e.key))suggest()};
  text.onkeydown=e=>{
    if(!options.length||e.isComposing)return;
    if(e.key==="Escape"){e.preventDefault();hideMenu();return}
    if(["Enter","Tab"].includes(e.key)&&!e.shiftKey){
      e.preventDefault();insert(options[choice],true);return;
    }
    if(!["ArrowDown","ArrowUp"].includes(e.key))return;
    e.preventDefault();suggestions.children[choice].classList.remove("active");
    choice=(choice+options.length+(e.key==="ArrowUp"?-1:1))%options.length;
    const btn=suggestions.children[choice];
    btn.classList.add("active");btn.scrollIntoView({block:"nearest"});
  };
  panel.addEventListener("pointerdown",e=>{if(e.target!==text&&!suggestions.contains(e.target))hideMenu()});
  function rename(item){
    const next=item.field.value.trim().normalize("NFKC").replace(/^@/,"");
    if(!valid.test(next)||items.some(i=>i!==item&&normalized(i.name)===normalized(next))){
      item.field.value=item.name;
      note(tr("名称不能重复，请用 1–32 个中英文字、数字、短横线或下划线。","Use a unique name of 1–32 letters, digits, hyphens or underscores."),true);
      return;
    }
    const old=item.name;
    if(old!==next){
      const cursor=text.selectionStart;
      const replaced=text.value.replace(named(old),"@"+next);
      if(replaced.length>text.maxLength){item.field.value=old;return note(tr("文字过长，请缩短后再试","Text too long."),true)}
      const offset=text.value.slice(0,cursor).replace(named(old),"@"+next).length;
      text.value=replaced;
      text.setSelectionRange(offset,offset);
      removed.add(old);removed.delete(next);
    }
    item.name=item.field.value=next;
    item.box.setAttribute("aria-label",tr("附上 ","Include ")+next);
    item.insert.title=tr("在文字中引用 ","Insert " )+"@"+next;
    item.remove.setAttribute("aria-label",tr("移除 ","Remove ")+next);
    hideMenu();
  }
  function discard(item){
    item.cover?.abort();
    if(item.owned)URL.revokeObjectURL(item.url);
    item.row.remove();
    removed.add(item.name);
    items.splice(items.indexOf(item),1);
  }
  function render(item){
    const row=item.row=document.createElement("div");
    row.className="glItem";
    row.innerHTML='<input type="checkbox"><button type="button" class="glMini"></button>'+
      '<label><span>@</span><input type="text" maxlength="32" autocomplete="off" spellcheck="false"></label>'+
      '<button type="button" class="glInsert"></button><button type="button" class="glRemove">×</button>';
    const thumb=row.querySelector(".glMini");
    item.box=row.querySelector("input");item.field=row.querySelector('input[type="text"]');
    item.insert=row.querySelector(".glInsert");item.remove=row.querySelector(".glRemove");
    item.insert.textContent=tr("引用","Insert");
    item.field.value=item.name;
    item.field.setAttribute("aria-label",tr("附件名称","Attachment name"));
    item.field.onchange=()=>rename(item);
    item.field.onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();item.field.blur()}};
    item.box.onchange=()=>{item.checked=item.box.checked;controls(locked,vision)};
    item.remove.onclick=()=>{discard(item);hideMenu();controls(locked,vision)};
    item.insert.onclick=()=>insert(item);
    const video=item.kind==="video";
    thumb.title=item.title||tr("预览","Preview");
    thumb.setAttribute("aria-label",thumb.title);
    thumb.onclick=()=>view(item);
    if(video)thumb.classList.add("video");
    const img=document.createElement("img");
    img.alt="";img.loading="lazy";
    if(item.path){
      row.dataset.coverUrl="/api/asset-cover/"+encodeURIComponent(item.path);
      thumb.dataset.coverTarget="";
      if(!video)thumb.textContent="▧";
    }else if(video){
      thumb.textContent=tr("视频","Video");
      // Decode one cover at a time. No player stays attached to the list.
      item.cover=new AbortController();
      const signal=item.cover.signal;
      covers=covers.then(async()=>{
        if(signal.aborted)return;
        const [frame]=await sample(item,1,160,signal);
        if(!signal.aborted){img.src=frame.jpeg;thumb.replaceChildren(img)}
      }).catch(()=>{});
    }else{
      img.src=item.url;thumb.append(img);
    }
    list.append(row);rename(item);
  }
  function add(rows,include){
    if(include&&(locked||!vision))return false;
    const batch=[],existing=[];
    for(const row of rows){
      if(!["image","video"].includes(row.kind))throw Error(tr("只支持图片和视频","Choose images or videos only."));
      const dupe=items.find(i=>row.path&&i.path===row.path);
      if(dupe)existing.push(dupe);
      else if(!row.path||!batch.some(x=>x.path===row.path))batch.push(row);
    }
    if(items.length+batch.length>maxItems||[...items,...batch].filter(i=>i.kind==="video").length>maxVideos)
      throw Error(tr("最多 12 项附件，其中视频最多 4 段。请先移除多余附件。","Up to 12 attachments, including up to 4 videos. Remove extra items first."));
    if(include)for(const item of existing)item.checked=true;
    for(const row of batch){
      const base=row.kind==="image"?tr("图片","Image"):tr("视频","Video");
      let name;
      do{name=base+(++serial)}while(removed.has(name)||items.some(i=>i.name===name));
      const url=row.path?asset(row.path):row.file?URL.createObjectURL(row.file):row.url;
      const item={kind:row.kind,path:row.path,url,owned:!!row.file&&!row.path,title:row.title,name,checked:include};
      items.push(item);render(item);
    }
    controls(locked,vision);
    mediaViews.watch(list);
    return true;
  }
  function chooseFiles(files){
    if(!files.length||locked||!vision)return;
    try{
      add([...files].map(file=>{
        const kind=file.type.split("/")[0]||(/\.(mp4|mov|m4v|webm)$/i.test(file.name)?"video":
          /\.(png|jpe?g|heic|heif|webp|gif|avif)$/i.test(file.name)?"image":"");
        return {kind,file,title:file.name};
      }),true);
      note("");
    }catch(e){note(e.message,true)}
  }
  $("glChoose").onclick=()=>file.click();
  file.onchange=()=>{chooseFiles(file.files);file.value=""};
  $("glLibrary").onclick=()=>window.browseMaterials(rows=>add(rows.map(r=>({kind:r.kind,path:r.path,title:r.name})),true));
  panel.addEventListener("dragover",e=>{if(Array.from(e.dataTransfer?.types||[]).includes("Files"))e.preventDefault()});
  panel.addEventListener("drop",e=>{
    if(!e.dataTransfer?.files.length)return;
    e.preventDefault();e.stopPropagation();chooseFiles(e.dataTransfer.files);
  });
  function mark(checked){
    items.forEach(i=>i.checked=checked);controls(locked,vision);
  }
  $("glAll").onclick=()=>mark(items.some(i=>!i.checked));
  $("glClear").onclick=()=>{for(const item of [...items])discard(item);hideMenu();controls(locked,vision)};
  function clear(){
    session++;closePreview();hideMenu();
    covers=Promise.resolve();
    for(const item of [...items])discard(item);
    serial=0;removed.clear();file.value="";
    controls(true,false);
  }
  function open(image){
    clear();
    const rows=[];
    const push=(kind,path,url)=>{if(path||url)rows.push({kind,path,url})};
    if(image)for(const i of imState.refs)push("image",i.path,i.url);
    else if(state.mode==="ref2v"){
      for(const i of state.refAssets.images)push("image",i.path);
      for(const i of state.refAssets.videos)push("video",i.path);
    }else if(state.mode==="viggle"){
      for(const i of state.viggle.refs)if(i)push("image",i.path);
      push("video",state.viggle.source?.path);
    }else if(state.mode!=="t2v"){
      push("image",uploaded.first);
      if(state.mode==="flf2v")push("image",uploaded.last);
    }
    add(rows.slice(0,maxItems),false);
    return rows.length>maxItems;
  }
  function jpeg(el,width,height,edge){
    if(!width||!height)throw Error(tr("画面不可用","Unable to read image"));
    const canvas=document.createElement("canvas"),factor=Math.min(1,edge/Math.max(width,height));
    canvas.width=Math.max(1,Math.round(width*factor));canvas.height=Math.max(1,Math.round(height*factor));
    const ctx=canvas.getContext("2d");
    ctx.drawImage(el,0,0,canvas.width,canvas.height);
    const result=canvas.toDataURL("image/jpeg",.88);
    canvas.width=canvas.height=0;
    if(!result.startsWith("data:image/jpeg;base64,"))throw Error(tr("无法提取画面","Could not extract frame"));
    return result;
  }
  function waitFor(video,event,start,signal){
    return new Promise((resolve,reject)=>{
      const finish=error=>{
        clearTimeout(timer);
        video.removeEventListener(event,done);video.removeEventListener("error",failed);
        signal.removeEventListener("abort",failed);
        error?reject(error):resolve();
      };
      const failed=()=>finish(Error(tr("视频读取失败，请使用可播放的 MP4 或 MOV","Video unavailable. Try a playable MP4 or MOV.")));
      const done=()=>finish();
      const timer=setTimeout(failed,20000);
      video.addEventListener(event,done);video.addEventListener("error",failed);
      signal.addEventListener("abort",failed);
      try{start()}catch{failed()}
    });
  }
  async function sample(item,budget,edge,signal){
    const video=document.createElement("video");
    video.muted=true;video.playsInline=true;video.preload="auto";
    try{
      await waitFor(video,"loadeddata",()=>{video.src=item.url},signal);
      const seconds=video.duration;
      if(!Number.isFinite(seconds)||seconds<=0)throw Error(tr("视频时长无效","Invalid duration"));
      const n=Math.min(budget,Math.max(1,Math.ceil(seconds*2))),frames=[];
      for(let i=0;i<n;i++){
        if(signal.aborted)throw Error("已停止");
        const at=seconds*(i+.5)/n;
        await waitFor(video,"seeked",()=>{video.currentTime=at},signal);
        frames.push({at:Math.round(at*1000)/1000,jpeg:jpeg(video,video.videoWidth,video.videoHeight,edge)});
      }
      return frames;
    }finally{video.pause();video.removeAttribute("src");video.load()}
  }
  function validate(){
    for(const name of [...removed,...items.filter(i=>!i.checked).map(i=>i.name)]){
      if(named(name).test(text.value))throw Error(tr("请勾选对应附件或移除引用 ","Select the attachment or remove " )+"@"+name);
    }
  }
  async function prepare(signal){
    validate();
    const current=session,selected=active(),videos=selected.filter(i=>i.kind==="video").length;
    const budget=videos?Math.min(6,Math.floor((maxFrames-selected.length+videos)/videos)):0;
    const edge=selected.length===1&&!videos?1024:selected.length+videos*budget>8?640:800;
    const result=[];
    for(const item of selected){
      if(signal.aborted||current!==session)throw Error("已停止");
      note(tr("正在准备 ","Preparing ")+"@"+item.name+" · "+(result.length+1)+"/"+selected.length);
      try{
        let frames;
        if(item.kind==="video")frames=await sample(item,budget,edge,signal);
        else{
          const img=new Image();
          img.src=item.url;
          await img.decode();
          frames=[{jpeg:jpeg(img,img.naturalWidth,img.naturalHeight,edge)}];
        }
        result.push({name:item.name,kind:item.kind,frames});
      }catch(e){
        if(signal.aborted)throw Error("已停止");
        throw Error("@"+item.name+" · "+(item.kind==="image"?tr("参考图格式无效","Invalid reference image."):e.message));
      }
    }
    if(JSON.stringify(result).length>11*1024*1024)throw Error(tr("附件过大，请减少附件数量","Attachments too large. Include fewer items."));
    return result;
  }
  return {open,clear,controls,prepare,validate,uncheck:()=>mark(false),count:()=>active().length};
}
