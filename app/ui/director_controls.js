// Creative intent goes to the video prompt. Only explicitly chosen, validated
// board controls become conditioning or a deterministic local finishing pass.
const directorControls=(()=>{
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  const options=(cn,en)=>tr(cn,en).split("|");
  const moves=()=>options("按运镜文字|固定机位|向前推进|向后拉远|向左横移|向右横移|向上摇|向下摇|绕主体弧移|侧面跟拍|升降臂上升|轻微手持",
    "Written directions|Locked camera|Dolly in|Dolly out|Truck left|Truck right|Tilt up|Tilt down|Arc around subject|Side tracking|Crane up|Subtle handheld");
  const scales=()=>options("自动景别|大远景|全景|中景|近景|特写|极特写","Auto framing|Extreme wide|Wide shot|Medium shot|Medium close-up|Close-up|Extreme close-up");
  const angles=()=>options("自动角度|平视|低机位仰拍|高机位俯拍|正俯视|过肩|主观视角","Auto angle|Eye level|Low angle|High angle|Top-down|Over shoulder|POV");
  const lenses=()=>options("自动焦段|18 mm 广角|24 mm 广角|35 mm 环境人像|50 mm 标准|85 mm 人像|135 mm 长焦",
    "Auto lens|18 mm ultra wide|24 mm wide|35 mm environmental|50 mm standard|85 mm portrait|135 mm telephoto");
  const compositions=()=>options("自动构图|主体居中|主体在左三分线|主体在右三分线|前景框构图|对称构图|保留前进方向的空间",
    "Auto composition|Centered subject|Subject on left third|Subject on right third|Frame within a frame|Symmetry|Lead room in direction of travel");
  const direction=()=>options("自由调度|从左向右|从右向左|朝镜头走近|背向镜头远去|保持原位","Free blocking|Left to right|Right to left|Approach camera|Move away from camera|Stay in place");
  const cuts=()=>options("硬切 · 独立镜头|承接上一镜末帧","Hard cut · independent|Continue from last frame");
  const profiles=[
    null,[100,50,50,115,50,50,10,90,1],[115,50,50,100,50,50,10,90,1],
    [115,100,50,115,0,50,0,100,1],[115,0,50,115,100,50,0,100,1],
    [115,50,100,115,50,0,0,100,1],[115,50,0,115,50,100,0,100,1],
    [110,50,50,120,60,40,0,100,1]
  ];
  const images=()=>state.refAssets?.images||[];
  const ref=()=>state.mode==="ref2v";
  const slots=()=>images().map(x=>x.path);
  const canGuide=()=>["t2v","ref2v"].includes(state.mode)&&!window.videoModelStudio?.active?.()&&!window.magiStudio?.active?.()&&
    !/remix|hyperflow/i.test($("modelSelect")?.value||"")&&!/pika/i.test($("loraSelect")?.value||"");
  const frameNames=()=>[tr("未指定","None"),...images().map((_,i)=>tr("图 ","Image ")+(i+1))];
  function automaticShot(link,move){
    // Small, bounded digital moves only. Physical travel and depth stay in the model.
    const profile=["native","push","pull","left","right","up","down"].indexOf(move);
    const path=profile>0?profiles[profile].slice():null;
    if(path){path[0]=Math.min(path[0],108);path[3]=Math.min(path[3],108)}
    return {carry:link?1:0,profile:Math.max(0,profile),path,keepFrame:!!path};
  }
  function assetIndex(path){
    if(!path)return 0;
    const i=slots().indexOf(path);
    if(i<0)throw Error(tr("参考图已更换，请重新选择。","Reference changed. Select the image again."));
    return i+1;
  }
  function compile(s,index,video){
    const c=s.control||{},directives=[],words=[];
    const guidePics=[c.first,c.beat,c.last];
    if(guidePics.some(Boolean)){
      if(!canGuide())throw Error(tr("当前模式不支持 H3 指定帧。请先清除指定帧或恢复普通 H3。","Clear the H3 keyframes or restore a compatible H3 workflow."));
      if(c.first&&c.carry)throw Error(tr("首帧图与上镜末帧不能同时使用。","Choose either a first image or the previous frame."));
      if(c.beat&&c.at!==undefined&&(!Number.isInteger(c.at)||c.at<1||c.at>99))
        throw Error(tr("动作锚点位置须为 1–99% 的整数。","Use a whole anchor percentage from 1 to 99."));
      const last=Math.max(0,Math.round(s.seconds*24)-1);
      const frames=[0,Math.round(last*(c.at??50)/100),last];
      const pairs=guidePics.flatMap((path,i)=>path?[frames[i]+"="+assetIndex(path)]:[]);
      if(new Set(pairs.map(x=>x.split("=")[0])).size!==pairs.length)
        throw Error(tr("两个动作锚点落在同一帧，请调整时间。","Two motion anchors fall on the same frame."));
      directives.push("@keyframes "+pairs.join(","));
    }
    if(c.carry){
      if(!index)throw Error(tr("首镜不能承接上镜。","First shot has no predecessor."));
      if(state.mode==="viggle")throw Error(tr("换人模式不能承接末帧。","Swap does not support last-frame continuation."));
      directives.push(c.carry===22?"@carry 22":"@carry auto");
    }else if(s.control)directives.push("@carry off");
    if(c.path)directives.push("@reframe "+c.path.join(","));
    if(c.video>0){
      if(!ref()||!state.refAssets.videos?.length)throw Error(tr("需要第一条参考视频。","Add a motion reference video."));
      video=c.video===1;
    }
    if(c.actor||c.scene){
      if(!ref())throw Error(tr("角色图和场景图需要参考生成。","Actor and set references need Reference mode."));
      if(c.actor)words.push("<Picture "+assetIndex(c.actor)+"> "+tr("锁定角色面容、发型与服装。","Keep face, hair and costume."));
      if(c.scene)words.push("<Picture "+assetIndex(c.scene)+"> "+tr("锁定环境布局与光源方向。","Keep set layout and lighting direction."));
    }
    if(c.video===1)words.push(tr("按 <Video 1> 中的肢体运动和节奏表演，保持原速。","Match the body movement and timing of <Video 1> at natural speed."));
    const look=[[scales,c.scale],[angles,c.angle],[lenses,c.lens],[compositions,c.composition],[direction,c.direction]]
      .filter(([,v])=>v).map(([fn,v])=>fn()[v]);
    if(look.length)words.push(look.join(" · ")+tr("。","."));
    const action=[c.opening?.trim(),s.action,c.landing?.trim()].filter(Boolean).join(" → ");
    // A digital path operates on real footage. Request one stable plate, avoiding two stacked moves.
    const camera=c.path?[c.keepFrame?s.camera:"",tr("全程固定机位，稳定地平线，四周留出构图余量，主体动作完整入画。","Locked camera, level horizon, allow crop room around all action.")].filter(Boolean).join(" "):
      c.move?moves()[c.move]+tr("，随动作起势，动作结束时稳定构图。",", motivated by the action, settling as it ends."):s.camera;
    return {video,directives,words,action,camera};
  }
  function shelf(host,refresh){
    host.replaceChildren();
    host.hidden=!canGuide()&&!ref();host.classList.toggle("framesOnly",!ref());
    if(host.hidden)return;
    const text=document.createElement("p");
    text.textContent=ref()?tr("参考生成 · 可为每镜分配角色、场景和动作。","References · assign actor, set and action per shot."):
      tr("普通 H3 · 按帧指定图片。要绑定角色、场景和动作视频，请先选参考生成。","H3 image anchors. Choose References for actors, sets or motion video.");
    const strip=document.createElement("div");strip.className="dcShelf";
    for(const [i,item] of images().entries()){
      const node=document.createElement("figure"),img=document.createElement("img"),caption=document.createElement("figcaption");
      img.src=item.preview||API+"/api/asset/"+encodeURIComponent(item.path);img.alt="";
      caption.textContent=String(i+1);node.append(img,caption);
      const remove=document.createElement("button");
      remove.type="button";remove.textContent="×";remove.title=tr("移除图 ","Remove image ")+(i+1);
      remove.onclick=()=>{
        const del=document.querySelector('[data-ref-del="images"][data-ref-idx="'+i+'"]');
        if(del&&images()[i]===item){del.click();refresh()}
      };
      node.append(remove);strip.append(node);
    }
    for(const kind of ref()?["images","videos"]:["images"]){
      const add=document.createElement("button"),input=document.createElement("input");
      add.type="button";add.textContent=kind==="images"?tr("＋ 图片","+ Images"):tr("＋ 动作视频","+ Motion video");
      input.type="file";input.multiple=kind==="images";input.accept=kind==="images"?"image/*":"video/*";input.hidden=true;
      input.onchange=async()=>{if(input.files.length)await refresh(kind,input.files)};
      add.onclick=()=>input.click();strip.append(add,input);
    }
    if(ref()&&state.refAssets.videos?.length)text.textContent+=tr(" 动作取视频 1。"," Motion from Video 1.");
    host.append(text,strip);
  }
  function group(el,label,open=false){
    const details=document.createElement("details"),summary=document.createElement("summary"),body=document.createElement("div");
    details.className="dcModule";details.open=open;body.className="dcGrid";summary.textContent=label;
    details.append(summary,body);el.append(details);return body;
  }
  function field(parent,label,node){
    const wrap=document.createElement("label");wrap.textContent=label;wrap.append(node);parent.append(wrap);return node;
  }
  function select(parent,label,items,value,change){
    const node=field(parent,label,document.createElement("select"));
    items.forEach((name,i)=>node.add(new Option(name,String(i))));
    node.value=String(value||0);node.onchange=()=>change(+node.value);return node;
  }
  function number(parent,label,value,min,max,change){
    const n=field(parent,label,document.createElement("input"));
    n.type="number";n.min=min;n.max=max;n.step=1;n.value=value;
    n.oninput=()=>change(n.valueAsNumber);return n;
  }
  function explain(parent,text){
    const p=document.createElement("p");p.textContent=text;parent.append(p);return p;
  }
  function pathEditor(parent,c,update){
    const box=document.createElement("section");box.className="dcPath";parent.append(box);
    if(!c.path)return;
    const path=c.path;
    const display=document.createElement("div");display.className="dcView";
    const image=images().find(x=>x.path===(c.first||c.scene))||images()[0];
    if(image?.preview){
      const img=document.createElement("img");img.alt="";img.src=image.preview;display.append(img);
    }
    const w=Number($("width")?.value),h=Number($("height")?.value);
    const aspect=w>0&&h>0?w/h:16/9;
    display.style.aspectRatio=String(aspect);
    display.style.maxWidth=Math.round(aspect*240)+"px";
    const rect=document.createElement("div");rect.className="dcRect";display.append(rect);box.append(display);
    const scrub=field(box,tr("预览画框 · 进度","Preview frame · progress"),document.createElement("input"));
    scrub.type="range";scrub.min=0;scrub.max=100;scrub.value=100;
    const draw=()=>{
      let t=Math.min(1,Math.max(0,(+scrub.value-path[6])/(path[7]-path[6])));
      if(path[8])t=t*t*(3-2*t);
      const size0=100/path[0],size1=100/path[3],size=size0*(1-t)+size1*t;
      const pos=i=>path[i]*(1-size0)*(1-t)+path[i+3]*(1-size1)*t;
      Object.assign(rect.style,{width:size*100+"%",height:size*100+"%",left:pos(1)+"%",top:pos(2)+"%"});
    };
    scrub.oninput=draw;
    [tr("起幅","Start"),tr("落幅","End")].forEach((label,i)=>{
      const row=document.createElement("div");row.className="dcGrid";box.append(row);
      [label+" %","X %","Y %"].forEach((k,j)=>number(row,k,path[i*3+j],j?0:100,j?100:200,v=>{
        path[i*3+j]=v;scrub.value=100*i;draw();update();
      }));
    });
    const times=document.createElement("div");times.className="dcGrid";box.append(times);
    number(times,tr("开始 %","In %"),path[6],0,99,v=>{path[6]=v;draw();update()});
    number(times,tr("结束 %","Out %"),path[7],1,100,v=>{path[7]=v;draw();update()});
    select(times,tr("曲线","Curve"),options("匀速|缓入缓出","Linear|Ease"),path[8],v=>{path[8]=v;draw();update()});
    explain(box,tr("拖动进度查看取景范围。X、Y 在可裁切余量内定位。放大会裁边并损失细节，不产生新视差。","Scrub to inspect the crop. X/Y position it in the available margin. Zoom loses edges and detail and adds no parallax."));
    draw();
  }
  function mount(el,s,index,sync){
    const c=s.control||{};
    const camera=el.querySelector('[data-key="camera"]');
    const update=()=>{
      s.control=c;
      camera.closest("label").hidden=!!(c.path?!c.keepFrame:c.move);
      sync();
    };
    const pick=(parent,label,list,key)=>select(parent,label,list,c[key],v=>{c[key]=v;update()});
    const group1=group(el,tr("镜头设计 · 景别、机位与构图","Shot design · framing, lens and blocking"));
    pick(group1,tr("景别","Shot size"),scales(),"scale");
    pick(group1,tr("机位","Angle"),angles(),"angle");
    pick(group1,tr("镜头","Lens"),lenses(),"lens");
    pick(group1,tr("构图","Composition"),compositions(),"composition");
    pick(group1,tr("调度","Blocking"),direction(),"direction");
    const motion=pick(group1,tr("生成运镜","Camera intent"),moves(),"move");
    explain(group1,tr("这些设置写入模型提示词。使用数字构图时，生成阶段改用固定机位。","These guide the model through text. Digital reframing requests a stationary shot instead."));
    const action=group(el,tr("动作与衔接 · 起势、关键帧与落点","Action and cuts · beats and keyframes"));
    for(const [key,name] of [["opening",tr("起势","Starting pose")],["landing",tr("落点","End pose")]]){
      const n=field(action,name,document.createElement("input"));n.value=c[key]||"";
      n.oninput=()=>{c[key]=n.value;update()};
    }
    if(index&&state.mode!=="viggle"){
      const choices=cuts();
      if(c.carry===22)choices.push(tr("续接 22 帧（含动作）","Continue 22 frames"));
      select(action,tr("剪接","Cut"),choices,c.carry===22?2:c.carry,v=>{c.carry=v===2?22:v;update()});
    }
    function imageSlot(key,label,parent){
      const names=frameNames();
      let i=c[key]?slots().indexOf(c[key])+1:0;
      if(c[key]&&!i){names.push(tr("已失效","Missing"));i=names.length-1}
      select(parent,label,names,i,v=>{c[key]=slots()[v-1]||null;update()});
    }
    if(ref()||c.actor||c.scene||c.video){
      imageSlot("actor",tr("人物参考","Actor"),action);
      imageSlot("scene",tr("场景参考","Set"),action);
      if(state.refAssets.videos?.length||c.video)
        pick(action,tr("动作视频","Motion video"),options("跟随全局|使用视频 1|不用视频","Global|Guide with Video 1|No video"),"video");
    }
    if(canGuide()||c.first||c.beat||c.last){
      imageSlot("first",tr("首帧","First"),action);
      imageSlot("beat",tr("动作锚点","Pose anchor"),action);
      imageSlot("last",tr("末帧","Last"),action);
      number(action,tr("动作位置 %","Pose at %"),c.at??50,1,99,v=>{c.at=v;update()});
      explain(action,tr("H3 按 24 fps 传入指定帧作为采样条件。参考图只引导生成，不能保证逐像素一致。","H3 receives timed image conditioning at 24 fps. Pixel-perfect matching is not guaranteed."));
    }
    const crop=group(el,tr("数字构图 · 本机逐帧执行","Digital framing · local per-frame finish"));
    const choose=select(crop,tr("轨迹","Path"),options("关闭|推进|拉远|左移|右移|上移|下移|自定义","Off|Push in|Pull out|Pan left|Pan right|Tilt up|Tilt down|Custom"),c.profile,v=>{
      c.keepFrame=false;c.profile=v;c.path=profiles[v]?.slice()||null;
      motion.closest("label").hidden=!!c.path;
      crop.querySelector(".dcPath")?.remove();pathEditor(crop,c,update);update();
    });
    choose.parentElement.style.gridColumn="1/-1";
    motion.closest("label").hidden=!!c.path;
    camera.closest("label").hidden=!!(c.path?!c.keepFrame:c.move);
    pathEditor(crop,c,update);
  }
  return {compile,mount,shelf,automaticShot};
})();
