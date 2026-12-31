"""Four linked still renders. Only publish a fully assembled sheet."""
import functools
import json
import math
import re
import subprocess
import tempfile
from pathlib import Path
import pipeline as g
from pipeline import require

# Portrait + three equal columns. Dimensions are native multiples of 32.
SIZES = {(1152, 864): 256, (1440, 1088): 320, (1728, 1280): 384}
VIEWS = ("正面特写", "正面全身", "左侧全身", "背面全身")
ROLES = ("identity","front","left","back","wardrobe")


def reference_roles(raw,count):
    if raw is None:return (["identity"]+["wardrobe"]*(count-1)) if count else []
    require(type(raw) is list and len(raw)==count and all(type(x) is str and x in ROLES for x in raw),
            "人物设定图参考视角设置无效")
    require(all(raw.count(r)<=1 for r in ROLES if r!="wardrobe"),
            "脸部、正面、左侧和背面各只能指定一张参考图")
    return list(raw)


@functools.lru_cache(maxsize=64)
def _source_counts(path, fingerprint):
    # No face identities, embeddings, source image pixels or prompt are
    # retained here. The native checker returns local geometry only.
    row=inspect(path,timeout=6)
    return len(row["faces"]),len(row["poses"])


def check_references(spec):
    refs=spec.get("sources",spec.get("images",[]))
    roles=reference_roles(spec.get("sheet_reference_roles"),len(refs))
    for i,path in enumerate(refs,1):
        p=Path(path)
        try:
            st=p.stat()
            faces,poses=_source_counts(str(p),(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns))
        except (OSError,ValueError,TypeError,KeyError):
            raise ValueError(f"参考图 {i} · 无法检查单个视角，请确认图片可用或重新裁切。") from None
        if faces>1 or poses>1:
            raise ValueError(f"参考图 {i} · 检测到多个视角或人物，请先使用「选择单个视角」裁切，再生成设定图。")
    return roles



def configure(spec, *, remote=False):
    require((spec["width"], spec["height"]) in SIZES, "请选择人物设定图尺寸")
    require(not spec.get("composite") and not spec.get("auto_mask") and spec.get("image_strength") is None,
            "人物设定图不能使用局部蒙版或底图重绘")
    require(len(spec.get("sources", spec.get("images", []))) <= 8, "人物设定图最多 8 张参考图")
    require(len(spec["prompt"]) <= 4200, "人物设定最多 4200 字")
    spec["character_sheet"] = True
    if "sheet_reference_roles" in spec:
        spec["sheet_reference_roles"]=reference_roles(spec["sheet_reference_roles"],len(spec.get("sources",spec.get("images",[]))))
    if spec["backend"] == "mlx":
        import image_models as im
        require(remote or im.EDIT_ENTRY.is_file(), "请先安装 Qwen-Image 2.1 指令编辑")
        require(spec["image_engine"] == ("edit" if spec["sources"] else "generate"),
                "请使用自动模式生成设定图")
    return spec


def portrait_text(text):
    # Omit lower-body clauses only for the headshot. Keep facial details and jewelry.
    lower = r"全身|身高|身材|腿|比例修长|裤|裙摆|裙子|袜|靴|鞋|高跟|脚|膝|腰带|站立|行走|walking|standing|full[- ](?:body|length)|\b(?:feet|shoes?|heels?|boots?|legs?|skirt|dress|stockings|tights|pants|jeans|trousers)\b"
    text = re.sub(r"披散至腰间|长至腰间|及腰", "自然垂落", text)
    text = re.sub(r"(?:短款|长款)?连衣裙", "衣领", text)
    parts = re.split(r"[，,。；;！!\n]|(?<=\.)\s+", text)
    return "，".join(p.strip() for p in parts if p.strip() and not re.search(lower, p, re.I))


