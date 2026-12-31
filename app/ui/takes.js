// Each entry is a complete, immutable version. Forks do not overwrite the working draft.
(()=>{
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  const entry=document.createElement("button");
  entry.id="takeOpen";entry.type="button";entry.className="text-btn";
  entry.textContent="镜头树";
  $("histCount").after(entry);
  const dialog=document.createElement("dialog");
  dialog.id="takeDialog";dialog.setAttribute("translate","no");
  dialog.setAttribute("aria-labelledby","takeTitle");
  document.body.append(dialog);
  const label=op=>({
    import:tr("导入","Import"),draft:tr("初稿","Draft"),branch:tr("分叉续写","Fork"),retake:tr("双端重拍","Retake"),
    refine:tr("选段精修","Refine"),export:tr("仅导出","Export")
  })[op];
  const stamp=v=>v.name.slice(4,8)+" · "+v.name.slice(9,11)+":"+v.name.slice(11,13)+":"+v.name.slice(13,15);
  const option=(parent,text,value)=>parent.add(new Option(text,String(value)));
  const time=f=>(f/24).toFixed(2)+"s";
  let busy=false;
  dialog.addEventListener("close",()=>{
    const video=$("takeVideo");
    if(video){video.pause();video.removeAttribute("src");video.load()}
  });
  async function enqueue(request,output,button){
      if(busy)return;
      busy=button.disabled=true;
      try{
        const {job_id:id}=await api("/api/takes",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(request)});
        if(!id)throw Error(tr("提交失败","Submission failed"));
        state.currentJob=id;state.activeJobs.push(id);addGenPlaceholder(id,label(request.action));
        syncGenerateButton();startJobPolling();dialog.close();
        toast(tr("已加入本机队列","Added to local queue"),"success");
      }catch(e){output.textContent=e.message}
      finally{busy=button.disabled=false}
  }
  entry.onclick=async()=>{
    if(busy||dialog.open)return;
    const versions=(await api("/api/history").catch(err=>{toast(err.message,"error");return null}))?.items;
    if(!versions||busy||dialog.open)return;
    const rows=versions.filter(v=>v.take?.parts?.length);
    dialog.innerHTML=`
      <header><strong id="takeTitle">${tr("长镜头树","Long take tree")}</strong><small>Mac · Metal</small>
        <button id="takeImport">${tr("导入视频…","Import video…")}</button>
        <button id="takeClose">${tr("关闭","Close")}</button></header>
      <section hidden id="takeSource">
        <div class="takeRange">
          <select id="takeFile" aria-label="${tr("视频","Video")}"></select>
          <input id="takeDisk" hidden type="file" accept="video/*">
          <button id="takeBrowse">${tr("选本机视频…","Browse…")}</button>
          <label>${tr("从（秒）","In (s)")}<input id="takeIn" type="number" min="0" step="any" value="0"></label>
          <label>${tr("到（秒）","Out (s)")}<input id="takeOut" type="number" min="0" step="any" placeholder="${tr("片尾","End")}"></label>
          <button id="takeEncode">${tr("加入镜头树","Add to tree")}</button>
        </div>
        <p class="sgMuted">${tr("按 24 帧/秒转入，最多 600 秒。保留原文件，画面和声音经 VAE 重新编码。选择本机文件会同时加入素材库。重拍默认使用 H3 文生视频，请改写提示词。","Import up to 600 s at 24 fps. VAE encoding may change the image and sound. Originals stay intact. Browsing adds a copy to Materials. Edit the prompt before an H3 text-to-video retake.")}</p>
        <output id="takeImportStatus" role="status"></output>
      </section>
      <div class="takeEmpty" id="takeEmpty"><b>${tr("从一条长视频开始","Start with a long video")}</b>
        <p>${tr("在时长下方打开「长视频 · 连续音画」，勾选「连续解码 · 保存到镜头树」。完成后可从任意一段续写、重拍或精修。旧作品仍可使用「成片工具 → 续写并拼接」。","Enable Long video and Continuous decode under Duration. Once rendered, fork, retake, or refine any window. Use Finishing → Extend and join for older videos.")}</p>
        <button id="takeSetup">${tr("定位到长视频设置","Find long video settings")}</button></div>
      <div class="takeMain" id="takeMain">
        <aside><h3>${tr("版本与分支","Versions")}</h3><div id="takeTree"></div></aside>
        <section>
          <div class="takeRange"><input id="takeName" maxlength="60" placeholder="${tr("版本名","Version title")}">
            <button id="takeRename">${tr("保存名称","Save title")}</button></div>
          <video id="takeVideo" playsinline controls preload="metadata"></video>
          <div class="takeCaption"><span id="takeInfo"></span><button id="takeCompare">${tr("与上版对比","Compare to parent")}</button><button id="takePlay">${tr("播放选段","Play range")}</button></div>
          <div id="takeTrack"></div>
          <div class="takeRange">
            <label>${tr("操作","Action")}<select id="takeOp"></select></label>
            <label>${tr("从","From")}<select id="takeA"></select></label>
            <label>${tr("到","Through")}<select id="takeB"></select></label>
            <label id="takeFork">${tr("分叉时间","Fork at")}<select id="takeOffset"></select></label>
          </div>
          <label id="takeCutLine"><input type="checkbox" id="takeCut">${tr("切到新场景，不沿用上一段音画条件","Start a new scene without previous conditioning")}</label>
          <div id="takeHD" class="takeRange">
            <label>${tr("画布倍率","Scale")}<select id="takeScale"></select></label>
            <label>${tr("重绘强度","Strength")}<input id="takeStrength" type="number" min=".05" max=".7" step=".05" value=".30"></label>
          </div>
          <div id="takeOutput" class="takeRange">
            <label>${tr("导出画幅","Output")}<select id="takeQuality"></select></label>
            <label>${tr("光色保护","Tone")}<select id="takeTone"></select></label>
          </div>
          <p class="sgMuted" id="takeHint"></p>
          <div id="takeTexts"></div>
        </section>
      </div>
      <footer id="takeFoot"><output role="status" id="takeMsg"></output>
        <button id="takeSubmit"></button></footer>`;
    $("takeClose").onclick=()=>dialog.close();
    $("takeSetup").onclick=()=>{
      dialog.close();
      if(state.mode==="viggle")return toast(tr("请先选择参考生成或图生视频","Select Reference or Image to Video first"));
      $("lvOn").scrollIntoView({block:"center"});$("lvOn").focus();
    };
    const file=$("takeFile"),msg=$("takeImportStatus");
    option(file,tr("选择作品或视频素材…","Select a work or video asset…"),"");
    for(const item of versions)option(file,tr("作品 · ","Work · ")+item.name,"library:"+item.name);
    let loaded=false;
    $("takeImport").onclick=async()=>{
      $("takeSource").hidden=!$("takeSource").hidden;
      if(loaded)return;
      loaded=true;
      try {
        const items=(await api("/api/materials")).items;
        for(const item of items)if(item.kind==="video"&&!item.hidden)option(file,item.name,"asset:"+item.path);
      }catch(e){loaded=false;msg.textContent=e.message}
    };
    $("takeBrowse").onclick=()=>$("takeDisk").click();
    $("takeDisk").onchange=async e=>{
      const f=e.target.files[0];if(!f)return;
      e.target.value="";
      $("takeBrowse").disabled=$("takeEncode").disabled=true;
      try{
        const id=await uploadRefFile(f);
        option(file,f.name,"asset:"+id);file.value="asset:"+id;msg.textContent="";
      }catch(e){msg.textContent=e.message}
      finally{$("takeBrowse").disabled=$("takeEncode").disabled=false}
    };
    $("takeEncode").onclick=async()=>{
      if(!file.value){msg.textContent=tr("请先选择视频","Select a video first");return}
      const [key,id]=file.value.split(":");
      await enqueue({action:"import",[key]:id,in:+$("takeIn").value,out:$("takeOut").value?+$("takeOut").value:null},msg,$("takeEncode"));
    };
    $("takeEmpty").hidden=!!rows.length;
    $("takeMain").hidden=$("takeFoot").hidden=!rows.length;
    dialog.showModal();
    if(!rows.length)return;
    const op=$("takeOp"),from=$("takeA"),to=$("takeB"),fork=$("takeOffset"),player=$("takeVideo"),submit=$("takeSubmit");
    for(const name of ["retake","branch","refine","export"])option(op,label(name),name);
    for(const [name,val] of [[tr("原始尺寸","Native"),"native"],["1080p · 24","fit24"],["1080p · 60","fit60"],["4K · 60","4k"]])option($("takeQuality"),name,val);
    for(const [name,val] of [[tr("自动换景","Adaptive"),"auto"],[tr("稳定人像","Portrait"),"portrait"],[tr("关闭","Off"),"off"]])option($("takeTone"),name,val);
    let current,parts,texts,stopAt=0;
    const first=i=>parts[i][0]+parts[i][3],last=i=>parts[i][0]+parts[i][2];
    const range=()=>[+from.value,+to.value];
    const point=()=>first(+from.value)+(op.value==="branch"&&+fork.value ? +fork.value+(+from.value?0:5) : 0);
    player.ontimeupdate=()=>{if(stopAt && player.currentTime>=stopAt){player.pause();stopAt=0}};
    $("takePlay").onclick=()=>{
      stopAt=last(+to.value)/24;
      player.currentTime=point()/24;
      player.play().catch(()=>{stopAt=0});
    };
    function update(){
      const branch=op.value==="branch",hd=op.value==="refine",exp=op.value==="export";
      to.disabled=branch;
      if(branch)to.value=String(parts.length-1);
      if(+to.value<+from.value)to.value=from.value;
      const [a,b]=range();
      for(const o of to.options)o.disabled=+o.value<a;
      $("takeHD").hidden=!hd;$("takeOutput").hidden=!exp;$("takeFork").hidden=!branch;
      for(const [i,node] of Array.from($("takeTrack").children).entries())node.setAttribute("aria-pressed",String(i>=a&&i<=b));
      const prev=fork.value;fork.replaceChildren();option(fork,time(first(a)),0);
      const [_,n,end,skip]=parts[a];
      for(let k=17;k<=n-(skip||5)-17 && k<end-skip;k+=17)option(fork,time(first(a)+k+(a?0:5)),k);
      if(fork.dataset.i===from.value&&Array.from(fork.options).some(o=>o.value===prev))fork.value=prev;
      fork.dataset.i=from.value;
      $("takeCutLine").hidden=!branch||!a||+fork.value!==0;
      if($("takeCutLine").hidden)$("takeCut").checked=false;
      const hints={
        branch:tr("保留起点之前的画面，从选定时间续写到片尾。分叉点按模型的 17 帧间隔排列。","Keep the opening and rewrite the rest. Fork points follow the 17-frame latent grid."),
        retake:tr("只重拍选段。沿用前后镜头的音画交接，片头或片尾仅锁定相邻一端。","Regenerate only the range and preserve neighboring transitions where available."),
        refine:tr("选段用原生 Euler 再采样 4 步，保留声音。其他段只匹配尺寸。没有放大模型时使用潜空间插值。","Run 4 native Euler steps on the range and keep audio. Other shots only resize. Uses latent interpolation if no upscaler is installed."),
        export:tr("从缓存重新解码选段，无需再采样。","Decode the selected range from cache without sampling.")
      };
      $("takeHint").textContent=hints[op.value];
      const editor=$("takeTexts");editor.replaceChildren();
      if(!exp&&!hd)for(let i=a;i<=b;i++){
        const row=document.createElement("label"),input=document.createElement("textarea");
        row.textContent="#"+(i+1)+"   "+time(i===a?point():first(i))+" – "+time(last(i));
        input.maxLength=8000;input.value=texts[i];input.rows=3;
        input.oninput=()=>{texts[i]=input.value};row.append(input);editor.append(row);
      }
      $("takeMsg").textContent=tr("另存作品，保留原版","Save as a new version")+" · "+time(last(b)-point());
      submit.textContent=label(op.value)+" · "+(b-a+1)+tr(" 段"," shots");
      stopAt=0;player.pause();player.currentTime=point()/24;
    }
    function select(row) {
      current=row;
      const t=row.take;parts=t.parts;
      $("takeName").value=t.title||"";$("takeCut").checked=false;
      $("takeRename").onclick=async()=>{
        const next=$("takeName").value.trim();if(!next)return;
        try{
          const result=await api("/api/takes",{method:"POST",headers:{"Content-Type":"application/json"},
            body:JSON.stringify({source:row.name,action:"rename",name:next})});
          row.take.title=result.title;
          const item=Array.from($("takeTree").children).find(v=>v.dataset.name===row.name);
          if(item)item.firstChild.textContent=(byName.has(t.parent)?"↳ ":"")+result.title;
        }catch(e){$("takeMsg").textContent=e.message}
      };
      $("takeCompare").hidden=!byName.has(t.parent);
      $("takeCompare").onclick=()=>{dialog.close();studioTools.openWork(row.name,"sfWipe",t.parent)};
      for(const btn of $("takeTree").children)btn.setAttribute("aria-current",String(btn.dataset.name===row.name));
      const raw=t.prompt.split("||").map(v=>v.trim());
      texts=parts.map((_,i)=>raw.length===1?raw[0]:raw[i]);
      player.src=API+"/api/output/"+encodeURIComponent(row.name);
      $("takeInfo").textContent=t.width+" × "+t.height+"   ·   "+time(last(parts.length-1))+"   ·   "+Math.ceil(t.bytes/1048576)+" MiB";
      from.replaceChildren();to.replaceChildren();$("takeTrack").replaceChildren();
      $("takeTone").value=t.style;
      $("takeScale").replaceChildren();
      for (const r of [1,1.25,1.5,2]){
        const w=Math.round(t.width*r/32)*32,h=Math.round(t.height*r/32)*32;
        if(w*h<=1344*768&&Math.max(w,h)<=2048)option($("takeScale"),r+"× · "+w+" × "+h,r);
      }
      if($("takeScale").options.length>1)$("takeScale").selectedIndex=1;
      parts.forEach((p,i)=>{
        for(const sel of [from,to])option(sel,"#"+(i+1),i);
        const button=document.createElement("button");
        button.textContent="#"+(i+1)+" · "+time(first(i));
        button.title=texts[i]+" · Seed "+t.seeds[i];
        button.onclick=()=>{from.value=to.value=String(i);update()};
        $("takeTrack").append(button);
      });
      update();
    }
    const byName=new Map(rows.map(r=>[r.name,r])),seen=new Set();
    function visit(row,depth) {
      if(seen.has(row.name))return;
      seen.add(row.name);
      const b=document.createElement("button"),t=row.take,small=document.createElement("small");
      b.dataset.name=row.name;b.title=row.name;
      b.style.marginLeft=Math.min(depth,6)*12+"px";
      b.textContent=(depth?"↳ ":"")+(t.title||label(t.action)+(t.start!=null?" #"+(t.start+1)+(t.end!==t.start?"–"+(t.end+1):""):""));
      small.textContent=stamp(row)+" · "+t.width+"×"+t.height;
      b.append(small);b.onclick=()=>select(row);$("takeTree").append(b);
      for(const child of rows)if(child.take.parent===row.name)visit(child,depth+1);
    }
    for(const row of rows)if(!byName.has(row.take.parent))visit(row,0);
    for(const row of rows)visit(row,0);
    for(const node of [from,to,fork,op])node.onchange=update;
    op.onchange=()=>{to.value=op.value==="export"?String(parts.length-1):from.value;update()};
    select(rows.find(r=>$("resultVideo")?.src?.split("?")[0].endsWith("/"+r.name))||rows[0]);
    submit.onclick=async()=>{
      if(busy)return;
      const [start,end]=range(),action=op.value;
      const request={source:current.name,start,end,action};
      if(action==="branch"){
        request.offset=+fork.value;
        if($("takeCut").checked)request.cut=true;
      }
      if(["retake","branch"].includes(action))request.prompts=texts.slice(start,end+1);
      if(action==="refine")Object.assign(request,{ratio:+$("takeScale").value,strength:+$("takeStrength").value});
      if(action==="export")Object.assign(request,{quality:$("takeQuality").value,style:$("takeTone").value});
      await enqueue(request,$("takeMsg"),submit);
    };
  };
})();
