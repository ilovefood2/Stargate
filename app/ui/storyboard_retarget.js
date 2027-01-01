// Exact portable timeline planning. No submission, uploads, edits or model switches.
const stargateRetarget = (() => {
  const en=()=>typeof document!=="undefined"&&document.documentElement.lang==="en";
  const t=(zh,eng)=>en()?eng:zh;
  const must=(ok,zh,eng)=>{if(!ok)throw Error(t(zh,eng))};
  const FL="flf2v",REF="ref2v",I="i2v",T="t2v";
  const LTX="ltx25_distilled_22b",VACE="wan_vace_14b",WAN="wan22_ti2v_5b";
  const known={wan21:16,hunyuan:24,ltx:24,[VACE]:16,[WAN]:24,[LTX]:24};
  const copy=x=>JSON.parse(JSON.stringify(x));
  function dimensions(p,model,h3,original,magi=false) {
    let w=p.width,h=p.height;
    if(magi){
      const area={352:640*352,480:832*480,540:896*512,720:1280*720}[p.resolution],
        ratio={"16:9":16/9,"9:16":9/16,"1:1":1,"4:3":4/3,"3:4":.75,"21:9":21/9}[p.aspect];
      const dim=n=>Math.min(2048,Math.max(64,Math.round(Math.sqrt(n)/16)*16));
      w=dim(area*ratio);h=dim(area/ratio);
      if(p.magi_second){w=Math.round(w*1.5/16)*16;h=Math.round(h*1.5/16)*16;}
      must(w*h<=2100000&&Math.max(w,h)<=2048,"MAGI-2 二采画幅超限","MAGI-2 second-pass canvas exceeds limit");
    }
    must(Number.isInteger(w)&&Number.isInteger(h)&&w>0&&h>0&&w%2===0&&h%2===0,"检查原生画幅","Check native canvas");
    if(h3){
      must(p.quality==="native","请选择原始画质导出，转换分镜不做隐式放大或补帧。","Select native export. Retargeting never silently upscales or interpolates.");
      let target=[w,h],c=original?.controls||{};
      if(original?.family==="ltx25"&&["720","1080"].includes(c.vmQuality)){
        const portrait=c.vmAspect==="portrait",n=Number(c.vmQuality);
        target=portrait?[n,n===720?1280:1920]:[n===720?1280:1920,n];
      }else if(original?.family==="h3"&&c.macExport==="native")target=[Number(c.width),Number(c.height)];
      else if(original?.family==="vace"&&c.vmQuality==="native"&&c.vmRes==="720")target=c.vmAspect==="portrait"?[720,1280]:[1280,720];
      if(target.every((n,i)=>Number.isInteger(n)&&n>0&&n%2===0&&n<=[w,h][i]&&[w,h][i]-n<=64))return target;
      return [w,h];
    }
    if(magi||p.quality==="native")return [w,h];
    must(["1080","720"].includes(p.quality),"此导出格式无法保持原始帧率","Export cannot preserve native frame rate");
    const n=Number(p.quality),x=n===720?[1280,720]:[1920,1080];
    return p.portrait?x.reverse():x;
  }
  function describe(base,original,compute={}) {
    const p=base?.params||{},model=base?.model||"",h3=["t2v","i2v","flf2v","ref2v"].includes(p.mode)&&!!model;
    const info=compute.modelInfo||{},diff=p.mode==="diffusers_video"&&(Object.hasOwn(known,model)||info.family==="video-diffusers"),
      magi=p.mode==="magi2";
    must((h3||diff||magi)&&!p.magi_refine_source,"当前工作流需要源视频或后期编辑，不能直接解释便携图片时间轴。请选择生成模型。","This workflow requires source video or post-processing, not a portable image timeline. Choose a generation model.");
    const mode=h3?p.mode:magi?p.magi_mode:model===LTX?p.ltx25_mode:model===VACE?p.vace_mode:compute.mode||p.preset_mode||(p.image_path?I:T);
    must([FL,REF,I,T].includes(mode)&&(!info.modes||info.modes.includes(mode)),"当前模型的模式不支持转换","The selected model mode cannot be retargeted");
    if(compute.provider&&compute.provider!=="local")must(["hyperstack","deepinfra_ssh"].includes(compute.provider)&&compute.standard!==false,
      "便携分镜批次使用固定 Hyperstack/DeepInfra SSH 标准 CUDA 节点。","Portable batches require fixed Hyperstack/DeepInfra SSH standard CUDA.");
    if(magi){
      must([24,25,30].includes(p.fps),"MAGI-2 请选 24、25 或 30fps 以保持可核验的批次输出。","Choose MAGI-2 24, 25 or 30 FPS for verifiable batch output.");
      must(compute.provider==="local"||compute.provider==="hyperstack"&&/A100|H100|H200/.test(compute.gpu||""),"MAGI-2 云端需要 Hyperstack A100/H100/H200。","MAGI-2 cloud requires Hyperstack A100/H100/H200.");
    }
    if(model==="hunyuan")must(compute.provider!=="local"&&/A100|H100|H200/.test(compute.gpu||""),"HunyuanVideo 需要 80GB 级云端 GPU。","HunyuanVideo needs an 80GB-class cloud GPU.");
    if(h3){
      must(!["longform","refine","control","soundtrack","force_audio","auto_relay","finish_op","reuse","refmods","save_steps","spectral"].some(k=>Array.isArray(p[k])?p[k].length:!!p[k]),
        "先关闭长视频、二采、控制、强制音轨、指定续写等全局处理，再转换精准分镜。","Disable longform, refinement, control, forced audio, extension and other global processing before exact retargeting.");
    }
    if(/sulphur/i.test(model)&&/bf16/i.test(model)){
      must(compute.provider==="hyperstack"&&compute.standard&&/A100|H100|H200/i.test(compute.gpu||""),"Sulphur-3 BF16 需要已验证的 80GB 级标准 CUDA（A100/H100/H200）；A6000 不支持。可切 Q4 或自行另选合适节点。","Sulphur-3 BF16 requires verified 80GB-class standard CUDA (A100/H100/H200), not A6000. Choose Q4 or select a qualified node yourself.");
    }
    if(h3&&compute.provider&&compute.provider!=="local")must(compute.standard!==false,"精准便携分镜使用标准 CUDA，关闭 tela。","Exact portable timelines use standard CUDA; turn tela off.");
    const guides=h3&&info.family!=="hyperflow"&&!info.remix&&!/hyperflow|flash|remix/i.test(model)&&!/pika/i.test(p.lora_name||"");
    const fps=h3?24:magi?p.fps:(info.fps||known[model]),min=h3?5:2;
    must([16,24,25,30].includes(fps),"无法确认目标模型的帧率","Cannot verify target model FPS");
    const limit=h3?360:magi?fps*(compute.provider==="local"?5:15):fps*((model===LTX&&p.resolution==="1080")?3:compute.provider==="local"?3:5);
    const options=mode===FL?(guides||model===LTX?["timed","split"]:["split"]):
      mode===REF?(guides||model===LTX?["timed",...(h3?["refs"]:[])]:h3||magi||model===VACE?["refs"]:[]):
      mode===I&&(h3||magi||[LTX,VACE,WAN,"ltx"].includes(model))?["start"]:mode===T?["text"]:[];
    must(options.length,"该模式不能接受这些时序锚点；切换兼容模式。","This mode cannot use these timed anchors. Select a compatible mode.");
    const output=dimensions(p,model,h3,original,magi);
    return {model,mode,h3,magi,fps,min,limit,guides,options,output,native:magi?output:[p.width,p.height],strength:model===LTX?p.ltx25_strength:null};
  }
  function build(rows,base,original,compute,strategy,retime=false) {
    const d=describe(base,original,compute),p0=base.params;
    must(d.options.includes(strategy),"该模型不支持所选转换策略","Selected model does not support this strategy");
    const entries=[],loss=["start","text","refs"].includes(strategy);
    let timeline=0,targetEnd=0,fpsChanged=false,originalTotal=0,sourceFPS=null;
    for(const [i,r] of rows.entries()){
      const x=r.exact;let keys=r.anchorFrames;
      must(x&&[16,24].includes(x.fps)&&(retime||x.fps===d.fps)&&Number.isSafeInteger(x.frames)&&x.frames>=2&&x.frames<=360&&
        Math.abs(Number(r.duration)*x.fps-x.frames)<1e-6&&r.carry==="off"&&!r.pass&&r.video===false&&
        Array.isArray(keys)&&keys.length>=2&&keys.length<=5&&keys[0].frame===0&&keys.at(-1).frame===x.frames-1&&
        keys.every((k,j)=>Number.isInteger(k.frame)&&(!j||k.frame>keys[j-1].frame)&&/^[a-f0-9]{32}\.png$/.test(k.path))&&new Set(keys.map(k=>k.path)).size===keys.length,
        "分镜与目标帧率不匹配或原始时序无效。不能隐式重采样。","Shot FPS differs from the target or anchor timing is invalid. No implicit time resampling.");
      must(sourceFPS===null||sourceFPS===x.fps,"原分镜帧率不一致，请分批转换。","Original shots have mixed FPS; separate their batches.");
      sourceFPS=x.fps;originalTotal+=x.frames;
      timeline+=x.frames/x.fps;
      const targetBoundary=Math.round(timeline*d.fps),mappedCount=targetBoundary-targetEnd;
      targetEnd=targetBoundary;
      if(x.fps!==d.fps){
        fpsChanged=true;
        keys=keys.map(k=>({...k,sourceFrame:k.frame,frame:Math.round(k.frame*(mappedCount-1)/(x.frames-1))}));
        must(mappedCount>=2&&keys.every((k,j)=>!j||k.frame>keys[j-1].frame),
          "目标帧率会让关键帧相撞，不能保留全部时序。","Target FPS collapses anchors to the same frame; their timeline cannot be retained.");
      }
      const selectedSeed=r.seed===""?p0.seed:Number(r.seed);
      const seed=r.seed===""&&compute.vary&&selectedSeed>=0?(selectedSeed+i)%2**31:selectedSeed;
      must(Number.isInteger(seed)&&seed>=-1&&seed<2**31,"种子无效","Invalid shot seed");
      let spans=[];
      if(strategy==="split")spans=keys.slice(0,-1).map((_,j)=>keys.slice(j,j+2));
      else if(strategy==="timed"&&mappedCount>d.limit){
        // Only split at an actual provided anchor, never invent a frame.
        for(let j=0;j<keys.length-1;){
          let k=j+1;while(k+1<keys.length&&keys[k+1].frame-keys[j].frame+1<=d.limit)k++;
          spans.push(keys.slice(j,k+1));j=k;
        }
      }else spans=[keys];
      for(const [part,span] of spans.entries()){
        const a=span[0].frame,b=span.at(-1).frame,sample=b-a+1,head=part?1:0;
        must(sample>=d.min&&sample<=d.limit,
          "指定锚点之间的片段太短或太长，目标模型无法精确生成。请选择其它模型或降低输出规格。",
          "Anchor interval is outside the target model's supported length. Change model or output specification.");
        const p=copy(p0);
        for(const k of ["image_path","last_image_path","refs","guides","ltx25_keyframe_indices","duration_plan","prompt_only_images"])delete p[k];
        p.seed=seed;p.duration_mode="manual";p.seconds=sample/d.fps;
        p.prompt=spans.length>1?
          t("仅自然完成本段首尾参考图之间的动作。保持身份、服装、构图、光照、机位和运动连续，不重复整镜动作；准确衔接本段首尾。","Move naturally between these two segment anchors only. Preserve identity, costume, framing, lighting and camera; do not repeat the full shot action. Match the segment endpoints."):
          r.prompt.trim();
        if(d.h3){
          p.length=sample+(5-sample%17+17)%17;p.mute=true;p.portable_timeline={width:d.output[0],height:d.output[1]};
        }else {
          p.length=sample;
          if(d.magi){p.video_audio=false;p.quality="native";[p.width,p.height]=d.native;}
        }
        const frames=span.map(k=>k.frame-a);
        let use=[];
        if(["timed","split"].includes(strategy)){
          use=span;
          if(base.model===LTX){
            p.ltx25_mode=span.length>2||d.mode===REF?REF:FL;
            if(p.ltx25_mode===REF){p.refs={images:span.map(k=>k.path),videos:[],audios:[]};p.ltx25_keyframe_indices=frames;}
            else {p.image_path=span[0].path;p.last_image_path=span.at(-1).path;}
          }else if(d.h3&&d.mode===REF){
            p.refs={images:span.map(k=>k.path),videos:[],audios:[]};
            p.guides=span.map((k,j)=>({frame:frames[j],path:k.path}));
          }else {
            p.image_path=span[0].path;p.last_image_path=span.at(-1).path;
            if(d.h3&&span.length>2)p.guides=span.slice(1,-1).map(k=>({frame:k.frame-a,path:k.path}));
          }
        }else if(strategy==="start"){
          use=[span[0]];
          if(d.magi)p.refs={images:[span[0].path],videos:[],audios:[]};
          else p.image_path=span[0].path;
        }else if(strategy==="refs"){
          use=base.model===VACE&&span.length>3?[span[0],span.slice(1,-1).reduce((a,k)=>Math.abs(k.frame-(span[0].frame+span.at(-1).frame)/2)<Math.abs(a.frame-(span[0].frame+span.at(-1).frame)/2)?k:a),span.at(-1)]:span;
          p.refs={images:use.map(k=>k.path),videos:[],audios:[]};
        }
        if(d.magi&&strategy==="text")p.refs={images:[],videos:[],audios:[]};
        const exact={frames:sample-head,fps:d.fps,sample_frames:sample,trim_head:head,output:d.output,strategy};
        entries.push({owner:i,part:part+1,parts:spans.length,from:a,to:b,keys:use.map(k=>k.frame),
          dropped:span.filter(k=>!use.includes(k)).map(k=>k.frame),
          mapping:span.map(k=>[k.sourceFrame??k.frame,k.frame]),originalPrompt:r.prompt,
          entry:{model:base.model,title:(r.title||t("分镜 ","Shot ")+(i+1))+(spans.length>1?" · "+(part+1)+"/"+spans.length:""),params:p,
            source:null,carry:"off",slice:false,pass:false,sound:"",range:{start:r.start+a/d.fps,end:r.start+(b+1)/d.fps},exact}});
      }
    }
    return {description:d,strategy,loss,fpsChanged,sourceFPS,originalTotal,entries,total:entries.reduce((n,s)=>n+s.entry.exact.frames,0)};
  }
  return {describe,build};
})();
if(typeof module!=="undefined")module.exports=stargateRetarget;
