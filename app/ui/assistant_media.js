// Session-only attachment tray. Only the selected, resized JPEGs go to /api/glimmer.
function assistantMedia(panel,text,tr,note,onChange=()=>{}){
  const list=$("glItems"),suggestions=$("glMentions"),file=$("glFile");
  const items=[],removed=new Set(),maxItems=12,maxVideos=4,maxFrames=16;
  const sequence={image:0,video:0};
  let locked=true,vision=false,serial=0,session=0,choice=0,options=[],mentionStart=-1;
  let covers=Promise.resolve();
  // Checked means selected in this *draft*. Selection is retained across
  // provider changes; nothing is uploaded until the send/review boundary.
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
  const named=(name)=>new RegExp("(?<![A-Za-z0-9_.+-])@"+name+(/^(?:图片|图像|Image|Picture|视频|Video)\d+$/iu.test(name)?"(?![0-9A-Za-z_-])":"(?![\\p{L}\\p{N}_-])"),"gu");
  // Numbered workbench slots and aliases retain the original meaning even
  // when the tray uses the other UI language or a custom attachment name.
  const tagPattern=/(?<![A-Za-z0-9_.+-])@(?:图片|图像|image|picture|视频|video)\s*\d+(?![0-9A-Za-z_-])|<(?:图片|图像|image|picture|视频|video)\s*\d+>/giu;
  function refs(){
    const found=new Map();
    for(const item of items)if(named(item.name).test(text.value))found.set("@"+item.name,item);
    for(const match of text.value.matchAll(tagPattern)){
      const token=match[0],num=Number(token.match(/\d+/)[0]),kind=/视频|video/i.test(token)?"video":"image";
      const direct=items.find(i=>normalized(i.name)===normalized(token.slice(1).replace(/>$/,"").replace(/\s+/g,"")));
      const item=(token.startsWith("<")?null:direct)||items.find(i=>i.kind===kind&&i.slot===num)||
        (token.startsWith("<")?null:items.find(i=>i.kind===kind&&i.defaultNumber===num&&i.name===i.defaultName));
      // Unbound placeholders in an otherwise text-only draft are valid.
      // Existing/removed media makes a numbered reference actionable.
      if(item||items.length||removed.size)found.set(token,item||null);
    }
    for(const name of removed)if(named(name).test(text.value)&&!found.has("@"+name))found.set("@"+name,null);
    return found;
  }
  function blocked(){
    const references=refs(),tokens=[...references.keys()],missing=[...references].filter(([,item])=>!item||!item.checked).map(([name])=>name);
    if(!vision&&(tokens.length||active().length)){
      return tr("当前模型不支持图片或视频采样帧；请选择视觉模型，或取消所有附件选择并明确移除媒体引用。","This model cannot read images or video frames. Switch to a vision model, or deselect all media and explicitly remove media references.")+
        (tokens.length?" "+tokens.join(", "):"");
    }
    if(missing.length)return tr("请勾选对应附件或移除引用 ","Select the attachment or remove ")+missing.join(", ");
    return "";
  }
  function change(){controls(locked,vision);onChange()}

  function hideMenu(){
    suggestions.hidden=true;
    suggestions.replaceChildren();
    text.setAttribute("aria-expanded","false");
    options=[];mentionStart=-1;
  }
  function controls(busy,canSee){
    locked=busy;vision=canSee;
    const count=active().length;
    for(const id of buttons)$(id).disabled=locked;
    $("glAll").hidden=$("glClear").hidden=!items.length;
    $("glClear").disabled=locked;
    $("glAll").textContent=count===items.length?tr("全不选","Select none"):tr("全选","Select all");
    $("glCount").textContent=(vision?tr("本次已选 ","Selected for this request "):tr("草稿已选 ","Draft selected "))+count+" / "+items.length+tr(" 项（上限 12）"," items (limit 12)")+
      (vision?"":tr(" · 当前模型不发送附件"," · This model does not receive media"));
    $("glHint").textContent=vision?
      tr("勾选附件，改名后用 @ 引用。最多 4 段视频，每段最多抽取 6 帧，全部最多 16 帧，带时间、不含声音。","Select attachments, rename and reference with @. Up to 4 videos, 6 frames per video, 16 images/frames total; timestamps, no audio."):
      tr("可选择、添加或引用草稿附件，但此模型只发送文字。切换视觉模型后才可分析已选素材。","You may select, add or reference draft attachments, but this model sends text only. Switch to a vision model to analyze selected media.");
    const warning=$("glRefWarning"),reason=blocked();
    warning.textContent=reason;warning.hidden=!reason;
    const selectRefs=$("glSelectRefs");
    selectRefs.hidden=![...refs().values()].some(i=>i&&!i.checked);
    selectRefs.disabled=locked;
    for(const item of items){
      item.box.checked=item.checked;item.row.classList.toggle("included",item.checked);
      item.box.disabled=item.insert.disabled=locked;
      item.field.disabled=item.remove.disabled=locked;
    }
    if(busy)hideMenu();
  }
  function insert(item,fromMenu=false){
    if(locked)return;
    const start=fromMenu?mentionStart:text.selectionStart,end=text.selectionEnd;
    const prefix=start>0&&!/\s/.test(text.value[start-1])?" ":"";
    const token=prefix+"@"+item.name+" ";
    if(text.value.length-end+start+token.length>text.maxLength)return note(tr("文字过长，请缩短后再试","Text too long. Shorten it and retry."),true);
    text.setRangeText(token,start,end,"end");
    item.checked=true;
    hideMenu();change();text.focus();
  }
  function suggest(){
    if(locked||text.selectionStart!==text.selectionEnd)return hideMenu();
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
  text.oninput=text.oncompositionend=()=>{suggest();onChange();controls(locked,vision)};
  text.onclick=suggest;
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
    hideMenu();change();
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
    item.box.onchange=()=>{item.checked=item.box.checked;change()};
    item.remove.onclick=()=>{discard(item);hideMenu();change()};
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
    if(include&&locked)return false;
    const batch=[],existing=[];
    for(const row of rows){
      if(!["image","video"].includes(row.kind))throw Error(tr("只支持图片和视频","Choose images or videos only."));
      const same=i=>row.path&&i.path===row.path&&(!row.slot||i.kind===row.kind&&i.slot===row.slot);
      const dupe=items.find(same);
      if(dupe)existing.push(dupe);
      else if(!batch.some(same))batch.push(row);
    }
    if(items.length+batch.length>maxItems||[...items,...batch].filter(i=>i.kind==="video").length>maxVideos)
      throw Error(tr("最多 12 项附件，其中视频最多 4 段。请先移除多余附件。","Up to 12 attachments, including up to 4 videos. Remove extra items first."));
    if(include)for(const item of existing)item.checked=true;
    for(const row of batch){
      const base=row.kind==="image"?tr("图片","Image"):tr("视频","Video");
      let name,n=row.slot||sequence[row.kind]+1;
      while(removed.has(base+n)||items.some(i=>i.kind===row.kind&&i.defaultNumber===n||i.name===base+n))n++;
      sequence[row.kind]=Math.max(sequence[row.kind],n);
      name=base+n;
      const url=row.path?asset(row.path):row.file?URL.createObjectURL(row.file):row.url;
      const item={kind:row.kind,path:row.path,url,owned:!!row.file&&!row.path,title:row.title,name,
        slot:row.slot,defaultName:name,defaultNumber:n,uid:++serial,checked:include};
      items.push(item);render(item);
    }
    change();
    mediaViews.watch(list);
    return true;
  }
  function chooseFiles(files){
    if(!files.length||locked)return;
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
    items.forEach(i=>i.checked=checked);change();
  }
  $("glAll").onclick=()=>mark(items.some(i=>!i.checked));
  $("glClear").onclick=()=>{for(const item of [...items])discard(item);hideMenu();change()};
  $("glSelectRefs").onclick=()=>{if(!locked){for(const item of refs().values())if(item)item.checked=true;change()}};
  function clear(){
    session++;closePreview();hideMenu();
    covers=Promise.resolve();
    for(const item of [...items])discard(item);
    serial=0;sequence.image=sequence.video=0;removed.clear();file.value="";
    controls(true,false);
  }
  function open(image){
    clear();
    const rows=[];
    const push=(kind,path,url,slot)=>{if(path||url)rows.push({kind,path,url,slot})};
    if(image)imState.refs.forEach((i,n)=>push("image",i.path,i.url,n+1));
    else if(state.mode==="ref2v"){
      state.refAssets.images.forEach((i,n)=>push("image",i.path,null,n+1));
      state.refAssets.videos.forEach((i,n)=>push("video",i.path,null,n+1));
    }else if(state.mode==="viggle"){
      state.viggle.refs.forEach((i,n)=>{if(i)push("image",i.path,null,n+1)});
      push("video",state.viggle.source?.path,null,1);
    }else if(state.mode!=="t2v"){
      push("image",uploaded.first,null,1);
      if(state.mode==="flf2v")push("image",uploaded.last,null,2);
    }
    let videos=0;
    const selected=rows.filter(i=>i.kind!=="video"||++videos<=maxVideos).slice(0,maxItems);
    add(selected,false);
    return rows.length>selected.length;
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
  function validate(){const reason=blocked();if(reason)throw Error(reason)}
  function summary(){
    const selected=active(),videos=selected.filter(i=>i.kind==="video").length,images=selected.length-videos;
    const max=images+(videos?Math.min(6,Math.floor((maxFrames-images)/videos))*videos:0);
    return {images,videos,max,names:selected.map(i=>"@"+i.name)};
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
        result.push({name:item.name,kind:item.kind,frames,...(item.slot?{slot:item.slot}:{})});
      }catch(e){
        if(signal.aborted)throw Error("已停止");
        throw Error("@"+item.name+" · "+(item.kind==="image"?tr("参考图格式无效","Invalid reference image."):e.message));
      }
    }
    if(JSON.stringify(result).length>11*1024*1024)throw Error(tr("附件过大，请减少附件数量","Attachments too large. Include fewer items."));
    return result;
  }
  return {open,clear,controls,prepare,validate,blocked,summary,signature:()=>JSON.stringify(active().map(i=>[i.uid,i.name,i.slot||0])),count:()=>active().length};
}
