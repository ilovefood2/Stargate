"""CPU-only Depth Anything V2 guide processor, running in a dedicated interpreter.

Decode one frame at a time and write a bounded gray stream. No torch dependency in
the app server, no hub fallback and no materialized full-resolution image sequence.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys


def dimensions(width,height):
    # DINOv2 needs multiples of the patch size. Cap the long edge, so wider
    # shots never create a very large attention matrix.
    if not 128<=min(width,height)<=max(width,height)<=2048:
        raise ValueError("深度输入尺寸无效")
    scale=37/max(width,height)
    return tuple(14*max(1,round(edge*scale)) for edge in (width,height))


def load(folder):
    import torch
    from transformers import DepthAnythingForDepthEstimation
    config=folder/"config.json"
    if not config.is_file() or config.stat().st_size>1024*1024 or not (folder/"model.safetensors").is_file():
        raise ValueError("请指定 Depth Anything V2 的本机 Transformers 目录")
    cfg=json.loads(config.read_text())
    backbone=cfg.get("backbone_config",{})
    if (cfg.get("model_type")!="depth_anything" or cfg.get("depth_estimation_type","relative")!="relative"
        or backbone.get("model_type","dinov2")!="dinov2" or cfg.get("patch_size",14)!=14
        or backbone.get("patch_size",14)!=14 or cfg.get("use_pretrained_backbone")
        or (folder/"adapter_config.json").exists() or cfg.get("quantization_config")):
        raise ValueError("请选择标准相对深度版 Depth Anything V2")
    # Explicit class bypasses AutoModel and any repository-provided code.
    model,details=DepthAnythingForDepthEstimation.from_pretrained(
        str(folder),local_files_only=True,trust_remote_code=False,use_safetensors=True,
        output_loading_info=True)
    if details.get("missing_keys") or details.get("mismatched_keys") or details.get("error_msgs"):
        raise ValueError("Depth Anything V2 权重不完整或配置不匹配")
    model.to(device="cpu",dtype=torch.float32).eval()
    mean=torch.tensor((.485,.456,.406)).view(1,3,1,1)
    std=torch.tensor((.229,.224,.225)).view(1,3,1,1)

    @torch.inference_mode()
    def predict(rgb,w,h):
        arr=torch.frombuffer(bytearray(rgb),dtype=torch.uint8).view(1,h,w,3).permute(0,3,1,2)
        depth=model(pixel_values=(arr.float()/255-mean)/std).predicted_depth
        if depth.shape!=(1,h,w) or not torch.isfinite(depth).all():
            raise ValueError("深度图尺寸或数值异常")
        return depth[0].numpy()
    return predict


def normalize(depth,previous):
    import numpy as np
    # A lit, neutral relief. Stabilize exposure rather than averaging spatially
    # unrelated face pixels as a subject moves.
    lo,hi=np.percentile(depth,[2,99.5])
    if hi<=lo:
        return np.full(depth.shape,192,dtype=np.uint8).tobytes(),previous
    if previous:
        a,b=previous
        if max(abs(a-lo),abs(b-hi))<.35*(hi-lo):
            lo=.75*a+.25*lo
            hi=.75*b+.25*hi
    pixels=np.clip((depth-lo)/(hi-lo),0,1)*165+80
    return pixels.round().astype(np.uint8).tobytes(),(lo,hi)


@contextmanager
def decoder(src,w,h,count):
    args=["ffmpeg","-nostdin","-v","error","-threads","2","-i",src,"-an","-map","0:v:0",
          "-vf",f"scale={w}:{h}:flags=bicubic","-frames:v",str(count),"-threads","1",
          "-pix_fmt","rgb24","-f","rawvideo","-"]
    with subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE) as proc:
        try:
            yield proc.stdout
            proc.stdout.close()
            if proc.wait(timeout=30):
                raise ValueError("深度输入视频解码失败")
        finally:
            proc.stdout.close()
            if proc.poll() is None:proc.kill()


def process(src,out,width,height,count,predict,mask=None):
    if not 5<=count<=2880:raise ValueError("深度帧数无效")
    w,h=dimensions(width,height)
    frame_size=w*h*3
    mask_size=(width//4)*(height//4)
    if mask and mask.stat().st_size!=mask_size*count:
        raise ValueError("深度蒙版长度与选段不符")
    previous=None
    with decoder(src,w,h,count) as raw,out.open("xb") as stream:
        matte=mask.open("rb") if mask else None
        try:
            for i in range(count):
                rgb=raw.read(frame_size)
                if len(rgb)!=frame_size:raise ValueError("深度输入视频缺帧")
                if matte and not matte.read(mask_size).strip(b"\0"):
                    # A fully black mask passes the original frame through.
                    pixels=bytes(w*h)
                    previous=None
                else:
                    pixels,previous=normalize(predict(rgb,w,h),previous)
                stream.write(pixels)
                if i==0 or (i+1)%12==0 or i+1==count:
                    print(f"STAGE Depth Anything V2 · CPU · {i+1}/{count}",flush=True)
        finally:
            if matte:matte.close()


def main(folder,src,out,width,height,count,*mask):
    os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1",
                      HF_HUB_DISABLE_PROGRESS_BARS="1")
    import torch
    torch.set_num_threads(min(4,os.cpu_count() or 1))
    torch.set_num_interop_threads(1)
    process(Path(src),Path(out),int(width),int(height),int(count),load(Path(folder)),Path(mask[0]) if mask else None)


if __name__=="__main__":
    try:main(*sys.argv[1:])
    except Exception as exc:
        print("ERROR 深度白模 · "+str(exc).replace("\n"," ")[:300],flush=True)
        raise SystemExit(1)