def panel(spec, index, outputs, attempt=0, *, previous_reason="", duplicate_retry=False):
    width, height = spec["width"], spec["height"]
    column = SIZES[width, height]
    qwen = spec["backend"] == "mlx"
    key = "sources" if qwen else "images"
    supplied=spec[key]
    explicit="sheet_reference_roles" in spec
    roles=reference_roles(spec.get("sheet_reference_roles"),len(supplied))
    grouped={r:[p for p,v in zip(supplied,roles) if v==r] for r in ROLES}
    identity=(grouped["identity"] or grouped["front"] or supplied)[:1]
    single_retry=attempt>0 and (duplicate_retry or previous_reason=="画面有多个人物")
    studio = "只生成一张单人写实棚拍照片，中性浅灰无缝背景，柔和均匀的光线，无文字、拼图、并列视角、重复人物或参考图布局。"
    # The exported sheet column is much narrower than a normal portrait.
    # Generate on a 2x-width working canvas, then crop the complete person
    # using detected silhouette geometry. Never ask the model to squeeze
    # a full person into the final narrow strip.
    full = ("单人竖幅全身棚拍，镜头后退，人物约占画面高度的 75–80%，"
            "完整展示发顶、双臂、两只鞋和鞋底；头上和脚下各保留约 10–12% 浅灰留白，"
            "身体左右也留空；人物居中自然站立，双臂自然垂落。"
            "Full-length long shot, head and both shoes entirely inside the frame; generous empty studio space on all four sides. ")
    feedback = ""
    if index and attempt:
        if previous_reason in ("头顶或脚部贴边","人体轮廓贴边","人体轮廓过宽，无法安全裁入分栏","裁切后人物过小或脚部不完整"):
            feedback = ("上次构图未通过检查：必须进一步拉远相机，留足发顶、两只鞋和手臂外侧的空白，"
                        "不要沿用参考图原来的取景边界。 Camera farther back; no cropped hair, arms, heels or toes. ")
        elif previous_reason in ("人物过小或脚部不完整","无法确认脚踝位置","脚踝下方没有完整的脚部轮廓"):
            feedback = "上次脚部检查未通过。鞋与地面清楚分离，双脚完整可辨，保持正常人体比例，不要裁掉脚。 "
        elif previous_reason=="画面有多个人物":
            feedback = "只允许一个人、一张照片，不能复制人物或把参考图拼进画面。 "

    if index == 0:
        refs = identity
        anchor = "保持参考图中人物的面貌和发型，重新取景。" if refs else ""
        frame = ("正面脸部大特写，目光直视镜头。画面只包含完整的头部、颈部和肩膀，脸占画面宽度的三分之二。",
                 "Zoom in tightly on the face. Straight-on headshot from crown to collarbone, both eyes looking into camera. ",
                 "证件照式正脸近景，完整头顶到锁骨，双眼平视。面部占据画面中心大部分区域。")[attempt]
        prompt = anchor + frame + portrait_text(spec["prompt"]) + "。" + studio + "构图从发顶到肩部，仅展示服装领口。"
    elif index == 1:
        clothes=grouped["front"]+grouped["wardrobe"] if explicit else supplied
        if explicit and not clothes:clothes=identity  # ordinary single full-body photo may also contain the outfit
        refs=[str(outputs[0]),*clothes]
        role_hint="图一只参考面貌和发型。"
        if explicit and grouped["front"]:
            role_hint+="第二张是同一人物的正面构图参考（只参考人物，服装以本次要求为准）。"
            if grouped["wardrobe"]:role_hint+="其余图片只参考服饰。"
        elif clothes:role_hint+="沿用服饰参考的细节，服装以本次要求为准。"
        # If a multi-image edit duplicated the subject, a quality retry can
        # use a single designated front view or the validated portrait. Do
        # not drop separately supplied wardrobe references.
        if single_retry and not grouped["wardrobe"]:
            if explicit and grouped["front"]:
                refs=grouped["front"]
                role_hint="仅以此同一人物的正面参考图保持身份和比例，按要求修改服装。"
            else:
                refs=[str(outputs[0])]
                role_hint="仅以这一张已经检查的脸部参考保持人物身份，根据本次描述生成完整服装。"
        frame = ("将半身肖像扩展成正面全身照。", "Zoom out to a complete head-to-toe front view. ",
                 "拉远镜头，完整展示人物从发顶到双脚的正面穿搭。")[attempt]
        if explicit and grouped["front"]:
            # Keep each attempt's explicit re-framing instruction even
            # for a supplied front view; previously it replaced all 3.
            frame += "按正面参考图生成一张同一人物的正面全身照片，保持完整头脚和自然比例；不沿用原图的裁切边界。"
        prompt = (frame + role_hint + spec["prompt"] + "。" + studio + full + "脸、肩、胯和双脚正对镜头，双脚稍微分开。")
    else:
        # A single approved, clothed body is the sole rotation reference.
        refs = [str(outputs[1])]
        view_refs=grouped["left" if index==2 else "back"] if explicit and not single_retry else []
        refs+=view_refs
        side = ("将图中人物整体转身90度，改为严格的左侧全身照。鼻尖、胸口、膝盖和鞋尖全部指向画面左边，肩膀重叠，只看见一只眼睛。",
                "Rotate the entire person 90 degrees to face the LEFT edge. Strict left-facing profile, only one eye visible, shoulders aligned, both toes pointing left. ",
                "相机移到人物的正侧方，拍摄朝画面左侧站立的全身侧影。鼻尖朝左，头与躯干同向，鞋尖朝左。")
        back = ("将图中人物整体旋转180度，拍摄正背面全身照。人物完全背对相机，只能看到后脑勺、后背和鞋跟，脸部完全不可见。",
                "Turn the entire person around 180 degrees. Full rear view from behind, back of head and both heels visible. Face completely hidden. ",
                "相机移到人物正后方。只展示同一人的背影，从后脑到两只鞋跟，头和身体朝远离相机的方向，不回头。")
        hint="第一张已通过的正面照决定同一人物和新服装、鞋及配饰。"
        if view_refs:hint+="第二张只参考同一人物的对应朝向和姿势，不沿用第二张旧服饰或复制第二张中的构图。"
        prompt = (side if index == 2 else back)[attempt] + hint + "保持人物身份、背景和光线。" + studio + full
    result = dict(spec, width=2*column, height=height,
                  seed=(spec["seed"] + index + 4*attempt) % 2**31, prompt=feedback+prompt, **{key:refs})
    result.pop("character_sheet", None)
    result.pop("sheet_reference_roles",None)
    if qwen and refs:
        result.update(image_engine="edit", edit_strength=1, auto_mask="", use_kv_cache=spec.get("use_kv_cache",True),
                      use_step_cache=spec.get("use_step_cache",False),
                      reference_resolution=spec.get("reference_resolution",1024))
    return result


