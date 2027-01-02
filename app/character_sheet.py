"""Four linked still renders. Only publish a fully assembled sheet."""
import functools
import json
import math
import re
import statistics
import subprocess
import tempfile
from pathlib import Path
import pipeline as g
from pipeline import require

# Portrait + three equal body columns; the optional wide sheet has four
# equal columns for wings, broad outfits or props. All are native multiples of 32.
WIDE_SIZE=(2048,864)
EXTRA_WIDE_SIZE=(2048,640)
SIZES = {(1152, 864): 256, (1440, 1088): 320, (1728, 1280): 384, WIDE_SIZE:512, EXTRA_WIDE_SIZE:512}
WIDE_CUE=re.compile(r"翅膀|羽翼|翼展|宽裙摆|大裙摆|长道具|\b(?:wings?|winged (?:character|angel|creature|person)|wingspan|broad skirt|wide costume)\b",re.I)

def broad_subject(text):
    text=re.sub(r"(?:没有|无|不要|去掉|移除)\s*(?:翅膀|羽翼)|\b(?:no|without|remove)\s+(?:the\s+)?wings?\b","",text,flags=re.I)
    return bool(WIDE_CUE.search(text))
FRAMING_REASONS={"人体轮廓过宽，无法安全裁入分栏","裁切后人物过小或脚部不完整","人物过小或脚部不完整","完整画面在当前分栏下人物过小或脚部不完整"}

def aspect_scale(target):
    # Keep the old physical orientation thresholds for the normal columns.
    # A wider export changes normalized x distances, not body anatomy.
    return (target[0]/target[1])/(256/864) if target in ((512,864),(512,640)) else 1.

def wide_options(requested):
    ratio=SIZES[requested]/requested[1]
    return [size for size in (WIDE_SIZE,EXTRA_WIDE_SIZE) if SIZES[size]/size[1]>ratio]

def working_width(width,height,index):
    # A whole-frame fit must retain >=68% person height. A huge width
    # surplus (e.g. 768 -> 512) would make that impossible in explicit
    # wide mode. Use a small safe framing reserve, exact multiples of 32.
    # Keep all three conventional layouts' raw working sizes unchanged.
    if (width,height)==EXTRA_WIDE_SIZE:return 544 if index else 512
    return (544 if index else 640) if (width,height)==WIDE_SIZE else 2*SIZES[width,height]
VIEWS = ("正面特写", "正面全身", "左侧全身", "背面全身")
ROLES = ("identity","front","left","back","wardrobe")
CLOUD_ENGINES = ("auto","generate","edit","h3")
CLOUD_MESSAGE = "云端设定图需要原版 Qwen-Image 2.1 或 MiniMax H3 Image、固定 SSH 标准 CUDA、模型缓存及至少 10 分钟总时限"

def cloud_config(params, config):
    require(params.get("mode")=="image" and isinstance(config,dict) and config.get("provider") in ("hyperstack","deepinfra_ssh")
            and "tela" not in config and config.get("cache") is True
            and type(config.get("minutes")) is int and config["minutes"]>=10
            and params.get("image_engine","auto") in CLOUD_ENGINES,CLOUD_MESSAGE)
    if params.get("image_engine")=="h3":
        from video_models import license_scope
        return license_scope(params,"h3image",True)
    return None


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
    require(type(spec.get("sheet_auto_fit",False)) is bool,"自动适配设定图选项无效")
    spec["sheet_auto_fit"]=spec.get("sheet_auto_fit",False)
    if "sheet_reference_roles" in spec:
        spec["sheet_reference_roles"]=reference_roles(spec["sheet_reference_roles"],len(spec.get("sources",spec.get("images",[]))))
    if spec["backend"] == "mlx":
        import image_models as im
        require(remote or im.EDIT_ENTRY.is_file(), "请先安装 Qwen-Image 2.1 指令编辑")
        require(spec["image_engine"] == ("edit" if spec["sources"] else "generate"),
                "请使用自动模式生成设定图")
    return spec


# Character-sheet users often paste an entire turnaround-sheet prompt. The
# model receives one view at a time, so repeating those layout directives in
# each subrequest actively asks it to reproduce the multi-panel composition.
# Remove recognizable layout syntax, not the source prompt or outfit/identity.
_EN_LAYOUT=re.compile(r"\b(?:(?:three|four|multi|[34])[- ]views?\s+)?(?:character(?: design)?\s+)?(?:"
                      r"turnaround(?:\s+sheet)?|(?:character|model|design|reference)\s+(?:reference\s+)?sheet|"
                      r"(?:three|four|multi|[34])[- ](?:views?|panels?)(?:\s+(?:sheet|layout|composition|grid))?|"
                      r"(?:side[- ]by[- ]side|multi[- ]panel)\s+(?:views?|layout|composition)|collage|triptych|diptych)"
                      r"(?:\s+(?:layout|format|arrangement|composition|grid))?\b",re.I)
_ZH_LAYOUT=re.compile(r"(?:角色|人物)(?:三|四|多)?视?设定图|(?:角色|人物)?(?:三|四|多|[34])(?:个|种)?视(?:图|角)(?:排版|布局|设定图)?|"
                      r"多栏(?:拼图|排版|布局)|(?:并排|并列|左右排列)(?:的)?(?:多视角|视图|排版|布局|构图)|拼图")
_EN_VIEW=r"(?:front|(?:(?:left|right)\s+)?(?:side|profile)|back|rear|headshot|close[- ]?up)(?:\s+views?)?"
_EN_SEQUENCE=re.compile(r"\b(?:(?:across|in|for|between|from|including|showing|show|with|of)\s+(?:(?:all|the|both)\s+)*)?"
                        +_EN_VIEW+r"(?:(?:\s*[,/、&+]\s*(?:and\s+)?|\s+and\s+)"+_EN_VIEW+r"){1,}\b",re.I)
