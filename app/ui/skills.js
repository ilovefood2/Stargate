// Workflows are bundled plain text. Only the dedicated panel can change client files.
(() => {
  const t=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  const post=body=>api("/api/skills",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const dlg=document.createElement("dialog");
  dlg.id="sgSkills";dlg.setAttribute("translate","no");dlg.setAttribute("aria-labelledby","skHeading");
  dlg.innerHTML=`<style>
    #sgSkills{width:min(920px,94vw);max-height:88vh;padding:0;border:1px solid var(--border-light);border-radius:17px;color:var(--text);background:var(--panel);margin:auto}
    #sgSkills::backdrop{background:var(--backdrop)}
    #sgSkills header,#sgSkills footer,#skTop,#skActions{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
    #sgSkills header,#sgSkills footer{padding:14px 20px;border-bottom:1px solid var(--border-light)}
    #sgSkills footer{border-top:1px solid var(--border-light);border-bottom:0}
    #sgSkills button,#sgSkills select{border:1px solid var(--border-light);padding:7px 12px;border-radius:8px;color:inherit;background:transparent;font:inherit;cursor:pointer}
    #sgSkills button:not(.primary):hover,#sgSkills button[aria-pressed=true]{border-color:var(--accent-2);background:var(--accent-glow)}
    #sgSkills button:disabled{opacity:.48;cursor:default}
    #sgSkills .primary{background:var(--accent);color:white}
    #sgSkills .primary:hover{background:var(--accent-hover)}
    #skHeading{font-size:17px;margin-right:auto}
    #skGrid{display:grid;grid-template-columns:220px minmax(0,1fr);min-height:360px}
    #skList{display:flex;flex-direction:column;gap:6px;padding:14px;border-right:1px solid var(--border-light)}
    #skList button{text-align:left;line-height:1.5}
    #skList small{display:block;opacity:.76;font-size:11px}
    #skDetail{padding:20px;min-width:0}
    #skDetail p,#skPath,#skHint,#skStatus{line-height:1.6;font-size:13px;margin:9px 0;overflow-wrap:anywhere;user-select:text}
    #skPath,#skHint{opacity:.78}
    #skText{width:100%;min-height:180px;height:27vh;resize:vertical;background:#8483990f;border:1px solid var(--border-light);border-radius:8px;padding:13px;font:13px/1.65 system-ui;color:inherit;margin:10px 0;user-select:text}
    #skStatus{flex:1;color:var(--accent,#a191ff)}
    #sgSkills .warn{color:var(--amber,#d9944f)}
  </style>
  <header><b id="skHeading"></b><select id="skClient"></select><button id="skExport"></button><button id="skClose">✕</button></header>
  <div id="skGrid"><nav id="skList"></nav><div id="skDetail">
    <h3 id="skName"></h3><p id="skSummary"></p><div id="skTop"><button id="skGuide"></button><button id="skDemo"></button><button id="skBrief"></button><button id="skCopy"></button><button id="skLoad"></button></div>
    <textarea id="skText" readonly></textarea><div id="skActions"><button id="skApply" class="primary"></button><button id="skRemove"></button><button id="skRestore"></button><button id="skZip">ZIP</button></div>
    <div id="skPath"></div><div id="skHint"></div>
  </div></div><footer><span id="skStatus" role="status"></span><button id="skAll"></button></footer>`;
  document.body.append(dlg);
  const entry=document.createElement("button"),prefs=document.createElement("button");
  entry.id="sgSkillsButton";prefs.id="sgSkillsPref";
  entry.className=prefs.className="text-btn";
  $("sgAssistant").before(entry);
  $("sgOptions").querySelector(".sgLine").after(prefs);
  let client="codex", key="stargate-drama", catalog, example=false, busy=false, revision=0;
  function badge(items){
    const count=items.filter(s=>s.state==="changed").length;
    entry.textContent="Skills"+(count?" • "+count:"");
    prefs.textContent=t("配套 Skills","Companion Skills")+(count?" • "+count:"");
  }
  badge([]);
  new MutationObserver(()=>badge(catalog?.items||[])).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  const msg=(s,error=false)=>{$("skStatus").textContent=s;$("skStatus").classList.toggle("warn",error)};
  const label=s=>({missing:t("未安装","Not installed"),current:t("已安装","Installed"),changed:t("可更新或本地已修改","Update or local edits"),conflict:t("目录冲突","Folder conflict")})[s];
  async function select(){
    const rev=++revision;
    const s=catalog.items.find(x=>x.id===key);
    $("skList").querySelectorAll("button").forEach(b=>b.setAttribute("aria-pressed",String(b.value===key)));
    $("skName").textContent=t(s.zh,s.en)+"  ·  v"+s.version;
    $("skSummary").textContent=t(s.desc,s.summary);
    $("skPath").textContent=catalog.path+"/"+key+(s.installed?"  ·  v"+s.installed:"");
    $("skApply").disabled=["current","conflict"].includes(s.state);
    $("skApply").textContent=s.state==="changed"?t("备份并更新","Back up & update"):s.state==="current"?t("已安装","Installed"):t("安装","Install");
    $("skRemove").hidden=!["current","changed"].includes(s.state);
    $("skRestore").hidden=!s.backups||s.state==="conflict";
    $("skRestore").textContent=t("恢复上次备份","Restore backup")+" ("+s.backups+")";
    $("skHint").textContent=(s.mode==="viggle"?t("示例需在人物替换中放入源视频","Example requires a video in Character Swap"):t("示例使用参考生成","Example uses References"))+
      t(" 和 "+s.images+" 张图。安装后在客户端新开会话。"," with "+s.images+" image(s). Start a new client session after installing.");
    $("skBrief").setAttribute("aria-pressed","false");$("skText").value="";$("skLoad").disabled=true;
    $("skGuide").setAttribute("aria-pressed",String(!example));$("skDemo").setAttribute("aria-pressed",String(example));
    const doc=await post({action:"read",id:key});
    if(rev!==revision)return;
    $("skText").value=example?doc.example:doc.text;
    $("skLoad").disabled=false;
  }
  async function render(data){
    catalog=data;badge(data.items);
    $("skClient").replaceChildren(...data.clients.map(c=>new Option(c.label+(c.detected?t(" · 已检测"," · detected"):""),c.id)));
    $("skClient").value=client;
    $("skList").replaceChildren(...data.items.map(s=>{
      const b=document.createElement("button"),status=document.createElement("small");
      b.value=s.id;b.textContent=t(s.zh,s.en);status.textContent=label(s);b.append(status);
      b.onclick=wrap(()=>{key=s.id;example=false;return select()});
      return b;
    }));
    $("skAll").disabled=!data.items.some(s=>["missing","changed"].includes(s.state));
    await select();
  }
  function wrap(fn){return async()=>{
    if(busy)return;busy=true;msg("");$("skGrid").inert=true;$("skClient").disabled=true;
    try{await fn()}catch(e){msg(e.message,true)}
    finally{busy=false;$("skGrid").inert=false;$("skClient").disabled=false}
  }}
  const refresh=()=>post({client}).then(render);
  entry.onclick=prefs.onclick=wrap(async()=>{
    $("sgOptions").close();
    for(const [id,zh,en] of [["Heading","配套 Skills","Companion Skills"],["Export","导出全部 ZIP","Export all ZIP"],["Guide","指南","Guide"],["Brief","按当前素材生成委托","Brief from current media"],["Demo","分镜示例","Example"],["Copy","复制","Copy"],["Load","载入示例","Load example"],["Remove","备份并卸载","Back up & remove"],["All","安装或更新全部","Install & update all"]])$("sk"+id).textContent=t(zh,en);
    $("skClient").setAttribute("aria-label",t("选择客户端","Client"));
    $("skClose").title=t("关闭","Close");dlg.showModal();await refresh();
  });
  $("skClose").onclick=()=>dlg.close();
  $("skClient").onchange=wrap(()=>{client=$("skClient").value;return refresh()});
  $("skGuide").onclick=wrap(()=>{example=false;return select()});
  $("skDemo").onclick=wrap(()=>{example=true;return select()});
  $("skBrief").onclick=()=>{
    const swap=state.mode==="viggle",r=state.refAssets,v=state.viggle;
    const n=swap?v.refs.filter(Boolean).length:r.images.length;
    const times=swap?$("swWindows").textContent:$("lvOn").checked?$("lvList").textContent:"";
    const request=swap?
      t("原片选段 "+$("swStart").value+"–"+$("swEnd").value+" 秒，编辑目标 "+$("swGoal").selectedOptions[0].textContent+"，声音 "+$("swAudio").selectedOptions[0].textContent+"。",
        "Source range "+$("swStart").value+"–"+$("swEnd").value+" s. Goal "+$("swGoal").value+". Sound "+$("swAudio").value+"."):
      t("参考视频 "+r.videos.length+" 段，独立音频 "+r.audios.length+" 段。","Guide videos "+r.videos.length+", standalone audio "+r.audios.length+".");
    const stage=swap&&$("swGoal").value==="stage";
    $("skText").value=["$"+key,
      t("当前参考图共 "+n+" 张。","Current picture count "+n+".")+request,
      stage?t("最后一张只提供场景。其余每张设定图对应一人，按首次同框从左到右建立一次映射，交叉后继续跟踪身份。",
        "The last picture is the set. Map one person per earlier picture from left to right once and track them across crossings."):"",
      t("先核对目标时长、画幅、人物、场景和缺失素材。只写计划，不提交生成。","Confirm duration, aspect ratio, cast, setting and missing assets. Plan only. Do not submit."),
      times?t("每窗仅写新增动作并用 || 分隔，严格对应以下时间。","Describe new action per window. Separate with || and match these times.")+"\n"+times:
        t("提供可直接导入的分镜 MD，每镜使用六段式提示词，镜内素材从 1 重新编号。","Return importable storyboard Markdown with six sections per shot and local reference numbers starting at 1."),
      $("prompt").value.trim()].filter(Boolean).join("\n\n");
    for(const id of ["skBrief","skGuide","skDemo"])$(id).setAttribute("aria-pressed",String(id==="skBrief"));
    msg(t("仅生成文字，未上传素材。请先检查内容再复制。","Text only. No media sent. Review before copying."));
  };
  $("skCopy").onclick=wrap(async()=>{
    try{await navigator.clipboard.writeText($("skText").value);msg(t("已复制","Copied"))}
    catch{$("skText").select();msg(t("请按 ⌘C","Press ⌘C"))}
  });
  $("skLoad").onclick=wrap(async()=>{
    const item=catalog.items.find(s=>s.id===key);
    const doc=await post({action:"read",id:key});
    dlg.close();
    try{
      if(state.mode!==item.mode)document.querySelector('.seg[data-mode="'+item.mode+'"]').click();
      await stargateBoard.loadText(doc.example);
    }catch(e){toast(e.message,"error")}
  });
  for(const id of ["Zip","Export"])$("sk"+id).onclick=wrap(async()=>{
    const result=await post({action:"export",id:id==="Zip"?key:"all",client});
    msg(result.path);window.webkit?.messageHandlers?.folders?.postMessage("skillZip:"+result.file);
  });
  for(const [id,action] of [["Apply","install"],["All","install"],["Remove","remove"],["Restore","restore"]]){
    $("sk"+id).onclick=wrap(async()=>{
      const keys=id==="All"?catalog.items.filter(s=>["missing","changed"].includes(s.state)).map(s=>s.id):[key];
      if(!confirm($("sk"+id).textContent+" · "+$("skClient").selectedOptions[0].text+"\n"+catalog.path+"\n"+keys.join(", ")+"\n"+
        t("替换或卸载前将备份现有内容。","Existing copies will be backed up before replacement or removal.")))return;
      let data;
      try{for(const k of keys)data=await post({action,client,id:k})}
      catch(e){await refresh();throw e}
      await render(data);msg(t("已完成","Done")+" · "+keys.length);
    });
  }
  post({client}).then(data=>{if(!catalog)badge(data.items)}).catch(()=>{});
})();
