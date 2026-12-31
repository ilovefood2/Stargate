"""Private job settings for the optional MPS guidance and Metal latent passes."""
from pathlib import Path
import math
import pipeline as g
from pipeline import require
import model_paths as mp
from materials import content_type

def configure(p,s,cfg,media,*,remote=False):
    scale=float(p.get("cfg",1))
    negative=p.get("negative_prompt","")
    require(math.isfinite(scale) and 1<=scale<=6 and isinstance(negative,str) and len(negative)<=4000,
            "CFG 范围为 1–6，负面提示词上限 4000 字")
    require(not negative.strip() or scale>1,"视频负面提示词需要 CFG 大于 1")
    hints=p.get("guides",[])
    require(isinstance(hints,list) and len(hints)<=9,"最多 9 个指定帧")
    guide=p.get("guidance_mode","")
    mount=p.get("lora_mount","")
    slg=p.get("slg")
    require(guide in ("","zero_star","tcfg","norm","apg") and (not guide or scale>1),"替代引导需要 CFG 大于 1")
    require(mount in ("","merge","bypass") and (not mount or s.get("lora")),"请先选择主 LoRA")
    if mount=="merge":
        require(str(s.get("model","")).lower().endswith(".safetensors"),"融合需要 safetensors 模型")
    if guide or slg is not None or mount:
        require(not remote,"扩展引导和手动挂载仅限本机 MPS")
    if guide:s["guidance_mode"]=guide
    if mount:s["lora_mount"]=mount
    if slg is not None:
        reason="请检查 SLG 层号、强度和起止区间"
        require(isinstance(slg,dict),reason)
        layers=slg.get("layers")
        require(isinstance(layers,list) and 1<=len(layers)<=49 and all(type(x) is int and 0<=x<50 for x in layers)
                and len(set(layers))==len(layers),reason)
        start,end,strength=[slg.get(k) for k in ("start","end","strength")]
        require(all(type(x) in (int,float) for x in (start,end,strength)) and
                0<=start<end<=1 and 0<strength<=5,reason)
        s["slg"]=dict(layers=layers,start=start,end=end,strength=strength)
    if not (guide or mount or slg or scale!=1 or hints or p.get("control") or p.get("dials")):return False
    require(not s.get("swap") and not s.get("pika") and not s.get("flash") and not p.get("finish_op"),
            "额外引导需要普通 H3 模型，请取消 Pika、换人或续写")
    if p.get("dials"):
        s["dials"]=dial_plan(p["dials"],cfg)
    if scale!=1:s.update(cfg=scale,negative_prompt=negative)
    for item in hints:
        require(isinstance(item,dict) and type(item.get("frame")) is int and
                0<=item["frame"]<round(s["seconds"]*24),"指定帧超出了成片范围")
        frame=item["frame"]
        require(not (frame==0 and s.get("first")) and not (frame==s["frames"]-1 and s.get("last")) and
                all(x["frame"]!=frame for x in s.get("guides",[])),"指定帧与已有关键帧重复")
        path=media(item["path"])
        require(content_type(Path(path).name).startswith("image/"),"指定帧请使用图片")
        s.setdefault("guides",[]).append(dict(frame=frame,path=path))
    if p.get("control"):
        require(s["mode"] in ("t2v","i2v","flf2v"),"ControlNet 仅支持 FL2VA")
        ctrl=p["control"]
        require(isinstance(ctrl,dict) and ctrl.get("mode") in ("hint","mask","both"),"无效控制类型")
        model=mp.path(cfg,"control")
        if not remote or "control" in cfg:mp.inspect("control",model)
        weight=float(ctrl["strength"])
        start,end=float(ctrl["start"]),float(ctrl["end"])
        require(0<weight<=3 and 0<=start<end<=1, "请检查控制强度与生效区间")
        edges=ctrl.get("edges",False)
        require(type(edges) is bool and not (edges and ctrl["mode"]=="mask"), "边缘提取需要控制图或视频")
        control=dict(model=str(model),strength=weight,start=start,end=end,edges=edges)
        for key in (["hint"] if ctrl["mode"]=="hint" else ["mask","source"] if ctrl["mode"]=="mask" else ["mask","source","hint"]):
            path=media(ctrl.get(key))
            require(content_type(Path(path).name).startswith(("video/","image/")), "需要控制图、视频或对应蒙版")
            control[key]=path
        s["control"]=control
    # Independent target-frame guides go through Metal. Keep the remote
    # request contract, CFG family, control and Dial workflows unchanged.
    return bool(remote or guide or mount or slg or scale!=1 or p.get("control") or p.get("dials"))

def reuse(p,s,*,remote=False):
    if not p.get("reuse"):return
    require(p["reuse"] in ("denoise","core"),"未知的采样复用方式")
    compatible=(s["backend"]=="metal" and s["sampler"]=="euler" and s["steps"]>=10 and
                not any(s.get(key) for key in ("swap","flash","finish_op","refine","pika")))
    if remote and not compatible:return
    require(compatible,"偏好设置中的采样复用仅支持普通 Metal Euler，至少 10 步，关闭二采与后期")
    s["reuse"]=p["reuse"]