_ZH_VIEW=r"(?:正面|前面|左侧(?:面)?|右侧(?:面)?|侧面|背面|后面|脸部特写)(?:全身|视图|照)?"
_ZH_SEQUENCE=re.compile(r"(?:(?:包括|展示|呈现|分别为|按|从)\s*)?"+_ZH_VIEW+
                        r"(?:(?:\s*[、，,/＋+]\s*|\s*(?:和|及|以及|与)\s*)"+_ZH_VIEW+r"){1,}")
_SINGLE_VIEW_EN=re.compile(r"\b(?:front|(?:(?:left|right)\s+)?side|back|rear)\s+(?:full[- ]body\s+)?views?\b",re.I)
_SINGLE_VIEW_ZH=re.compile(r"(?:正面|前面|左侧(?:面)?|右侧(?:面)?|侧面|背面|后面)(?:全身)?(?:视图|照)")
_META_PREFIX=re.compile(r"^\s*(?:(?:please|keep|use|create|generate|make|design|produce|show|maintain|preserve|match|recreate|"
                        r"render|replicate|draw|the|a|an|exact|exactly|same|original|existing|new|one|as|in)\s+)*$",re.I)


def single_view_description(text):
    """Produce appearance text without known multi-view layout instructions.

    Only recognized directives and explicit view sequences are removed; no
    generative rewrite or loss of the stored original. View-specific garment
    details such as 'front and back pockets' are not layout instructions.
    """
    # Leave an ordinary appearance description byte-for-byte unchanged.
    if not (_EN_LAYOUT.search(text) or _ZH_LAYOUT.search(text) or
            _SINGLE_VIEW_EN.search(text) or _SINGLE_VIEW_ZH.search(text) or
            any(re.search(r"\b(?:views?|headshot|profile|close[- ]?up)\b",m.group(),re.I) for m in _EN_SEQUENCE.finditer(text)) or
            any(re.search(r"视图|全身|特写|照",m.group()) or len(re.findall(_ZH_VIEW,m.group()))>=3 for m in _ZH_SEQUENCE.finditer(text))):
        return text.strip()
    result=[]
    for clause in re.split(r"[。；;！？!\n]+|(?<=\.)\s+",text):
        original=clause.strip()
        if not original:continue
        en=_EN_LAYOUT.search(original)
        zh=_ZH_LAYOUT.search(original)
        explicit=bool(en or zh)
        value=original
        if en:
            if _META_PREFIX.fullmatch(value[:en.start()]+(" " if en.start() else "")):
                value=value[en.end():]
                value=re.sub(r"^\s*(?:of|for|featuring|depicting|showing)\b\s*","",value,flags=re.I)
            value=_EN_LAYOUT.sub("",value)
        if zh:
            value=_ZH_LAYOUT.sub("",value)
            value=re.sub(r"^\s*(?:请|生成|绘制|制作|创建|保持|沿用|使用|按照|同样|相同|原有|的)+(?=\s*[:：，,、]|$)","",value)
        value=_EN_SEQUENCE.sub(lambda m:"" if explicit or re.search(r"\b(?:views?|headshot|profile|close[- ]?up)\b",m.group(),re.I)
                               else m.group(),value)
        value=_ZH_SEQUENCE.sub(lambda m:"" if explicit or re.search(r"视图|全身|特写|照",m.group()) or
                               len(re.findall(_ZH_VIEW,m.group()))>=3 else m.group(),value)
        value=_SINGLE_VIEW_EN.sub("",value)
        value=_SINGLE_VIEW_ZH.sub("",value)
        # Preserve any actual subject/background details after a layout list;
        # trim only punctuation and an orphaned layout connector.
        value=re.sub(r"^(?:\s*[:：,，、/\-–—.])+\s*","",value)
        value=re.sub(r"\s*(?:[:：,，、/]+\s*)+([.])?$",lambda m:m.group(1) or "",value)
        value=re.sub(r"\s+([,.。])",r"\1",value.strip()).rstrip(".。")
        if value and not _META_PREFIX.fullmatch(value+" ") and not re.fullmatch(r"(?:的|和|及|与|相同|一致|同一|以及|分别|视图|布局|排版|构图|请|生成|制作)[。.]?",value):
            result.append(value)
    return ("。" if re.search(r"[\u4e00-\u9fff]",text) else ". ").join(result)


def portrait_text(text):
    # Omit lower-body clauses only for the headshot. Keep facial details and jewelry.
    lower = r"全身|身高|身材|腿|比例修长|裤|裙摆|裙子|袜|靴|鞋|高跟|脚|膝|腰带|站立|行走|walking|standing|full[- ](?:body|length)|\b(?:feet|shoes?|heels?|boots?|legs?|skirt|dress|stockings|tights|pants|jeans|trousers)\b"
    text = re.sub(r"披散至腰间|长至腰间|及腰", "自然垂落", text)
    text = re.sub(r"(?:短款|长款)?连衣裙", "衣领", text)
    parts = re.split(r"[，,。；;！!\n]|(?<=\.)\s+", text)
    return "，".join(p.strip() for p in parts if p.strip() and not re.search(lower, p, re.I))


