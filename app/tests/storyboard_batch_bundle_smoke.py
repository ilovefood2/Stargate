"""Actual bundle API, local synthetic passthrough clips, no inference or external service."""
from pathlib import Path
import fcntl,json,os,select,subprocess,sys,tempfile,time,urllib.request,urllib.parse,uuid
bundle=Path(sys.argv[1]).resolve();script=bundle/"Contents/Resources/studio_server.py"
with tempfile.TemporaryDirectory(prefix="sg-board-fixture-") as tmp:
    root=Path(tmp)/"project";home=Path(tmp)/"home";root.mkdir();home.mkdir()
    uploads=root/"StargateRuntime/uploads";uploads.mkdir(parents=True)
    name=uuid.uuid4().hex+".mp4"
    subprocess.run(["ffmpeg","-v","error","-nostdin","-f","lavfi","-i","color=c=blue:s=320x192:r=24:d=2","-c:v","libx264","-pix_fmt","yuv420p",str(uploads/name)],check=True)
    env={**os.environ,"HOME":str(home),"STARGATE_RAM":str(48<<30),"STARGATE_GPU":"Fixture"}
    proc=subprocess.Popen(["/usr/bin/python3","-ISBu",str(script),str(root)],cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        assert select.select([proc.stdout],[],[],12)[0];base=proc.stdout.readline().strip();assert base.startswith("http://127.0.0.1:")
        origin=urllib.parse.urlsplit(base);origin=f"{origin.scheme}://{origin.netloc}"
        def api(data):
            req=urllib.request.Request(base+"api/storyboard-batch",data=json.dumps(data).encode(),
                headers={"Content-Type":"application/json","Origin":origin})
            with urllib.request.urlopen(req,timeout=20) as response:return json.loads(response.read())
        shots=[dict(index=i,title=f"Fixture {i+1}",model="",params={"mode":"ref2v","prompt":""},
                    source=name,carry=0,slice=True,range={"start":i,"end":i+1},sound="",**{"pass":True}) for i in range(2)]
        req={"op":"prepare","request":uuid.uuid4().hex,"shots":shots,"merge":True,"relay":False,"cloud":{"provider":"local"}}
        for route,filename in (("model-license-wan.txt","Wan2.1-Apache-2.0.txt"),("model-license-ltx.txt","LTX-Video-2B-v0.9-RAIL-M.txt"),("model-license-sulphur.txt","MiniMax-H3-Community.txt"),("model-license-hunyuan.txt","Tencent-HunyuanVideo-Community.txt")):
            model_notice=bundle/"Contents/Resources/model_notices"/filename
            if model_notice.is_file():
                with urllib.request.urlopen(base+route,timeout=10) as response:assert response.read()==model_notice.read_bytes()
        preview=api(req);assert preview["count"]==2 and preview["paid_count"]==0
        assert not list((root/"outputs/Stargate").glob("*/video.mp4"))
        ticket=preview["ticket"];initial=api({"op":"confirm","ticket":ticket})["batch"];assert initial["count"]==2
        # New HTTP requests, no browser/client run loop controls the backend.
        time.sleep(.4)
        deadline=time.monotonic()+12
        while time.monotonic()<deadline:
            state=api({"op":"status"})["batch"]
            if state["status"] not in ("queued","running","stopping"):break
            time.sleep(.15)
        assert state["status"]=="done",state
        assert [s["status"] for s in state["shots"]]==["done","done"]
        assert state["output"] and len(list((root/"outputs/Stargate").glob("*/video.mp4")))==3
        assert api({"op":"confirm","ticket":ticket})["batch"]["id"]==state["id"]
        assert len(list((root/"outputs/Stargate").glob("*/video.mp4")))==3
        print("PASS · actual bundle: two local frozen excerpts queued once, persisted status, merged output, idempotent confirmation")
        # Simulate the original queue owner's shared file lock in this
        # isolated project. The running leaf belongs to another service,
        # so this actual HTTP API must not claim or report it as failed.
        runtime=root/"StargateRuntime";record=runtime/"storyboard-batch.json"
        fake="20261231-000100-aabbccdd"
        foreign=dict(schema=1,id=uuid.uuid4().hex,status="running",owner_session="fixture-foreign",
                     cloud={"provider":"hyperstack"},merge=False,relay=False,shots=[
                         {"title":"Foreign fixture","index":0,"status":"running","job":fake,"progress":0}])
        with (runtime/".storyboard-batch.lock").open("rb+") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            record.write_text(json.dumps(foreign))
            before=record.read_bytes()
            for _ in range(2):
                data=api({"op":"status","cloud":{"provider":"local"}})
                assert data["batch"]["id"]==state["id"] and data["batch"]["status"]=="done"
                assert data["conflict"]=="legacy_unknown"
                observed=data["other_batches"][0]
                assert observed["status"]=="running" and observed["owner_local"] is False
                assert observed["shots"][0]["job_local"] is False and observed["shots"][0]["progress"] is None
                with urllib.request.urlopen(base+"api/job/"+fake,timeout=10) as response:
                    unknown=json.loads(response.read())
                assert unknown["status"]=="unavailable" and unknown["owned"] is False
                assert record.read_bytes()==before
            assert len(list((root/"outputs/Stargate").glob("*/video.mp4")))==3
            foreign["status"]="done";foreign["shots"][0]["status"]="done"
            record.write_text(json.dumps(foreign))
            fcntl.flock(lock,fcntl.LOCK_UN)
        assert api({"op":"status"})["batch"]["status"]=="done"
        print("PASS · foreign batch remained live without local leaf, no duplicate jobs, terminal history preserved")
    finally:
        if proc.poll() is None:proc.terminate();proc.wait(timeout=10)
