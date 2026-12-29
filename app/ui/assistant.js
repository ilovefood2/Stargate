// Local MCP drafts have no route to submission. The user can load one into the ordinary editor.
(() => {
  const tr=(cn,en)=>document.documentElement.lang==="en"?en:cn;
  const open=document.createElement("button");
  open.className="text-btn";
  open.id="sgAssistant";
  open.textContent="MCP";
  $("btnRefreshHistory").before(open);
  const sheet=document.createElement("dialog");
  sheet.id="sgMcpPanel";
  sheet.setAttribute("aria-labelledby","sgMcpTitle");
  sheet.innerHTML=`
    <style>
      .preview-head:has(#sgAssistant){height:auto;min-height:48px;gap:8px}
      .preview-head:has(#sgAssistant) h2 {flex:none}
      .preview-actions:has(#sgAssistant){flex-wrap:wrap;justify-content:flex-end}
      #sgMcpPanel{margin:auto;width:min(610px,92vw);padding:22px;color:var(--text);background:var(--panel);border:1px solid var(--border-light);border-radius:15px;max-height:88vh;overflow:auto;color-scheme:dark}
      #sgMcpPanel::backdrop{background:#04060db0}
      #sgMcpPanel p{color:#acb5cc;line-height:1.6;margin:12px 0;font-size:13px}
      #sgMcpPanel .bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
      #sgMcpPanel h2{font-size:17px;flex:1}
      #sgMcpPanel button{border:1px solid var(--border-light);border-radius:8px;padding:7px 11px;font-size:13px;background:#202538;color:var(--text)}
      #sgMcpPanel button.primary{background:var(--accent,#6854ec);color:white}
      #sgMcpPanel button:hover{filter:brightness(1.15)}
      #sgMcpPanel textarea{font:12px/1.6 ui-monospace,monospace;user-select:text;padding:10px;background:#10121b;color:var(--text);width:100%;border:1px solid var(--border);border-radius:8px;resize:vertical;margin:8px 0}
      #sgMcpPanel #sgMcpReview{border-top:1px solid var(--border);padding-top:16px;margin-top:16px}
      #sgMcpPanel #sgMcpReview pre{white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.6 system-ui;padding:12px 0;user-select:text}
      #sgMcpPanel #sgMcpWarning{color:var(--amber)}
    </style>
    <div class="bar"><h2 id="sgMcpTitle"></h2><button id="sgMcpClose"></button></div>
    <p id="sgMcpExplain"></p>
    <div class="bar"><button id="sgMcpToggle"></button><button id="sgMcpConfig" hidden></button></div>
    <p id="sgMcpStatus" role="status"></p>
    <div id="sgMcpSetup" hidden>
      <p id="sgMcpGuide"></p>
      <textarea translate="no" aria-label="MCP JSON" rows="7" readonly id="sgMcpJson"></textarea>
      <button id="sgMcpCopy"></button>
    </div>
    <div id="sgMcpReview" hidden>
      <strong id="sgMcpLabel"></strong>
      <pre id="sgMcpContents" translate="no"></pre>
      <p id="sgMcpNote"></p>
      <div class="bar"><button class="primary" id="sgMcpApply"></button><button id="sgMcpDismiss"></button></div>
    </div>
    <p id="sgMcpWarning" role="alert"></p>`;
  document.body.append(sheet);
  let timer,pending,enabled=false,busy=false;
  const hideConfig=()=>{$("sgMcpJson").value="";$("sgMcpSetup").hidden=true};
  const set=(id,value)=>{$("sgMcp"+id).textContent=value};
  function draw(response){
    const before=pending;
    pending=response.pending;
    enabled=response.enabled;
    open.textContent=pending?"MCP • 1":enabled?"MCP •":"MCP";
    open.title=pending?tr("有一份草稿待审核","One draft to review"):tr("本地助手","Local Assistant");
    open.style.color=pending?"var(--amber)":enabled?"var(--green)":"";
    if(!sheet.open)return;
    set("Toggle",enabled?tr("停用并清空待审草稿","Disable and clear pending draft"):tr("仅本次启动启用","Enable for This Session"));
    $("sgMcpToggle").className=enabled?"":"primary";
    $("sgMcpConfig").hidden=!enabled;
    set("Config",tr("查看客户端配置","Show Client Configuration"));
    set("Status",enabled?tr("已启用 · 调用 ","Enabled · Calls ")+response.calls+
      (response.last?" · "+response.last:""):tr("已关闭","Disabled"));
    if(!enabled)hideConfig();
    $("sgMcpReview").hidden=!pending;
    if(pending){
      if(before?.id!==pending.id)hideConfig();
      const s=pending.settings,r=s.refs;
      const ids=r?[...r.images,...r.videos.map(v=>v.video),...r.audios]:[s.image_path,s.last_image_path].filter(Boolean);
      set("Contents",[s.model,s.mode+" · "+s.width+" × "+s.height+" · "+s.seconds+" s · "+
          (s.lora_name?"Pika · ":"")+"Euler "+s.steps+" · Seed "+s.seed,...ids,"",s.prompt].join("\n"));
    }else set("Contents","");
  }
  async function request(action,id){
    if(busy)return;
    clearTimeout(timer);
    busy=true;
    const controls=["Toggle","Apply","Dismiss","Config"].map(n=>$("sgMcp"+n));
    controls.forEach(b=>b.disabled=true);
    try{
      const result=await api("/api/assistant",{method:"POST",headers:{"Content-Type":"application/json"},
          body:JSON.stringify({action,id})});
      draw(result);
      if(action==="config" && sheet.open){
        $("sgMcpJson").value=JSON.stringify(result.config,null,2);
        $("sgMcpSetup").hidden=false;
      }
      if(result.accepted){
        reuseSettings(result.accepted);
        if(result.accepted.mode==="ref2v")renderRefs();
        sheet.close();
        toast(tr("已载入草稿，请核对后手动生成","Draft loaded. Review before generating."));
      }
    }catch(err){
      if(sheet.open)set("Warning",err.message);
    }finally{
      busy=false;
      controls.forEach(b=>b.disabled=false);
      if(enabled)timer=setTimeout(()=>request("status"),sheet.open?1800:4500);
    }
  }
  open.onclick=()=>{
    set("Title",tr("本地助手 · MCP","Local Assistant · MCP"));
    set("Close",tr("关闭","Close"));
    set("Explain",tr("启用后，持有配置的本机 MCP 客户端可查看队列进度、模型名称、作品参数及可见素材的编号、类型和大小，也可提交一份视频草稿。不会提供原提示词、媒体内容或文件路径。仅连接可信客户端，外部助手可能将收到的信息传到其服务。",
      "Local clients with this configuration can read queue progress, model names, video settings, visible media IDs, types and sizes, and stage one video draft. Existing prompts, media contents and file paths stay private. Use trusted clients only. They may forward metadata to their provider."));
    set("Guide",tr("将 JSON 合并进本机 MCP 客户端配置并重新连接。包含临时密钥，请勿分享。关闭此窗口仍保持启用。停用或退出应用后密钥失效。",
      "Merge this JSON into the local MCP client configuration and reconnect. Keep the temporary key private. Closing this panel leaves the session active. Disabling MCP or quitting Stargate revokes the key."));
    set("Copy",tr("复制 JSON","Copy JSON"));
    set("Label",tr("待审核的视频草稿","Pending Video Draft"));
    set("Note",tr("载入会替换工作台当前提示词、参考素材和参数。检查后仍需手动点击生成。","Loading replaces the current prompt, references and settings. You still need to click Generate after review."));
    set("Apply",tr("确认载入工作台","Load into Studio"));
    set("Dismiss",tr("忽略这份草稿","Dismiss Draft"));
    set("Warning","");
    sheet.showModal();
    draw({enabled,pending,calls:"…"});
    request("status");
  };
  $("sgMcpClose").onclick=()=>sheet.close();
  sheet.onclose=hideConfig;
  $("sgMcpCopy").onclick=async()=>{
    try{await navigator.clipboard.writeText($("sgMcpJson").value);set("Copy",tr("已复制","Copied"))}
    catch{ $("sgMcpJson").select();set("Warning",tr("请按 ⌘C 复制","Press ⌘C to copy")) }
  };
  $("sgMcpToggle").onclick=()=>request(enabled?"disable":"enable");
  $("sgMcpConfig").onclick=()=>request("config");
  $("sgMcpDismiss").onclick=()=>pending && request("reject",pending.id);
  $("sgMcpApply").onclick=()=>{
    if(!pending)return;
    const s=pending.settings;
    if(!state.models.some(m=>m.available && m.name===s.model) ||
       (s.lora_name && !state.loras.some(l=>l.name===s.lora_name && l.available))){
      set("Warning",tr("草稿需要的模型已不可用，请检查模型路径。","Draft model unavailable. Check Model Paths."));
      return;
    }
    request("accept",pending.id);
  };
  request("status");
})();
