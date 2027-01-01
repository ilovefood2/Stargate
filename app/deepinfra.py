"""Map explicitly selected hosted models to Stargate's local review and gallery."""
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile

import cloud
import pipeline as g
from pipeline import require

CLIENT=Path(__file__).with_name("deepinfra_client.py")
MODELS={"video":"Wan-AI/Wan3.0-Video","image":"Qwen/Qwen-Image-3.0-Pro","scale":"Lightricks/LTX-Upscale"}


def check():
    try:
        r=subprocess.run([cloud.BIN/"python","-IB",CLIENT,"check"],env=g.CLEAN,stdin=subprocess.DEVNULL,
                         capture_output=True,text=True,timeout=45)
    except (OSError,subprocess.TimeoutExpired):
        raise ValueError("未能验证 DeepInfra，请检查钥匙串和网络") from None
    if r.returncode or r.stdout.strip()!="CONNECTED":
        raise ValueError("无法验证 DeepInfra，请检查密钥、账号访问权限与网络")
    return dict(connected=True)


def plan(s,data):
    mode=s["mode"]
    require(not any(s.get(k) for k in ("swap","longform","finish_op","refine","control","guides","refmods",
            "dials","extra_loras","sigmas","prompt_only_images","audio_shift")) and not data.get("auto_relay"),
            "DeepInfra 托管模型不支持这个工作流，请选 Colab 或 Mac")
    if mode=="image":
        require(s.get("image_engine") in ("generate","edit","auto"),
                "DeepInfra API 使用托管 Qwen Image 3.0 Pro，不支持运行所选 H3 Image 或 Ideogram 权重")
        require(len(s.get("sources",s.get("images",[])))<=3 and not s.get("auto_mask"),
                "DeepInfra 图片支持最多 3 张参考图，自动蒙版请用 Colab")
        require(512**2<=s["width"]*s["height"]<=2048**2,"DeepInfra 图片像素范围为 512²–2048²")
        kind="image"
        s["api_body"]=dict(prompt=s["prompt"],size=f"{s['width']}*{s['height']}",seed=s["seed"],num_images=1,prompt_extend=False)
        if s.get("negative_prompt"):s["api_body"]["negative_prompt"]=s["negative_prompt"]
    elif mode in ("metal_scale","viggle_2x"):
        kind="scale"
        info,_,_=g.probe(s["source"])
        w,h=s["width"],s["height"]
        require(min(info["width"],info["height"])>=480 and max(w,h)<=3840,"LTX 放大要求原片短边至少 480 像素，目标最高 4K")
        tier="4k" if max(w,h)>1920 or min(w,h)>1080 else "1080p"
        require(2<=s["frames"]<=(601 if tier=="4k" else 2401),"LTX 视频过长，请先截取")
        s["api_body"]=dict(resolution=tier)
    else:
        require(mode in ("t2v","i2v","flf2v","ref2v") and not s.get("negative_prompt"),
                "请使用文生、首尾帧或参考生成。H3 换人请用 Colab。")
        kind="video"
        seconds=round(s["seconds"])
        require(2<=seconds<=30,"Wan 3.0 视频时长为 2–30 秒")
        require(not any(a for _,a in s["videos"]),"绑定音轨请用 Colab")
        ratios={"16:9":16/9,"9:16":9/16,"1:1":1,"4:3":4/3,"3:4":3/4}
        aspect=s["width"]/s["height"]
        ratio=min(ratios,key=lambda k:abs(math.log(ratios[k]/aspect)))
        require(abs(math.log(ratios[ratio]/aspect))<.1,"Wan 3.0 支持 16:9、9:16、4:3、3:4 和方形")
        duration=sum(min(15,g.probe(v)[1]) for v,_ in s["videos"])
        require(duration+seconds<=30.01,"参考视频与生成视频合计最长 30 秒")
        prompt=re.sub(r"<(Picture|Video|Audio) (\d+)>",lambda m:("Image" if m[1]=="Picture" else m[1])+" "+m[2],s["prompt"])
        s["api_body"]=dict(prompt=prompt,seed=s["seed"],duration=seconds,resolution=data["cloud"].get("resolution","720P"),
                           ratio=ratio,prompt_extend=False,audio=not s.get("mute") and not s.get("soundtrack"))
        require(s["api_body"]["resolution"] in ("480P","720P","1080P"),"请检查 Wan 画质")
        s["seconds"]=seconds
        s["prompt"]=prompt
    s["api_kind"]=kind
    s["sampler"]=None
    s["steps"]=None
    return {"base":dict(repo=MODELS[kind],size=0)},{}


