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
    env=dict(os.environ,HOME=str(home),HF_HOME=str(home/"hf"),STARGATE_RAM=str(48*1024**3),STARGATE_GPU="Fixture")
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
            script=get("app.js").decode()
            assert 'workspaceTools' in script and 'loadCatalog' in script
            assert 'id="imRecoveryActions"' not in script
            assert 'id="imRecovery"' in script and 'id="imReviewRecovery"' in script
            assert "配置图片云端环境…" in script
            css=get("style.css").decode()
            assert ".im-footer > :is(#imRecovery,#imReviewRecovery){width:100%" in css
            assert b'#workflowSummary' in get("workbench_ux.css")
            print("PASS · actual bundled server, empty project setup, unified catalog, task/history, system and UI resources")
        finally:
            # Only the process started for this empty fixture can be stopped.
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)
