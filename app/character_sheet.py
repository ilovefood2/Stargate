"""Four linked still renders. Only publish a fully assembled sheet."""
import json
import re
import subprocess
import tempfile
from pathlib import Path
import pipeline as g
from pipeline import require

# Portrait + three equal columns. Dimensions are native multiples of 32.
SIZES = {(1152, 864): 256, (1440, 1088): 320, (1728, 1280): 384}
VIEWS = ("正面特写", "正面全身", "左侧全身", "背面全身")


def configure(spec, *, remote=False):
    require((spec["width"], spec["height"]) in SIZES, "请选择人物设定图尺寸")
    require(not spec.get("composite") and not spec.get("auto_mask") and spec.get("image_strength") is None,
            "人物设定图不能使用局部蒙版或底图重绘")
    require(len(spec.get("sources", spec.get("images", []))) <= 8, "人物设定图最多 8 张参考图")
    require(len(spec["prompt"]) <= 4200, "人物设定最多 4200 字")
    spec["character_sheet"] = True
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


def panel(spec, index, outputs, attempt=0):
    width, height = spec["width"], spec["height"]
    column = SIZES[width, height]
    qwen = spec["backend"] == "mlx"
    key = "sources" if qwen else "images"
    studio = "单人写实棚拍，中性浅灰无缝背景，柔和均匀的光线，无文字或拼图。"
    full = "竖构图，从头顶到两只鞋的鞋底完整入镜，头顶和脚下各留一小段灰色空白，人物居中自然站立，双臂自然垂落。"
    if index == 0:
        refs = spec[key][:1]
        anchor = "保持参考图中人物的面貌和发型，重新取景。" if refs else ""
        frame = ("正面脸部大特写，目光直视镜头。画面只包含完整的头部、颈部和肩膀，脸占画面宽度的三分之二。",
                 "Zoom in tightly on the face. Straight-on headshot from crown to collarbone, both eyes looking into camera. ",
                 "证件照式正脸近景，完整头顶到锁骨，双眼平视。面部占据画面中心大部分区域。")[attempt]
        prompt = anchor + frame + portrait_text(spec["prompt"]) + "。" + studio + "构图从发顶到肩部，仅展示服装领口。"
    elif index == 1:
        refs = [str(outputs[0]), *spec[key]]
        frame = ("将半身肖像扩展成正面全身照。", "Zoom out to a complete head-to-toe front view. ",
                 "拉远镜头，完整展示人物从发顶到双脚的正面穿搭。")[attempt]
        prompt = (frame + "图一只参考面貌和发型。" + ("沿用其余参考图的服饰。" if spec[key] else "")
                  + spec["prompt"] + "。" + studio + full + "脸、肩、胯和双脚正对镜头，双脚稍微分开。")
    else:
        # A single approved, clothed body is the sole rotation reference.
        refs = [str(outputs[1])]
        side = ("将图中人物整体转身90度，改为严格的左侧全身照。鼻尖、胸口、膝盖和鞋尖全部指向画面左边，肩膀重叠，只看见一只眼睛。",
                "Rotate the entire person 90 degrees to face the LEFT edge. Strict left-facing profile, only one eye visible, shoulders aligned, both toes pointing left. ",
                "相机移到人物的正侧方，拍摄朝画面左侧站立的全身侧影。鼻尖朝左，头与躯干同向，鞋尖朝左。")
        back = ("将图中人物整体旋转180度，拍摄正背面全身照。人物完全背对相机，只能看到后脑勺、后背和鞋跟，脸部完全不可见。",
                "Turn the entire person around 180 degrees. Full rear view from behind, back of head and both heels visible. Face completely hidden. ",
                "相机移到人物正后方。只展示同一人的背影，从后脑到两只鞋跟，头和身体朝远离相机的方向，不回头。")
        prompt = (side if index == 2 else back)[attempt] + "保持同一个人、发型、服装、鞋和配饰，保持原图背景和光线。" + full
    result = dict(spec, width=column if index else 2*column, height=height,
                  seed=(spec["seed"] + index + 4*attempt) % 2**31, prompt=prompt, **{key:refs})
    result.pop("character_sheet", None)
    if qwen and refs:
        result.update(image_engine="edit", edit_strength=1, auto_mask="", use_kv_cache=spec.get("use_kv_cache",True),
                      use_step_cache=spec.get("use_step_cache",False),
                      reference_resolution=spec.get("reference_resolution",1024))
    return result


def inspect(path):
    g.check_stop()
    try:
        proc = subprocess.run([g.BIN.with_name("StargateSheetCheck"), path], env=g.CLEAN,
                              capture_output=True, timeout=30, check=True)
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
    pose = info["poses"][0]
    def point(k):
        p = pose.get(k)
        return p if p and p[2] >= .16 else None

    bottom = mask["bottom"]
    if mask["top"] < .006 or bottom > .994 or mask["footLeft"] < .01 or mask["footRight"] > .99:
        return "头顶或脚部贴边"
    if bottom - mask["top"] < .68 or bottom < .83:
        return "人物过小或脚部不完整"
    # In a true profile the far ankle can be completely occluded.
    ankles = [point(k) for k in ("la", "ra") if point(k)]
    if len(ankles) < (1 if index == 2 else 2):
        return "无法确认脚踝位置"
    for x, y, _ in ankles:
        band = int(x*32)
        floor = max(mask["soles"][max(0,band-3):band+4], default=0)
        if not (.66 < y < .97 and .015 < floor-y < .17):
            return "脚踝下方没有完整的脚部轮廓"
    # Joint order flips between front and back. Profiles compress both spans.
    def span(a, b):
        return point(a)[0]-point(b)[0] if point(a) and point(b) else None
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
        elif not nose or not ears or max(p[0] for p in ears)-nose[0] < .115:
            return "无法确认左侧脸"
    else:
        if face or shoulders is None or shoulders > -.24 or hips is None or hips > -.09:
            return "未完全背对镜头"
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
        for i, view in enumerate(VIEWS):
            for attempt in range(3):
                guard()
                work = root/f"{i}-{attempt}"
                work.mkdir()
                suffix = f" · 重试 {attempt}/2 · {reason}" if attempt else ""
                g.say(f"STAGE 人物设定图 {i+1}/4 · {view}{suffix}")
                piece = panel(spec, i, outputs, attempt)
                g.say(f"SHEET {i+1}/4 · seed {piece['seed']}")
                render_one(piece, work)
                guard()
                raw = work/"image.png"
                info = g.probe(raw)[0]
                require((info.get("width"), info.get("height")) == (piece["width"], piece["height"]),
                        "设定图分栏尺寸不符 · "+view)
                g.say("STAGE 检查人物视角 · "+view)
                path = raw if i else work/"portrait.png"
                reason = "" if i else portrait_crop(raw,path,width,height)
                if not reason:
                    reason = reject(inspect(path),i)
                guard()
                if not reason:
                    outputs.append(path)
                    g.say("SHEET 通过 · "+view)
                    break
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
