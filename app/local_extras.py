"""Pinned, optional on-device models. Run from the project root."""
import concurrent.futures as futures
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile

import model_paths as mp
from pipeline import require

FILES = json.loads(Path(__file__).with_name("tela_models.json").read_text())
ROOT = mp.WEIGHTS
IDEOGRAM = ("ideo", "ideo_clip", "flux")

def paths(size):
    if size == "ideo":
        return {k:ROOT/"Ideogram-4.6"/FILES[k]["file"] for k in IDEOGRAM}
    require(size in ("2","4","8"), "Plato 仅支持 2B / 4B / 8B")
    return {k:ROOT/"Plato"/(size+"B")/Path(v["file"]).name for k,v in FILES.items()
            if k=="key"+size or k.startswith("q"+size+"_")}

def installed(size):
    files = paths(size)
    return bool(files) and all(p.is_file() and p.stat().st_size==FILES[k]["size"] for k,p in files.items())

def gated_fetch(url,folder,offset,end,total):
    import urllib.request, time
    from optional_weights import check
    part=folder/(str(offset)+".part")
    require(not part.is_symlink(),"无效的缓存")
    for attempt in range(6):
        check()
        if part.is_file() and part.stat().st_size==end-offset+1:return part
        try:
            req=urllib.request.Request(url,headers={"Range":f"bytes={offset}-{end}"})
            with urllib.request.urlopen(req,timeout=90) as response:
                require(response.status==206 and response.headers.get("Content-Range")==f"bytes {offset}-{end}/{total}",
                        "分段范围错误")
                with part.open("wb") as out:
                    shutil.copyfileobj(response,out,1024**2)
            if part.stat().st_size==end-offset+1:return part
        except OSError:
            pass
        time.sleep(1+attempt)
    raise ValueError("模型下载中断，请检查网络和访问权限后续传")


def download(k,p):
    from tela_worker import valid
    import optional_weights as w
    row = FILES[k]
    w.check()
    if valid(p,row): return
    require(not p.exists(), "请检查不匹配的文件 "+str(p))
    p.parent.mkdir(parents=True,exist_ok=True)
    print("Installing",p.name,flush=True)
    fetch=w.fetch
    url = "https://huggingface.co/{repo}/resolve/{revision}/{file}".format(**row)
    if k in IDEOGRAM:
        from huggingface_hub import get_hf_file_metadata
        info=get_hf_file_metadata(url,token=True)
        require(info.size==row["size"] and info.etag==row["sha256"] and info.location.startswith("https://"),"权重版本不匹配")
        url=info.location
        fetch=gated_fetch
    total = row["size"]
    chunk = 16*1024**2
    folder = p.parent/("."+p.name+".parts")
    folder.mkdir(exist_ok=True)
    tmp = folder/"pending"
    require(not folder.is_symlink() and not tmp.is_symlink(),"无效的下载路径")
    if total < chunk:
        sp.run(["/usr/bin/curl","-q","-fsSL","--proto","=https","--proto-redir","=https",
                "--max-time","150","--retry","3","--max-filesize",str(total),"-o",str(tmp),url],check=True)
    else:
        start = w.size(tmp)
        require(start<=total,"断点文件异常")
        w.g.room(ROOT,total-start+w.RESERVE+chunk*12)
        with futures.ThreadPoolExecutor(max_workers=8) as pool:
            while start<total:
                parts = [pool.submit(fetch,url,folder,i,min(i+chunk,total)-1,total)
                         for i in range(start,min(start+chunk*8,total),chunk)]
                for f in parts:
                    part=f.result()
                    with part.open("rb") as src,tmp.open("ab") as out:
                        shutil.copyfileobj(src,out,1024**2)
                        out.flush()
                        os.fsync(out.fileno())
                    part.unlink()
                start=w.size(tmp)
                print(start,total,flush=True)
    if not valid(tmp,row):
        tmp.unlink()
        raise ValueError("下载校验失败 "+k)
    os.replace(tmp,p)
    try:folder.rmdir()
    except OSError:pass

