"""Test the signed app's real localhost recovery entrypoints; synthetic PNGs only."""
import hashlib,json,os,select,struct,subprocess,sys,tempfile,urllib.error,urllib.parse,urllib.request,zlib
from pathlib import Path
bundle=Path(sys.argv[1]).resolve()
def png(w,h):
    def chunk(k,b):return struct.pack(">I",len(b))+k+b+struct.pack(">I",zlib.crc32(k+b)&0xffffffff)
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,0,0,0,0))+chunk(b"IDAT",zlib.compress((b"\x00"+b"\x80"*w)*h))+chunk(b"IEND",b"")
with tempfile.TemporaryDirectory(prefix="sg-sheet-recovery-bundle-") as t:
    base=Path(t).resolve();root=base/"project";home=base/"home";root.mkdir();home.mkdir()
    jobid="20261231-010000-ffffffff";job=root/"outputs/Stargate"/jobid
    folder=job/"sheet-recovery";folder.mkdir(mode=0o700,parents=True)
    original=root/"unrelated.txt";original.write_text("keep")
    meta=dict(mode="image",character_sheet=True,width=1440,height=1088,prompt="Synthetic gray fixture",seed=42,steps=40,image_engine="generate",backend="cloud")
    (job/"job.json").write_text(json.dumps(meta))
    def entry(kind,i,w,h):
        payload=png(w,h);digest=hashlib.sha256(payload).hexdigest()
        name=f"{kind}-{i}-{digest[:24]}.png";(folder/name).write_bytes(payload);(folder/name).chmod(0o600)
        return dict(file=name,size=[w,h],sha256=digest)
    accepted=[dict(index=i,raw=entry("raw",i,640,1088),panel=entry("panel",i,512,864),method="crop",padded=False) for i in range(3)]
    candidate=dict(index=3,raw=entry("candidate",3,640,1088),reason="无法确认全身姿势",seed=53)
    receipt=dict(schema=1,scope="a"*64,requested=[1440,1088],actual=[2048,864],accepted=accepted,candidates=[candidate],attempts=[1,1,1,3])
    (folder/"checkpoint.json").write_text(json.dumps(receipt));(folder/"checkpoint.json").chmod(0o600)
    proc=subprocess.Popen(["/usr/bin/python3","-ISBu",str(bundle/"Contents/Resources/studio_server.py"),str(root)],cwd=root,
                          env={**os.environ,"HOME":str(home),"STARGATE_RAM":str(48*1024**3),"STARGATE_GPU":"Fixture"},
                          stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
    try:
        assert select.select([proc.stdout],[],[],15)[0]
        url=proc.stdout.readline().strip();assert url.startswith("http://127.0.0.1:")
        u=urllib.parse.urlsplit(url);origin=f"{u.scheme}://{u.netloc}"
        def api(route,body=None,raw=False):
            req=urllib.request.Request(url+"api/"+route,data=None if body is None else json.dumps(body).encode(),
                                      headers={} if body is None else {"Content-Type":"application/json","Origin":origin})
            with urllib.request.urlopen(req,timeout=45) as resp:return resp.read() if raw else json.loads(resp.read())
        def fails(route,body=None):
            try:api(route,body)
            except urllib.error.HTTPError:return
            raise AssertionError("unsafe request accepted: "+route)
        data=api("images")
        assert data["unfinished"]["sheet_recovery"]["remaining"]==1
        assert data["recoverable"]["sheet_recovery"]["accepted"][2]["index"]==2
        assert not data["items"]
        name=candidate["raw"]["file"]
        assert api("sheet-recovery/"+jobid+"/"+name,raw=True)==(folder/name).read_bytes()
        fails("sheet-recovery/"+jobid+"/job.json")
        fails("sheet-recovery/manual-finish",dict(job=jobid,candidate=name,confirmed=False))
        fails("sheet-recovery/manual-finish",dict(job=jobid,candidate=name,confirmed=True)) # genuine Vision on non-person gray PNG fails closed
        assert not list(root.glob("outputs/Stargate/*/image.png"))
        fails("sheet-recovery/discard",dict(job=jobid,confirmed=False))
        assert (folder/name).exists()
        assert api("sheet-recovery/discard",dict(job=jobid,confirmed=True))["ok"]
        assert original.read_text()=="keep" and (job/"job.json").is_file()
        assert not folder.exists() and api("images")["recoverable"] is None
        print("PASS actual signed bundle: explicit preview, unconfirmed/manual gray-candidate rejection, safe discard; no generation.")
    finally:
        if proc.poll() is None:proc.terminate();proc.wait(timeout=10)