def inspect(path, *, timeout=30):
    g.check_stop()
    try:
        proc = subprocess.run([g.BIN.with_name("StargateSheetCheck"), path], env=g.CLEAN,
                              capture_output=True, timeout=timeout, check=True)
        info = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ValueError("无法启动人物视角检查，请检查 Stargate 安装") from exc
    g.check_stop()
    return info


def reject(info, index):
    """Reject uncertain orientation rather than treating any missing face as a back."""
    faces, mask = info["faces"], info["mask"]
    if len(faces) > 1 or len(info["poses"]) > 1:
        return "画面有多个人物"
    face = faces[0] if faces else None
    yaw = face.get("yaw") if face else None
    if index == 0:
        if info["split"]:
            return "特写出现横向拼接"
        if not face or face["width"] < .47 or face["height"] < .20:
            return "脸部过小或未检测到脸"
        if (abs(face["x"]-.5) > .12 or not .20 < face["y"] < .64 or
                face["width"] > .94 or mask["top"] < .002):
            return "特写偏移或头部被裁切"
        if yaw is None or abs(yaw) > .36:
            return "特写未正对镜头"
        return ""
    if not info["poses"]:
        return "无法确认全身姿势"
    edges = body_edges(info)
    if edges:
        return edges
    bottom = mask["bottom"]
    if bottom - mask["top"] < .68 or bottom < .83:
        return "人物过小或脚部不完整"
    return body_pose_reject(info,index)


def body_edges(info):
    """Fail closed on raw or final clipping, including arms/hair."""
    mask=info["mask"]
    if mask["top"] < .006 or mask["bottom"] > .994 or mask["footLeft"] < .01 or mask["footRight"] > .99:
        return "头顶或脚部贴边"
    # These four values come from the native segmentation's complete
    # foreground extent, not only the lowest fifth containing the shoes.
    # A missing/invalid geometry report must not permit a destructive crop.
    box=[mask.get(k) for k in ("bodyLeft","bodyTop","bodyRight","bodyBottom")]
    if any(not isinstance(v,(float,int)) or not math.isfinite(v) for v in box):
        return "无法确认完整人体轮廓"
    left,top,right,bottom=box
    if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
        return "无法确认完整人体轮廓"
    if left < .01 or right > .99 or top < .006 or bottom > .994:
        return "人体轮廓贴边"
    return ""


