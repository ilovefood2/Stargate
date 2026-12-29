"""Stateless previews. No generated asset is registered until the UI confirms it."""
import json
from pathlib import Path
import subprocess
import threading

import materials
import pipeline as g

HELPER = g.BIN.with_name("StargateReferenceFace")
WORKERS = threading.BoundedSemaphore(2)


def preview(body, media):
    g.require(isinstance(body,dict) and set(body) in ({"image"},{"image","crop","level"}),
              "请检查参考图与裁切参数")
    name=body["image"]
    g.require(materials.content_type(name).startswith("image/"),"请使用图片素材")
    path=Path(media(name))
    g.require(path.stat().st_size<=64*1024**2,"参考照片不能超过 64 MiB")
    args=[str(HELPER),str(path)]
    if "crop" in body:
        crop,level=body["crop"],body["level"]
        g.require(isinstance(crop,list) and len(crop)==3 and
                  all(type(n) is int and 0<=n<=4096 for n in crop) and crop[2]>=32
                  and type(level) is int and 0<=level<=3,"请调整裁切区域或去模糊强度")
        args.extend(map(str,(*crop,level)))
    try:
        with WORKERS:
            proc=subprocess.run(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL,timeout=25,env=g.CLEAN)
    except (subprocess.TimeoutExpired,OSError):
        raise ValueError("本机人脸增强工具未响应，请检查安装或重试") from None
    g.require(proc.returncode==0,"无法读取参考图或裁切区域，建议使用至少 32 像素的 JPG 或 PNG")
    return json.loads(proc.stdout)