def wardrobe_edit(text):
    """Once dressed, rotate the approved subject without replaying a garment edit."""
    garment=r"\b(?:dress|armor|armour|outfit|clothes|clothing|costume|garments?|jacket|shirt|coat|skirt|uniform|pauldrons?|boots?|shoes)\b|衣|服装|裙|甲|靴|鞋|换装"
    action=r"\b(?:remove|replace|change|swap|switch|redress|strip|dress up)\b|脱掉|移除|去掉|换成|更换|改穿|换装|替换"
    return any(re.search(action,c,re.I) and re.search(garment,c,re.I)
               for c in re.split(r"[。；;！？!\n]+|(?<=\.)\s+",text))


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
    subject=single_view_description(spec["prompt"])
    studio = ("本次输出唯一一个主体、唯一一张写实棚拍照片，一人独立站在中性浅灰无缝背景前，"
              "光线柔和均匀，纯照片画面。 Exactly one person, one photograph, one camera angle. ")

    # The exported sheet column is much narrower than a normal portrait.
    # Generate on a 2x-width working canvas, then crop the complete person
    # using detected silhouette geometry. Never ask the model to squeeze
    # a full person into the final narrow strip.
    full = ("单人竖幅全身棚拍，镜头后退，人物约占画面高度的 75–80%，"
            "完整展示发顶、双臂、双脚和脚底；头上和脚下各保留约 10–12% 浅灰留白，"
            "身体左右也留空；人物居中自然站立，双臂自然垂落。"
            "Full-length long shot, head and both feet entirely inside the frame; generous empty studio space on all four sides. ")
    feedback = ""
    if index and (attempt or previous_reason):
        if previous_reason in ("头顶或脚部贴边","人体轮廓贴边","人体轮廓过宽，无法安全裁入分栏","裁切后人物过小或脚部不完整"):
            feedback = ("上次构图未通过检查：必须进一步拉远相机，留足发顶、双脚和手臂外侧的空白，"
                        "不要沿用参考图原来的取景边界。 Camera farther back; no cropped hair, arms, heels or toes. ")
        elif previous_reason in ("人物过小或脚部不完整","完整画面在当前分栏下人物过小或脚部不完整","无法确认脚踝位置","脚踝下方没有完整的脚部轮廓"):
            feedback = "上次人物大小或脚部检查未通过。人物完整占画面约 80–85% 高度，双脚与地面清楚分离，保留完整头脚和两侧空白，不要过度拉远。 "
            if index==3:feedback+="背面站姿，双脚稍分开，脚跟、脚踝和地面清楚；翅膀与长衣不遮挡下肢。保留同一人物所有外观特征。 "
        elif previous_reason in ("无法确认全身姿势","未完全背对镜头") and index==3:
            feedback = ("上次未能确认完整背面姿态。保持同一人的原服装、翼形、配饰与身份，"
                        "双翼朝两侧自然展开，不要遮住肩、背、腰、双腿和脚跟；双脚稍分开、清楚着地，"
                        "人物完全背对相机，不回头，镜头平视，完整发顶与脚跟。 "
                        "Full rear view, visible shoulders, hips, separated legs and both heels; wings do not obscure the body.")
        elif previous_reason=="画面有多个人物":
            feedback = "本次重新拍摄一人、一张独立照片、一种相机角度；人物是唯一且居中的主体。 Exactly one person in one photograph. "

    if index == 0:
        refs = identity
        anchor = "保持参考图中人物的面貌和发型，重新取景。" if refs else ""
        frame = ("正面脸部大特写，目光直视镜头。画面只包含完整的头部、颈部和肩膀，脸占画面宽度的三分之二。",
                 "Zoom in tightly on the face. Straight-on headshot from crown to collarbone, both eyes looking into camera. ",
                 "证件照式正脸近景，完整头顶到锁骨，双眼平视。面部占据画面中心大部分区域。")[attempt]
        prompt = anchor + frame + portrait_text(subject) + "。" + studio + "构图从发顶到肩部，仅展示服装领口。"
    elif index == 1:
        front=grouped["front"]
        wardrobe=grouped["wardrobe"] if explicit else supplied[1:]
        face=str(outputs[0])
        # If the front view supplied the portrait identity, sending both the
        # original front and its derived face asks the editor to merge two
        # pictures of the same person. Use one authoritative input instead.
        direct=front if explicit and front and not grouped["identity"] else supplied if not explicit and len(supplied)==1 else []
        if direct:
            refs=[*direct,*wardrobe]
            role_hint="以第一张参考照片中的唯一人物为基础，保留身份和自然比例，按人物外观与服装要求修改。"
            if wardrobe:role_hint+="其余图片仅提供服饰细节。"
        elif explicit and front:
            refs=[face,*front,*wardrobe]
            role_hint="第一张只确定身份和面貌；第二张只参考正面构图，服装以本次描述和服饰参考为准。"
            if wardrobe:role_hint+="其余图片仅用于服饰细节。"
        else:
            refs=[face,*wardrobe]
            role_hint="第一张只确定唯一人物的面貌和发型。其他参考图仅用于服饰细节。"
        if single_retry:
            if wardrobe:
                # Never drop deliberately designated wardrobe details. Remove
                # redundant whole-body front/identity copies instead.
                refs=[face,*wardrobe]
                role_hint="第一张仅确定唯一人物身份；其余照片只提供服饰细节。"
            elif direct and attempt==2:
                # Vary both source and edit intent across quality retries.
                # The third attempt returns to a single original front image
                # after the independently validated portrait-only attempt.
                refs=direct[:]
                role_hint="编辑这一张单人参考照片，只保留一位人物并按本次外观要求重新取景。"
            else:
                refs=[face]
                role_hint="仅以已通过检查的一张脸部参考确定身份，按照本次人物及服装描述创作唯一的完整人物。"
        if len(refs)==1 and front and refs[0]==front[0]:
            frame=("重新取景并编辑这张单人正面照片。","拉远相机拍摄一张完整的单人正面照。","将同一位人物放在单一的竖幅全身照片中，重新拍摄。")[attempt]
        else:
            frame=("从已检查的面貌参考生成一张独立的正面全身照片。","Zoom out to a single complete head-to-toe front photograph. ",
                   "从人物外观参考重新创作一张独立的单人正面全身照。")[attempt]
        prompt = (frame + role_hint + "人物外观与服装：" + subject + "。" + studio + full +
                  "脸、肩、胯和双脚正对镜头，双脚稍微分开。")
    else:
        # A single approved, clothed body is the sole rotation reference.
        refs = [str(outputs[1])]
        view_refs=grouped["left" if index==2 else "back"] if explicit and not single_retry else []
        locked=wardrobe_edit(subject)
        if locked:
            # Old angle references can show an entirely different costume.
            view_refs=[str(outputs[2])] if index==3 and len(outputs)>2 and not single_retry else []
        refs+=view_refs
        side = ("将图中人物整体转身90度，改为严格的左侧全身照。鼻尖、胸口、膝盖和脚尖全部指向画面左边，肩膀重叠，只看见一只眼睛。",
                "Rotate the entire person 90 degrees to face the LEFT edge. Strict left-facing profile, only one eye visible, shoulders aligned, both toes pointing left. ",
                "相机移到人物的正侧方，拍摄朝画面左侧站立的全身侧影。鼻尖朝左，头与躯干同向，脚尖朝左。")
        back = ("将图中人物整体旋转180度，拍摄正背面全身照。人物完全背对相机，只能看到后脑勺、后背和脚跟，脸部完全不可见。",
                "Turn the entire person around 180 degrees. Full rear view from behind, back of head and both heels visible. Face completely hidden. ",
                "相机移到人物正后方。只展示同一人的背影，从后脑到两只脚跟，头和身体朝远离相机的方向，不回头。")
        hint="第一张已通过的正面照决定同一人物和新服装、足部及配饰。"
        hint+="只改变相机角度，严格保持已通过正面的整套服装、颜色、材质、裁剪、覆盖范围与所有配件。"
        if locked:
            if view_refs:hint+="第二张是已通过的同一套服装侧面，沿用肩部、袖口、腰部、下摆及足部细节。"
            hint+="保留双肩原有的衣物或护甲以及背面对应结构，不增减服饰，不改变穿着。"
        elif view_refs:hint+="第二张只参考同一人物的对应朝向和姿势，不沿用第二张旧服饰或复制第二张中的构图。"
        final_angle="唯一视角：严格左侧全身侧影，人物面朝画面左方。" if index==2 else "唯一视角：完全背对相机，从后脑到两只脚跟。"
        prompt = (side if index == 2 else back)[attempt] + hint + "保持人物身份、背景和光线。" + ("" if locked else "人物外观补充（只用于本栏当前角度）：" + subject + "。") + studio + full + final_angle
    if index and re.search(r"赤脚|赤足|光脚|裸足|光着脚|\bbare(?:foot|[ -]+feet)\b",subject,re.I):
        prompt += " 保留赤脚造型，足部自然裸露，双脚略分开站在地面，脚踝与脚后跟清晰可见。 Bare feet, exposed ankles and natural heels touching the ground."
    if not qwen and refs:
        # The H3 Image conditioning node labels inputs explicitly. Preserve
        # the ordered identity/wardrobe references from the same sheet plan.
        prompt="参考图片（按下文编号）："+" ".join(f"<Picture {i+1}>" for i in range(len(refs)))+"。"+prompt
    result = dict(spec, width=working_width(width,height,index), height=height,
                  seed=(spec["seed"] + index + 4*attempt) % 2**31, prompt=feedback+prompt, **{key:refs})
    result.pop("character_sheet", None)
    result.pop("sheet_reference_roles",None)
    result.pop("sheet_auto_fit",None)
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