def refine(p,s,cfg,*,remote=False):
    if not p.get("refine"):return
    require(s["backend"]=="metal" and not s.get("swap") and not s.get("finish_op") and
            not s.get("flash") and not s.get("lora") and not s.get("extra_loras") and s["sampler"]=="euler",
            "潜空间二采需使用原生 Euler 并关闭 LoRA")
    ratio=float(p["refine"]["ratio"])
    amount=float(p["refine"]["strength"])
    require(ratio in (1.25,1.5,2) and .05<=amount<=.7,"二采倍率或强度无效")
    width,height=[round(s[k]*ratio/32)*32 for k in ("width","height")]
    require(width*height<=1344*768 and max(width,height)<=2048, "二采后超出 Metal 画布限制，请降低首轮尺寸")
    path=mp.path(cfg,"latent2x")
    if not remote or "latent2x" in cfg:mp.inspect("latent2x",path)
    s["refine"]=dict(width=width,height=height,strength=amount,weights=str(path))

def second_pass(s,model,dest,tmp,env):
    plan=s["refine"]
    weights=tmp/"latent-resizer"
    weights.mkdir()
    (weights/"model.safetensors").symlink_to(Path(plan["weights"]).resolve(strict=True))
    target=tmp/"resized.h3lt"
    g.say("STAGE 放大潜空间并保留声音")
    g.run([g.BIN.with_name("StargateMedia"),"upscale",weights,tmp/"first.h3lt",target,
           str(plan["width"]),str(plan["height"]),g.BIN.parent.parent/"Resources"])
    env.pop("STARGATE_RENDER_SAVE_LATENT")
    env.update(STARGATE_RENDER_INITIAL=str(target),STARGATE_RENDER_WIDTH=str(plan["width"]),
               STARGATE_RENDER_HEIGHT=str(plan["height"]),STARGATE_RENDER_STEPS="4",
               STARGATE_RENDER_REFINE=str(plan["strength"]))
    g.say(f"STAGE 二次采样 · {plan['width']} × {plan['height']}")
    g.run([g.BIN,"render",model,dest/"native.mp4",s["prompt"],*s["images"]],env)


def dial_plan(raw,cfg):
    reason="Dial 必须来自模型目录，最多 8 个，强度为 -5 到 5"
    require(isinstance(raw,list) and 0<len(raw)<=8,reason)
    choices=mp.dial_options(cfg)
    seen=set()
    selection=[]
    for item in raw:
        require(isinstance(item,dict) and set(item)<={"id","strength","hold"},reason)
        key=item.get("id")
        weight=item.get("strength",1)
        hold=item.get("hold",False)
        require(isinstance(key,str) and key in choices and key not in seen and
                type(weight) in (int,float) and -5<=weight<=5 and type(hold) is bool,reason)
        seen.add(key)
        selection.append(dict(choices[key],strength=weight,hold=hold))
    return selection


def _off_basis(vector,basis):
    # Orthogonalize twice. Avoid large rounding errors for nearly parallel directions.
    for _ in range(2):
        for unit in basis:
            amount=math.fsum(a*b for a,b in zip(vector,unit))
            vector=[a-amount*b for a,b in zip(vector,unit)]
    return vector


def dial_shifts(selection):
    """Keep pre- and post-refiner coordinates independent. Hold protects a direction
    from the other, unlocked sliders, even at zero strength.
    """
    by_mode={"pre":[],"post":[]}
    for item in selection:
        mode,vec=mp.dial_vector(Path(item["path"]))
        require(mode==item["mode"],"Dial 文件已变化，请重新扫描")
        by_mode[mode].append((vec,item["strength"],item["hold"]))
    for mode,entries in by_mode.items():
        if not entries:continue
        basis=[]
        for vec,_,hold in entries:
            if hold:
                v=_off_basis(vec,basis)
                length=math.hypot(*v)
                if length>math.hypot(*vec)*1e-8:
                    basis.append([x/length for x in v])
        total=[0.0]*5376
        for vec,weight,hold in entries:
            v=vec if hold else _off_basis(vec,basis)
            total=[x+weight*y for x,y in zip(total,v)]
        require(all(math.isfinite(x) and abs(x)<65504 for x in total),"Dial 超出范围，请降低强度")
        yield mode,total


def with_dials(model,selection,torch,run):
    """Apply a per-token offset for this sampling call. Never mutate checkpoint weights."""
    from contextlib import ExitStack
    layers={"pre":"condition_proj","post":"token_refiner"}
    targets=model.model.diffusion_model
    used=set()
    with ExitStack() as stack:
        for mode,values in dial_shifts(selection):
            module=getattr(targets,layers[mode],None)
            require(module is not None,"此模型不支持 H3 Dial")
            vector=torch.tensor(values,dtype=torch.float32,device="cpu")
            def steer(layer,inputs,output,kind=mode,shift=vector):
                require(output.shape[-1]==5376,"此模型不支持 H3 Dial")
                used.add(kind)
                return output+shift.to(output)
            stack.callback(module.register_forward_hook(steer).remove)
        result=run()
        require(used=={item["mode"] for item in selection},"Dial 未生效，请检查模型和推理环境")
        return result
