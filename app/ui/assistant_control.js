// Only explicit form fields and local tools cross this bridge.
(() => {
  const post=(key,value)=>api("/api/"+key,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(value)});
  const require=(ok,reason)=>{if(!ok)throw Error(reason)};
  const prefs={theme:"woTheme",zoom:"woScale",notify:"woNotify",metal:"woMetal",live:"woLive",reuse:"woReuse",crf:"woCrf"};
  const swap={prompt:"prompt",seed:"swSeed",model:"modelSelect",swap_goal:"swGoal",swap_audio:"swAudio",swap_preset:"swPreset",
    lora_strength:"swWeight",swap_window:"swWindow",swap_start:"swStart",swap_end:"swEnd",swap_expand:"swExpand"};
  const normal={model:"modelSelect",lora_name:"loraSelect",lora_strength:"loraStrength",prompt:"prompt",seed:"seed",width:"width",height:"height",steps:"steps",sampler_name:"sampler"};
  const still={prompt:"imPrompt",steps:"imSteps",seed:"imSeed",sheet_size:"imSheetSize",sheet_auto_fit:"imSheetAutoFit"};
  const magi={model:"modelSelect",prompt:"prompt",seed:"miSeed",steps:"miSteps",seconds:"miSec"};
  const controls=()=>imageStudio.open?still:state.mode==="viggle"?swap:window.magiStudio?.active?.()?magi:normal;
  const read=map=>Object.fromEntries(Object.entries(map).map(([k,id])=>{
    const el=$(id);
    return [k,el.type==="checkbox"?el.checked:["number","range"].includes(el.type)?el.valueAsNumber:el.value];
  }));
  function patch(map,args){
    for(const k of Object.keys(args))require(Object.hasOwn(map,k),"Unsupported field in this mode: "+k);
    for(const [k,id] of Object.entries(map)){
      if(!Object.hasOwn(args,k))continue;
      const el=$(id),v=args[k];
      require(!el.disabled,"Disabled field: "+k);
      if(el.options)require([...el.options].some(o=>o.value===String(v)&&!o.disabled),"Unavailable option: "+k);
      if(el.type==="checkbox")el.checked=v;
      else{
        const prev=el.value;
        el.value=v;
        if(!el.checkValidity()||el.maxLength>=0&&String(v).length>el.maxLength||el.type==="range"&&+el.value!==v){
          el.value=prev;throw Error("Invalid value: "+k);
        }
      }
      el.dispatchEvent(new Event("input",{bubbles:true}));
      el.dispatchEvent(new Event("change",{bubbles:true}));
    }
  }
  function form(){
    if(imageStudio.open)return {tab:"image",...read(still),character_sheet:$("imSheet").checked,images:imState.refs.map(x=>x.path),engine:imEngine(),compute_provider:imProvider()};
    if(window.videoModelStudio?.active?.()){
      const d=window.videoModelStudio.draft();
      return {tab:state.mode,model:d.model,...d.params,compute:videoCloud.publicTarget(),board:stargateBoard.status()};
    }
    const refs=Object.fromEntries(Object.entries(state.refAssets).map(([k,a])=>[k,a.map(x=>x.path)]));
    const result={tab:state.mode,...read(controls()),board:stargateBoard.status()};
    if(window.magiStudio?.active?.())return {...result,aspect:$("miAspect").value,resolution:+$("miRes").value,
      fps:+$("miFps").value,steps:+$("miSteps").value,magi_lora:$("miPower").disabled?0:+$("miPower").value,
      magi_second:$("miSecond").checked,assets:state.mode==="ref2v"?refs:state.mode==="i2v"?{first:uploaded.first}:{}};
    if(state.mode==="viggle")return {...result,source:state.viggle.source?.path,portraits:state.viggle.refs.map(x=>x?.path),short_edge:+$("vgQuality").querySelector(".active")?.dataset.se};
    return {...result,seconds:$("duration").value,assets:state.mode==="ref2v"?refs:{...uploaded}};
  }
  async function asset(name,a){
    const {slot,id,kind,index}=a;
    const isFrame=slot==="first"||slot==="last",isSwap=slot==="source"||slot==="portraits";
    const dest=imageStudio.open?"image":isSwap?"swap":isFrame?slot:"ref";
    require(imageStudio.open?slot==="images":isSwap?state.mode==="viggle":isFrame?
      state.mode==="flf2v"||state.mode==="i2v"&&slot==="first":state.mode==="ref2v","Switch to the matching tab first");
    const expected=slot==="source"||slot==="videos"?"video":slot==="audios"?"audio":"image";
    require(!id||kind===expected,"Incorrect media type");
    const item={path:id,kind,name:id};
    const v=state.viggle;
    const entries=imageStudio.open?imState.refs:isFrame?(uploaded[slot]?[uploaded[slot]]:[]):isSwap?
      (slot==="source"?[v.source]:v.refs).filter(Boolean):state.refAssets[slot];
    if(index!==undefined)require(index>=1&&index<=entries.length,"Check slot index");
    if(name==="add_asset"||name==="update_asset"&&(isFrame||slot==="source")){
      require(await window.sgApplyMedia([item],dest),"Cancelled");
    }else{
      const copy=[...entries];
      if(!id){
        if(index===undefined)copy.length=0;else copy.splice(index-1,1);
      }else{
        const url=API+"/api/asset/"+id;
        copy[index-1]={path:id,url,preview:url,vurl:url,file:{name:id}};
      }
      if(imageStudio.open)imReferences(copy);
      else if(isFrame)setFrame(slot,null);
      else if(isSwap){
        entries.filter(x=>!copy.includes(x)).forEach(releaseRef);
        invalidateMediaImport(slot);
        if(slot==="source")v.source=null;
        else v.refs=copy.concat(Array(9-copy.length).fill(null));
        renderViggleRefs();
      }else{entries.filter(x=>!copy.includes(x)).forEach(releaseRef);state.refAssets[slot]=copy;renderRefs()}
    }
    return form();
  }
  async function execute(name,a){
    if(name==="get_form")return form();
    if(name==="get_settings"||name==="update_settings"){patch(prefs,a);return read(prefs)}
    if(name==="get_window_template")return longVideo.timeline(a.seconds,a.window||243,a.overlap||39,state.mode==="flf2v");
    if(videoCloud.active()){
      const d=()=>videoDraft();
      if(name==="preview_generation"){
        require(!window.videoPresetPreview?.pending?.(),window.videoPresetPreview?.reason?.()||"Apply or discard the preview first");
        require(!a.storyboard&&!imageStudio.open,"Only the current video draft is available in cloud MCP");
        return {...d(),compute:videoCloud.publicTarget()};
      }
      // Never select a GPU, pass a confirmation ticket, or simulate clicking
      // Approve. The normal app's review is the sole paid submission gate.
      if(name==="generate"){
        require(!window.videoPresetPreview?.pending?.(),window.videoPresetPreview?.reason?.()||"Apply or discard the preview first");
        const target=videoCloud.publicTarget();
        require(!a.storyboard&&!stargateBoard.status().open&&!imageStudio.open&&!state.submitting&&!state.catalogLoading,
          "Close any storyboard/image modal or pending submission first");
        require(a.expected_provider==="hyperstack"&&target.provider===a.expected_provider&&target.standard&&
          ["wan22_ti2v_5b","ltx25_distilled_22b"].includes(a.expected_model)&&typeof a.expected_gpu==="string"&&target.gpu===a.expected_gpu,
          "Explicitly select and verify the same standard Hyperstack GPU and requested Wan 2.2 or LTX 2.5 model in Stargate");
        const body=d();require(body.model===a.expected_model&&body.params.mode==="diffusers_video"&&body.params.seconds<=5,
          "The active model or sampling duration does not match the requested task");
        require(state.serviceReady&&!window.videoModelStudio.blockReason(),"Check the draft and selected compute configuration first");
        // A review may be left open indefinitely. Do not hold the MCP socket
        // until the human answers; standard UI handles queue status after approval.
        void generate();
        return {status:"review_requested_in_window",submitted:false,model:body.model,provider:target.provider,gpu:target.gpu};
      }
      throw Error("Cloud MCP supports only preview and explicit reviewed Wan 2.2 / LTX 2.5 generation; select Local for other controls");
    }
    require(name!=="generate"||!a.expected_provider&&!a.expected_model&&!a.expected_gpu,"Cloud request cannot run on Local Mac");
    if(name==="switch_tab"){
      if(a.tab==="image"){if(!imageStudio.open)await window.showImageStudio()}
      else{
        if(imageStudio.open)imageStudio.close();
        document.querySelector('.seg[data-mode="'+a.tab+'"]').click();
      }
      return form();
    }
    if(name==="set_form"){
      const {seconds,short_edge,character_sheet,...fields}=a;
      if(character_sheet!==undefined){
        require(imageStudio.open,"Open Image Studio first");
        $(character_sheet?"imSheet":"imAuto").checked=true;imControls();
      }
      if(!imageStudio.open && state.mode!=="viggle" &&
          window.magiStudio?.isModel?.(fields.model||$("modelSelect").value)){
        require(state.expertMode&&short_edge==null,"Select Expert mode and a MAGI-2 generation mode first");
        patch(magi,seconds==null?fields:{...fields,seconds});
        return form();
      }
      if(seconds!=null)require(!imageStudio.open&&state.mode!=="viggle"&&!$("lvOn").checked&&seconds>=.21&&seconds<=15,"Set duration in regular video mode");
      if(short_edge!=null)require(!imageStudio.open&&state.mode==="viggle"&&[480,576,736].includes(short_edge),"Invalid swap short edge");
      patch(controls()===magi?normal:controls(),fields);
      if(seconds!=null)restoreTiming({seconds});
      if(short_edge!=null)$("vgQuality").querySelector('[data-se="'+short_edge+'"]').click();
      return form();
    }
    if(["add_asset","remove_asset","update_asset"].includes(name))return asset(name,a);
    if(name==="load_storyboard_md")return {loaded:await stargateBoard.loadText(a.text),...stargateBoard.status()};
    if(name==="storyboard_md_set"){stargateBoard.configure({on:a.on,join:a.merge,chain:a.chain});return stargateBoard.status()}
    if(name==="storyboard_md_exit"){stargateBoard.exit();return stargateBoard.status()}
    if(name==="preview_generation"){
      require(imageStudio.open?!window.stargatePreset?.imagePending?.():!window.videoPresetPreview?.pending?.(),"Apply or discard the imported settings preview first");
      if(a.storyboard)return stargateBoard.previewShots();
      if(imageStudio.open)return {...imReadOptions(),sources:imState.refs.map(x=>x.path),compute_provider:imProvider()};
      return videoDraft();
    }
    if(name==="split_prompt_by_shots"){
      const parts=stargateBoard.splitPrompt($("prompt").value);
      patch(normal,{prompt:parts.join(" || ")});return {count:parts.length};
    }
    if(name==="generate"){
      require(imageStudio.open?!window.stargatePreset?.imagePending?.():!window.videoPresetPreview?.pending?.(),"Apply or discard the imported settings preview first");
      if(a.storyboard){stargateBoard.review();return {status:"review_in_window"}}
      require(!stargateBoard.status().open,"Set storyboard=true or close the storyboard");
      if(imageStudio.open){
        require(!imState.batch&&!imState.job&&!imState.loading&&imState.ready&&+$("imBatchCount").value===1,"Choose one image and wait for readiness");
        imReadOptions();await $("imRun").onclick();require(imState.job,"See Image Studio for details");return {job_id:imState.job};
      }
      const job_id=await generate();
      require(job_id,"Not queued. Check form and task log.");return {job_id};
    }
    if(name==="show_history_item"){stargateBoard.preview(a.id);return {id:a.id}}
    if(name==="delete_history"){
      require(studioLocale.confirm("将这件作品移到废纸篓？\n"+a.id),"Cancelled");
      const result=await post("history/trash",{name:a.id});await loadHistory();return result;
    }
    if(name==="face_fix"){
      const {path}=await post("finish",{op:"material",name:a.id});
      return {loaded:await swapStudio.fixFace(path)};
    }
    if(name==="upscale_history_item"){
      const result=await post("generate",{model:a.model,params:{mode:"metal_scale",source_video:a.id,
        scale_model:a.model,scale_window:a.window||9,factor:a.factor||2}});
      state.activeJobs.push(result.job_id);addGenPlaceholder(result.job_id,a.model);
      startJobPolling();syncGenerateButton();return result;
    }
    throw Error("Unknown operation");
  }
  let active=false,timer,working=false;
  async function poll(){
    if(!active||working)return;
    working=true;
    try{
      const {command}=await post("assistant",{action:"take"});
      if(active&&command){
        let response;
        try{response={value:await execute(command.name,command.args)}}
        catch(e){response={error:String(e.message).slice(0,240)}}
        if(JSON.stringify(response).length>60000)response={error:"Result too large. Select fewer shots."};
        await post("assistant",{action:"reply",id:command.id,response});
      }
    }catch(e){if(active)$("sgMcpWarning").textContent=e.message}
    finally{working=false;if(active)timer=setTimeout(poll,550)}
  }
  window.sgControlPolling=on=>{
    if(active===on)return;
    active=on;clearTimeout(timer);if(on)poll();
    $("sgAssistant").style.fontWeight=on?"bold":"";
  };
})();
