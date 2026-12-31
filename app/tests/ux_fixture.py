"""Make offline fixture pages; no real user data and no server."""
from pathlib import Path
import re,subprocess,base64,sys,struct,zlib,plistlib
root=Path.cwd()
out=root/"output"/"ux-review"
out.mkdir(parents=True,exist_ok=True)
setup=r"""
window.studioPreferences={theme:THEME,language:LANG,expert:EXPERT,version:VERSION};
const mockModels=["fl2va","ref2va"].map(v=>({name:"minimax_h3_"+v+"_demo",variant:v,family:"minimax-h3",format:"safetensors",path:"Demo model",available:v==="fl2va",size_gb:18.1,label:"MiniMax H3 "+v.toUpperCase()}));
const mockPaths={fl2va:{bytes:1,path:"Demo model"},ref2va:{bytes:0},clip:{bytes:1,path:"Demo encoder"},video:{bytes:1},audio:{bytes:1},viggle:{bytes:0},relay:{bytes:0},decoder:{bytes:0}};
const catalog={models:mockModels,paths:mockPaths,encoder_paths:{clip:"Demo encoder"},loras:[],text_encoders:["clip"],vae:["video","audio"]};
window.fetch=async(url,opt)=>{
  const route=url.split("/api/").pop().split("?")[0];
  const d=route==="health"?{comfy_connected:true,active:[],colab_runtime:null}:
    route==="system"?{ok:true,gpu:"Apple M-series",ram_total:48*1024**3,ram_used:33.7*1024**3,swap_used:14.3*1024**3,disk_free:62*1024**3,pressure:"warn"}:
    ["catalog","models","loras","text_encoders","vae"].includes(route)?catalog:
    route==="history"?{items:[1,2,3].map(i=>({name:"20261231-000000-0000000"+i+".mp4",settings:{mode:"t2v",model:"Demo H3",seed:40+i,prompt:"Synthetic sample"}}))}:
    route==="inspiration"?{revision:"demo",library:{categories:[]}}:
    route==="refmods"?{items:[]}:route==="magi2-status"?{ready:false}:route.startsWith("job/")?{status:"running"}:
    route==="images"?{model:{label:"Qwen-Image 2.1",path:"Synthetic fixture",bytes:1},items:SHOW_SHEET?[{name:"fixture-sheet.png",character_sheet:true,width:1440,height:1088,steps:40,seed:42,prompt:"Synthetic four-column preview",cover_version:"1"}]:[]}:{items:[],presets:[],stars:[]};
  if(route.includes("cover"))return {ok:false,text:async()=>"Demo"};
  return {ok:true,json:async()=>d};
};
"""
post=r"""
(async()=>{
  await init(); clearInterval(state.statusTimer);
  setInterfaceLanguage(LANG); state.serviceReady=true;
  if(SHOW_MAGI){
    state.expertMode=true;applyExpertMode();
    $("modelSelect").value="magi2_qtip_2bit";
    $("modelSelect").dispatchEvent(new Event("change",{bubbles:true}));
  }
  $("prompt").value=LANG==="en"?"A sunrise over a still alpine lake. The camera slowly moves forward as fog drifts over the water.":"清晨的山间湖泊，薄雾掠过水面，镜头缓慢向前推进。自然光，真实电影感。";
  $("prompt").dispatchEvent(new Event("input",{bubbles:true}));
  const id="20261231-000000-00000000";
  state.activeJobs=[id];
  addGenPlaceholder(id,LANG==="en"?"Synthetic demo render":"合成演示任务");
  const card=$("histGen-"+id);
  card.querySelector(".hg-text").textContent=LANG==="en"?"Sampling 3/20 · 15%":"采样 3/20 · 15%";
  card.querySelector(".hg-bar i").style.width="15%";
  window.renderStage?.(id,{backend:"metal",note:"denoise enqueue",step:3,total:20,elapsed:4020,progress_age:85,video_step_average:750,video_sampling_left:12750});
  syncGenerateButton();modelCheckup();await checkService();
  $("toast").style.display="none";
  if(SHOW_SHEET){
    await showImageStudio();
    // The fixture explicitly opens its synthetic gallery item; user startup
    // should not silently select historical output.
    $("imStrip").querySelector("button")?.click();
    $("imSheet").click();
    $("imPrompt").value="界面演示（不是模型生成的图片）";
    $("imPrompt").dispatchEvent(new Event("input",{bubbles:true}));
  }
  // Persist layout facts for headless DOM capture.
  document.documentElement.dataset.fixtureReady="yes";
  requestAnimationFrame(()=>{
    const fits=id=>{const e=$(id);if(!e)return false;const r=e.getBoundingClientRect();return r.width>0&&r.right<=innerWidth+1&&r.left>=-1&&r.bottom<=innerHeight+1};
    document.documentElement.dataset.fit=JSON.stringify({generate:fits("btnGenerate"),language:fits("interfaceLanguage"),status:fits("statusChip"),models:fits("modelPathsButton"),export:fits("macExport")});
  });
})().catch(err=>{document.documentElement.dataset.fixtureError=String(err);console.error(err)});
"""
def get(path,base):
    return subprocess.check_output(["git","show","25e7b01:"+path],text=True) if base else (root/path).read_text()