def body_pose_reject(info,index,*,x_scale=1.,y_scale=1.,y_offset=0.):
    """Exact existing pose tests, with raw joints projected into the planned crop.

    Raw feet still have to exist in their actual pixels. The second inspection
    checks the real cropped pixels independently, before the next GPU request.
    """
    mask=info["mask"]
    face=info["faces"][0] if info["faces"] else None
    yaw=face.get("yaw") if face else None
    pose=info["poses"][0]
    def point(k):
        p = pose.get(k)
        return p if p and p[2] >= .16 else None

    # In a true profile the far ankle can be completely occluded.
    ankles = [point(k) for k in ("la", "ra") if point(k)]
    if len(ankles) < (1 if index == 2 else 2):
        return "无法确认脚踝位置"
    for x, y, _ in ankles:
        band = int(x*32)
        radius=max(1,int(3/x_scale))
        floor = max(mask["soles"][max(0,band-radius):band+radius+1], default=0)
        if not (.66 < y*y_scale-y_offset < .97 and .015 < (floor-y)*y_scale < .17):
            return "脚踝下方没有完整的脚部轮廓"
    # Joint order flips between front and back. Profiles compress both spans.
    def span(a, b):
        return (point(a)[0]-point(b)[0])*x_scale if point(a) and point(b) else None
    shoulders, hips = span("ls","rs"), span("lh","rh")
    if index == 1:
        if yaw is None or abs(yaw) > .38 or shoulders is None or shoulders < .24 or hips is None or hips < .09:
            return "正面全身未正对镜头"
    elif index == 2:
        if ((shoulders is not None and abs(shoulders) > .22) or
                (hips is not None and abs(hips) > .16)):
            return "躯干没有完全侧转"
        if shoulders is None and hips is None:
            return "侧身角度不确定"
        nose = point("nose")
        ears = [point(k) for k in ("le","re") if point(k)]
        if yaw is not None:
            if yaw > -.95:
                return "未朝画面左侧"
        elif not nose or not ears or (max(p[0] for p in ears)-nose[0])*x_scale < .115:
            return "无法确认左侧脸"
    else:
        if face or shoulders is None or shoulders > -.24 or hips is None or hips > -.09:
            return "未完全背对镜头"
    return ""


