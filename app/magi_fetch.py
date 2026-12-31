"""Fetch the signed app's pinned, public MAGI-2 manifest. No prompt or media access."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple
from urllib.request import Request,urlopen
import hashlib,json,os,shutil,sys,time

class Variant(NamedTuple):
    label: str
    directory: str
    digest: str

    @property
    def marker(self):
        # Preserve existing verified QTIP installations on Mac and on the node.
        return "verified-files.json" if self == VARIANTS[QTIP] else f"verified-{self.directory}.json"

QTIP="magi2_qtip_2bit"
VARIANTS={
    "magi2_int8":Variant("INT8 8bit","int8_convrot_sharded","9b7d7e2119f3b44d895747d9a9730edfcb1c853f49cd4fc445a1417e2fc83063"),
    "magi2_w4a8":Variant("W4A8 4bit","w4a8_sharded","c63f9ec8e65e601119e76cd9bd7f1f5209d4692b12ae16c17a679ab66ede249b"),
    QTIP:Variant("QTIP 2bit","qtip_2bit_sharded","7ff802596b9d11940bd3362844eaa05dc8d782ce550e9c1ac001e47c1f7f2631"),
}

def check_manifest(model,rows):
    variant=VARIANTS[model]
    encoded=json.dumps(rows,sort_keys=True,separators=(",",":")).encode()
    if hashlib.sha256(encoded).hexdigest()!=variant.digest:
        raise ValueError("MAGI-2 manifest does not match selected model")
    return variant

def manifest(model):
    """Build the selected cloud packet locally. Never send the other variants."""
    rows=json.loads(Path(__file__).with_name("magi_files.json").read_bytes())
    if model!=QTIP:
        shards=json.loads(Path(__file__).with_name("magi_shards.json").read_bytes())
        rows=shards[model]+[row for row in rows if not row["file"].startswith("qtip_2bit_sharded/")]
    check_manifest(model,rows)
    return rows

def location(root,name):
    f=Path(name)
    if f.is_absolute() or ".." in f.parts:raise ValueError("model path")
    # ConvRot publishes shards at repository root. Isolate the local index and
    # filenames from the identically named W4A8 shards.
    if name.startswith(("model-","model.safetensors.index.")):
        return root/"diffusion_models"/VARIANTS["magi2_int8"].directory/f
    if name.startswith(("qtip_2bit_sharded/","w4a8_sharded/")):
        return root/"diffusion_models"/f
    kind=("diffusion_models" if name.startswith("audio_latent_stats") else
          "text_encoders" if name.startswith("qwen") else "loras" if name.startswith("loras/") else "vae")
    return root/kind/f.name

def stage(value):print("SG_STAGE MAGI-2 "+value,flush=True)

class InsufficientSpace(RuntimeError):
    pass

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

def install(root,rows,workers=6,*,model=QTIP):
    variant=check_manifest(model,rows)
    if not root.is_absolute() or root.name!="MAGI-2" or root.resolve()!=root:raise ValueError("root")
    root.mkdir(exist_ok=True,parents=True,mode=0o700)
    need=0
    for row in rows:
        p=location(root,row["file"])
        temp=p.with_suffix(p.suffix+".part")
        if not p.is_file() or p.stat().st_size!=row["size"]:
            partial=temp.stat().st_size if temp.is_file() else 0
            need+=row["size"]-(partial if partial<=row["size"] else 0)
    free=shutil.disk_usage(root).free
    stage(f"{variant.label} fetch {need/1e9:.2f} GB / free {free/1e9:.2f} GB")
    if free<need+3*1024**3:raise InsufficientSpace("storage")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i,_ in enumerate(pool.map(lambda x:fetch(root,x),sorted(rows,key=lambda x:x['size'])),1):
            stage(f"verified {i}/{len(rows)}")
    marker=root/variant.marker
    tmp=root/("verified-"+str(time.time_ns())+".tmp")
    with tmp.open("x") as out:json.dump(rows,out,indent=2)
    os.replace(tmp,marker)

if __name__=="__main__":
    rows=json.loads(Path(__file__).with_name("magi_files.json").read_bytes())
    model,root=(QTIP,sys.argv[1]) if len(sys.argv)==2 else sys.argv[1:]
    try:
        install(Path(root),rows,model=model)
    except InsufficientSpace:
        sys.exit(73)
