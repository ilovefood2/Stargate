// The assistant receives text only. User-controlled media and finishing go through board review.
(() => {
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  const icon='<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" aria-hidden="true"><path d="M3 10h18v10H3zM3 10 2 6l18-4 1 4-18 4ZM7 5l3 3m3-4 3 3M7 14h10M7 17h6"/></svg>';
  const button=document.createElement("button");
  button.id="sgDirector";button.type="button";button.setAttribute("aria-haspopup","dialog");
  $("mediaBrowse").before(button);
  const dialog=document.createElement("dialog");
  dialog.id="sgDirectorPanel";dialog.setAttribute("translate","no");dialog.setAttribute("aria-labelledby","dirTitle");
  document.body.append(dialog);
  let plan=null,undo=null,target=null,config=null,job="",busy=false,session=0,stopping=false;
  let route="",source=false,sourcePath,automatic=true,localAI=null,checkingAI=false;
  const post=(action,data={})=>api("/api/glimmer",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action,...data})});
  const note=(text,bad=false)=>{$("dirStatus").textContent=text;$("dirStatus").classList.toggle("bad",bad)};
  const guard=fn=>async()=>{try{await fn()}catch(e){note(e.message,true)}};
  const input=(id,label,rows,hint="")=>'<label>'+label+'<textarea id="'+id+'" rows="'+rows+'" placeholder="'+hint+'"></textarea></label>';
  let record=null,seriesOn=false,paused=false,workingSeries=false;
  let usage={},jobsCount=0,reported=0;
  const subscription=()=>["codex","antigravity"].includes(route);
  function showUsage(counters){
    if(counters){
      jobsCount++;
      if(Number.isInteger(counters.prompt_tokens)&&Number.isInteger(counters.completion_tokens)){
        reported++;
        for(const k of ["prompt_tokens","completion_tokens","total_tokens","reasoning_tokens"])
          if(Number.isInteger(counters[k]))usage[k]=(usage[k]||0)+counters[k];
      }
    }
    const view=$("dirUsage");
    view.hidden=!jobsCount;
    view.textContent=reported?[tr("输入 ","Input ")+usage.prompt_tokens,tr("输出 ","Output ")+usage.completion_tokens,
      tr("总计 ","Total ")+(usage.total_tokens??(usage.prompt_tokens+usage.completion_tokens))+" tokens",
      usage.reasoning_tokens?tr("含思考 ","Incl. thinking ")+usage.reasoning_tokens:"",
      reported!==jobsCount?tr("部分调用未报告用量","Partial usage"):""].filter(Boolean).join(" · "):
      tr("客户端未报告 token 用量。","No token usage reported by the client.");
  }
  function seriesView(saved){
    record=saved;
    const host=$("dirEpisodes");host.replaceChildren();
    if(!saved)return;
    const d=saved.data;
    if(![...$("dirProjects").options].some(o=>o.value===saved.id))$("dirProjects").add(new Option(d.title||d.story.slice(0,36),saved.id));
    $("dirProjects").value=saved.id;
    $("dirProjects").selectedOptions[0].textContent=d.title||d.story.slice(0,36);
    if(d.bible){
      const show=document.createElement("details"),label=document.createElement("summary"),script=document.createElement("pre");
      label.textContent=tr("查看全剧设定与剧本","Series bible and script");
      show.append(label,script);host.append(show);
      show.ontoggle=()=>{
        if(!show.open)return;
        script.textContent=[d.title,d.bible,...d.episodes.flatMap((e,i)=>[(i+1)+". "+e.title,e.arc,
          ...e.scenes.flatMap(sc=>[sc.title,sc.setting,sc.beat,sc.handoff,...(sc.plan?.shots||[]).flatMap(s=>[s.title+" · "+s.seconds+"s",s.details,s.action,s.performance,s.micro,s.camera,s.sound,s.continuityOut])])])].filter(Boolean).join("\n");
      };
    }
    for(const [i,ep] of d.episodes.entries()){
      const row=document.createElement("div"),name=document.createElement("span");
      name.textContent=(i+1)+". "+ep.title+(ep.seconds?" · "+ep.seconds+" s":"");
      row.append(name);
      if(ep.output){
        const watch=document.createElement("button");watch.className="dirWatch";
        watch.textContent=tr("播放","Play");watch.disabled=busy;
        watch.onclick=()=>{if(!busy){stargateBoard.preview(ep.output);dialog.close()}};
        row.append(watch);
        if(ep.acting?.length){
          const report=document.createElement("details"),title=document.createElement("summary");
          title.textContent=tr("表演检查","Acting review");
          report.append(title);
          ep.acting.forEach(x=>{const line=document.createElement("p");line.textContent=x;report.append(line)});
          row.append(report);
        }
      }else{
        const count=document.createElement("span");
        count.textContent=ep.scenes.filter(s=>s.plan).length+"/"+ep.scenes.length+tr(" 场"," scenes");
        row.append(count);
      }
      host.append(row);
    }
  }
  async function toggleSeries(enabled){
    seriesOn=enabled;
    $("dirSeries").checked=enabled;
    controls();
    if(!enabled)return;
    const items=await directorSeries.list();
    $("dirProjects").replaceChildren(new Option(tr("新建长剧","New series"),""),...items.map(s=>new Option(s.title,s.id)));
    seriesView(record);
  }
  async function loadSeries(){
    const wanted=$("dirProjects").value;
    if(!wanted){seriesView(null);usage={};jobsCount=reported=0;$("dirStory").value="";note("");controls();return}
    const saved=await directorSeries.load(wanted);
    if($("dirProjects").value!==wanted)return;
    seriesView(saved);$("dirStory").value=saved.data.story;
    ({usage={},jobsCount=0,reported=0}=saved.data.usage||{});
    note(saved.data.complete?tr("全剧已完成。","Series complete."):tr("将保留已完成镜头，从上次进度继续。","Resume without rerendering completed shots."));
    controls();
  }
  function seriesControls(){
    const on=automatic&&seriesOn;
    $("dirSeriesPanel").hidden=!on;
    $("dirSeriesToggle").hidden=!automatic;
    $("dirSeconds").parentElement.hidden=on;
    $("dirUse").hidden=on&&!!record;
    $("dirStory").readOnly=on&&!!record;
    $("dirPause").hidden=!workingSeries;
    $("dirPause").disabled=paused;
    if(workingSeries)$("dirStop").hidden=true;
    if(on){
      $("dirIntro").querySelector("h3").textContent=tr("从故事到整部剧","From story to series");
      $("dirIntro").querySelector("p").textContent=tr("导演根据剧本安排集数、场次和时长。自动保存进度，每集在作品库单独成片。","The director chooses episode count, scenes and timing. Progress is saved and each episode appears in the gallery.");
      $("dirAuto").disabled||=!!record?.data.complete;
      if(["deepseek","lan","external"].includes(route)){
        $("dirAuto").disabled=true;
        $("dirPolicy").textContent=tr("自动长剧使用本机助手或已登录的订阅客户端，不调用按量 API。","For series, select a local assistant or a signed-in subscription client.");
      }
      if(videoCloud.publicTarget().provider==="local")$("dirConsent").textContent=tr("点击确认在本机制作全剧。每集独立成片，自动保存进度。","Approve local series production. Each episode is saved separately.");
      $("dirAuto").textContent=busy?tr("正在制作…","Working…"):record?tr("继续制作","Resume series"):tr("自动制作全剧","Produce series");
    }else{
      $("dirIntro").querySelector("h3").textContent=tr("你写故事，Stargate 拍成短片","From a brief to a finished film");
      $("dirIntro").querySelector("p").textContent=tr("按剧情决定时长和运镜。转折时看清人物反应，台词与环境声分开编排。","Story-led pacing and camera movement. Hold on reactions. Plan dialogue separately from ambience.");
    }
    $("dirLocalServer").hidden=route!=="local";
    $("dirConnect").disabled=busy||checkingAI;
    if(route==="local"){
      $("dirPolicy").textContent=checkingAI?tr("正在检查连接…","Checking…"):localAI?.ready?
        tr("已连接本地 AI","Local AI connected")+(localAI.port?" · 127.0.0.1:"+localAI.port:""):
        localAI?.message||tr("请手动启动本机服务。端口留空时自动检查 8081 和 8082。","Start your local server. Leave blank to check ports 8081 and 8082.");
      if(!localAI?.ready)$("dirAuto").disabled=$("dirRun").disabled=true;
    }
    $("dirAccount").hidden=!subscription();
    $("dirPrefer").hidden=!config||route===(config.director||"local")||!(subscription()||route==="local");
    if(subscription()){
      $("dirPolicy").textContent=tr("通过已登录的订阅客户端发送剧本文字和拍摄参数，不附加素材。不使用 API Key，受账号额度与积分设置影响。","The signed-in client receives script text and shooting parameters, without attachments. Account limits apply. No API key.");
    }
    showUsage();
  }
  async function askDirector(text,format){
    const deep=route==="deepseek",lan=route==="lan",sub=subscription();
    if(text.length>(deep||sub?64000:8000))throw Error(tr("本次上下文超过助手容量，请缩短场次或改选长上下文助手。","Scene context exceeds the assistant capacity."));
    const params={provider:route,mode:"director",text};
    if(route==="local"&&localAI?.port)Object.assign(params,{
      port:Number($("dirPort").value),local_target:{port:localAI.port,model:localAI.model}});
    if(sub)Object.assign(params,{format,confirmed:true});
    if(deep||lan)Object.assign(params,{model:config.model,endpoint:config.endpoint,deepModel:config.deepModel});
    let r=await post("start",params);
    job=r.id;controls();
    while(["loading","writing","stopping"].includes(r.state)){
      if(stopping||r.state==="stopping")note(tr("正在停止…","Stopping…"));
      else if(!workingSeries&&r.state==="writing")note(tr("导演正在写分镜…","Planning shots…"));
      await new Promise(resolve=>setTimeout(resolve,600));
      r=await post("status",{id:job});
    }
    job="";showUsage(r.usage||{});return r;
  }
  async function makeSeries(directing,request,settings){
    if(["deepseek","lan","external"].includes(route))
      throw Error(tr("自动长剧请选择本机助手或订阅客户端，避免后台产生按量 API 费用。","Choose a local assistant or subscription for series production."));
    if(source)throw Error(tr("长剧需要独立生成各集，请先移除跨集的原片或动作视频。","Remove the shared source or motion video before producing independent episodes."));
    paused=false;workingSeries=true;controls();
    try{
      const scope=videoCloud.storyboardScope();
      const ask=async(kind,text)=>{
        const r=await askDirector(text,kind);
        if(r.state!=="done")throw Error(r.error||tr("已停止，进度已保留。","Stopped. Progress saved."));
        return r.text;
      };
      await directorSeries.produce({record,story:request.story,provider:route,directing,settings,ask,note,scope,
        counters:()=>({usage:{...usage},jobsCount,reported}),refresh:seriesView,paused:()=>paused,view:name=>stargateBoard.preview(name)});
    }finally{workingSeries=false}
  }
  function layout(){
    button.innerHTML=icon+tr("导演模式","Director");
    const saved=Object.fromEntries(["dirStory","dirStyle","dirSeconds","dirCount","dirChanges","dirReply"].filter(id=>$(id)).map(id=>[id,$(id).value]));
    dialog.classList.toggle("dirSimple",automatic);
    dialog.innerHTML=`
      <header><h2 id="dirTitle">${icon}${tr("导演模式","Director")}</h2>
        <span id="dirRender"></span><button id="dirAdvanced"></button><button id="dirNew">${tr("新建","New")}</button><button id="dirClose">${tr("关闭","Close")}</button></header>
      <div class="dirBody">
        <section class="dirBrief">
          <div id="dirIntro"><h3>${tr("你写故事，Stargate 拍成短片","From a brief to a finished film")}</h3>
            <p>${tr("自动编排剧情、机位和表演，逐镜生成并按原速合成。","Stargate plans the story, blocking and camera, renders each shot and assembles the film at normal speed.")}</p></div>
          <label id="dirSeriesToggle"><input type="checkbox" id="dirSeries">${tr("自动长剧 · 分集制作","Series · automatic episodes")}</label>
          <section id="dirSeriesPanel" hidden>
            <label>${tr("本机项目","Local project")}<select id="dirProjects"></select></label>
            <div id="dirEpisodes"></div>
          </section>
          <div class="dirLine"><h3>${tr("创作要求","Brief")}</h3>
            <button id="dirUse">${tr("取工作台提示词","Use studio prompt")}</button></div>
          ${input("dirStory",tr("故事或剧本","Story or script"),5,tr("谁在什么地方，发生了什么？也可以粘贴剧本和对白。","Describe a scene or paste a script with dialogue."))}
          ${input("dirStyle",tr("风格与角色要求","Style and character notes"),2,tr("例如，冷色写实，黑色短发，深灰夹克","Cool tones, natural light, charcoal jacket"))}
          <div class="dirPair">
            <label>${tr("目标秒数（可选）","Seconds (optional)")}<input id="dirSeconds" type="number" step="any" placeholder="${tr("自动","Auto")}"></label>
            <label>${tr("镜头数","Shots")}<input id="dirCount" type="number" min="1" step="1" placeholder="${tr("自动","Auto")}"></label>
          </div>
          <button id="dirManual">${tr("精准模式 · 每行一镜，不调用 AI","Manual · one shot per line, no AI")}</button>
          <div id="dirRetake" hidden>
            <div class="dirLine"><b id="dirWhich"></b><button id="dirCancel">${tr("取消返工","Cancel retake")}</button></div>
            ${input("dirChanges",tr("修改意见","Direction"),2,tr("改用固定近景，突出眼神变化","Hold a close-up on the change in her eyes"))}
          </div>
          <label>${tr("导演助手","Director assistant")}<select id="dirProvider"></select></label>
          <div class="dirLine"><p id="dirPolicy"></p><button id="dirPrefer" type="button" hidden>${tr("设为本项目默认","Set as project default")}</button></div>
          <div class="dirLine" id="dirLocalServer" hidden>
            <label>${tr("本机端口","Local port")}<input type="number" id="dirPort" min="1024" max="65535" placeholder="${tr("自动","Auto")}"></label>
            <button type="button" id="dirConnect">${tr("检查连接","Check connection")}</button>
          </div>
          <div class="dirLine" id="dirAccount" hidden>
            <button id="dirCheckLogin">${tr("检查订阅登录","Check account sign-in")}</button>
            <span id="dirLoginStatus" role="status"></span>
          </div>
          <button class="dirPrimary" id="dirRun"></button>
          <button id="dirPause" hidden>${tr("暂停后续制作","Pause after current work")}</button>
          <button id="dirStop" hidden>${tr("停止撰写","Stop writing")}</button>
          <div id="dirShelf"></div>
          <details id="dirExternal">
            <summary>${tr("粘贴或修正 Agent 回复","Paste or correct an agent reply")}</summary>
            ${input("dirReply",tr("分镜 JSON","Storyboard JSON"),5)}
            <button id="dirRead">${tr("读取到预览","Read into preview")}</button>
          </details>
        </section>
        <section class="dirReview">
          <div class="dirLine"><h3>${tr("分镜预览","Shot preview")}</h3><span id="dirSummary"></span>
            <button id="dirFit" hidden>${tr("按目标分配秒数","Fit target time")}</button>
            <button id="dirUndo" hidden>${tr("撤回上次改写","Undo rewrite")}</button></div>
          <div id="dirEmpty"><div>${icon}</div>
            <h3>${tr("先看一组 12 秒分镜","Explore a 12-second sequence")}</h3>
            <p>${tr("从值班员抬头到雨滴逆流，看看三镜如何衔接。","Follow a night guard’s gaze to a raindrop running uphill in three shots.")}</p>
            <button id="dirExample">${tr("载入雨夜示例 · 离线","Load rainy night example · Offline")}</button>
          </div>
          <div id="dirPlan" hidden>
            <nav id="dirTimeline" aria-label="${tr("跳转到镜头","Jump to shot")}"></nav>
            ${input("dirLock",tr("全片一致性 · 写入每一镜","Continuity · included in every shot"),2)}
            <div id="dirCards"></div>
          </div>
        </section>
      </div>
      <footer><div><p id="dirStatus" role="status" aria-live="polite"></p>
        <label id="dirSourceRow" hidden><input type="checkbox" id="dirSource"><span id="dirSourceText"></span></label>
        <p id="dirUsage" hidden></p><p id="dirConsent"></p></div>
        <button id="dirAuto" class="dirPrimary"></button>
        <button id="dirCopy">${tr("复制 MD","Copy MD")}</button>
        <button id="dirApply">${tr("载入分镜表","Load storyboard")}</button>
        <button id="dirReview" class="dirPrimary">${tr("核对并生成…","Review render…")}</button></footer>`;
    for(const [id,value] of Object.entries(saved))$(id).value=value;
    $("dirSeries").checked=seriesOn;
    $("dirSeries").onchange=guard(()=>{ $("dirSeries").dataset.explicit="1";return toggleSeries($("dirSeries").checked) });
    $("dirProjects").onchange=guard(loadSeries);
    $("dirPause").onclick=()=>{paused=true;note(tr("已请求暂停，当前分集任务完成后保留进度。","Pause requested. The current episode will finish."));controls();if(job)$("dirStop").click()};
    $("dirClose").onclick=()=>dialog.close();
    $("dirAdvanced").onclick=()=>{
      automatic=!automatic;
      if(automatic)retake(null);
      controls();
    };
    $("dirAuto").onclick=event=>{
      if(route==="external"){
        automatic=false;$("dirExternal").open=true;controls();$("dirStory").focus();return;
      }
      return run(event).catch(e=>note(e.message,true));
    };
    // A pasted brief can specify a total. Per-shot times in prose are not a film limit.
    const duration=$("dirSeconds");
    duration.addEventListener("input",()=>{delete duration.dataset.inferred});
    $("dirStory").addEventListener("input",()=>{
      if(!automatic||seriesOn)return;
      if(!$("dirSeries").dataset.explicit&&/(?:连续剧|长剧|电视剧|全剧|分集剧|[两二三四五六七八九十百0-9]+集(?:剧|的|[，。 ])|^第[一二三四五六七八九十0-9]+集|\b(?:TV series|episodes)\b)/im.test($("dirStory").value)){
        toggleSeries(true).catch(e=>note(e.message,true));return;
      }
      if(duration.value&&!duration.dataset.inferred)return;
      const story=$("dirStory").value.trim();
      const m=/(?:^(?=\d+(?:\.\d+)?\s*(?:分钟|小时|秒|seconds?|s)[，。,.！!\s]|\d+(?:\.\d+)?\s*(?:分钟|小时|秒|seconds?|s)$)|总时长|成片时长|片长|^时长|duration|length)[ ：:为]*(\d+(?:\.\d+)?)\s*(分钟|小时|秒|minutes?\b|mins?\b|hours?\b|seconds?\b|s\b)/i.exec(story)
        || /(\d+(?:\.\d+)?)\s*(分钟|小时|秒|minutes?|hours?|seconds?|s)\s*(?:的?短片|的?视频|的?电影|film|video|clip)/i.exec(story);
      const scale=m&&/^(分钟|m)/i.test(m[2])?60:m&&/^(小时|h)/i.test(m[2])?3600:1;
      duration.value=m&&+m[1]>0?String(+m[1]*scale):"";
      duration.dataset.inferred="1";
    });
    $("dirNew").onclick=()=>{
      if(!confirm(tr("清空本窗口的导演草稿？已载入的分镜表不会改变。","Clear the director draft in this window? The loaded storyboard will stay intact.")))return;
      for(const id of ["dirStory","dirStyle","dirCount","dirLock"])$(id).value="";
      $("dirSeconds").value="";
      plan=undo=null;retake(null);draw();note("");$("dirStory").focus();
    };
    $("dirStory").oninput=$("dirStyle").oninput=()=>{
      if(plan&&!automatic)note(tr("左侧要求已更新。右侧仍是上次分镜，重新撰写后才会变化。","Brief changed. The preview still shows the previous plan until you replan."));
    };
    $("dirUse").onclick=()=>{
      const text=$("prompt").value.trim();
      if(!text)return note(tr("工作台提示词为空。","Studio prompt is empty."),true);
      if(!$("dirStory").value.trim()||confirm(tr("用工作台提示词替换故事？","Replace the story with the studio prompt?"))){
        $("dirStory").value=text;$("dirStory").dispatchEvent(new Event("input"));
      }
    };
    $("dirExample").onclick=example;
    $("dirManual").onclick=guard(manual);
    $("dirPrefer").onclick=guard(async()=>{
      if(busy||!config||!(subscription()||route==="local"))return;
      const answer=await post("director-settings",{op:"prefer",provider:route});
      config.director=answer.director;controls();note(tr("已保存本项目的导演选择。","Saved director for this project."));
    });
    $("dirCheckLogin").onclick=guard(async()=>{
      if(busy||!subscription())return;
      const current=route;
      $("dirLoginStatus").textContent=tr("正在检查账号…","Checking sign-in…");
      const result=await post("director-settings",{provider:current,op:"has"});
      if(route===current)$("dirLoginStatus").textContent=result.ready?
        tr("已登录 · 未发起推理","Signed in · no generation request"):result.message;
    });
    $("dirPort").oninput=()=>{localAI=null;controls()};
    $("dirConnect").onclick=guard(async()=>{
      if(busy||checkingAI)return;
      const port=$("dirPort");
      if(!port.validity.valid)throw Error(tr("请检查端口。","Check the port."));
      const number=+port.value,requestId=session;
      checkingAI=true;localAI=null;controls();
      try{
        const info=await post("check",{port:number});
        if(requestId===session&&+port.value===number){
          localAI=info;
          if(info.ready)window.sgLocalPort=number;
          note(info.ready?tr("已连接本地 AI","Connected to local AI"):info.message,!info.ready);
        }
      }finally{checkingAI=false;controls()}
    });
    $("dirProvider").onchange=()=>{
      $("dirLoginStatus").textContent="";
      route=$("dirProvider").value;
      $("dirExternal").open=route==="external";note("");controls();
      if(route==="local")$("dirConnect").click();
    };
    $("dirLock").oninput=e=>{plan.continuity=e.target.value;sync()};
    $("dirSeconds").oninput=$("dirCount").oninput=$("dirSource").onchange=sync;
    $("dirCancel").onclick=()=>retake(null);
    $("dirFit").onclick=guard(()=>{
      const next=directorPlan.distribute(plan,brief().seconds);
      undo=plan;plan=next;draw();
      note(tr("已按比例调整分镜秒数，播放速度仍为 1×。","Shot durations adjusted proportionally. Playback stays at 1×."));
    });
    $("dirUndo").onclick=()=>{retake(null);plan=undo;undo=null;draw();note(tr("已撤回。","Reverted."))};
    $("dirRead").onclick=guard(()=>accept($("dirReply").value,revision()));
    $("dirRun").onclick=guard(run);
    $("dirStop").onclick=guard(async()=>{
      if(!job||stopping)return;
      stopping=true;controls();
      try{await post("stop",{id:job})}catch(e){stopping=false;controls();throw e}
    });
    $("dirCopy").onclick=guard(()=>copy(output(),tr("已复制可导入的分镜 MD。","Importable storyboard MD copied.")));
    $("dirApply").onclick=guard(()=>load(false));
    $("dirReview").onclick=guard(()=>load(true));
    async function load(review){
      const md=output();
      busy=true;controls();
      try{
        if(review){
          const base=videoDraft(true);
          stargateBoard.parse(md).rows.forEach((row,i)=>{
            if(row.keys&&state.mode==="t2v")row.frameMedia=state.refAssets.images.map(x=>x.path);
            try{stargateBoard.plan(row,base,i)}catch(e){throw Error("#"+(i+1)+" · "+e.message)}
          });
        }
        if(await stargateBoard.loadText(md)){
          dialog.close();
          if(review)stargateBoard.review();
        }
      }finally{busy=false;controls()}
    }
  }
  layout();
  new MutationObserver(()=>{if(!dialog.open)layout()}).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  dialog.oncancel=e=>{if(busy){e.preventDefault();$(workingSeries?"dirPause":"dirStop").click()}};
  dialog.onclose=()=>{if(!dialog.open)session++};
  function providerName(p){
    return {local:tr("本地 AI","Local AI"),
      lan:tr("局域网 · ","LAN · ")+(config?.model||config?.endpoint),deepseek:config?.deepModel,
      codex:"ChatGPT · GPT-6.3 Astra (Max)",antigravity:"Gemini · Carbon (High)",
      external:tr("外部 Agent · 手动复制粘贴","External agent · manual copy/paste")}[p];
  }
  function controls(){
    const external=route==="external",deep=route==="deepseek",lan=route==="lan";
    dialog.classList.toggle("dirSimple",automatic);
    $("dirAdvanced").textContent=automatic?tr("分镜编辑","Shot editor"):tr("自动导演","Auto director");
    $("dirAdvanced").disabled=busy;
    const local=videoCloud.publicTarget().provider==="local";
    $("dirConsent").textContent=automatic?(external?tr("自动制作需要可用的导演助手。外部 Agent 请使用分镜编辑。","Choose an available assistant for automatic production. External agents use the shot editor."):
      local?tr("点击即确认本机制作整片，沿用当前视频设置。需要许可时会另行核对。","Approve the full local render with the current video settings. Licence review may still be required."):
        tr("已选云端，生成前须确认上传和费用。","Cloud selected. Review uploads and charges before rendering.")):
        tr("载入分镜不会提交任务。核对后可生成。","Loading shots does not submit a job. Review before rendering.");
    $("dirAuto").textContent=busy?tr("正在制作…","Working…"):local?tr("一键导演并生成","Direct & render"):tr("自动导演并核对…","Direct & review…");
    if(external)$("dirAuto").textContent=tr("打开手动分镜编辑","Open manual shot editor");
    $("dirAuto").disabled=busy||!route;
    $("dirStory").rows=automatic?7:5;
    $("dirPolicy").textContent=external?tr("点「复制导演任务」，粘给 Codex 等助手。把完整 JSON 回复粘到下方，点「读取到预览」。不会自动发送或生成。","Copy the brief to your agent, then paste its JSON reply. No automatic sending."):
      deep?tr("发送文字到 DeepSeek，按用量计费。可在 AI 助手中更换服务。","Sends text to DeepSeek. Usage charges apply. Change services in AI Assistant."):
      lan?tr("仅将文字发到局域网服务。","Sends only text to the LAN service."):
      tr("仅在本机处理文字，不更改默认助手。","Processes text on this Mac without changing your saved assistant.");
    $("dirRun").textContent=external?tr("复制导演任务","Copy director brief"):target!==null?
      tr("只改这一镜","Revise this shot"):plan?tr("让导演重新分镜","Replan shots"):tr("让导演拆分镜头","Plan shots");
    $("dirRun").hidden=busy||automatic;$("dirStop").hidden=!busy;$("dirStop").disabled=!job||stopping;
    $("dirNew").disabled=$("dirClose").disabled=busy;
    for(const el of dialog.querySelectorAll(".dirBody :is(input,select,textarea,button):not(#dirStop,#dirPause)"))el.disabled=busy;
    $("dirRun").disabled=busy||!route;
    $("dirSeconds").disabled=$("dirCount").disabled=busy||target!==null;
    $("dirSource").disabled=busy||state.mode==="viggle";
    $("dirManual").hidden=target!==null;
    $("dirUndo").hidden=!undo;
    seriesControls();sync();
  }
  function brief(){
    if(seriesOn&&automatic)return {story:$("dirStory").value.trim(),style:""};
    const seconds=$("dirSeconds").valueAsNumber,count=$("dirCount").valueAsNumber;
    if(!$("dirCount").validity.valid||$("dirSeconds").validity.badInput||
      ($("dirSeconds").value&&!(seconds>0))||($("dirCount").value&&!Number.isSafeInteger(count)))
      throw Error(tr("秒数须为正数，镜头数须为正整数，也可留空。","Use positive seconds and a whole shot count, or leave them blank."));
    return {story:$("dirStory").value.trim(),style:$("dirStyle").value.trim(),seconds,count};
  }
  function revision(){
    if(target===null)return null;
    const request=$("dirChanges").value.trim();
    if(!request)throw Error(tr("请写下这一镜的修改意见。","Enter direction for the retake."));
    return {plan,index:target,request};
  }
  function retake(i){
    target=i;
    $("dirRetake").hidden=i===null;
    $("dirWhich").textContent=tr("返工第 "+(i+1)+" 镜","Retake shot "+(i+1));
    $("dirChanges").value=$("dirReply").value="";
    for(const [j,node] of [...$("dirCards").children].entries())node.classList.toggle("retake",i===j);
    controls();
    if(i!==null)$("dirChanges").focus();
  }
  function output(){
    const {seconds,count}=brief();
    if(count&&plan.shots.length!==count)throw Error(tr("镜数与目标不符，请调整目标或重新分镜。","Shot count differs. Update the target or replan."));
    if(seconds&&Math.abs(directorPlan.timeline(plan.shots).total-seconds)>.00005)
      throw Error(tr("总时长与目标不符，请修改秒数或清空目标。","Duration differs. Edit the timing or clear the target."));
    const useSource=source&&$("dirSource").checked;
    return directorPlan.markdown(plan,useSource,useSource&&state.mode==="viggle"?Number($("swStart")?.value||0):0);
  }
  function sync(){
    $("dirReview").disabled=$("dirApply").disabled=$("dirCopy").disabled=true;
    $("dirFit").hidden=true;
    const summary=$("dirSummary");
    summary.textContent="";summary.classList.remove("bad");
    if(!plan)return;
    try{
      const {total,ranges}=directorPlan.timeline(plan.shots);
      summary.textContent=plan.shots.length+tr(" 镜"," shots")+" · "+total+" s";
      const {seconds}=brief();
      $("dirFit").hidden=target!==null||!seconds||Math.abs(total-seconds)<=.00005;
      const cards=$("dirCards").children,bars=$("dirTimeline").children;
      plan.shots.forEach((s,i)=>{
        cards[i].querySelector(".dirRange").textContent=ranges[i].start+"–"+ranges[i].end+" s";
        cards[i].querySelector(".dirCaution").hidden=!!(s.control?.move||s.control?.path)||!directorPlan.conflictingCamera(s.camera);
        bars[i].style.flexGrow=s.seconds/total*100;
        bars[i].title=s.title+" · "+s.seconds+" s";
      });
      output();
      $("dirReview").disabled=$("dirApply").disabled=$("dirCopy").disabled=busy;
    }catch(e){summary.textContent+=" · "+e.message;summary.classList.add("bad")}
  }
  function draw(){
    $("dirPlan").hidden=!plan;$("dirEmpty").hidden=!!plan;
    const cards=$("dirCards"),strip=$("dirTimeline");
    cards.replaceChildren();strip.replaceChildren();
    if(plan){
      $("dirLock").value=plan.continuity;
      plan.shots.forEach((s,i)=>{
        const el=document.createElement("article");
        el.innerHTML=`<div class="dirLine"><b>${String(i+1).padStart(2,"0")}</b>
          <input aria-label="${tr("镜头标题","Title")}" data-key="title">
          <span class="dirRange"></span><label><input aria-label="${tr("秒数","Seconds")}" type="number" step="any" data-key="seconds"> s</label>
          <button>${tr("返工","Retake")}</button></div>`+
          [["action",tr("动作","Action")],...[["details",tr("细节","Detail")],["performance",tr("表演","Acting")],["micro",tr("微表情","Reaction")],["continuityOut",tr("镜末","End pose")]].filter(([key])=>s[key]),["camera",tr("运镜","Camera")],["sound",tr("声音","Sound")]].map(([key,label])=>
            '<label>'+label+'<textarea rows="'+(key==="sound"?1:2)+'" data-key="'+key+'"></textarea></label>').join("");
        const caution=document.createElement("p");
        caution.className="dirCaution";
        caution.textContent=tr("同时提到了固定机位和运镜，请检查是否冲突。","Check whether a camera move contradicts the fixed framing.");
        el.append(caution);
        const jump=document.createElement("button");
        jump.textContent=String(i+1).padStart(2,"0");
        jump.onclick=()=>{el.scrollIntoView({block:"nearest"});el.querySelector("[data-key=action]").focus({preventScroll:true})};
        strip.append(jump);
        for(const field of el.querySelectorAll("[data-key]")){
          const key=field.dataset.key;
          field.value=s[key];
          field.oninput=()=>{s[key]=key==="seconds"?field.valueAsNumber:field.value;sync()};
        }
        el.querySelector("button").onclick=()=>retake(i);
        el.classList.toggle("retake",target===i);
        mountControls(el,s,i);cards.append(el);
      });
    }
    controls();
  }
  function accept(raw,revision){
    const next=directorPlan.decode(raw,revision);
    directorPlan.timeline(next.shots);
    $("dirExternal").open=false;
    const index=revision?.index;
    retake(null);undo=plan;plan=next;draw();
    if(revision)$("dirCards").children[index].scrollIntoView({block:"nearest"});
    else $("dirPlan").scrollTop=0;
    note(revision?tr("已改写第 "+(index+1)+" 镜，时长和其他镜头不变。","Revised shot "+(index+1)+". Timing and other shots kept."):
      tr("可逐镜修改动作、运镜和声音。","Review action, camera and sound in each shot."));
  }
  async function copy(text,message){
    try{await navigator.clipboard.writeText(text)}
    catch{
      const field=document.createElement("textarea");
      field.value=text;dialog.append(field);field.select();
      try{if(!document.execCommand("copy"))throw Error(tr("无法复制，请检查剪贴板权限。","Check clipboard permissions."))}
      finally{field.remove()}
    }
    note(message);
  }
  async function run(click){
    if(busy||!route)return;
    const auto=!!click;
    const request=brief();
    if(auto&&!request.story)throw Error(tr("请填写故事或想法。","Enter a story or idea."));
    const series=auto&&seriesOn;
    const directing=auto?stargateBoard.beginDirection(click,series):null;
    const settings=auto?directorGeneration.settings(directing,request.story,source&&$("dirSource").checked,
      directing.base.params.mode==="magi2"?window.magiStudio?.dimensions?.():undefined):null;
    const shared=directorGeneration.disclosure(settings);
    if(auto){request.count=undefined;request.style=""}
    const change=auto?null:revision(),text=directorPlan.instruction(request,change,settings);
    if(route==="external"){
      $("dirExternal").open=true;
      await copy(text,tr("已复制任务。请交给 Agent，再将回复粘贴到下方。","Brief copied. Give it to your agent and paste its reply below."));
      $("dirReply").focus();return;
    }
    const deep=route==="deepseek",sub=subscription(),remote=deep||route==="lan"||sub;
    if(series&&!sub&&remote)throw Error(tr("长剧请选择本机模型或订阅客户端。","Choose a local or subscription assistant for series."));
    if(!series&&text.length>(deep||sub?64000:8000))throw Error(tr("超出助手输入上限。请分场撰写或选择外部 Agent。","Assistant input too long. Split by scene or choose an external agent."));
    if(sub){
      const cost=tr("使用官方订阅客户端，可能消耗订阅额度或已有积分。如账号启用超额付费或自动充值，可能产生费用。不会调用按量 API。","Uses your signed-in client and can consume plan quota or credits. Account overages or auto-reload may cost extra. No metered API fallback.");
      const content=series?tr("将多次发送本项目剧本、人物设定及分镜文字，直至完成或暂停。","Multiple requests send this series script, character notes and shots until complete or paused."):tr("发送故事和分镜文字。","Send story and shot text.");
      if(!confirm(providerName(route)+"\n"+content+shared+"\n"+cost+"\n"+tr("确认使用所选订阅？","Use this subscription?")))return;
    }else if(remote){
      const destination=deep?"DeepSeek · "+config.deepModel:config.endpoint+" · "+(config.model||tr("单一模型","Single model"));
      const details=change?tr("含故事、风格、修改意见、全片一致性和相邻镜头。","Includes the story, style, notes, continuity, current and adjacent shots."):
        tr("含故事、风格和分镜要求。","Includes the story, style and shot requirements.");
      if(!confirm(destination+"\n"+details+shared+"\n"+text.length+tr(" 字文字，不发送附件。"," characters of text. No attachments.")+
        (deep?tr(" 本次按用量计费，输出上限 8192 token。"," Usage charges apply, with up to 8192 output tokens."):"")+
        "\n"+tr("确认发送一次？","Send this request?")))return;
    }
    if(!series||!record){usage={};jobsCount=reported=0;}
    busy=true;stopping=false;controls();note(tr("正在连接导演助手…","Connecting to the director…"));
    try{
      if(series)return await makeSeries(directing,request,settings);
      let input=text;
      const ask=()=>askDirector(input,auto?"auto":"shots");
      let r=await ask();
      if(stopping||r.state==="stopped")return note(tr("已停止，预览未变。","Stopped. Preview unchanged."));
      try{
        if(r.state!=="done")throw Error(r.error||tr("助手未完成回复。","Incomplete reply."));
        if(!auto)accept(r.text||"",change);
        else{
          let next;
          try{next=directorPlan.decode(r.text||"",null,settings)}
          catch(error){
            // One local text-only repair, before any queue transaction.
            if(remote||!r.text)throw error;
            const fix=tr("请重写为完全符合格式的 JSON，检查每镜必填字段。","Rewrite as valid JSON and check every required field.");
            if(input.length+fix.length>=8000)throw error;
            input+="\n"+fix;
            note(tr("正在本机修复分镜格式…","Repairing shot format locally…"));
            r=await ask();
            if(stopping||r.state==="stopped")return note(tr("已停止","Stopped"));
            if(r.state!=="done")throw Error(r.error||error.message);
            next=directorPlan.decode(r.text||"",null,settings);
          }
          // Fit the proposed timeline before rendering. No playback speed changes.
          const timed=request.seconds?directorPlan.distribute(next,request.seconds):next;
          const useSource=source&&$("dirSource").checked;
          const md=directorPlan.markdown(timed,useSource,useSource&&state.mode==="viggle"?Number($("swStart")?.value||0):0,settings);
          undo=plan;plan=timed;target=null;$("dirCount").value="";$("dirReply").value="";
          $("dirStyle").value="";draw();
          note(tr("已完成导演编排，正在检查本片的模型、素材和时长…","Direction complete. Checking the model, media and timing…"));
          const id=await directing.render(md,null,timed);
          if(id){
            dialog.close();
            await window.openStoryboard("shots");
          }else note(tr("未提交，导演分镜已保留。","Not submitted. The director plan is still available."));
        }
      }catch(e){
        if(r.text){$("dirReply").value=r.text;$("dirExternal").open=true;$("dirExternal").scrollIntoView({block:"nearest"})}
        throw e;
      }
    }catch(e){
      if(job)await post("stop",{id:job}).catch(()=>{});
      throw e;
    }finally{job="";busy=false;stopping=false;controls()}
  }
  function example(){
    if(($("dirStory").value||$("dirStyle").value)&&!confirm(tr("用示例替换左侧创作要求？","Replace the brief with this example?")))return;
    $("dirStory").value=tr("雨夜，值班员听到窗外一声轻响，放下笔抬头，看见一滴水沿着玻璃逆流而上。",
      "On a rainy night a guard hears a tap, puts her pen down and sees a drop of water climb the window.");
    $("dirSeconds").value=12;$("dirCount").value=3;
    $("dirStyle").value=tr("写实电影，克制的冷色调。","Live action, restrained cool tones.");
    plan={continuity:tr("雨夜值班室，冷蓝窗光。短发女值班员穿深灰夹克，坐在左侧，右手边是面向雨窗的木桌。",
      "Rainy night, blue window light. A short-haired guard in a charcoal jacket sits left of a desk facing the window on the right."),shots:[
      {title:tr("轻响","The tap"),seconds:4,action:tr("她右手执笔写字，听见敲击声，笔尖停在纸上。","She writes with her right hand. A tap stops the pen on the page."),
        camera:tr("固定侧面中景，左侧是她的脸，右侧保留雨窗和停笔的手。","Hold a medium profile with her face on the left and her still hand and window on the right."),
        sound:tr("细雨声，笔尖摩擦声被一声轻响打断。","Rain and scratching pen, interrupted by a tap.")},
      {title:tr("抬眼","Looking up"),seconds:3,action:tr("她把笔放在纸张右边，抬眼看向右侧玻璃。","She lays the pen to the right of the paper and looks up to the right."),
        camera:tr("从手部近景随她抬头向上摇，落在侧脸和右向视线上。","Tilt up from her hand as she lifts her head. Settle on her profile looking right."),
        sound:tr("钢笔轻碰桌面，雨声不断。","The pen taps the desk. Steady rain.")},
      {title:tr("逆流","Against gravity"),seconds:5,action:tr("她屏住呼吸，窗上一颗水滴沿湿痕向上滑动，停在她的视线高度。","She holds her breath. One drop climbs a wet trail to eye level."),
        camera:tr("固定玻璃特写，左侧保留她模糊的倒影，水滴最后停在画面右上方。","Hold a close-up of the glass with her soft reflection on the left. The drop stops in the upper right."),
        sound:tr("窗外雨声，室内呼吸声停下。","Rain outside. Her breathing stops.")}
    ]};
    plan.shots[0].control={scale:3,composition:2,angle:1,lens:3};
    plan.shots[1].control={scale:4,lens:4,carry:1};
    plan.shots[2].control={scale:5,lens:5,profile:1,path:[100,50,50,115,75,25,10,90,1]};
    draw();note(tr("离线示例，未请求助手。","Offline example. No assistant call."));
  }
  function refreshMedia(){
    const swap=state.mode==="viggle";
    const path=swap?state.viggle?.source?.path:state.mode==="ref2v"?state.refAssets?.videos?.[0]?.path:null;
    source=swap||!!path;
    if(swap||path!==sourcePath)$("dirSource").checked=source;
    sourcePath=path;
    $("dirSourceRow").hidden=!source;
    $("dirSourceText").textContent=swap?tr("从换人选区起点按镜取原片","Use source from the swap in point"):tr("按时间轴截取工作台第一条参考视频","Trim the first studio video by shot");
    directorControls.shelf($("dirShelf"),async(kind,files)=>{
      busy=true;controls();
      try{
        if(kind)await handleRefFiles(kind,files);
        refreshMedia();draw();
      }finally{busy=false;controls()}
    });
  }
  function manual(){
    const {story,style,seconds,count}=brief();
    const lines=story.split(/\n|\|\|/).map(t=>t.trim()).filter(Boolean);
    if(!lines.length)throw Error(tr("每行填写一镜的动作。","Write one shot per line."));
    if(count&&count!==lines.length)throw Error(tr("每行一镜，请清空镜头数或使行数与镜数相同。","Use one line per shot. Clear the shot count or match the number of lines."));
    const shots=lines.map((action,i)=>({title:tr("分镜 ","Shot ")+(i+1),seconds:5,action,
      camera:tr("固定机位，动作完成后保持构图。","Hold a steady frame through the end of the action."),sound:""}));
    const next={continuity:style,shots};
    const timed=seconds?directorPlan.distribute(next,seconds):next;
    retake(null);undo=plan;plan=timed;draw();
    note(tr("手动分镜已就绪。展开每镜下方的控制项调整构图与动作。","Manual plan ready. Open the controls below each shot."));
  }
  function editShot(i,op){
    if(busy||!plan)return;
    const shots=structuredClone(plan.shots);
    if(op==="add")shots.splice(i+1,0,{title:tr("新分镜","New shot"),seconds:5,action:"",camera:tr("固定机位","Static shot"),sound:""});
    if(op==="remove")shots.splice(i,1);
    if(op==="up")shots.splice(i-1,0,shots.splice(i,1)[0]);
    if(op==="down")shots.splice(i+1,0,shots.splice(i,1)[0]);
    retake(null);undo=plan;plan={...plan,shots};draw();
    const k=op==="up"?i-1:op==="add"||op==="down"?i+1:i;
    const card=$("dirCards").children[k];
    if(card){card.scrollIntoView({block:"nearest"});if(op==="add")card.querySelector('[data-key="action"]').focus()}
  }
  function mountControls(el,s,i){
    directorControls.mount(el,s,i,sync);
    const bar=document.createElement("div");bar.className="dcEdit";
    for(const [key,label,hide] of [["up","↑",!i],["down","↓",i===plan.shots.length-1],
      ["add",tr("＋ 插入一镜","+ Insert shot")],["remove",tr("移除","Remove"),plan.shots.length===1]]){
      if(hide)continue;
      const b=document.createElement("button");b.type="button";b.textContent=label;
      b.onclick=()=>editShot(i,key);bar.append(b);
    }
    el.append(bar);
  }
  async function open(){
    if(dialog.open)return;
    automatic=true;target=null;$("dirRetake").hidden=true;
    const id=++session;
    $("dirLoginStatus").textContent="";
    const {provider,gpu}=videoCloud.publicTarget();
    $("dirRender").textContent=[tr("视频","Video"),$("modelSelect")?.value,provider==="local"?tr("本机 Mac","Local Mac"):provider,provider==="local"?"":gpu].filter(Boolean).join(" · ");
    const w=Number($("width")?.value),h=Number($("height")?.value);
    if(w>0&&h>0&&w*h<320*192&&/^pi_h3_1_5_2step/i.test($("loraSelect")?.value||""))
      $("dirRender").textContent+=tr(" · 极小画布可能出现彩斑，横屏试片可用 320 × 192。"," · Tiny previews may show color artifacts. Try 320 × 192 for landscape.");
    refreshMedia();
    const preferred=route;
    route="";config=null;
    $("dirProvider").replaceChildren();
    draw();note(tr("检查助手设置…","Checking assistant settings…"));
    dialog.showModal();$("dirStory").focus();
    if(seriesOn)toggleSeries(true).catch(e=>note(e.message,true));
    $("dirPort").value=window.sgLocalPort||"";
    const [settings,status]=await Promise.all([post("settings").catch(()=>null),post("check",{port:Number($("dirPort").value)}).catch(()=>null)]);
    if(!dialog.open||id!==session)return;
    config=settings;localAI=status;
    const options=new Set(["local","codex","antigravity",...(["deepseek","lan"].includes(config?.provider)?[config.provider]:[]),"external"]);
    for(const p of options){
      const unavailable=p==="deepseek"?!config.keys?.deepseek:p==="lan"&&config.keys?.lan===null;
      const option=new Option(providerName(p)+(unavailable?tr(" · 未就绪"," · unavailable"):""),p);
      option.disabled=unavailable;$("dirProvider").append(option);
    }
    const chosen=[...$("dirProvider").options].find(o=>o.value===(preferred||config?.director)&&!o.disabled);
    route=$("dirProvider").value=chosen?.value||"local";
    note("");
    $("dirExternal").open=route==="external"||!!$("dirReply").value;
    controls();
  }
  button.onclick=window.openDirector=open;
})();