def review(s,r):
    body=s["api_body"]
    if s["api_kind"]=="video":
        r["format"]=body["resolution"]+" · "+body["ratio"]+" · "+str(body["duration"])+" s"
        r["photos"]=[Path(x).name for x in (s.get("first"),s.get("last"),*s.get("images",[])) if x]
        r["uploads"]=[]
        if s["videos"]:r["uploads"].append(f"参考视频 / Video × {len(s['videos'])} (≤15 s)")
        if s["sounds"]:r["uploads"].append(f"参考音轨 / Audio × {len(s['sounds'])} (≤15 s)")
    elif s["api_kind"]=="scale":r["format"]=body["resolution"]+" · LTX"
    else:r["format"]=body["size"]
    r.update(deepinfra=True,notes=["平台托管模型，工作台的 H3/MLX 权重、LoRA、步数和强度不适用 / Hosted model, no local weights, steps or strengths."])
    return r


def render(s,expected,dest):
    import colab_workbench as wb,image_models as im
    require(wb.stamp(s)==expected,"素材已变化，请重新确认")
    with tempfile.TemporaryDirectory(prefix=".api-",dir=dest) as scratch:
        tmp=Path(scratch)
        kind=s["api_kind"]
        packet=wb.Packet(s,tmp,expected)
        media=[]
        if kind=="scale":
            media.append(("video",packet.asset(s["source"],"source")))
        else:
            if kind=="image":prepared=im.prepare_mask(s,tmp)
            for key,label in (("first","first_frame"),("last","last_frame")):
                if s.get(key):media.append((label,packet.asset(s[key],"image")))
            for p in s.get("images",s.get("sources",[])):media.append(("reference_image",packet.asset(p,"image")))
            for movie,_ in s.get("videos",[]):
                require(g.probe(movie)[1]>=1,"参考视频至少一秒")
                media.append(("reference_video",packet.asset(movie,"video",360)))
            for path in s.get("sounds",[]):media.append(("reference_audio",packet.asset(path,"force",357)))
        for role,name in media:
            size=(tmp/name).stat().st_size
            limit={"video":10,"reference_video":98,"reference_audio":14}.get(role,19)
            require(size<=limit*1024**2,"DeepInfra 附件过大，请缩小素材或改用 Colab")
        require(wb.stamp(s)==expected,"素材已变化，请重新确认")
        (tmp/"api.json").write_text(json.dumps(dict(model=MODELS[kind],kind=kind,body=s["api_body"],
                                                   media=media,timeout=s["cloud"]["minutes"]*60)))
        g.run([cloud.BIN/"python","-IBu",CLIENT,"run",tmp])
        raw=tmp/"response.bin"
        if kind=="image":
            generated=tmp/"generated.png"
            g.ff("-protocol_whitelist","file,pipe","-i",raw,"-frames:v","1","-vf",
                 f"scale={s['width']}:{s['height']}:flags=lanczos,format=rgba",generated)
            im.composite_mask(generated,s,prepared).replace(dest/"image.png")
            return
        # Normalize a single returned stream. Never change playback speed.
        native=dest/"native.mp4"
        g.ff("-protocol_whitelist","file,pipe","-i",raw,"-map","0:v:0","-map","0:a:0?",
             "-c","copy",native)
        info,length,sound=g.probe(native)
        require(info and length>0 and abs(length-s["seconds"])<.2,"请检查 DeepInfra 返回的视频时长")
        if kind=="scale":
            size=s.get("relay_size")
            video_args=g.relay_video_args(size) if size and size!=[info["width"],info["height"]] else ["-c:v","copy"]
            g.ff("-i",native,"-i",s["source"],"-map","0:v:0","-map","1:a:0?",*video_args,
                 "-c:a","aac" if size else "copy",dest/"video.mp4")
        else:g.export(native,dest/"video.mp4",s["quality"],min(length,s["seconds"]),s.get("soundtrack"),mute=s["mute"],crf=s["crf"])