for tag,base,theme,lang in [("before",True,"dark","zh-Hans"),("after",False,"dark","zh-Hans"),("after-light",False,"light","en"),("after-magi",False,"dark","zh-Hans"),("after-sheet",False,"dark","zh-Hans")]:
    html=get("app/ui/index.html",base)
    html=re.sub(r'<link rel="stylesheet" href="([^"]+)"\s*/>',lambda m:"<style>"+get("app/ui/"+m[1],base)+"</style>",html)
    svg=base64.b64encode(get("app/ui/logo.svg",base).encode()).decode()
    html=html.replace('src="logo.svg"','src="data:image/svg+xml;base64,'+svg+'"')
    scriptlist=re.search(r"SCRIPTS = \((.*?)\)",get("app/webui.py",base),re.S)[1]
    scripts=re.findall(r'"([^"]+\.js)"',scriptlist)
    sheet="true" if tag=="after-sheet" else "false"
    pre=setup.replace("THEME",repr(theme)).replace("LANG",repr(lang)).replace("VERSION",repr("2.36" if base else plistlib.loads((root/"app/Info.plist").read_bytes())["CFBundleShortVersionString"])).replace("EXPERT",repr("1" if tag=="after-magi" else "0")).replace("SHOW_SHEET",sheet)
    end=post.replace("SHOW_MAGI","true" if tag=="after-magi" else "false").replace("LANG",repr(lang)).replace("SHOW_SHEET",sheet)
    js=(pre+"\nconst studioEnglish="+get("app/ui/en.json",base)+";\n"+"\n;\n".join(get("app/ui/"+f,base) for f in scripts if f!="start.js")+"\n;\n"+end).replace("</script>","<\\/script>")
    html=html.replace('<script src="app.js"></script>',"<script>"+js+"</script>")
    (out/(tag+".html")).write_text(html)

    if tag=="after-sheet":
        # Four synthetic geometric silhouettes, not real people or generated artwork.
        # The corners identify crop boundaries for the real WebKit pixel test.
        fixture=out/"sheet-fixture"
        still=fixture/"api"/"still"
        still.mkdir(parents=True,exist_ok=True)
        (fixture/"index.html").write_text(html)
        width,height=1440,1088
        pixels=bytearray(width*height*3)
        colors=((214,226,238),(230,219,198),(211,231,217),(225,217,237))
        spans=((0,480),(480,800),(800,1120),(1120,1440))
        for (left,right),color in zip(spans,colors):
            row=bytes(color)*(right-left)
            for y in range(height):
                i=(y*width+left)*3;pixels[i:i+len(row)]=row
        def shape(left,top,right,bottom,color,ellipse=False):
            cx,cy=(left+right)/2,(top+bottom)/2
            rx,ry=(right-left)/2,(bottom-top)/2
            for y in range(top,bottom):
                span=int(rx*((max(0,1-((y-cy)/ry)**2))**.5)) if ellipse else int(rx)
                a,b=int(cx)-span,int(cx)+span
                i=(y*width+a)*3;pixels[i:i+(b-a)*3]=bytes(color)*(b-a)
        hair=(53,64,85); skin=(203,153,119); cloth=(41,108,123); shoes=(45,53,69)
        shape(80,190,400,600,hair,True);shape(105,250,375,595,skin,True)
        shape(140,620,340,790,skin);shape(18,728,462,1088,cloth,True)
        shape(155,390,175,410,shoes,True);shape(305,390,325,410,shoes,True)
        for i,x in enumerate((640,960,1280)):
            headw=71 if i==1 else 95;head=(x-headw//2,150,x+headw//2,260)
            shape(*head,hair,True)
            if i!=2:shape(x-headw//2+7,178,x+headw//2-7,265,skin,True)
            if i==1:shape(x-headw//2-5,201,x-headw//2+15,221,skin,True)
            bodyw=78 if i==1 else 128
            shape(x-bodyw//2,280,x+bodyw//2,615,cloth,True)
            shape(x-bodyw//2,482,x-bodyw//2+28,662,skin)
            shape(x+bodyw//2-28,482,x+bodyw//2,662,skin)
            for offset in (-30,30) if i!=1 else (-15,15):
                shape(x+offset-23,586,x+offset+23,885,shoes)
                shape(x+offset-27,880,x+offset+28,912,shoes,True)
        def chunk(kind,data):
            return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data)&0xffffffff)
        raw=b"".join(b"\0"+pixels[y*width*3:(y+1)*width*3] for y in range(height))
        png=b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",width,height,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(raw))+chunk(b"IEND",b"")
        (still/"fixture-sheet.png").write_bytes(png)
