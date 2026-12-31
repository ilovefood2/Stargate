// Compare only completed jobs. No render, upload, network API or billing action.
(()=>{
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  const launch=document.createElement("button"),dialog=document.createElement("dialog");
  launch.type="button";launch.className="text-btn";launch.id="cloudCompare";launch.hidden=true;
  launch.textContent="CUDA / tela";
  $("histCount").after(launch);
  dialog.id="cloudComparison";dialog.setAttribute("translate","no");
  dialog.setAttribute("aria-labelledby","compareTitle");
  document.body.append(dialog);
  const release=()=>{
    for(const video of dialog.querySelectorAll("video")){
      video.pause();video.removeAttribute("src");video.load();
    }
  };
  dialog.addEventListener("close",release);
  let rendered=[];
  window.syncCloudCompare=items=>{
    rendered=items.filter(x=>x.timing&&["CUDA","tela"].includes(x.timing.engine));
    launch.hidden=!rendered.length;
  };
  launch.onclick=()=>{
    const items=rendered;
    if(!items.length)return;
    dialog.innerHTML='<header><strong id="compareTitle"></strong><button type="button">×</button></header><select class="select"></select><p></p><section></section><footer><button type="button"></button><input type="range" min="0" max="1000" value="0"></footer>';
    dialog.querySelector("strong").textContent=tr("云端画质与耗时对比","Cloud video and timing comparison");
    const close=dialog.querySelector("header button"),choice=dialog.querySelector("select");
    close.setAttribute("aria-label",tr("关闭","Close"));
    close.onclick=()=>dialog.close();
    const view=dialog.querySelector("section"),note=dialog.querySelector("p");
    const play=dialog.querySelector("footer button"),slider=dialog.querySelector("input");
    slider.setAttribute("aria-label",tr("同步定位","Seek together"));
    choice.setAttribute("aria-label",tr("选择作品","Select a video"));
    const target=item=>items.find(other=>other.timing.engine!==item.timing.engine&&
      other.timing.gpu===item.timing.gpu&&other.timing.provider===item.timing.provider&&
      other.timing.inputs===item.timing.inputs);
    for(const [i,item] of items.entries()){
      const stat=item.timing;
      choice.add(new Option([stat.gpu,stat.engine,item.name,target(item)?"✓":""].join(" · "),String(i)));
    }
    const best=items.findIndex(target);
    choice.selectedIndex=best<0?0:best;
    function draw(){
      release();view.replaceChildren();
      const item=items[choice.selectedIndex],other=target(item);
      const pair=other?[item,other].sort((a,b)=>a.timing.engine.localeCompare(b.timing.engine)):[item];
      note.textContent=!other?tr("还没有另一引擎的匹配结果。复用这条作品的参数和种子，在同平台、同型号 GPU 切换引擎生成后即可对比。","No matching output yet. Reuse the settings and seed on the same provider and GPU model with the other engine."):
        other.timing.weights===item.timing.weights?
        tr("输入、权重清单及主要参数相同。总耗时含传输和环境准备。","Same inputs, weight manifest and main settings. Total includes setup and transfer."):
        tr("输入和主要参数相同，权重清单不同。耗时和画质可能受模型差异影响。","Same inputs and main settings, different weight manifests. Model differences can affect timing and quality.");
      const videos=[];
      for(const entry of pair){
        const stat=entry.timing,box=document.createElement("article"),video=document.createElement("video");
        const title=document.createElement("b"),detail=document.createElement("small"),name=document.createElement("small");
        title.textContent=stat.engine+" · "+stat.gpu+" · "+tr("总耗时 ","Total ")+stat.elapsed_sec+" s";
        name.textContent=entry.name;
        const labels=[];
        if(stat.window_sec)labels.push(tr("渲染 ","Render ")+stat.window_sec+" s");
        if(stat.build_sec!=null)labels.push((stat.cached?tr("编译缓存命中，自检 ","Cached build, checks "):tr("编译与自检 ","Build and checks "))+stat.build_sec+" s");
        detail.textContent=labels.join(" · ");
        video.muted=true;video.playsInline=true;video.preload="metadata";
        video.src=API+"/api/output/"+encodeURIComponent(entry.name);
        video.setAttribute("aria-label",title.textContent);
        videos.push(video);box.append(title,video,detail,name);view.append(box);
      }
      const duration=()=>Math.min(...videos.map(v=>v.duration));
      const pause=()=>{videos.forEach(v=>v.pause());play.textContent=tr("播放","Play");};
      pause();slider.value=0;
      play.disabled=slider.disabled=true;
      for(const v of videos){
        v.onloadedmetadata=()=>{if(Number.isFinite(duration())&&duration()>0)play.disabled=slider.disabled=false;};
        v.onended=pause;
        v.onerror=()=>{pause();note.textContent=tr("无法打开作品，请刷新作品库。","Video unavailable. Refresh the library.");};
      }
      videos[0].ontimeupdate=()=>{
        if(videos[0].paused||!Number.isFinite(duration()))return;
        const t=videos[0].currentTime;
        slider.value=Math.round(t/duration()*1000);
        if(videos[1]&&Math.abs(videos[1].currentTime-t)>.12)videos[1].currentTime=t;
      };
      slider.oninput=()=>{pause();for(const v of videos)v.currentTime=duration()*Number(slider.value)/1000;};
      play.onclick=async()=>{
        if(videos.some(v=>!v.paused))return pause();
        if(videos.some(v=>v.ended||v.currentTime>=duration()-.01))videos.forEach(v=>v.currentTime=0);
        try{await Promise.all(videos.map(v=>v.play()));play.textContent=tr("暂停","Pause");}
        catch{pause();}
      };
    }
    choice.onchange=draw;draw();dialog.showModal();
  };
})();
