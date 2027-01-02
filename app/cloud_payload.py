"""RunPod sends this module. No local paths, credentials or project imports."""
def render_packet(packet, persistent, limit):
    import base64
    import io
    import os
    import re
    import subprocess
    import sys
    import tempfile
    import zipfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(packet,validate=True))) as z:
            for name in z.namelist():
                if not re.fullmatch(r"(?:worker|magi_fetch|tela_worker|tela_sm80|moss_cuda|video_worker|cuda_workbench|cuda_media|cuda_optim|cuda_weights|cuda_reuse|encoder_merge|cuda_diagnostics)\.py|state\.safetensors|magi_files\.json|magi_install\.sh|input\d+\.(?:png|mp4|wav|latent)|job\.json|(?:first|last|ref[0-8])\.png",name):
                    raise ValueError("Invalid packet")
                (root/name).write_bytes(z.read(name))
        env = dict(os.environ, SG_MODEL_DIR="/sg-models/h3" if persistent else str(root/"weights"))
        # Never return the worker's stderr (dependency messages can include private data).
        run = subprocess.run([sys.executable,"-Iu","worker.py"],cwd=root,env=env,
                             capture_output=True,timeout=limit)
        steps = re.findall(rb"(?m)^SG_STAGE ([A-Za-z0-9 ]{1,48})$",run.stdout)
        stage = steps[-1].decode() if steps else "GPU check"
        if run.returncode or stage!="complete":
            info={"failed":stage}
            helper=root/"cuda_diagnostics.py"
            if helper.is_file():
                import runpy
                diag=runpy.run_path(str(helper))
                # A bounded single event; never return stdout/stderr.
                phase="startup"
                for line in run.stdout[-65536:].splitlines():
                    phase=diag["safe_phase"](line,phase)
                    row=diag["parse"](line)
                    if row:info["diagnostic"]=row
                if "diagnostic" not in info:
                    row=diag["exit_record"](run.returncode,phase)
                    if row:info["diagnostic"]=row
            return info
        if (root/"result.zip").is_file():
            return {"bundle":base64.b64encode((root/"result.zip").read_bytes()).decode("ascii")}
        return {"result":base64.b64encode((root/"result.mp4").read_bytes()).decode("ascii")}
