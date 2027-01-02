// Completed gallery outputs only. The server rechecks each work's lock before Trash.
(()=>{
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  const dialog=document.createElement("dialog");
  dialog.id="workManager";
  dialog.translate=false;
  dialog.setAttribute("aria-labelledby","wmTitle");
  document.body.append(dialog);
  function entry(after,id,image){
    const b=document.createElement("button");
    b.type="button";b.id=id;b.className="text-btn";b.translate=false;
    b.setAttribute("aria-haspopup","dialog");
    b.onclick=()=>open(image);
    $(after).after(b);
    return b;
  }
  const movies=entry("histCount","manageWorks",false),pictures=entry("imCount","managePictures",true);
  function label(){
    movies.textContent=tr("作品批量管理","Manage works");
    pictures.textContent=tr("图片批量管理","Manage images");
  }
  label();
  new MutationObserver(label).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});

  let generation=0,images=false,items=[],visible=[],review=false,busy=false,stop=false,anchor=null;
  const selected=new Set(),errors=new Map();
  const list=()=>dialog.querySelector("#wmList");
  function reset(){
    selected.clear();anchor=null;
    $("wmMessage").textContent="";
    list().scrollTop=0;
    draw();
  }
  function controls(){
    const n=selected.size;
    $("wmCount").textContent=tr("已选 ","Selected ")+n+" / "+visible.length;
    $("wmClear").disabled=$("wmReview").disabled=!n;
    $("wmAll").disabled=n===visible.length;
    $("wmInvert").disabled=!visible.length;
    $("wmReview").textContent=tr("移到废纸篓","Move to Trash")+" ("+n+")…";
    $("wmConfirm").textContent=tr("确认移走 ","Confirm Trash · ")+n+tr(" 件","");
    $("wmConfirm").disabled=busy||!n;
    $("wmFilters").hidden=$("wmReview").hidden=review;
    $("wmWarning").hidden=$("wmBack").hidden=$("wmConfirm").hidden=!review;
    $("wmStop").hidden=!busy;
    $("wmBack").disabled=$("wmClose").disabled=busy;
  }
  function card(row){
    const b=document.createElement("button");
    b.type="button";
    b.dataset.coverUrl=(images?"/api/still-cover/":"/api/history/cover/")+encodeURIComponent(row.name);
    b.dataset.version=String(row.cover_version||"");
    b.innerHTML='<span data-cover-target>▧</span><strong></strong><small></small><span class="wmFailure"></span>';
    b.querySelector("strong").textContent=row.name;
    const s=row.settings||row;
    b.querySelector("small").textContent=[s.mode?.toUpperCase()||s.image_label,
      s.width&&s.height?s.width+" × "+s.height:"",s.seed!=null?"S "+s.seed:""].filter(Boolean).join(" · ");
    b.title=[row.name,s.prompt].filter(Boolean).join("\n");
    b.onclick=e=>{
      if(review||busy)return;
      const i=visible.indexOf(row),add=!selected.has(row.name);
      const start=e.shiftKey&&anchor!==null?anchor:i;
      for(let k=Math.min(i,start);k<=Math.max(i,start);k++){
        const name=visible[k].name;
        if(add)selected.add(name);else selected.delete(name);
      }
      anchor=i;draw();
    };
    return b;
  }
  function draw(){
    const search=$("wmSearch").value.trim().toLowerCase();
    visible=items.filter(row=>{
      const s=row.settings||row;
      return [row.name,s.prompt,s.mode,s.model,s.image_label,s.seed].join(" ").toLowerCase().includes(search);
    });
    const rows=review?visible.filter(r=>selected.has(r.name)):visible;
    if(list().firstChild?.nodeType===Node.TEXT_NODE)list().replaceChildren();
    mediaViews.sync(list(),rows,r=>r.name,card,(b,row)=>{
      b.setAttribute("aria-pressed",String(selected.has(row.name)));
      b.disabled=review;
      b.querySelector(".wmFailure").textContent=errors.get(row.name)||"";
    });
    if(!rows.length)list().textContent=tr("没有匹配的作品","No matching works");
    controls();
  }
  async function open(image){
    if(dialog.open||busy)return;
    const rev=++generation;
    images=image;items=[];review=false;errors.clear();
    dialog.innerHTML=`<header><h2 id="wmTitle">${image?pictures.textContent:movies.textContent}</h2>
      <button id="wmClose">${tr("关闭","Close")}</button></header>
      <div id="wmFilters"><input id="wmSearch" type="search" placeholder="${tr("搜索文件名、提示词、模型或种子","File, prompt, model or seed")}">
      <button id="wmAll">${tr("全选当前结果","Select all results")}</button>
      <button id="wmInvert">${tr("反选","Invert")}</button><button id="wmClear">${tr("清空选择","Clear selection")}</button></div>
      <p id="wmWarning" hidden>${tr("请核对下方作品。每件作品的整个文件夹（成片、中间文件、日志和参数）将移到访达废纸篓。素材库、模型和另存的外部副本会保留。","Review the works below. Each entire work folder, including intermediate files, logs and settings, will move to Finder Trash. Library assets, models and separate external copies are kept.")}</p>
      <div id="wmList"></div>
      <footer><strong id="wmCount"></strong><span id="wmMessage" role="status"></span>
      <button id="wmReview" class="wmDanger"></button><button id="wmBack" hidden>${tr("返回修改","Back")}</button>
      <button id="wmConfirm" class="wmDanger" hidden></button>
      <button id="wmStop" hidden>${tr("停止后续操作","Stop after current")}</button></footer>`;
    $("wmSearch").setAttribute("aria-label",$("wmSearch").placeholder);
    $("wmSearch").oninput=reset;
    $("wmClose").onclick=()=>dialog.close();
    $("wmAll").onclick=()=>{for(const r of visible)selected.add(r.name);anchor=null;draw()};
    $("wmInvert").onclick=()=>{for(const {name} of visible)if(!selected.delete(name))selected.add(name);anchor=null;draw()};
    $("wmClear").onclick=reset;
    $("wmReview").onclick=()=>{
      if(busy||!selected.size)return;
      review=true;list().scrollTop=0;$("wmMessage").textContent="";draw();$("wmBack").focus();
    };
    $("wmBack").onclick=()=>{review=false;draw();$("wmReview").focus()};
    $("wmConfirm").onclick=move;
    $("wmStop").onclick=()=>{stop=true;$("wmStop").disabled=true};
    dialog.showModal();reset();
    list().textContent=tr("正在读取作品…","Loading works…");
    $("wmSearch").disabled=true;
    try{
      const data=await api(image?"/api/images":"/api/history");
      if(rev!==generation||!dialog.open)return;
      items=data.items;draw();
      $("wmSearch").disabled=false;
      $("wmMessage").textContent=tr("按住 Shift 连选，搜索会清空选择。","Shift-click for a range. Searching clears selection.");
    }catch(e){if(rev===generation&&dialog.open)list().textContent=e.message}
  }
  async function move(event){
    if(event?.detail>1||!review||busy||!selected.size)return;
    const names=visible.filter(r=>selected.has(r.name)).map(r=>r.name);
    if(names.length!==selected.size)return;
    busy=true;stop=false;errors.clear();$("wmStop").disabled=false;controls();
    const moved=new Set();
    let refreshError="";
    try{
      for(const name of names){
        if(stop)break;
        $("wmMessage").textContent=tr("正在移走 ","Moving ")+(moved.size+errors.size+1)+" / "+names.length;
        try{
          const result=await api("/api/history/trash",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({name})});
          if(!result?.ok)throw Error(result?.error||tr("移除结果未确认，请刷新","Unconfirmed result. Refresh the gallery."));
          moved.add(name);selected.delete(name);
        }catch(e){errors.set(name,e.message)}
      }
      items=items.filter(r=>!moved.has(r.name));
      if(images){
        if(moved.has(imState.lastJob+".png"))imState.lastJob=null;
        if(moved.has(imState.selected?.name))selectPicture(null);
        await refreshImages();
      }else{
        const player=$("resultVideo");
        if(player.src&&moved.has(new URL(player.src).pathname.split("/").pop())){
          player.pause();player.removeAttribute("src");player.load();player.style.display="none";
          if(!state.activeJobs.length)$("emptyState").style.display="flex";
        }
        state.history=state.history.filter(r=>!moved.has(r.name));
        await loadHistory();
      }
    }catch(e){refreshError=" · "+e.message}
    finally{
      busy=false;review=false;anchor=null;draw();
      $("wmMessage").textContent=tr("已移走 ","Moved ")+moved.size+" / "+names.length+
        (errors.size?tr(" · 失败 "," · Failed ")+errors.size:"")+
        (stop?tr(" · 已停止"," · Stopped"):"")+refreshError;
    }
  }
  dialog.oncancel=e=>{if(busy)e.preventDefault()};
  dialog.onclose=()=>{if(dialog.open)return;generation++;list().replaceChildren();items=[];visible=[];selected.clear();errors.clear()};
})();
