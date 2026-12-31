"""Fetch the signed app's pinned, public MAGI-2 manifest. No prompt or media access."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request,urlopen
import hashlib,json,os,shutil,sys,time

def location(root,name):
    f=Path(name)
    if f.is_absolute() or ".." in f.parts:raise ValueError("model path")
    kind=("diffusion_models" if name.startswith(("qtip_","audio_latent_stats")) else
          "text_encoders" if name.startswith("qwen") else "loras" if name.startswith("loras/") else "vae")
    return root/kind/(f if name.startswith("qtip_") else f.name)

def stage(value):print("SG_STAGE MAGI-2 "+value,flush=True)

def fetch(root,row,request=urlopen):
    final=location(root,row["file"])
    url="https://huggingface.co/{repo}/resolve/{revision}/{file}".format(**row)
    size=row["size"]
    part=final.with_suffix(final.suffix+".part")
    if final.resolve()!=final or part.is_symlink() or final.is_symlink():raise ValueError("model link")
    final.parent.mkdir(exist_ok=True,parents=True,mode=0o700)
    if any(p.exists() and (not p.is_file() or p.stat().st_nlink!=1) for p in (final,part)):raise ValueError("model file")
    for attempt in range(5):
        path=final if final.exists() else part
        digest=hashlib.sha256() if row["sha256"] else hashlib.sha1(b"blob "+str(size).encode()+b"\0")
        offset=0
        if path.exists():
            with path.open("rb") as f:
                while block:=f.read(4<<20):
                    digest.update(block)
                    offset+=len(block)
        if offset==size and digest.hexdigest()==(row["sha256"] or row["git"]):
            if path==part:os.replace(part,final)
            return
        if path==final or offset>=size:
            # Keep any existing file that does not match the signed manifest.
            path.rename(path.with_name(path.name+f".invalid-{time.time_ns()}"))
            continue
        try:
            headers={"User-Agent":"Stargate-MAGI2/1"}
            if offset:headers["Range"]=f"bytes={offset}-"
            with request(Request(url,headers=headers),timeout=110) as response:
                if offset and (response.status!=206 or not response.headers.get("Content-Range","").startswith(f"bytes {offset}-")):
                    if response.status==200:part.unlink()
                    raise OSError("range")
                with part.open("ab") as f:
                    while block:=response.read(4<<20):
                        offset+=len(block)
                        if offset>size:raise ValueError("size")
                        f.write(block)
                        digest.update(block)
            if offset==size and digest.hexdigest()==(row["sha256"] or row["git"]):
                os.replace(part,final)
                return
        except (OSError,TimeoutError):
            stage(f"retry {attempt+1}/5")
        time.sleep(2**attempt)
    raise RuntimeError("download or checksum failed")

def install(root,rows,workers=6):
    if not root.is_absolute() or root.name!="MAGI-2" or root.resolve()!=root:raise ValueError("root")
    root.mkdir(exist_ok=True,parents=True,mode=0o700)
    need=0
    for row in rows:
        p=location(root,row["file"])
        temp=p.with_suffix(p.suffix+".part")
        if not p.is_file() or p.stat().st_size!=row["size"]:
            need+=max(0,row["size"]-(temp.stat().st_size if temp.is_file() else 0))
    stage(f"verify and fetch {need/1e9:.1f} GB")
    if shutil.disk_usage(root).free<need+3*1024**3:raise RuntimeError("storage")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i,_ in enumerate(pool.map(lambda x:fetch(root,x),sorted(rows,key=lambda x:x['size'])),1):
            stage(f"verified {i}/{len(rows)}")
    marker=root/"verified-files.json"
    tmp=root/("verified-"+str(time.time_ns())+".tmp")
    with tmp.open("x") as out:json.dump(rows,out,indent=2)
    os.replace(tmp,marker)

if __name__=="__main__":
    rows=json.loads(Path(__file__).with_name("magi_files.json").read_bytes())
    if len(rows)!=44 or sum(r["size"] for r in rows)!=157638527872:raise ValueError("manifest")
    install(Path(sys.argv[1]),rows)