def back_pose_evidence(info,index):
    """Recover mapped rear landmarks only with two agreeing full-height crops.

    Original faces, silhouette and person count remain authoritative. Weak
    posture evidence cannot be replaced by an invented skeleton or by merely
    failing to detect a face. Do not overwrite reliable contradictory joints.
    """
    if index!=3 or info["faces"] or len(info["poses"])>1:return info
    required=("ls","rs","lh","rh","la","ra")
    def point(pose,k):
        a=pose.get(k)
        return a if isinstance(a,(tuple,list)) and len(a)==3 and all(type(x) in (int,float) and math.isfinite(x) and 0<=x<=1 for x in a) and a[2]>=.16 else None
    if (type(info.get("instances")) is int and info["instances"]>1) or any(len(p)>1 for p in info.get("poseAlternates",[])):
        # Keep the same multiple-person rejection path, not a false success.
        return dict(info,multiple_pose_evidence=True)
    primary=info["poses"][0] if info["poses"] else {}
    if all(point(primary,k) for k in required):return info
    if info.get("instances")!=1:return info
    alternatives=info.get("poseAlternates",[])
    if len(alternatives)!=2 or any(len(x)!=1 for x in alternatives):return info
    a,b=[x[0] for x in alternatives]
    # Require independent anatomically consistent joint observations.
    # A face-free crop alone never proves a back view.
    for k in required:
        u,v=point(a,k),point(b,k)
        if u is None or v is None or abs(u[0]-v[0])>.06 or abs(u[1]-v[1])>.045:return info
        original=point(primary,k)
        if original and (abs(original[0]-u[0])>.085 or abs(original[1]-u[1])>.06):return info
    for pose in (primary,a,b):
        for left,right in (("ls","rs"),("lh","rh")):
            l,r=point(pose,left),point(pose,right)
            if l and r and l[0]>=r[0]:return info
    # Use one complete observation, never combine guessed limbs. Existing
    # orientation, ankles, raw silhouette and actual-output tests all apply.
    chosen=max((a,b),key=lambda p:min(p[k][2] for k in required))
    return dict(info,poses=[chosen],rear_landmarks="two_crops")


