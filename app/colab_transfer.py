"""Split transfers below Jupyter's per-request limit. Never put user data into notebook code."""
from pathlib import Path
import asyncio
import hashlib
import re
import secrets

CHUNK = 24*1024**2
LIMIT = 16*1024**3


async def transfer(call,cfg,stage,fail):
    # Keep weights outside this per-job namespace. Even after an interrupted
    # transfer a later job cannot read a previous upload or result.
    prefix="sg-"+secrets.token_hex(8)
    try:
        await _transfer(call,cfg,stage,fail,prefix)
    except BaseException:
        if cfg.get("web"):
            # Never stop or interrupt a notebook we did not create. If its
            # kernel is idle, remove only this job's random transfer namespace.
            clean=f"""import pathlib,shutil
for root in set(p.resolve() for p in map(pathlib.Path,['.','/content','/'])):
    for pattern in ['{prefix}-in-*.bin','{prefix}-out-*.bin']:
        for part in root.glob(pattern):part.unlink(missing_ok=True)
    work=root/'{prefix}-work'
    if work.is_dir() and not work.is_symlink():shutil.rmtree(work)
print('SG_CLEANED')
"""
            try:
                await asyncio.wait_for(call("exec","--timeout","120",code=f"exec({clean!r}, {{}})\n"),18)
            except Exception:pass
        raise


async def _transfer(call,cfg,stage,fail,prefix):
    packet=Path("input.zip")
    length=packet.stat().st_size
    if not 0<length<=LIMIT:raise fail("Colab 传输包超出 16 GiB")
    digest=hashlib.sha256()
    count=(length+CHUNK-1)//CHUNK
    block=Path("transfer.bin")
    with packet.open("rb") as f:
        for i in range(count):
            stage(f"Colab · 上传 {i+1}/{count}")
            data=f.read(CHUNK)
            digest.update(data)
            block.write_bytes(data)
            await call("upload",str(block),f"{prefix}-in-{i}.bin")
    block.unlink()
    cache="/content/drive/MyDrive/Stargate-H3/models" if cfg["cache"] else "/content/sg-models"
    stage("Colab · 检查权重并运行工作台")
    code=f"""import hashlib, os, sys, zipfile, subprocess, pathlib, shutil
root=next(p for p in map(pathlib.Path,['.','/content','/']) if (p/'{prefix}-in-0.bin').is_file()).resolve()
work=root/'{prefix}-work'
work.mkdir()
pack=work/'input.zip'
with pack.open('xb') as f:
    for i in range({count}):
        chunk=root/f'{prefix}-in-{{i}}.bin'
        with chunk.open('rb') as src: shutil.copyfileobj(src,f)
        chunk.unlink()
with pack.open('rb') as f:
    verify=hashlib.sha256()
    while buf:=f.read(4194304): verify.update(buf)
    if verify.hexdigest()!='{digest.hexdigest()}': raise RuntimeError('Upload checksum mismatch')
with zipfile.ZipFile(pack) as z: z.extractall(work)
pack.unlink()
cache=pathlib.Path({cache!r})
if {bool(cfg['cache'])} and not cache.parents[1].is_dir(): raise RuntimeError('Drive is unavailable')
env=dict(os.environ,SG_MODEL_DIR=str(cache))
# An inherited OS stdout is not a Jupyter IOPub stream. Forward only
# worker markers through the notebook thread; never print package logs.
import threading, signal, runpy
diagfile=work/'cuda_diagnostics.py'
diag=runpy.run_path(str(diagfile)) if diagfile.is_file() else None
with subprocess.Popen([sys.executable,'-Iu','worker.py'],cwd=work,env=env,
                      stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True) as worker:
    def stop_job():
        if worker.poll() is None:
            try:os.killpg(worker.pid,signal.SIGKILL)
            except ProcessLookupError:pass
    deadline=threading.Timer({cfg["minutes"]*60 if cfg.get("web") else 0},stop_job)
    if {bool(cfg.get("web"))}:deadline.start()
    try:
        diagnostic_sent=False
        last_phase="startup"
        for line in iter(lambda:worker.stdout.readline(131072),b''):
            if diag and line.startswith(b'SG_DIAG '):
                if diagnostic_sent:continue
                row=diag['parse'](line.rstrip(b'\\r\\n'))
                safe=diag['wire'](row)
                if safe:
                    print(safe.decode('ascii'),flush=True)
                    diagnostic_sent=True
            elif line.startswith((b'SG_STAGE ',b'SG_PREVIEW ')):
                if diag:last_phase=diag['safe_phase'](line.rstrip(b'\\r\\n'),last_phase)
                print(line.decode('utf-8','replace').strip(),flush=True)
        status=worker.wait()
        if status:
            if diag and not diagnostic_sent:
                safe=diag['wire'](diag['exit_record'](status,last_phase))
                if safe:print(safe.decode('ascii'),flush=True)
            raise RuntimeError("Stargate worker failed")
    finally:
        deadline.cancel()
        stop_job()
with (work/'result.zip').open('rb') as src:
    md=hashlib.sha256()
    n=0
    while data:=src.read({CHUNK}):
        md.update(data)
        (root/f'{prefix}-out-{{n}}.bin').write_bytes(data)
        n+=1
shutil.rmtree(work)
print('SG_RESULT_COUNT',n)
print('SG_DIGEST',md.hexdigest())
"""
    # A persistent IPython kernel must not retain job variables or the last block.
    out=await call("exec","--timeout","0",code=f"exec({code!r}, {{}})\n",stream=True)
    n=re.search(r"SG_RESULT_COUNT\s+([0-9]+)",out)
    sha=re.search(r"SG_DIGEST\s+([a-f0-9]{64})",out)
    if not n or not sha or not 1<=int(n[1])<=(LIMIT+CHUNK-1)//CHUNK:
        raise fail("Colab 未返回有效的视频或图片清单")
    total=int(n[1])
    digest=hashlib.sha256()
    with Path("result.zip").open("xb") as f:
        for i in range(total):
            stage(f"Colab · 下载 {i+1}/{total}")
            await call("download",f"{prefix}-out-{i}.bin",str(block))
            if not block.is_file() or not 0<block.stat().st_size<=CHUNK:raise fail("下载分片无效")
            data=block.read_bytes()
            block.unlink()
            f.write(data)
            digest.update(data)
    if digest.hexdigest()!=sha[1]:raise fail("Colab 返回文件校验失败")
    if cfg.get("keep"):
        stage("Colab · 清理本次素材和成片，保留模型缓存")
        cleanup=f"""import pathlib
root=next(p for p in map(pathlib.Path,['.','/content','/']) if (p/'{prefix}-out-0.bin').is_file()).resolve()
for i in range({total}):
    (root/f'{prefix}-out-{{i}}.bin').unlink()
print('SG_CLEANED')
"""
        out=await call("exec","--timeout","120",code=f"exec({cleanup!r}, {{}})\n")
        if "SG_CLEANED" not in out:raise fail("未确认远端任务文件已清理，请检查 Colab 环境")
