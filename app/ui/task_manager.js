// Workbench-wide task list. Re-submission always goes through the normal job review.
(()=>{
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  const open=document.createElement("button");
  open.type="button"; open.id="tmOpen"; open.className="text-btn";
  $("histCount").after(open);
  const relayOpen=document.createElement("button");
  relayOpen.type="button";relayOpen.id="relayStatus";relayOpen.className="text-btn";
  ($("relayExternal")?.parentElement||open).after(relayOpen);
  const dialog=document.createElement("dialog");
  dialog.id="taskManager";dialog.setAttribute("aria-labelledby","tmTitle");dialog.setAttribute("translate","no");
  document.body.append(dialog);
  const modes={ref2v:["参考生成","References"],viggle:["人物替换","Swap"],image:["图片生成","Image"],magi2:["MAGI-2","MAGI-2"],diffusers_video:["独立视频模型","Video model"],
    t2v:["文生视频","Text"],i2v:["首帧生成","First frame"],flf2v:["首尾帧","First & last"],excerpt:["原片直出","Excerpt"],
    finish:["成片处理","Post-process"],montage:["合并成片","Joined"],viggle_2x:["视频超分","Upscale"],metal_scale:["视频超分","Upscale"]};
  const states={running:["运行中","Running"],queued:["排队中","Queued"],cancelling:["清理中","Stopping"],other:["其他窗口","Other window"],
    done:["已完成","Done"],error:["失败","Failed"],cancelled:["已取消","Cancelled"],unfinished:["未完成","Incomplete"]};
  const tabs={all:["全部","All"],active:["进行中","Active"],queued:states.queued,error:states.error,
    cancelled:states.cancelled,unfinished:states.unfinished,done:states.done};
  const live=x=>["running","queued","cancelling","other"].includes(x.status);
  const canStop=x=>["running","queued"].includes(x.status);
  const post=body=>api("/api/tasks",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const pageSize=40, selected=new Map();
  let rows=[],shown=[],filteredRows=[],page=0,tab="all",paused=false,busy=false,timer=null,epoch=0,refreshFlight=null,lastFingerprint="",lastRefresh=0;
  const progress=new Map();
  window.updateUpscaleStatus=(id,job)=>{
    if(job.status==="queued"||job.status==="running")progress.set(id,job);
    else progress.delete(id);
    label();
  };
  const label=()=>{
    const running=[...progress.values()].find(t=>t.status==="running");
    relayOpen.textContent=tr("强化状态","Upscale status")+(running?" · "+running.progress+"%":progress.size?tr(" · 排队中"," · Queued"):"");
    relayOpen.title=running?.note||"";
    open.textContent=tr("任务管理","Tasks")+(paused?tr(" · 已暂停"," · Paused"):"");open.classList.toggle("paused",paused);};
  label();new MutationObserver(label).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  function storyboardStatus(){
    const btn=$("tmStoryboard");if(!btn)return;
    const summary=typeof stargateBoard!=="undefined"?stargateBoard.liveSummary?.():null;
    btn.hidden=!summary;
    if(summary)btn.textContent=tr("分镜后台队列 · ","Storyboard queue · ")+summary.remaining+" / "+summary.total+tr(" 待完成 · 查看"," remaining · View");
  }
  window.addEventListener("storyboardbatchchange",storyboardStatus);
  function message(text,error=false){
    $("tmMessage").textContent=text;
    $("tmMessage").classList.toggle("tmError",error);
  }
  function node(tag,txt,cls){
    const n=document.createElement(tag);n.textContent=txt;if(cls)n.className=cls;return n;
  }
  function mode(r){return modes[r.mode]?tr(...modes[r.mode]):r.mode;}
  function name(r){return (r.relay_file?.original||r.prompt||r.name||r.id).replace(/\s+/g," ").trim();}
  function elapsed(n){return Math.floor(n/60)+"m "+n%60+"s";}
  function chosen(){return rows.filter(r=>selected.get(r.id)===r.status);}
  function controls(){
    const sel=chosen(),n=sel.length;
    const count=shown.filter(r=>selected.has(r.id)).length;
    $("tmAll").checked=count>0&&count===shown.length;
    $("tmAll").indeterminate=count>0&&count<shown.length;
    $("tmAll").disabled=busy||!shown.length;
    $("tmSelected").textContent=tr("已选 ","Selected ")+n+tr(" 项","")+(n>count?tr("（含其他页 "," (other pages ")+(n-count)+tr("）",")"):"");
    $("tmCancel").disabled=busy||!sel.some(canStop);
    $("tmTrash").disabled=busy||!sel.some(x=>!live(x));
    $("tmRetry").disabled=busy||!sel.some(x=>x.retry);
    $("tmClear").disabled=busy||!n;
    $("tmPause").disabled=busy;
    $("tmPause").textContent=paused?tr("恢复队列","Resume queue"):tr("暂停队列","Pause queue");
    $("tmPause").classList.toggle("tmPrimary",paused);
    $("tmBanner").hidden=!paused;
    $("tmClose").disabled=busy;
    $("tmStopBatch").hidden=!busy;
    $("tmPanel").inert=busy;
    for(const box of $("tmList").querySelectorAll("input")){
      box.checked=selected.has(box.value);box.closest("article").classList.toggle("picked",box.checked);
    }
  }
  function draw(){
    const type=$("tmKind").value,search=$("tmSearch").value.toLowerCase().trim();
    const matches=rows.filter(r=>(!type||(type==="upscale"&&["viggle_2x","metal_scale"].includes(r.mode))||(type==="movie"&&!r.image)||(type==="image"&&r.image)||
         (type==="cloud"&&r.provider!=="local")||(type==="local"&&r.provider==="local")||type===r.mode)&&
        [r.id,r.seed,name(r),r.model,mode(r),r.provider,r.gpu,r.error].join(" ").toLowerCase().includes(search));
    const subset=t=>matches.filter(r=>t==="all"||(t==="active"?live(r):r.status===t));
    for(const b of $("tmTabs").children){
      b.textContent=tr(...tabs[b.value])+"  "+subset(b.value).length;
      b.setAttribute("aria-pressed",b.value===tab);
    }
    const filtered=filteredRows=subset(tab),pages=Math.max(1,Math.ceil(filtered.length/pageSize));
    page=Math.max(0,Math.min(page,pages-1));
    shown=filtered.slice(page*pageSize,(page+1)*pageSize);
    $("tmPrev").disabled=!page;$("tmNext").disabled=page+1>=pages;
    $("tmPage").textContent=(page+1)+" / "+pages;
    const list=$("tmList"),scroll=list.scrollTop;
    const focus=document.activeElement?.closest("#tmList article");
    const back=focus&&[focus.dataset.key,document.activeElement.dataset.action];
    const frag=document.createDocumentFragment();
    for(const r of shown){
      const line=document.createElement("article");line.dataset.key=r.id;
      const box=document.createElement("input");box.type="checkbox";box.value=r.id;box.dataset.action="pick";
      box.disabled=["other","cancelling"].includes(r.status);
      box.setAttribute("aria-label",tr("选择 ","Select ")+r.id);
      const main=node("div","","tmMain"),meta=node("div","","tmMeta"),info=node("div","","tmInfo"),actions=node("div","","tmActions");
      const top=node("div","","tmTitleLine");
      top.append(node("strong",mode(r)),node("span",r.id));
      main.append(top,node("div",name(r),"tmEllipsis"));main.title=name(r);
      const d=[r.seconds?Number(r.seconds).toFixed(2)+" s":"",r.steps?r.steps+tr(" 步"," steps"):"",r.seed!=null?"S "+r.seed:""].filter(Boolean);
      meta.append(node("strong",r.provider==="local"?"Mac":[r.provider,r.gpu].filter(Boolean).join(" · ")),node("div",d.join(" · ")||"—","tmEllipsis"));meta.title=r.model;
      const title=node("strong",tr(...states[r.status]),"st-"+r.status);
      if(r.status==="queued")title.append(" · #"+(r.ahead+1));
      if(r.elapsed!=null&&r.status!=="queued")title.append(node("span","  "+elapsed(r.elapsed),"tmTime"));
      if(r.relay_output)main.append(node("div",r.model+" · "+r.relay_output,"tmEllipsis"));
      if(r.relay_file?.saved)main.append(node("div",tr("原目录 · ","Beside source · ")+r.relay_file.saved,"tmSaved"));
      if(r.relay_file?.warning)main.append(node("div",tr(r.relay_file.warning,"Copy failed. Use Save As from the gallery."),"tmSaved tmError"));
      if(r.saved_frames||r.saved_tiles)main.append(node("div",tr("已保存 ","Saved ")+r.saved_frames+" / "+r.total_frames+tr(" 帧"," frames")+
        (r.saved_tiles?" · "+r.saved_tiles+tr(" 块"," tiles"):""),"tmSaved"));
      if(r.status==="running"&&r.progress!=null)title.append(" · "+r.progress+"%");
      const note=r.error||r.waiting_for||(r.status==="done"?r.model:r.note)||"";
      info.append(title,node("div",note,r.mode==="viggle_2x"&&live(r)?"tmSaved":"tmEllipsis"));info.title=note;
      if(r.status==="running"){
        const bar=node("progress","");bar.max=100;if(r.progress>0)bar.value=r.progress;info.append(bar);
      }
      const add=(key,text)=>{const b=node("button",text);b.type="button";b.dataset.action=key;actions.append(b);};
      if(r.name&&!r.image)add(r.can_reveal_relay?"external":"show",r.can_reveal_relay?tr("原目录","Folder"):tr("定位","Reveal"));
      if(r.retry&&r.mode==="viggle_2x")add("retry",(r.saved_frames||r.saved_tiles)?tr("续跑","Resume"):tr("重试","Retry"));
      else if(r.retry&&!r.image)add("reuse",tr("复用","Reuse"));
      add("log",tr("日志","Log"));
      line.append(box,main,meta,info,actions);frag.append(line);
    }
    if(!shown.length)frag.append(node("div",tr("没有符合条件的任务","No matching tasks"),"tmEmpty"));
    list.replaceChildren(frag);list.scrollTop=scroll;
    if(back)list.querySelector('article[data-key="'+back[0]+'"] [data-action="'+back[1]+'"]')?.focus({preventScroll:true});
    shown=shown.filter(r=>!["other","cancelling"].includes(r.status));
    controls();
  }
  function refresh(){
    // Slow disk/history requests must not overlap and invalidate one another.
    if(refreshFlight?.id===epoch)return refreshFlight.promise;
    const id=++epoch;
    const pull=async()=>{
      try{
        const data=await api("/api/tasks");
        if(!dialog.open||id!==epoch||busy)return;
        lastRefresh=Date.now();
        const fingerprint=JSON.stringify([data.paused,data.items]);
        if(fingerprint===lastFingerprint)return;
        lastFingerprint=fingerprint;
        rows=data.items;paused=data.paused;label();
        const index=new Map(rows.map(r=>[r.id,r.status]));
        for(const [key,status] of selected)if(index.get(key)!==status)selected.delete(key);
        draw();
      }catch(e){if(dialog.open&&id===epoch)message(e.message,true);}
      finally{if(refreshFlight?.id===id)refreshFlight=null;}
    };
    const promise=pull();
    refreshFlight={id,promise};
    return promise;
  }
  let stop=false;
  async function retry(items,report){
    const provider=window.stargateCompute?.provider?.()||"local";
    const images=new Set();
    for(const r of items){
      if(stop)break;
      if(r.provider!==provider){
        report.errors.push(r.id.slice(-8)+tr(" · 请先切换至 "," · Select ")+r.provider);
        continue;
      }
      message(tr("正在重新核对 ","Reviewing ")+r.id);
      try{
        const recipe=await post({action:"recipe",id:r.id});
        if(recipe.provider!==provider)throw Error(tr("请切换计算资源至 ","Switch compute to ")+recipe.provider);
        while(recipe.image && imState.job && images.has(imState.job) && !paused && !stop){
          message(tr("等待上一张图片完成，可随时停止后续提交","Waiting for the previous image. You can stop further submissions."));
          await new Promise(resolve=>setTimeout(resolve,1000));
        }
        if(stop)break;
        if(recipe.image && (imState.job||imState.batch))throw Error(tr("图片任务仍在运行","Image job still active"));
        if(r.external){
          const key=videoCloud.selectionKey();
          recipe.body.relay_ticket=await window.reselectRelay(recipe.body.params.source_video);
          if(stop||key!==videoCloud.selectionKey())throw Error(tr("已停止或环境已改变，未提交","Stopped or environment changed. Nothing queued."));
        }
        const result=await videoCloud.submit(recipe.body);
        if(!result?.job_id)throw Error(result?.error||tr("未返回任务编号","Missing job ID"));
        selected.delete(r.id);report.ok++;
        if(recipe.image){
          images.add(result.job_id);imState.job=result.job_id;imControls();pollImage();
        }else{
          state.activeJobs.push(result.job_id);state.currentJob=result.job_id;
          addGenPlaceholder(result.job_id,r.prompt);syncGenerateButton();startJobPolling();
        }
      }catch(e){
        report.errors.push(r.id.slice(-8)+" · "+e.message);
        if(provider!=="local"||/队列已满|queue full/i.test(e.message))break;
      }
    }
  }
  async function act(action,single=null){
    if(busy)return;
    const valid=action==="trash"?r=>!live(r):action==="cancel"?canStop:r=>r.retry;
    const items=(single?[single]:chosen()).filter(valid);
    if(!items.length)return;
    const n=items.length, skipped=single?0:selected.size-n;
    const questions={
      cancel:tr("取消选中的 "+n+" 项运行或排队任务？云端停止后实例仍可能计费。","Cancel "+n+" active jobs? Cloud instances may continue billing."),
      trash:tr("将 "+n+" 条任务记录及其中 "+items.filter(i=>i.name).length+" 件作品移到废纸篓？包括这些任务的参数、日志和中间文件。可从废纸篓恢复。","Move "+n+" job folders to Trash including outputs, settings and logs? You can restore them from Trash."),
      retry:tr("按原参数和种子重新提交 "+n+" 项？将新建任务。云端逐项确认，同一时间最多 8 项排队或运行。","Queue "+n+" new jobs with original settings and seeds? Review cloud jobs individually. Up to 8 active jobs.")
    };
    if(action==="retry"&&items.some(r=>r.external))questions.retry+="\n"+tr("请重新选取同一原视频来确认保存位置。已校验的本机分段会自动复用。","Reselect the same video for the save location. Verified local segments will be reused.");
    if(!studioLocale.confirm(questions[action]+(skipped?"\n"+tr("跳过不适用的 ","Skipping ")+skipped+tr(" 项"," ineligible items"):"")))return;
    const report={ok:0,errors:[]};
    busy=true;stop=false;epoch++;controls();
    try{
      if(action==="retry")await retry(items,report);
      else{
        for(let i=0;i<items.length&&!stop;i+=8){
          message(tr("已处理 ","Processed ")+i+" / "+n);
          const response=await post({action,items:items.slice(i,i+8).map(({id,status})=>({id,status}))});
          for(const res of response.results){
            if(res.ok){report.ok++;selected.delete(res.id);}
            else report.errors.push(res.id.slice(-8)+" · "+res.error);
          }
        }
        if(action==="trash"){await loadHistory();if(items.some(r=>r.image))await refreshImages();}
        if(action==="cancel")await pollActiveJobs();
      }
    }catch(e){report.errors.push(e.message);}
    finally{
      busy=false;
      const summary=tr("成功处理 ","Processed ")+report.ok+" / "+n;
      message([summary,...report.errors].join("  ·  "),!!report.errors.length);
      controls();await refresh();
    }
  }
  function reset(){
    selected.clear();page=0;$("tmList").scrollTop=0;message("");draw();
  }
  open.onclick=()=>show(false);
  relayOpen.onclick=()=>show(true);
  async function show(upscale){
    if(dialog.open)return;
    tab="all";rows=[];selected.clear();page=0;lastFingerprint="";lastRefresh=0;
    dialog.innerHTML=`<header><div><h2 id="tmTitle">${tr("任务管理","Task manager")}</h2><small>${tr("当前窗口的队列与本项目历史 · 暂停只影响后续任务","Current queue and project history · Pause affects upcoming jobs only")}</small></div>
      <button id="tmPause"></button><button id="tmRefresh">${tr("刷新","Refresh")}</button><button id="tmClose">${tr("关闭","Close")}</button></header>
      <button type="button" id="tmStoryboard" hidden></button><div id="tmBanner" hidden>${tr("队列已暂停。运行中的任务会继续，恢复后才启动下一项。","Paused. Running jobs continue. Resume to start the next job.")}</div>
      <section id="tmPanel">
       <div class="tmFilters"><input type="search" id="tmSearch" aria-label="${tr("搜索任务","Search tasks")}" placeholder="${tr("搜索任务编号、提示词、种子、模型或错误","Search ID, prompt, seed, model or error")}">
        <select id="tmKind" aria-label="${tr("任务类型","Task type")}"><option value="">${tr("所有类型","All types")}</option>
        <option value="movie">${tr("全部视频","Videos")}</option><option value="image">${tr("全部图片","Images")}</option>
        <option value="cloud">${tr("仅云端","Cloud")}</option><option value="local">${tr("仅本机","Mac")}</option></select>
       </div><nav id="tmTabs"></nav>
       <div id="tmTools"><label><input type="checkbox" id="tmAll"> ${tr("全选本页","Select page")}</label>
         <button id="tmMatch">${tr("全选筛选结果","Select all results")}</button><button id="tmClear">${tr("清空选择","Clear selection")}</button>
         <button id="tmPrev" aria-label="${tr("上一页","Previous page")}">‹</button><span id="tmPage"></span><button id="tmNext" aria-label="${tr("下一页","Next page")}">›</button></div>
       <div id="tmList"></div>
      </section>
      <footer><strong id="tmSelected"></strong><button id="tmStopBatch" hidden>${tr("停止后续操作","Stop remaining")}</button>
      <button id="tmTrash" class="tmDanger">${tr("移到废纸篓","Move to Trash")}</button>
      <button id="tmCancel">${tr("取消任务","Cancel jobs")}</button>
      <button id="tmRetry" class="tmPrimary">${tr("重新提交","Requeue")}</button></footer>
      <div id="tmMessage" role="status"></div>`;
    $("tmKind").add(new Option(tr("视频强化","Video upscaling"),"upscale"));
    if(upscale)$("tmKind").value="upscale";
    $("tmStoryboard").onclick=()=>{dialog.close();window.openStoryboard?.("shots")};storyboardStatus();
    for(const [key,value] of Object.entries(tabs)){const b=node("button",tr(...value));b.value=key;$("tmTabs").append(b);}
    for(const key of ["viggle","ref2v","magi2","diffusers_video","excerpt","montage","t2v","i2v","flf2v","finish","metal_scale"])
      $("tmKind").add(new Option(tr(...modes[key]),key));
    $("tmTabs").onclick=e=>{if(e.target.tagName==="BUTTON"){tab=e.target.value;reset();}};
    $("tmSearch").oninput=$("tmKind").onchange=reset;
    $("tmClear").onclick=()=>{selected.clear();controls();};
    $("tmAll").onchange=e=>{for(const r of shown)if(e.target.checked)selected.set(r.id,r.status);else selected.delete(r.id);controls();};
    $("tmMatch").onclick=()=>{for(const r of filteredRows)if(!["cancelling","other"].includes(r.status))selected.set(r.id,r.status);controls();};
    for(const [id,step] of [["tmPrev",-1],["tmNext",1]])$(id).onclick=()=>{page+=step;$("tmList").scrollTop=0;draw();};
    $("tmList").onclick=async e=>{
      const line=e.target.closest("article");if(!line||busy)return;
      const r=rows.find(x=>x.id===line.dataset.key);
      const operation=e.target.dataset.action;
      if(operation==="external"){
        try{await post({action:"reveal-relay",id:r.id})}
        catch(err){message(err.message,true)}
        return;
      }
      if(operation==="retry")return act("retry",r);
      if(operation==="log")return window.webkit.messageHandlers.folders.postMessage("imageLog:"+r.id);
      if(operation==="show")return window.webkit.messageHandlers.folders.postMessage("revealVideo:"+r.name);
      if(operation==="reuse"){
        try{
          const recipe=await post({action:"recipe",id:r.id});
          if(!dialog.open)return;
          dialog.close();reuseSettings({...recipe.body.params,model:recipe.body.model});
          if(recipe.body.params.mode==="ref2v")renderRefs();
        }catch(err){message(err.message,true);}
        return;
      }
      if(["cancelling","other"].includes(r.status))return;
      if(selected.has(r.id))selected.delete(r.id);else selected.set(r.id,r.status);
      controls();
    };
    $("tmStopBatch").onclick=()=>{stop=true;message(tr("将在当前操作后停止","Stopping after current action"));};
    $("tmPause").onclick=async()=>{
      if(busy)return;
      busy=true;epoch++;controls();
      try{paused=(await post({action:"pause",paused:!paused})).paused;label();lastFingerprint="";}
      catch(e){message(e.message,true);}
      finally{busy=false;controls();await refresh();}
    };
    $("tmCancel").onclick=()=>act("cancel");$("tmTrash").onclick=()=>act("trash");$("tmRetry").onclick=()=>act("retry");
    $("tmClose").onclick=()=>dialog.close();$("tmRefresh").onclick=refresh;
    shown=[];filteredRows=[];
    dialog.showModal();controls();await refresh();
    if(dialog.open)timer=setInterval(()=>{
      if(!busy&&!document.hidden&&(rows.some(live)||Date.now()-lastRefresh>10000))refresh();
    },3500);
  };
  dialog.oncancel=e=>{if(busy)e.preventDefault();};
  dialog.onclose=()=>{epoch++;clearInterval(timer);};
})();