def reject(info, index, *, orientation_scale=1.):
    """Reject uncertain orientation rather than treating any missing face as a back."""
    info=back_pose_evidence(info,index)
    faces, mask = info["faces"], info["mask"]
    if info.get("multiple_pose_evidence") or len(faces) > 1 or len(info["poses"]) > 1:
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
    return body_pose_reject(info,index,orientation_scale=orientation_scale)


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


def body_pose_reject(info,index,*,x_scale=1.,y_scale=1.,y_offset=0.,orientation_scale=1.):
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
        radius=max(1,int(3/(x_scale*orientation_scale)))
        floor = max(mask["soles"][max(0,band-radius):band+radius+1], default=0)
        if not (.66 < y*y_scale-y_offset < .97 and .015 < (floor-y)*y_scale < .17):
            return "脚踝下方没有完整的脚部轮廓"
    # Joint order flips between front and back. Profiles compress both spans.
    def span(a, b):
        return (point(a)[0]-point(b)[0])*x_scale*orientation_scale if point(a) and point(b) else None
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
        elif not nose or not ears or (max(p[0] for p in ears)-nose[0])*x_scale*orientation_scale < .115:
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
    info=back_pose_evidence(info,index)
    if info.get("multiple_pose_evidence") or len(info["faces"])>1 or len(info["poses"])>1:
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
    # Joint spans are distances relative to the classic physical column
    # aspect, not the number of pixels across a new wide column. This
    # preserves (rather than relaxes) the orientation and ankle tests.
    orientation_scale=aspect_scale(target_size)
    reason=body_pose_reject(info,index,x_scale=rw/cw,y_scale=rh/ch,y_offset=y/ch,orientation_scale=orientation_scale)
    if reason:return reason,None
    return "",(cw,ch,x,y)


def body_crop(raw,path,width,height,index,geometry,*,raw_size=None):
    target=SIZES[width,height]
    reason,rect=body_crop_plan(geometry,index,raw_size or (working_width(width,height,index),height),(target,height))
    if reason:return reason
    w,h,x,y=rect
    g.ff("-i",raw,"-vf",f"crop={w}:{h}:{x}:{y}:exact=1,scale={target}:{height}:flags=lanczos,setsar=1",
         "-frames:v","1",path)
    return ""