def install(size):
    ROOT.mkdir(parents=True,exist_ok=True)
    with (ROOT/".extras.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        for k,p in paths(size).items():
            download(k,p)

if __name__=="__main__":
    import sys
    for size in sys.argv[1:]:
        install(size)


def configure(s,p,supported,single):
    extras=("spark","dna","spectral","plato","join_mode")
    if not any(p.get(k) for k in extras):return
    require(supported and s["backend"]=="metal" and not s.get("chain")
            and not s.get("reduce_tokens"),"本机实验选项需要原生 H3 Metal，请关闭镜头树和令牌合并")
    if p.get("spark"):
        require(p["spark"] in ("20","35","50"),"Spark 比例无效")
        s["spark"]=int(p["spark"])
    if p.get("dna"):
        require(s["mode"]=="ref2v" and not any(s.get(k) for k in
                ("save_steps","reuse","swap","refine","finish_op")) and s["steps"]>=4,
                "DnA 需要至少 4 步的参考生成，关闭断点、步复用、换人和精修")
        s["dna"]=1
    if p.get("plato"):
        size=str(p["plato"])
        require(single and not any(s.get(k) for k in ("videos","sounds","soundtrack","guides")),
                "Plato 支持单段文字与图片输入")
        require(installed(size),f"请先安装 Plato {size}B 编码器")
        key=paths(size)["key"+size]
        s.update(plato=str(key),donor=str(key.parent))
    if p.get("spectral"):
        require(single and s["steps"]>=4 and min(s["width"],s["height"])>=256
                and not any(s.get(k) for k in ("save_steps","reuse","dna","soundtrack","guides","refmods"))
                and s.get("pika")!="lcm","频谱扩展需要单段 Euler ≥4 步，关闭 DnA、断点、步复用和额外控制")
        s["spectral"]=True
    if p.get("join_mode"):
        mode=p["join_mode"]
        require(s.get("longform") and mode in ("pin","average","warmup"),"请选择长视频衔接模式")
        if mode!="pin":
            parts=s["longform"]["parts"]
            require(not any(s.get(k) for k in ("soundtrack","reuse","dna","save_steps"))
                    and max(x[3] for x in parts)*2<=parts[0][1] and s["steps"]>=3,
                    "联合采样需要至少三步，重叠不超过半窗，请关闭指定音轨、DnA、断点、步复用")
            s["resident"]=True
        s["join_mode"]=mode


def image_info():
    return dict(label="Ideogram 4.6 dev",path=str(ROOT/"Ideogram-4.6"),
                bytes=sum(FILES[k]["size"] for k in IDEOGRAM) if installed("ideo") else 0)


def image_spec(p,seed,remote):
    require(not remote and not any(p.get(k) for k in ("sources","source","character_sheet","mask","auto_mask")),
            "本机 Ideogram 仅支持文生图，先移除参考图和蒙版")
    w,h=p["width"],p["height"]
    prompt=p["prompt"].strip()
    require(0<len(prompt)<=5000 and "\0" not in prompt,"请检查提示词")
    require(all(type(x) is int and 256<=x<=2048 and x%32==0 for x in (w,h)) and w*h<=2400000,
            "请使用 32 倍数尺寸，最多 240 万像素")
    require(type(p["steps"]) is int and 1<=p["steps"]<=60,"采样步数 1–60")
    require(installed("ideo"),"Ideogram 4.6 权重尚未齐全")
    files=paths("ideo")
    return dict(mode="image",backend="ideogram",image_engine="ideogram",seed=seed,prompt=prompt,
                model=str(files["ideo"]),clip=str(files["ideo_clip"]),vae=str(files["flux"]),
                width=w,height=h,steps=p["steps"],images=[])


def image_render(s,dest):
    import jobs,image_models as im,pipeline as g
    from resource_guard import Budget
    g.room(dest,12*g.GIB)
    with g.model_lock(),tempfile.TemporaryDirectory(dir=dest) as temp:
        request=Path(temp)/"request.json"
        request.write_text(json.dumps(s))
        g.run([jobs.PY,"-Bu",Path(__file__).with_name("apple_models.py"),request,temp,"ideogram"],
              budget=Budget(g.ROOT,report=im.memory_report,image=True))
        g.check_stop()
        img=Path(temp)/"image.png"
        require(img.is_file() and img.stat().st_size,"没有生成图片")
        img.rename(dest/img.name)
        g.say("RESULT "+str(dest/img.name))
