"""Exercise the actual bundled loopback entrypoint without launching UI or models.

Usage: /usr/bin/python3 app/tests/ux_bundle_smoke.py Stargate.app
"""
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import urllib.request

bundle=Path(sys.argv[1]).resolve()
server=bundle/"Contents/Resources/studio_server.py"
assert server.is_file(), "Bundle missing studio_server.py"
with tempfile.TemporaryDirectory(prefix="stargate-ux-smoke-") as tmp:
    root=Path(tmp)/"project"
    home=Path(tmp)/"home"
    root.mkdir();home.mkdir()
    env=dict(os.environ,STARGATE_RELAY_KEY="native-fixture",HOME=str(home),HF_HOME=str(home/"hf"),STARGATE_RAM=str(48*1024**3),STARGATE_GPU="Fixture")
    with tempfile.TemporaryFile(mode="w+") as log:
        proc=subprocess.Popen(["/usr/bin/python3","-ISBu",str(server),str(root)],cwd=root,env=env,
                              stdout=subprocess.PIPE,stderr=log,text=True)
        try:
            assert select.select([proc.stdout],[],[],15)[0], "Server startup timeout"
            url=proc.stdout.readline().strip()
            assert url.startswith("http://127.0.0.1:"),"Local server failed to start"
            def get(path):
                with urllib.request.urlopen(url+path,timeout=6) as response:
                    assert response.status==200
                    return response.read()
            def api(route):return json.loads(get("api/"+route))
            health=api("health")
            assert health["active"]==[] and not health["comfy_connected"],"Empty fixture should not load a model"
            catalog=api("catalog")
            assert all(isinstance(catalog[k],list) for k in ("models","loras","text_encoders","vae"))
            assert isinstance(catalog["paths"],dict)
            assert api("tasks")["items"]==[] and api("history")["items"]==[]
            assert api("system")["ok"]
            assert b'workbench_ux.css' in get("index.html")
            assert b'director.css' in get("index.html") and b'#sgDirectorPanel' in get("director.css")
            script=get("app.js").decode()
            assert "window.openDirector" in script and "const directorPlan" in script
            assert 'relayStatus' in script and 'relayFile' in script
            clip=Path(tmp)/"fixture.mp4"
            clip.write_bytes(b"test input for file picker")
            req=urllib.request.Request(url+"api/relay-import",data=json.dumps(dict(source=str(clip))).encode(),
                                       headers={"Origin":url.rsplit("/",2)[0],"Content-Type":"application/json"})
            try:urllib.request.urlopen(req,timeout=5)
            except urllib.error.HTTPError as exc:assert exc.code==400
            else:raise AssertionError("untrusted file path accepted")
            req.add_header("X-Stargate-Picker","native-fixture")
            with urllib.request.urlopen(req,timeout=6) as response:
                token=json.load(response)
                assert set(token)=={"path","ticket"} and str(clip) not in str(token)
                assert (root/"StargateRuntime"/"uploads"/token["path"]).read_bytes()==clip.read_bytes()
            assert 'workspaceTools' in script and 'loadCatalog' in script
            assert 'id="imRecoveryActions"' not in script
            assert 'id="imRecovery"' in script and 'id="imReviewRecovery"' in script
            assert "配置图片云端环境…" in script
            css=get("style.css").decode()
            assert ".im-footer > :is(#imRecovery,#imReviewRecovery){width:100%" in css
            assert b'#workflowSummary' in get("workbench_ux.css")
            # Genuine packaged HTTP entrypoint, with synthetic bounded PNGs only.
            sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
            from test_storyboard_bundle import fixture,archive
            manifest,images=fixture();payload=archive(manifest,images)
            def postzip(route):
                req=urllib.request.Request(url+"api/"+route,data=payload,method="POST",
                                           headers={"Content-Type":"application/zip","Origin":"/".join(url.split("/")[:3])})
                with urllib.request.urlopen(req,timeout=30) as response:
                    assert response.status==200
                    return json.load(response)
            assert not list(root.rglob("*.png"))
            preview=postzip("storyboard-bundle-preview")
            assert preview["total_frames"]==241 and len(preview["anchors"])==10
            assert not list(root.rglob("*.png")) and api("health")["active"]==[]
            imported=postzip("storyboard-bundle-import?digest="+preview["digest"])
            assert preview["manifest"]==imported["manifest"] and len(imported["assets"])==10
            assert all(any(path.name==name for path in root.rglob(name)) for name in imported["assets"].values())
            assert api("health")["active"]==[] and api("tasks")["items"]==[]
            print("PASS · actual bundled server, empty project setup, imports 241-frame portable storyboard without tasks, and UI resources")
        finally:
            # Only the process started for this empty fixture can be stopped.
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)