def portrait_crop(raw, path, width, height, *, raw_size=None):
    """Use the detected face to center a portrait without stretching its proportions."""
    info = inspect(raw)
    if info["split"] or len(info["faces"]) != 1:
        return "特写出现横向拼接" if info["split"] else "特写需要一张清晰正脸"
    face = info["faces"][0]
    if face["height"] < .14:
        return "脸部过小"
    # Crop at most 2x. Reserve space above the hair rather than centering the eyes.
    src_width,src_height = raw_size or (working_width(width,height,0),height)
    target = width-3*SIZES[width, height]
    scale = min(src_width/target, src_height/height, max(.5, face["width"]*src_width/(target*.65)))
    # Use exact aspect ratio, never stretch the face.
    d=math.gcd(target,height);n=max(1,math.floor(scale*d))
    w,h=n*(target//d),n*(height//d)
    x = max(0, min(src_width-w, round(face["x"]*src_width-w*.5)))
    y = max(0, min(src_height-h, round(min(info["mask"]["top"]*src_height-.025*h, face["y"]*src_height-.36*h))))
    g.ff("-i",raw,"-vf",f"crop={w}:{h}:{x}:{y},scale={target}:{height}:flags=lanczos,setsar=1",
         "-frames:v","1",path)
    return ""


def whole_frame_rect(info,raw_size,target_size):
    """Geometry of an aspect-preserving full-frame fit, without inventing pixels."""
    reason=body_edges(info)
    if reason:return reason,None
    rw,rh=raw_size;tw,th=target_size
    d=math.gcd(rw,rh);ux,uy=rw//d,rh//d
    n=min(tw//ux,th//uy,math.floor(1.5*d))
    if not n:return "完整画面在当前分栏下人物过小或脚部不完整",None
    fw,fh=n*ux,n*uy
    mask=info["mask"]
    # A whole 10:17 step loses 14 rows on a 512x864 panel. If only that
    # rounding would reject a full figure, use the nearest pixel fit.
    # No edge is discarded and actual pixels still undergo the same checks.
    if (mask["bottom"]-mask["top"])*fh < .68*th:
        scale=min(tw/rw,th/rh,1.5)
        fw,fh=round(rw*scale),round(rh*scale)
    x=(tw-fw)//2
    y=max(0,min(th-fh,round(.92*th-mask["bottom"]*fh)))
    sx,sy=fw/tw,fh/th
    left=(mask["bodyLeft"]*fw+x)/tw;right=(mask["bodyRight"]*fw+x)/tw
    top=(mask["bodyTop"]*fh+y)/th;bottom=(mask["bodyBottom"]*fh+y)/th
    if left<.01 or right>.99 or top<.006 or bottom>.994:
        return "头顶或脚部贴边",None
    if (mask["bottom"]-mask["top"])*sy<.68 or (mask["bottom"]*fh+y)/th<.83:
        return "完整画面在当前分栏下人物过小或脚部不完整",None
    return "",(fw,fh,x,y)


def fit_plan(info,index,raw_size,target_size):
    """Fit all accepted raw pixels; independently check actual output pixels."""
    info=back_pose_evidence(info,index)
    if info.get("multiple_pose_evidence") or len(info["faces"])>1 or len(info["poses"])>1:return "画面有多个人物",None
    if not info["poses"]:return "无法确认全身姿势",None
    reason,rect=whole_frame_rect(info,raw_size,target_size)
    if reason:return reason,None
    fw,fh,x,y=rect;tw,th=target_size
    reason=body_pose_reject(info,index,x_scale=fw/tw,y_scale=fh/th,y_offset=-y/th,orientation_scale=aspect_scale(target_size))
    if reason:return reason,None
    return "",rect


MANUAL_REAR_REASONS={"无法确认全身姿势","无法确认脚踝位置"}

def manual_profile_problem(info,size):
    """Manual review is limited to missing landmarks in a clear left profile."""
    if info.get("instances")!=1 or len(info["poses"])>1 or info.get("multiple_pose_evidence"):
        return "无法确认单人轮廓"
    if info.get("split") is not False:return "画面存在可能的拼接"
    if len(info["faces"])!=1 or not (info["faces"][0].get("yaw") is not None and
                                    info["faces"][0]["yaw"]<=-.95):
        return "无法确认左侧脸"
    reason=body_edges(info)
    if reason:return reason
    mask=info["mask"]
    if mask["bottom"]-mask["top"]<.68 or mask["bottom"]<.83:return "人物过小或脚部不完整"
    scale=aspect_scale(size)
    reason=reject(info,2,orientation_scale=scale)
    if reason and reason not in MANUAL_REAR_REASONS:return reason
    # Ankle rejection occurs before the torso checks in body_pose_reject.
    # Never let missing ankles mask a known wrong turn.
    if info["poses"]:
        pose=info["poses"][0]
        for left,right,limit in (("ls","rs",.22),("lh","rh",.16)):
            a,b=pose.get(left),pose.get(right)
            if a and b and min(a[2],b[2])>=.16 and abs(a[0]-b[0])*scale>limit:
                return "躯干没有完全侧转"
    return ""


def manual_rear_uncertainty(info,size):
    """A human may settle missing landmarks, never contradict observable evidence.

    The raw and final full canvas must both have an independent single-person
    instance, no visible face, no clipping, no detected opposing direction.
    The user, not software, must visibly confirm complete rear anatomy.
    """
    info=back_pose_evidence(info,3)
    if info.get("multiple_pose_evidence") or len(info["poses"])>1 or (type(info.get("instances")) is int and info["instances"]>1):
        return "画面有多个人物"
    if info["faces"]:return "未完全背对镜头"
    if info.get("split"):return "画面存在可能的拼接"
    reason=body_edges(info)
    if reason:return reason
    m=info["mask"]
    if m["bottom"]-m["top"]<.68 or m["bottom"]<.83:
        return "人物过小或脚部不完整"
    reason=reject(info,3,orientation_scale=(size[0]/size[1])/(256/864))
    if not reason:return ""
    if reason not in MANUAL_REAR_REASONS or info.get("instances")!=1:return reason
    if info["poses"]:
        p=info["poses"][0]
        physical=(size[0]/size[1])/(256/864)
        for l,r,limit in (("ls","rs",-.24),("lh","rh",-.09)):
            a,b=p.get(l),p.get(r)
            if a and b and a[2]>=.16 and b[2]>=.16 and (a[0]-b[0])*physical>limit:
                return "未完全背对镜头"
    return ""

def neutral_fill(raw):
    # A small local luminance summary of the original corners gives the
    # neutral padding a reasonable studio tone. No pixel data is logged.
    try:
        g.check_stop()
        result=subprocess.run(["ffmpeg","-nostdin","-v","error","-i",str(raw),"-vf","scale=8:8:flags=area,format=gray",
                               "-frames:v","1","-f","rawvideo","-"],env=g.CLEAN,capture_output=True,timeout=8,check=True)
        if len(result.stdout)==64:
            value=round(statistics.median(result.stdout[i] for i in (0,1,6,7,8,9,14,15,48,49,54,55,56,57,62,63)))
            return f"0x{value:02x}{value:02x}{value:02x}"
    except (OSError,subprocess.SubprocessError):pass
    return "0xb8b8b8"


def fit_frame(raw,path,target_size,rect):
    tw,th=target_size;fw,fh,x,y=rect
    padded=(fw,fh)!=(tw,th)
    filters=f"scale={fw}:{fh}:flags=lanczos,setsar=1"
    if padded:filters+=f",pad={tw}:{th}:{x}:{y}:color={neutral_fill(raw)}"
    g.ff("-i",raw,"-vf",filters,"-frames:v","1",path)
    return padded


def frame_view(record,layout,path,*,fit=False,previous=None):
    """Frame one raw view, then independently run Vision on actual pixels."""
    w,h=layout;index=record["index"]
    target=(SIZES[layout] if index else w-3*SIZES[layout],h)
    padded=False
    if not index:
        reason=portrait_crop(record["raw"],path,w,h,raw_size=record["size"])
        method="crop"
    elif fit:
        reason,rect=fit_plan(record["geometry"],index,record["size"],target)
        source=record["raw"]
        # A previously accepted frame is not regenerated when a later view
        # needs a wider layout. If its uncropped source is too distant, fit
        # its independently accepted prior panel without losing any of that
        # panel's pixels. Never use this shortcut for a newly rejected raw.
        if reason in FRAMING_REASONS and previous:
            source=previous["path"]
            reason,rect=fit_plan(previous["geometry"],index,previous["size"],target)
        if not reason:padded=fit_frame(source,path,target,rect) or bool(previous and previous["padded"] and source==previous["path"])
        method="fit"
    else:
        reason=body_crop(record["raw"],path,w,h,index,record["geometry"],raw_size=record["size"])
        method="crop"
    if reason:return reason,None
    geometry=inspect(path)
    image=g.probe(path)[0]
    require((image.get("width"),image.get("height"))==target,"设定图裁切尺寸不符")
    reason=reject(geometry,index,orientation_scale=aspect_scale(target) if index else 1.)
    g.say(f"CHECK 人物视角 {index+1}/4 · faces={len(geometry['faces'])} poses={len(geometry['poses'])}"+
          (" · 背面双裁窗关键点一致" if back_pose_evidence(geometry,index).get("rear_landmarks") and not reason else ""))
    if reason:return reason,None
    return "",dict(path=path,geometry=geometry,size=target,method=method,padded=padded)


def impossible_width(record,layouts):
    # Even the minimum accepted body height would be too wide in every
    # candidate output. Repeating the same ratio (and paying again) cannot
    # preserve this exact body envelope, so stop with an actionable reason.
    m=record["geometry"]["mask"];rw,rh=record["size"]
    body_w=(m["bodyRight"]-m["bodyLeft"])*rw
    body_h=(m["bottom"]-m["top"])*rh
    return body_h>0 and all(body_w/body_h*.68 > .98*SIZES[size]/size[1] for size in layouts)


def layout_metadata(dest,requested,actual,frames):
    if requested==actual and not any(f["method"]=="fit" for f in frames):return
    payload=dict(schema=1,requested=list(requested),actual=list(actual),
                 views=[dict(method=f["method"],padded=f["padded"]) for f in frames])
    # Commit the sidecar before publishing the PNG, with no raw images or
    # pose/prompt details. A failed or cancelled job is not a gallery result.
    with tempfile.NamedTemporaryFile(dir=dest,prefix=".layout-",mode="w",delete=False) as file:
        name=Path(file.name);json.dump(payload,file)
    try:name.replace(dest/"sheet-layout.json")
    finally:name.unlink(missing_ok=True)


def render(spec, dest, render_one, *, check=None):
    import sheet_recovery as recovery
    import shutil
    requested=actual=(spec["width"],spec["height"])
    auto=spec.get("sheet_auto_fit",False)
    broad=broad_subject(spec["prompt"])
    save=None
    try:save=recovery.Save(spec,dest)
    except (OSError,ValueError,TypeError,KeyError):g.say("SHEET 无法核对恢复记录范围，本次不保留未完成分栏")
    attempts=[0,0,0,0];candidates=[]
    def guard():
        g.check_stop()
        if check:check()
    with tempfile.TemporaryDirectory(prefix=".sheet-", dir=dest) as d:
        root=Path(d);records=[];frames=[];references=[]
        plan=spec.get("sheet_recovery")
        def persist():
            if save:
                try:save.write(requested,actual,records,frames,candidates,attempts)
                except (OSError,ValueError,TypeError,KeyError):g.say("SHEET 未能保存本机恢复分栏，当前生成继续")
        if plan:
            # Pin and re-check the original receipt and scope, then copy only
            # its verified approved pixels into this task's private scratch.
            folder,data=recovery.read(plan["job"])
            require(data==plan["data"] and data["scope"]==recovery.scope(spec),"上次设定图恢复记录已更改")
            actual=tuple(data["actual"]);attempts[:]=data["attempts"]
            for row in data["accepted"]:
                guard()
                i=row["index"];work=root/f"restored-{i}";work.mkdir()
                raw=work/"image.png";frame=work/("body.png" if i else "portrait.png")
                shutil.copyfile(recovery.safe_file(folder,row["raw"]),raw)
                shutil.copyfile(recovery.safe_file(folder,row["panel"]),frame)
                record=dict(raw=raw,size=tuple(row["raw"]["size"]),index=i)
                if i:record["geometry"]=inspect(raw)
                records.append(record)
                frames.append(dict(path=frame,geometry=inspect(frame),size=tuple(row["panel"]["size"]),
                                   method=row["method"],padded=row["padded"]))
                references.append(raw if i else frame)
            for j,row in enumerate(data["candidates"]):
                raw=root/f"previous-candidate-{j}.png"
                shutil.copyfile(recovery.safe_file(folder,row["raw"]),raw)
                candidates.append(dict(raw=raw,index=row["index"],reason=row["reason"],seed=row["seed"]))
            g.say(f"SHEET 已续用 {len(records)}/4 张此前通过的视角 · 只生成剩余视角")
            persist()
        if single_view_description(spec["prompt"])!=spec["prompt"].strip():
            g.say("SHEET 单视角提示词已整理 · 原人物描述及任务参数保留")
        for i in range(len(records),len(VIEWS)):
            view=VIEWS[i]
            if candidates and candidates[0]["index"]!=i:candidates.clear()
            duplicate_failure=False
            for attempt in range(3):
                guard()
                work=root/f"{i}-{attempt}";work.mkdir()
                suffix=f" · 重试 {attempt}/2 · {reason}" if attempt else ""
                g.say(f"STAGE 人物设定图 {i+1}/4 · {view}{suffix}")
                previous=reason if attempt else (candidates[-1]["reason"] if candidates else "")
                piece=panel(spec,i,references,attempt,previous_reason=previous,duplicate_retry=duplicate_failure)
                # A resumed view must not repeat the same seeds already tried.
                piece["seed"]=(spec["seed"]+i+4*attempts[i])%2**31
                attempts[i]+=1
                persist()
                g.say(f"SHEET {i+1}/4 · seed {piece['seed']}")
                render_one(piece,work);guard()
                raw=work/"image.png";info=g.probe(raw)[0]
                size=(piece["width"],piece["height"])
                require((info.get("width"),info.get("height"))==size,"设定图分栏尺寸不符 · "+view)
                g.say("STAGE 检查人物视角 · "+view)
                record=dict(raw=raw,size=size,index=i)
                if i:
                    geometry=inspect(raw);record["geometry"]=geometry
                    mask=geometry.get("mask",{})
                    margins=" ".join(f"{k}={v:.3f}" for k,v in
                        ((k,mask.get(k)) for k in ("bodyLeft","bodyTop","bodyRight","bodyBottom")) if isinstance(v,(float,int)))
                    g.say(f"CHECK 原始全身 {i+1}/4 · {size[0]}x{size[1]} · faces={len(geometry['faces'])} poses={len(geometry['poses'])} · {margins}")
                choices=[actual]+(wide_options(actual) if i and auto else [])
                new=None;reason="";prior_problem=False
                for layout in choices:
                    if reason and reason not in FRAMING_REASONS and not prior_problem:break
                    prior_problem=False
                    guard()
                    adapting=layout!=actual
                    # For wings / broad costumes, or auto-expanded layouts,
                    # fit the complete raw frame, not a mask-only crop.
                    ratio=0.
                    if i:
                        m=record["geometry"]["mask"]
                        ratio=(m["bodyRight"]-m["bodyLeft"])*size[0]/max(1,(m["bodyBottom"]-m["bodyTop"])*size[1]) if all(k in m for k in ("bodyLeft","bodyRight","bodyTop","bodyBottom")) else 0.
                    fit=bool(i and (broad or adapting or actual!=requested or layout in (WIDE_SIZE,EXTRA_WIDE_SIZE) and ratio>.45))
                    name=("body.png" if i else "portrait.png") if not adapting else f"fit-{layout[0]}x{layout[1]}.png"
                    reason,current=frame_view(record,layout,work/name,fit=fit)
                    if reason:continue
                    # Reframe existing approved raw views entirely locally
                    # before changing the chosen layout; no repeated GPU calls.
                    previous_frames=frames
                    if adapting:
                        previous_frames=[]
                        for old,prior in zip(records,frames):
                            guard()
                            name=f"adapt-{layout[0]}x{layout[1]}-{i}-{attempt}.png"
                            problem,previous=frame_view(old,layout,old["raw"].parent/name,fit=bool(old["index"]),previous=prior)
                            if problem and not old["index"]:
                                # The existing portrait is already approved;
                                # use its original approved pixels if reframing
                                # the uncropped headshot cannot meet the new ratio.
                                fallback=dict(index=0,raw=prior["path"],size=prior["size"])
                                problem,previous=frame_view(fallback,layout,old["raw"].parent/("portrait-"+name))
                            if problem:
                                reason=problem;prior_problem=True
                                break
                            previous_frames.append(previous)
                        if reason:continue
                        g.say(f"SHEET 自动适配宽分栏 · {actual[0]}x{actual[1]} → {layout[0]}x{layout[1]} · 原通过视角不重跑")
                    actual=layout;new=current;frames=previous_frames+[current]
                    break
                guard()
                if new is not None:
                    records.append(record)
                    references.append(raw if i else new["path"])
                    if new["method"]=="fit":
                        g.say("SHEET 完整画面等比适配"+(" · 灰色留白（未补绘人体）" if new["padded"] else " · 不裁去原始画面"))
                    candidates.clear();persist()
                    g.say("SHEET 通过 · "+view)
                    break
                candidates.append(dict(raw=raw,index=i,reason=reason,seed=piece["seed"]))
                candidates[:]=candidates[-3:];persist()
                duplicate_failure=duplicate_failure or reason=="画面有多个人物"
                g.say("SHEET 未通过 · "+view+" · "+reason)
                if prior_problem:
                    raise ValueError(view+" · 已通过的视角无法安全转换到另一版式 · "+reason+"；不会重复已通过视角")
                if i and reason in FRAMING_REASONS and impossible_width(record,choices):
                    advice="请选择更合适的宽分栏或更紧凑的完整姿态" if auto else "请开启自动适配宽分栏或手动选择宽分栏"
                    raise ValueError(view+" · "+reason+" · "+advice+"，不会重复同一画幅的生成")
            else:
                raise ValueError(view+" · "+reason+" · 已重试 2 次，未合成设定图")
        guard()
        g.say("STAGE 合成人物设定图")
        sheet=root/"sheet.png"
        g.ff(*[arg for frame in frames for arg in ("-i",frame["path"])],
             "-filter_complex","[0:v][1:v][2:v][3:v]hstack=inputs=4,format=rgb24","-frames:v","1",sheet)
        image=g.probe(sheet)[0]
        require((image.get("width"),image.get("height"))==actual,"设定图尺寸不符")
        guard()
        layout_metadata(dest,requested,actual,frames)
        sheet.replace(dest/"image.png")
        if save:
            try:save.clear()
            except (OSError,ValueError):g.say("SHEET 成品已保存，恢复缓存未全部清理")
        g.say("PROGRESS 人物设定图 4/4")
        g.say("RESULT "+str(dest/"image.png"))
