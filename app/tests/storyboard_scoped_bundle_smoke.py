"""Actual bundled loopback API against an isolated legacy lock and verified-node fixtures.

Optional second argument is a locally authorized private portable ZIP. It is
read into the isolated temporary project only; the test prints counts, never
media, prompt, node addresses, fingerprints, or capability URLs. No provider
connections, model installation, or generation requests.
"""
import fcntl,json,os,select,subprocess,sys,tempfile,urllib.request,uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import ssh_node
from test_storyboard_bundle import fixture,archive

app=Path(sys.argv[1]).resolve()
server=app/"Contents/Resources/studio_server.py"
def node(gpu,letter,digit):
    target=dict(address="ubuntu@fixture-"+letter.lower()+".invalid",port=22,fingerprint="SHA256:"+letter*43)
    uuid="GPU-"+digit*8+"-"+digit*4+"-"+digit*4+"-"+digit*4+"-"+digit*12
    return ssh_node.normalize(dict(target=target,python="3.12.1",disk=400<<30,cards=[
        dict(index=0,gpu=gpu,uuid=uuid,total=81920 if gpu=="H100" else 46068,free=45000,driver=570)]),"hyperstack")

with tempfile.TemporaryDirectory(prefix="sg-scoped-http-fixture-") as tmp:
    d=Path(tmp);root=d/"project";runtime=root/"StargateRuntime";home=d/"home";history=root/"outputs"/"Stargate"
    runtime.mkdir(parents=True);history.mkdir(parents=True);home.mkdir()
    old,new=node("H100","H","1"),node("A6000","A","2")
    profile=runtime/"hyperstack-ssh.json";profile.write_text(json.dumps(new));profile.chmod(0o600)
    cfg=dict(provider="hyperstack",node_id=old["id"],gpu="H100",index=0,profile="workbench",minutes=60,rate=.5,cache=True)
    key="20270101-000000-aaaaaaaa";job=history/key;job.mkdir();packet=job/".video-fixture";packet.mkdir()
    (job/"job.json").write_text(json.dumps({"cloud_render":cfg}))
    (packet/"options.json").write_text(json.dumps(dict(cfg,link=dict(target=old["target"],uuid=old["cards"][0]["uuid"]))))
    record=runtime/"storyboard-batch.json"
    legacy=dict(schema=1,id=uuid.uuid4().hex,status="running",cloud=cfg,merge=False,relay=False,created=1,plans=[],
                owner_session="old-window-fixture",shots=[dict(title="Synthetic old shot",index=i,status="running" if i==0 else "queued",job=key if i==0 else None) for i in range(4)])
    record.write_text(json.dumps(legacy));original=record.read_bytes();default=profile.read_bytes()
    gate=runtime/".storyboard-batch.lock";gate.touch(mode=0o600)
    with gate.open("rb+") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        env=dict(os.environ,HOME=str(home),STARGATE_GPU="Fixture",STARGATE_RAM=str(48<<30))
        env.pop("STARGATE_HYPERSTACK_SESSION",None);env.pop("STARGATE_DEEPINFRA_SESSION",None)
        with tempfile.TemporaryFile(mode="w+") as log:
            proc=subprocess.Popen(["/usr/bin/python3","-ISBu",str(server),str(root)],cwd=root,env=env,stdout=subprocess.PIPE,stderr=log,text=True)
            try:
                assert select.select([proc.stdout],[],[],15)[0],"Server did not start"
                base=proc.stdout.readline().strip();assert base.startswith("http://127.0.0.1:")
                origin="/".join(base.split("/")[:3])
                def request(route,body=None,mime="application/json"):
                    raw=None if body is None else body if isinstance(body,bytes) else json.dumps(body).encode()
                    req=urllib.request.Request(base+"api/"+route,data=raw,headers={"Origin":origin,"Content-Type":mime})
                    with urllib.request.urlopen(req,timeout=30) as response:return json.load(response)
                selected=dict(provider="hyperstack",gpu="A6000",index=0,node_id=new["id"])
                state=request("storyboard-batch",{"op":"status","cloud":selected})
                assert state["batch"] is None and state["conflict"]=="" and state["other_batches"][0]["gpu"]=="H100"
                active_before=request("health")["active"];tasks_before=request("tasks")["items"]
                assert active_before==[]
                payload=Path(sys.argv[2]).read_bytes() if len(sys.argv)>2 else archive(*fixture())
                preview=request("storyboard-bundle-preview",payload,"application/zip")
                assert preview["total_frames"]==241 and len(preview["anchors"])==10
                result=request("storyboard-bundle-import?digest="+preview["digest"],payload,"application/zip")
                assert len(result["assets"])==10 and result["manifest"]==preview["manifest"]
                assert request("health")["active"]==active_before and request("tasks")["items"]==tasks_before
                assert record.read_bytes()==original and profile.read_bytes()==default
                assert len(list((runtime/"hyperstack-sessions").glob("*.json")))==1
                # A terminal update from the old renderer does not create
                # an own batch, mutate the import, or select historical output.
                legacy["status"]="done";legacy["shots"][0]["status"]="done";record.write_text(json.dumps(legacy))
                fcntl.flock(lock,fcntl.LOCK_UN)
                state=request("storyboard-batch",{"op":"status","cloud":selected})
                assert state["batch"] is None and state["other_batches"]==[] and state["conflict"]==""
                assert all((runtime/"uploads"/name).is_file() for name in result["assets"].values())
                assert request("health")["active"]==[]
                print("PASS · actual bundle: legacy H100 held, A6000 recognized independent, 3 shots/10 anchors/241 frames imported locally and isolated; no jobs")
            finally:
                if proc.poll() is None:proc.terminate();proc.wait(timeout=10)
