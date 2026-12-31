// Glimmer returns editable text only. No model output is interpreted as a command.
(() => {
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  Object.assign(studioEnglish, {
    "AI 助手":"AI assistant","服务":"Provider","本机 Glimmer":"Local Glimmer","局域网 Glimmer":"LAN Glimmer",
    "连接设置":"Connection settings","局域网地址":"LAN address","模型名称":"Model ID","留空自动识别单个模型":"Leave blank to detect a single model",
    "保存设置":"Save settings","测试连接":"Test connection","忘记密钥":"Forget key","切换或修改后请先保存设置":"Save the changed settings first.",
    "密钥保存在此 Mac 的钥匙串，留空沿用同一地址的密钥。":"Stored in this Mac’s Keychain. Leave blank to keep the key for the same address.",
    "此地址使用明文 HTTP，请只在可信网络中使用。":"HTTP is unencrypted. Use only on trusted networks.",
    "通过局域网发送文字和勾选的图片":"Sends text and included images over the LAN",
    "DeepSeek 官方 API，按用量计费。发送的文字和勾选的图片会离开本机。":"DeepSeek API charges may apply. Text and included images leave this Mac.",
    "DeepSeek Pro 仅支持文字，请改用 Flash":"DeepSeek Pro only accepts text. Choose Flash for images.",
    "请先保存 DeepSeek API Key":"Save a DeepSeek API key first.",
    "请先保存连接设置":"Save connection settings first.","API Key 格式无效":"Invalid API key.",
    "服务器证书不受信任或已过期":"Server certificate is untrusted or expired.",
    "无法连接助手，请检查地址、服务及网络":"Cannot connect. Check the address, server and network.",
    "请检查 macOS 钥匙串访问权限":"Check Keychain access on this Mac.",
    "服务器有多个模型，请填写模型名称":"Several models are available. Enter a model ID.",
    "服务器未提供所选模型":"The selected model is unavailable.","服务器没有可用模型":"No models available.",
    "输出上限（token）":"Output limit (tokens)","思考模式":"Thinking mode","关闭思考（默认）":"Off (default)",
    "低强度思考":"Low effort","高强度思考":"High effort",
    "输出上限包含思考和正文；思考可能增加费用。":"The output budget includes thinking and text; thinking may increase charges.",
    "继续回答":"Continue answer","重新请求":"Retry request",
    "已保留部分回复 · 未完成":"Partial reply preserved · Incomplete",
    "DeepSeek 输出设置无效":"Invalid DeepSeek output settings.",
    "文字超过当前助手输入上限，请缩短或分段提问":"Input exceeds this assistant's limit. Shorten it or split it into questions.",
    "输入和输出预算超出服务可接受的长度，请减少文字或附件，或降低输出上限":"The input and output budget exceed the service limit. Reduce text, attachments or the output budget.",
    "请求无效，请检查模型、输入格式和图片支持":"Invalid request. Check the model, input format and image support.",
    "服务拒绝访问，请检查 API Key 和权限":"Access denied. Check the API key and permissions.",
    "远程服务暂时出错，请稍后重试":"Remote service error. Retry later.",
    "回复达到输出上限或上下文限制，已保留收到的正文。可提高输出预算、缩短输入或手动继续":"The reply reached the output/context limit. Received text was kept. Increase the budget, shorten input, or continue manually.",
    "服务因内容审核停止，未执行任何额外请求":"The service stopped due to content review. No additional request was made.",
    "服务系统资源不足，回复未完成，可稍后手动重试":"The service was resource-constrained. Retry manually later.",
    "服务中断了生成，回复未完成":"The service interrupted generation before completion.",
    "服务返回了未请求的工具调用，未执行":"The service returned an unrequested tool call. It was not executed.",
    "助手没有返回正文":"No answer text returned.",
    "服务未确认完成回复，请检查模型或手动重试":"The service did not confirm completion. Check the model or retry manually.",
    "等待远程回复超时，已保留收到的正文":"The response timed out. Received text was kept.",
    "远程连接中断，已保留收到的正文":"The remote connection was interrupted. Received text was kept.",
    "远程助手返回格式不完整，已保留收到的正文":"The response format was incomplete. Received text was kept.",
    "达到本机回复大小保护上限，已保留收到的正文":"Reached the app's response-size protection limit. Received text was kept.",
    "仅 DeepSeek 文字自由提问支持手动继续回复":"Manual continuation is available for text-only DeepSeek questions.",
    "API Key 无效或未填写":"Invalid or missing API key.","DeepSeek 余额不足":"Insufficient DeepSeek balance.",
    "服务器正在加载或繁忙，请稍后重试":"Server loading or busy. Retry shortly.",
    "服务正在加载或繁忙，请稍后重试":"Server loading or busy. Retry shortly.",
    "远程助手响应超时":"Remote assistant timed out.","远程助手请求失败":"Remote request failed.",
    "远程助手返回格式无效":"Invalid server response.","回复未完成，请缩短输入后重试":"Incomplete response. Shorten the input and retry.",
    "请输入局域网 IPv4 地址和端口，支持 HTTPS 和 HTTP，路径可选 /v1":"Enter a private IPv4 address and port with HTTPS or HTTP and an optional /v1 path.",
    "本机助手":"Local assistant", "撰写提示词":"Draft a prompt", "自由提问":"Ask a question",
    "输入想法、提示词或问题":"Enter an idea, prompt or question",
    "选择图片或视频":"Add images or videos", "从素材库选":"From library",
    "本机 Qwen4 · High":"Local Qwen4 · High", "全不选":"Deselect all", "清空附件":"Clear attachments",
    "勾选附件，改名后用 @ 引用。最多 4 段视频，每段最多抽取 6 帧，带时间、不含声音。":"Check to include. Rename and reference with @. Up to 4 videos, each with up to 6 timestamped frames and no audio.",
    "输入想法或问题，键入 @ 引用附件":"Enter an idea or question. Type @ to reference media.",
    "请输入问题、提示词或选择附件":"Enter a prompt, a question or select media.",
    "请连接 Data 磁盘并检查 Qwen4 模型和 llama-server":"Connect the Data drive and check Qwen4 and llama-server.",
    "正在加载 Qwen4…":"Loading Qwen4…",
    "附件名称不能重复":"Attachment names must be unique.", "勾选引用附件":"Select referenced media",
    "附件过大，请减少附件数量":"Attachments too large. Select fewer items.",
    "选择图片":"Choose image", "编辑回复":"Edit response", "填入提示词":"Use as prompt",
    "检查本机模型…":"Checking local model…", "正在加载 Glimmer…":"Loading Glimmer…",
    "正在撰写…":"Writing…", "正在停止…":"Stopping…", "已停止":"Stopped",
    "请等待当前本机任务完成":"Wait for the current local task to finish.",
    "请先等待或停止本机 AI 助手":"Wait for the local assistant to finish or stop it first.",
    "请连接 Data 磁盘并检查 Glimmer 模型":"Connect the Data drive and check the Glimmer files.",
    "Glimmer 运行文件不完整":"Glimmer runtime files are missing.",
    "Glimmer 运行文件校验失败":"Glimmer runtime verification failed.",
    "Glimmer 运行失败，请检查 Data 磁盘和可用内存":"Check the Data drive and available memory.",
    "Glimmer 启动失败，请检查模型和可用内存":"Check the Glimmer model and available memory.",
    "Glimmer 请求失败，请缩短输入后重试":"Request failed. Shorten your input and retry.",
    "Glimmer 加载超时":"Glimmer took too long to load.", "Glimmer 请求已过期":"This request expired.",
    "Glimmer 没有返回正文":"Glimmer returned no answer.",
    "Glimmer 回复未完成，请缩短输入后重试":"Incomplete response. Shorten the input and retry.",
    "参考图格式无效":"Invalid reference image.",
    "请输入问题、提示词或选择一张参考图":"Enter a question or prompt, or include a reference.",
    "本机运行 · 回复后释放内存":"Runs locally · Unloads after each reply",
    "未找到视觉模型，仍可输入文字":"Vision file unavailable. Text input is available.",
    "已完成，请核对后再填入提示词":"Review the response before applying it.",
    "原提示词已更改，请复制回复以免覆盖":"The original prompt changed. Copy the response to avoid overwriting it.",
    "文字过长，请缩短后再试":"Text is too long. Shorten it and try again.",
    "无法复制，请选中文字手动复制":"Select the text and copy it manually.",
    "已填入提示词，尚未生成":"Prompt updated. No render started.",
    "发送":"Send", "停止":"Stop", "关闭":"Close", "复制":"Copy", "已复制":"Copied"
  });
  for(const [zh,en] of Object.entries(studioEnglish)){
    if(zh.startsWith("Glimmer "))studioEnglish[zh.replace("Glimmer","Qwen4")]=en.replace("Glimmer","Qwen4");
  }
  $("btnInspiration").after(makeButton("sgGlimmer", false));
  $("imChars").before(makeButton("imGlimmer", true));
  function makeButton(id, image) {
    const btn=document.createElement("button");
    btn.id=id; btn.type="button"; btn.className="inspiration-btn";
    btn.textContent="AI 助手"; btn.title="Muse Glimmer 1.5 · Qwen4 High · LAN · DeepSeek";
    btn.onclick=()=>show(image);
    return btn;
  }
  const panel=document.createElement("dialog");
  panel.id="glimmerPanel";
  panel.setAttribute("aria-labelledby","glTitle");
  panel.innerHTML=`
    <div class="glRow"><h2 id="glTitle">AI 助手</h2>
      <select id="glProvider" aria-label="服务">
        <option value="local">本机 Glimmer</option><option value="qwen">本机 Qwen4 · High</option><option value="lan">局域网 Glimmer</option><option value="deepseek">DeepSeek</option>
      </select><button id="glClose">关闭</button></div>
    <div id="glRemote" hidden>
      <div id="glAddress" class="glRow"></div>
      <details id="glSettings"><summary>连接设置</summary>
        <div id="glLan">
          <label><span>局域网地址</span><input id="glEndpoint" type="text" placeholder="HTTPS · IPv4:port/v1" autocomplete="off" spellcheck="false"></label>
          <label><span>模型名称</span><input id="glModel" placeholder="留空自动识别单个模型" autocomplete="off" spellcheck="false"></label>
        </div>
        <label id="glDeep"><span>模型名称</span><select id="glDeepModel">
          <option value="deepseek-flash">DeepSeek Flash · Vision</option>
          <option value="deepseek-v4-pro">DeepSeek V4 Pro · Text</option>
        </select></label>
        <label><span>API Key</span><input type="password" id="glSecret" autocomplete="new-password" spellcheck="false" maxlength="1024"></label>
        <p>密钥保存在此 Mac 的钥匙串，留空沿用同一地址的密钥。</p>
        <p id="glPlain" hidden>此地址使用明文 HTTP，请只在可信网络中使用。</p>
        <div class="glRow"><button id="glSave">保存设置</button><button id="glTest">测试连接</button><button id="glForget">忘记密钥</button></div>
      </details>
    </div>
    <div class="glRow"><select id="glMode" aria-label="AI 助手">
      <option value="draft">撰写提示词</option><option value="ask">自由提问</option>
    </select><span id="glLocal">本机运行 · 回复后释放内存</span></div>
    <div id="glOutputOptions" hidden>
      <div class="glRow"><label for="glMaxTokens">输出上限（token）</label>
        <select id="glMaxTokens"><option value="4096">4,096</option><option value="8192" selected>8,192</option><option value="16384">16,384</option><option value="32768">32,768</option></select>
        <label for="glReasoning">思考模式</label><select id="glReasoning"><option value="none" selected>关闭思考（默认）</option><option value="low">低强度思考</option><option value="high">高强度思考</option></select>
      </div>
      <p class="im-help">输出上限包含思考和正文；思考可能增加费用。</p>
    </div>
    <textarea id="glInput" maxlength="8000" rows="5" aria-label="输入想法、提示词或问题" aria-controls="glMentions" placeholder="输入想法或问题，键入 @ 引用附件"></textarea>
    <div id="glMentions" hidden></div>
    <section id="glMedia">
      <div id="glCapability" class="glCapability" role="status" hidden><span id="glCapabilityText"></span><button type="button" id="glUseVision" class="glPrimary" hidden></button></div>
      <div class="glRow"><span id="glCount"></span><button id="glAll" hidden>全选</button><button id="glSelectRefs" hidden>勾选引用附件</button><button id="glClear" hidden>清空附件</button></div>
      <div id="glItems"></div>
      <p id="glHint">勾选附件，改名后用 @ 引用。最多 4 段视频，每段最多抽取 6 帧，带时间、不含声音。</p>
      <p id="glRefWarning" role="status" hidden></p>
    </section>
    <div class="glRow">
      <input type="file" id="glFile" accept="image/*,video/*" multiple hidden>
      <button id="glChoose">选择图片或视频</button>
      <button id="glLibrary">从素材库选</button>
      <button id="glStop" hidden>停止</button><button id="glSend" class="glPrimary">发送</button>
    </div>
    <p id="glStatus" role="status" aria-live="polite"></p>
    <p id="glUsage" role="status" hidden></p>
    <div id="glFollowup" class="glRow" hidden><button type="button" id="glContinue" hidden>继续回答</button><button type="button" id="glRetry" hidden>重新请求</button></div>
    <div id="glReview" hidden>
      <textarea id="glResult" rows="8" aria-label="编辑回复"></textarea>
      <div class="glRow"><button id="glCopy">复制</button><button id="glApply" class="glPrimary">填入提示词</button></div>
    </div>`;
  document.body.append(panel);
  const text=$("glInput"), result=$("glResult"),media=assistantMedia(panel,text,tr,note,attachmentChanged);
  const send=(action,params={})=>api("/api/glimmer",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({action,...params})});
  let field,original,mode,limit,ready,vision,busy=false,job="",preparing=null,session=0;
  const provider=$("glProvider"),secret=$("glSecret"),endpoint=$("glEndpoint");
  let saved={},local={},configuring=false,lastResponse=null,lastRequest=null;
  const inputLimit=()=>provider.value==="deepseek"&&$("glMode").value==="ask"?64000:8000;
  function updateInputLimit(){text.maxLength=inputLimit()}
  function outputOptions(){
    return provider.value==="deepseek"?{deep_max_tokens:Number($("glMaxTokens").value),deep_reasoning:$("glReasoning").value}:{};
  }
  function sameRequest(){
    return !!lastRequest&&provider.value===lastRequest.provider&&$("glDeepModel").value===lastRequest.deepModel&&
      text.value===lastRequest.text&&$("glMode").value===lastRequest.uiMode&&
      endpoint.value.trim()===lastRequest.endpoint&&$("glModel").value.trim()===lastRequest.model&&
      media.signature()===lastRequest.selection;
  }
  function followup(){
    const eligible=sameRequest()&&provider.value==="deepseek"&&!!lastResponse?.retryable;
    const canContinue=eligible&&lastRequest.uiMode==="ask"&&!lastRequest.attached&&
      ["partial","stopped"].includes(lastResponse.state)&&!!result.value.trim()&&result.value.length<=200000;
    $("glContinue").hidden=!canContinue;
    $("glRetry").hidden=!eligible;
    $("glFollowup").hidden=!eligible;
    $("glContinue").disabled=$("glRetry").disabled=busy||configuring||!ready||!!media.blocked();
  }
  function showUsage(usage){
    const p=$("glUsage"),valid=usage&&Number.isInteger(usage.prompt_tokens)&&Number.isInteger(usage.completion_tokens);
    p.hidden=!valid;
    p.textContent=valid?tr("输入 ","Input ")+usage.prompt_tokens+tr(" · 输出 "," · Output ")+usage.completion_tokens+" tokens"+
      (Number.isInteger(usage.reasoning_tokens)?tr(" · 思考 "," · Thinking ")+usage.reasoning_tokens:""):"";
  }
  function values(){
    return {provider:provider.value,endpoint:endpoint.value.trim(),model:$("glModel").value.trim(),deepModel:$("glDeepModel").value};
  }
  function dirty(){
    return !!secret.value||Object.entries(values()).some(([k,v])=>v!==saved[k]);
  }
  function savedKey(){
    const p=provider.value;
    if(p==="local"||p==="qwen"||p==="lan"&&endpoint.value.trim()!==saved.endpoint)return false;
    return saved.keys ? saved.keys[p] : p===saved.provider&&saved.hasKey;
  }
  function load(data){
    saved=data;
    provider.value=data.provider||"local";
    endpoint.value=data.endpoint||"";
    $("glModel").value=data.model||"";
    $("glDeepModel").value=data.deepModel||"deepseek-flash";
    secret.value="";
    display();
  }
  function display(){
    const lan=provider.value==="lan",deep=provider.value==="deepseek",here=!lan&&!deep;
    const changed=dirty(),pro=deep&&$("glDeepModel").value==="deepseek-v4-pro";
    $("glOutputOptions").hidden=!deep;updateInputLimit();
    const key=savedKey();
    const qwen=provider.value==="qwen",machine=qwen?local.qwen:local;
    ready=here?!!machine?.ready:!changed&&key!==null&&(!deep||!!key);
    vision=here?!!machine?.vision:!pro;
    $("glRemote").hidden=here;$("glLan").hidden=!lan;$("glDeep").hidden=!deep;
    $("glAddress").textContent=deep?"api.deepseek.com · "+$("glDeepModel").value:lan?endpoint.value:"";
    $("glPlain").hidden=!lan||!endpoint.value||/^https:\/\//i.test(endpoint.value);
    secret.placeholder=key?tr("已保存，留空沿用","Saved. Leave blank to reuse"):key===null?tr("钥匙串不可用","Keychain unavailable"):lan?tr("可选","Optional"):tr("必填","Required");
    $("glLocal").textContent=here?(qwen?tr("Qwen4 35B A3B Uncensored · Q4_K_M · 本机 High","Qwen4 35B A3B Uncensored · Q4_K_M · Local High"):"本机运行 · 回复后释放内存"):
      lan?tr("勾选的图片、视频采样帧和文字会发送至局域网服务；所选模型必须支持视觉","Selected media and text go to the LAN server; the configured model must support vision"):
      pro?tr("DeepSeek V4 Pro · 仅文字，按用量计费","DeepSeek V4 Pro · Text only, usage charges apply"):
      tr("文字、勾选的图片和视频采样帧将发送到 DeepSeek，按用量计费。","Text and selected media frames go to DeepSeek. Usage charges apply.");
    $("glSend").textContent=here?"发送":deep?tr("发送到 DeepSeek","Send to DeepSeek"):tr("发送到局域网","Send to LAN");
    $("glSettings").open=!here;
    note(here?(!ready?(qwen?"请连接 Data 磁盘并检查 Qwen4 模型和 llama-server":"请连接 Data 磁盘并检查 Glimmer 模型"):!vision?"未找到视觉模型，仍可输入文字":""):
        key===null?"请检查 macOS 钥匙串访问权限":changed?"切换或修改后请先保存设置":!ready?"请先保存 DeepSeek API Key":"",!ready&&!changed);
    controls(false);
  }
  provider.onchange=()=>{
    secret.value="";endpoint.value=saved.endpoint||"";$("glModel").value=saved.model||"";
    $("glDeepModel").value=saved.deepModel||"deepseek-flash";
    display();
    if(provider.value!==saved.provider && (provider.value==="local" || provider.value==="qwen" ||
        (provider.value==="lan" ? saved.endpoint && savedKey()!==null : savedKey())))
      return configure("save");
  };
  endpoint.oninput=()=>{secret.value="";display()};
  for(const el of [secret,$("glModel"),$("glDeepModel")])el.oninput=display;
  $("glMode").onchange=()=>{updateInputLimit();attachmentChanged()};
  text.addEventListener("input",attachmentChanged);
  $("glDeepModel").onchange=()=>{
    display();
    if(provider.value==="deepseek"&&savedKey()&&!secret.value&&dirty())return configure("save");
  };
  function proposedVision(){
    if(provider.value==="deepseek")return {provider:"deepseek",model:"deepseek-flash",label:tr("切换 Flash · Vision","Switch to Flash · Vision")};
    if(provider.value!=="qwen"&&local.qwen?.ready&&local.qwen.vision)
      return {provider:"qwen",label:tr("切换本机 Qwen4 视觉","Switch to local Qwen4 vision")};
    if(provider.value!=="local"&&local.ready&&local.vision)
      return {provider:"local",label:tr("切换本机 Glimmer 视觉","Switch to local Glimmer vision")};
    return {provider:"deepseek",model:"deepseek-flash",label:tr("切换 DeepSeek Flash（云端）","Switch to DeepSeek Flash (cloud)")};
  }
  function updateCapability(){
    const box=$("glCapability"),button=$("glUseVision"),label=$("glCapabilityText"),deep=provider.value==="deepseek",pro=deep&&$("glDeepModel").value==="deepseek-v4-pro";
    const waiting=configuring&&!Object.keys(local).length;
    box.hidden=!!vision||waiting;
    if(!box.hidden){
      label.textContent=pro?
        tr("V4 Pro 是纯文字模型。附件仅保留在草稿中，不会发送；要看图或分析视频抽帧，请切换 Flash。","V4 Pro is text-only. Attachments stay in this draft and will not be sent. Use Flash to analyze pictures or sampled video frames."):
        tr("当前本机视觉模型不可用。可保留和选择草稿附件，切换支持视觉的模型后再发送。","Vision is unavailable for this local model. You can keep/select draft attachments and switch to a vision model before sending.");
      button.textContent=proposedVision().label;
    }
    button.hidden=box.hidden;button.disabled=busy||configuring;
  }
  $("glUseVision").onclick=async()=>{
    if(busy||configuring||vision)return;
    const next=proposedVision();
    if(provider.value!==next.provider){
      provider.value=next.provider;secret.value="";endpoint.value=saved.endpoint||"";$("glModel").value=saved.model||"";
    }
    if(next.model)$("glDeepModel").value=next.model;
    display();
    if((next.provider==="local"||next.provider==="qwen"||next.provider==="deepseek"&&savedKey()&&!secret.value)&&dirty())
      await configure("save");
    // Selection and text are unchanged; switching never sends a request.
  };
  function attachmentChanged(){
    $("glSend").disabled=busy||configuring||!ready||!!media.blocked();
    $("glSend").title=media.blocked()||(!ready?tr("请先保存或检查连接设置","Save or check connection settings first"):"");
    followup();
  }
  async function configure(action){
    if(busy||configuring)return;
    const now=session;
    const config=values();
    if(action==="forget"&&!confirm(tr("从钥匙串删除此服务的密钥？","Delete the key for this service from Keychain?")))return;
    configuring=true;controls(false);note(action==="test"?tr("测试连接中…","Testing connection…"):tr("保存中…","Saving…"));
    try{
      const data=await send(action,{...config,...(action==="save"?{key:secret.value.trim()}:{})});
      if(now!==session)return;
      if(action==="test")note(tr("已连接 · ","Connected · ")+data.model);
      else{
        load(data);
        if(ready)note(action==="forget"?tr("已删除密钥","Key removed"):tr("已保存","Saved"));
      }
    }catch(err){if(now===session)note(err.message,true)}
    finally{configuring=false;controls(false)}
  }
  $("glSave").onclick=()=>configure("save");
  $("glTest").onclick=()=>configure("test");
  $("glForget").onclick=()=>configure("forget");
  function note(message,error=false){
    $("glStatus").textContent=message;
    $("glStatus").style.color=error?"var(--red)":"";
  }
  function controls(running){
    busy=running;
    const locked=busy||configuring;
    for(const id of ["glProvider","glEndpoint","glModel","glDeepModel","glSecret","glSave","glMaxTokens","glReasoning"])$(id).disabled=locked;
    $("glTest").disabled=locked||dirty()||!ready;
    $("glForget").hidden=dirty()||!savedKey();
    $("glForget").disabled=locked;
    $("glSend").hidden=busy;
    $("glStop").hidden=!busy;
    $("glStop").disabled=!job&&!preparing;
    media.controls(locked,vision);
    updateCapability();
    $("glMode").disabled=$("glApply").disabled=$("glClose").disabled=locked;
    text.readOnly=busy;
    attachmentChanged();
  }
  async function show(image){
    const current=++session;
    field=$(image?"imPrompt":"prompt");
    original=field.value;
    text.value=original;
    mode=image?($("imSheet").checked?"sheet":"image"):(state.mode==="viggle"?"swap":"video");
    limit=mode==="sheet"?4200:image?5000:8000;
    $("glMode").value="draft";
    $("glMaxTokens").value="8192";$("glReasoning").value="none";
    lastRequest=lastResponse=null;showUsage(null);
    $("glReview").hidden=true;
    $("glCopy").textContent="复制";
    result.value="";
    ready=vision=false;configuring=true;
    $("glRemote").hidden=true;provider.value="local";secret.value="";
    controls(false);
    note("检查本机模型…");
    panel.showModal(); text.focus();
    const overflow=media.open(image);
    try{
      const [status,config]=await Promise.all([send("check"),send("settings")]);
      if(current!==session)return;
      local=status;load(config);
      $("glSettings").open=!ready;
      if(overflow)note(tr("已列出前 12 项参考素材，可移除后另选。","Showing the first 12 items. Remove items to add more."));
    }catch(err){if(current===session){load({provider:"local"});note(err.message,true)}}
    finally{if(current===session){configuring=false;controls(false)}}
  }
  async function start(intent="send"){
    if(!ready||busy||configuring)return;
    if(text.value.length>inputLimit())return note("文字超过当前助手输入上限，请缩短或分段提问",true);
    const continuing=intent==="continue";
    if(intent!=="send"&&(!sameRequest()||!lastResponse?.retryable))return;
    try{media.validate()}catch(e){return note(e.message,true)}
    if(!text.value.trim()&&!media.count())return note("请输入问题、提示词或选择附件",true);
    if(continuing){
      if($("glContinue").hidden||!result.value.trim()||media.count())return note("仅 DeepSeek 文字自由提问支持手动继续回复",true);
      if(!confirm(tr("继续会把原问题及当前可见回复再次发送给 DeepSeek，是一次新请求，按用量另外计费。继续吗？","Continuing sends the original question and visible reply to DeepSeek in a new, separately billed request. Continue?")))return;
    }else if(media.count()&&(provider.value==="deepseek"||provider.value==="lan")){
      const info=media.summary(),deep=provider.value==="deepseek";
      const message=tr("本次将发送至 ","This request sends to ")+(deep?"DeepSeek Flash":tr("已配置的局域网服务","the configured LAN service"))+"："+text.value.length+tr(" 字文字，"," text characters, ")+
        info.images+tr(" 张图、"," images, ")+info.videos+tr(" 段视频（总计最多 "," videos (up to ")+info.max+tr(" 个图片/采样帧）。"," images/frames total).")+"\n"+
        info.names.join(", ")+"\n"+tr("只发送缩放图片和采样帧，不发送原视频、音频或本机路径。","Only resized images and sampled frames are sent, not original videos, audio or local paths.")+
        (deep?"\n"+tr("文字和图片将离开本机；本次请求按用量计费。","Text and images leave this Mac; this request is billed by usage."):"")+
        (intent==="retry"?"\n"+tr("这是一次新的重试请求。","This is a new retry request."):"")+"\n"+tr("确认发送？","Send these selected items?");
      if(!confirm(message))return;
    }else if(intent==="retry"&&!confirm(tr("重新请求会再次发送当前文字，DeepSeek 按用量另外计费。重试吗？","Retrying sends the current text again and incurs DeepSeek usage charges. Retry?")))return;
    const prior=continuing?result.value:"";
    const visible=reply=>{
      if(typeof reply!=="string"||!reply.trim())return false;
      result.value=prior?prior+"\n\n"+reply:reply;
      $("glReview").hidden=false;$("glCopy").textContent="复制";return true;
    };
    const controller=preparing=new AbortController();
    controls(true);
    try{
      const attachments=await media.prepare(controller.signal);
      if(controller.signal.aborted)return note("已停止");
      if(continuing&&attachments.length)return note("仅 DeepSeek 文字自由提问支持手动继续回复",true);
      preparing=null;controls(true);
      const originalRequest={...values(),text:text.value,mode:$("glMode").value==="ask"?"ask":mode,
        en:document.documentElement.lang==="en",attachments,...outputOptions()};
      lastRequest={...values(),text:text.value,uiMode:$("glMode").value,attached:attachments.length>0,selection:media.signature()};
      lastResponse=null;showUsage(null);
      note(provider.value==="local"?"正在加载 Glimmer…":provider.value==="qwen"?"正在加载 Qwen4…":tr("正在连接…","Connecting…"));
      let response=await send("start",{...originalRequest,...(continuing?{continuation:prior}:{})});
      job=response.id;
      controls(true);
      while(["loading","writing","stopping"].includes(response.state)){
        if(response.state==="writing"){note("正在撰写…");visible(response.text)}
        await new Promise(resolve=>setTimeout(resolve,650));
        response=await send("status",{id:job});
      }
      lastResponse=response;showUsage(response.usage);
      const hasText=visible(response.text);
      if(response.state==="stopped"){
        note(hasText?tr("已停止，已保留收到的部分正文。","Stopped. Received text was preserved."):"已停止");
      }else if(response.state==="done"){
        note("已完成，请核对后再填入提示词");
      }else{
        note((response.error||tr("助手没有返回正文","No answer returned."))+
          (!hasText&&result.value?tr(" · 本次未收到新正文，保留上一次回复。"," · No new text received; previous reply preserved."):""),true);
      }
      if(hasText)result.focus();
    }catch(err){
      if(job)send("stop",{id:job}).catch(()=>{});
      note(err.message,true);
    }finally{job="";preparing=null;controls(false)}
  }
  $("glSend").onclick=()=>start();
  $("glContinue").onclick=()=>start("continue");
  $("glRetry").onclick=()=>start("retry");
  $("glStop").onclick=async()=>{
    if(preparing){preparing.abort();note("正在停止…");return}
    if(!job)return;
    $("glStop").disabled=true;
    note("正在停止…");
    try{await send("stop",{id:job})}catch(err){note(err.message,true);$("glStop").disabled=false}
  };
  $("glCopy").onclick=async()=>{
    try{await navigator.clipboard.writeText(result.value);$("glCopy").textContent="已复制"}
    catch{result.select();note("无法复制，请选中文字手动复制",true)}
  };
  $("glApply").onclick=()=>{
    if(field.value!==original)return note("原提示词已更改，请复制回复以免覆盖",true);
    const value=result.value.trim();
    if(!value)return result.focus();
    if(value.length>limit)return note("文字过长，请缩短后再试",true);
    field.value=value;
    field.dispatchEvent(new Event("input",{bubbles:true}));
    panel.close();field.focus();
    toast("已填入提示词，尚未生成");
  };
  $("glClose").onclick=()=>panel.close();
  panel.oncancel=e=>{if(busy||configuring){e.preventDefault();if(busy)$("glStop").click()}};
  panel.onclose=()=>{
    if(panel.open)return;
    session++;
    media.clear();
    lastResponse=lastRequest=null;showUsage(null);
    secret.value=text.value=result.value="";
  };
})();