def body_crop_plan(info,index,raw_size,target_size):
    """Return an aspect-preserving crop wholly inside the original canvas.

    Only original pixels are used; never invent borders, outpaint missing
    anatomy, stretch a body or compensate for actual clipped raw content.
    """
    if len(info["faces"])>1 or len(info["poses"])>1:
        return "画面有多个人物",None
    if not info["poses"]:
        return "无法确认全身姿势",None
    reason=body_edges(info)
    if reason:return reason,None
    rw,rh=raw_size
    tw,th=target_size
    mask=info["mask"]
    left,top,right,bottom=(mask["bodyLeft"]*rw,mask["bodyTop"]*rh,
                           mask["bodyRight"]*rw,mask["bodyBottom"]*rh)
    # Aim for a body occupying 86% of the final height and leave room on
    # each side. The gcd ratio ensures exact, non-distorting scaling.
    d=math.gcd(tw,th)
    ux,uy=tw//d,th//d
    n=math.ceil(max((bottom-top)/(.86*uy),(right-left)/(.92*ux)))
    max_n=min(rw//ux,rh//uy)
    n=min(n,max_n)
    # Avoid artificially enlarging a very distant or ambiguous subject.
    # At most 1.5x resize, and actual output still needs >=68% body height.
    n=max(n,math.ceil(d/1.5))
    if n>max_n:return "人物过小或脚部不完整",None
    cw,ch=n*ux,n*uy
    x=max(0,min(rw-cw,round((left+right-cw)/2)))
    y=max(0,min(rh-ch,round((top+bottom-ch)/2)))
    # Strictly retain the raw silhouette, including hair and hands, and
    # verify that the *uncropped* geometry meets the projected framing.
    if left-x<.01*cw or x+cw-right<.01*cw or top-y<.006*ch or y+ch-bottom<.006*ch:
        return "人体轮廓过宽，无法安全裁入分栏",None
    if (mask["bottom"]-mask["top"])*rh/ch<.68 or (mask["bottom"]*rh-y)/ch<.83:
        return "裁切后人物过小或脚部不完整",None
    reason=body_pose_reject(info,index,x_scale=rw/cw,y_scale=rh/ch,y_offset=y/ch)
    if reason:return reason,None
    return "",(cw,ch,x,y)


def body_crop(raw,path,width,height,index,geometry):
    target=SIZES[width,height]
    reason,rect=body_crop_plan(geometry,index,(2*target,height),(target,height))
    if reason:return reason
    w,h,x,y=rect
    g.ff("-i",raw,"-vf",f"crop={w}:{h}:{x}:{y}:exact=1,scale={target}:{height}:flags=lanczos,setsar=1",
         "-frames:v","1",path)
    return ""


def portrait_crop(raw, path, width, height):
    """Use the detected face to center a portrait without stretching its proportions."""
    info = inspect(raw)
    if info["split"] or len(info["faces"]) != 1:
        return "特写出现横向拼接" if info["split"] else "特写需要一张清晰正脸"
    face = info["faces"][0]
    if face["height"] < .14:
        return "脸部过小"
    # Crop at most 2x. Reserve space above the hair rather than centering the eyes.
    src_width = 2*SIZES[width, height]
    target = width-3*SIZES[width, height]
    scale = min(1., max(.5, face["width"]*src_width/(target*.65)))
    w,h = round(target*scale), round(height*scale)
    x = max(0, min(src_width-w, round(face["x"]*src_width-w*.5)))
    y = max(0, min(height-h, round(min(info["mask"]["top"]*height-.025*h, face["y"]*height-.36*h))))
    g.ff("-i",raw,"-vf",f"crop={w}:{h}:{x}:{y},scale={target}:{height}:flags=lanczos,setsar=1",
         "-frames:v","1",path)
    return ""


def render(spec, dest, render_one, *, check=None):
    width,height = spec["width"],spec["height"]
    def guard():
        g.check_stop()
        if check:check()
    with tempfile.TemporaryDirectory(prefix=".sheet-", dir=dest) as d:
        root, outputs = Path(d), []
        references=[]
        for i, view in enumerate(VIEWS):
            duplicate_failure=False
            for attempt in range(3):
                guard()
                work = root/f"{i}-{attempt}"
                work.mkdir()
                suffix = f" · 重试 {attempt}/2 · {reason}" if attempt else ""
                g.say(f"STAGE 人物设定图 {i+1}/4 · {view}{suffix}")
                piece = panel(spec, i, references, attempt,previous_reason=reason if attempt else "",duplicate_retry=duplicate_failure)
                g.say(f"SHEET {i+1}/4 · seed {piece['seed']}")
                render_one(piece, work)
                guard()
                raw = work/"image.png"
                info = g.probe(raw)[0]
                require((info.get("width"), info.get("height")) == (piece["width"], piece["height"]),
                        "设定图分栏尺寸不符 · "+view)
                g.say("STAGE 检查人物视角 · "+view)
                path = work/("body.png" if i else "portrait.png")
                if i:
                    geometry=inspect(raw)
                    reason=body_crop(raw,path,width,height,i,geometry)
                    # Safe diagnostic only: no paths, private pixels or prompt.
                    mask=geometry.get("mask",{})
                    margins=" ".join(f"{k}={v:.3f}" for k,v in
                        ((k,mask.get(k)) for k in ("bodyLeft","bodyTop","bodyRight","bodyBottom"))
                        if isinstance(v,(float,int)))
                    g.say(f"CHECK 原始全身 {i+1}/4 · {piece['width']}x{piece['height']} · faces={len(geometry['faces'])} poses={len(geometry['poses'])} · {margins}")
                else:
                    reason=portrait_crop(raw,path,width,height)
                if not reason:
                    geometry=inspect(path)
                    reason=reject(geometry,i)
                    image=g.probe(path)[0]
                    require((image.get("width"),image.get("height"))==(SIZES[width,height] if i else width-3*SIZES[width,height],height),"设定图裁切尺寸不符")
                    g.say(f"CHECK 人物视角 {i+1}/4 · faces={len(geometry['faces'])} poses={len(geometry['poses'])}")
                guard()
                if not reason:
                    outputs.append(path)
                    # Preserve the accepted working aspect for image-to-image rotation.
                    # Both raw and final body pixels have independently passed.
                    references.append(raw if i else path)
                    g.say("SHEET 通过 · "+view)
                    break
                duplicate_failure=duplicate_failure or reason=="画面有多个人物"
                g.say("SHEET 未通过 · "+view+" · "+reason)
            else:
                raise ValueError(view+" · "+reason+" · 已重试 2 次，未合成设定图")
        guard()
        g.say("STAGE 合成人物设定图")
        sheet = root/"sheet.png"
        g.ff(*[arg for path in outputs for arg in ("-i",path)],
             "-filter_complex","[0:v][1:v][2:v][3:v]hstack=inputs=4,format=rgb24",
             "-frames:v","1",sheet)
        image = g.probe(sheet)[0]
        require((image.get("width"),image.get("height")) == (width,height), "设定图尺寸不符")
        guard()
        sheet.replace(dest/"image.png")
        g.say("PROGRESS 人物设定图 4/4")
        g.say("RESULT "+str(dest/"image.png"))
