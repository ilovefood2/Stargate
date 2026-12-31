"""Optional, single-user Linux SSH warm engine. Only the locked SSH runner
can start jobs. No listening TCP port, output log, prompt or asset file here.
"""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import select
import signal
import socket
import subprocess as sp
import sys
import time

IDLE=90
LIMIT=128<<10


def serve(exe,key):
    # One private socket per SSH account. The SSH render lock serializes
    # clients. Eagerly release the process group on client loss or error.
    os.umask(0o077)
    sock=Path("warm.sock")
    child=None
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(sock))
        try:
            listener.listen(1)
            listener.settimeout(IDLE)
            print("ready",flush=True)
            while True:
                try:conn,_=listener.accept()
                except socket.timeout:return
                with conn:
                    conn.settimeout(10)
                    with conn.makefile("rb") as src:
                        line=src.readline(LIMIT+1)
                    if len(line)>LIMIT or not line.endswith(b"\n"):return
                    if line==b"stop\n":return
                    req=json.loads(line)
                    if req.pop("key")!=key:
                        conn.sendall(b"replace\n")
                        return
                    work=Path(req["work"])
                    if not (work.parent==Path.cwd().parent and work.name.startswith("job-")
                            and work.is_dir() and not work.is_symlink() and work.stat().st_uid==os.getuid()
                            and req["args"][:3]==["--offline","--metadata","none"]):return
                    if child is None:
                        child=sp.Popen([exe,"sg-loop"],stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.STDOUT,
                                       start_new_session=True)
                        conn.sendall(b"cold\n")
                    else:conn.sendall(b"warm\n")
                    child.stdin.write(json.dumps(req).encode()+b"\n")
                    child.stdin.flush()
                    pending=b""
                    while True:
                        # Keep the idle deadline separate from an active job.
                        # Closing the SSH worker closes this socket immediately.
                        readable=select.select([conn,child.stdout],[],[],30)[0]
                        if conn in readable:return
                        if not readable:continue
                        data=os.read(child.stdout.fileno(),65536)
                        if not data:return
                        lines=(pending+data).replace(b"\r",b"\n").split(b"\n")
                        pending=lines.pop()[-65536:]
                        done=False
                        for row in lines:
                            if row==b"SG_RENDER_COMPLETE":
                                done=True
                                break
                            match=re.search(rb"(?i)\b(?:step|denoise|sampling)\s*[:= ]*(\d{1,4})\s*/\s*(\d{1,4})\b",row)
                            if match:conn.sendall(b"step "+match[1]+b"/"+match[2]+b"\n")
                        if done:
                            conn.sendall(b"done\n")
                            break
                    del req,lines,pending,data,line
        finally:
            if child is not None:
                with contextlib.suppress(ProcessLookupError):os.killpg(child.pid,signal.SIGKILL)
                child.wait(timeout=8)
            sock.unlink(missing_ok=True)


def connect(root,exe,key):
    sock=str(root/"warm.sock")
    client=socket.socket(socket.AF_UNIX)
    try:
        try:client.connect(sock)
        except (FileNotFoundError,ConnectionRefusedError):
            Path(sock).unlink(missing_ok=True)
            # Keep the helper independent of the caller's temporary directory.
            env=dict(os.environ,HOME=str(root),TMPDIR=str(root),TELA_CACHE=str(root),
                     XDG_CACHE_HOME=str(root),CUDA_CACHE_DISABLE="1",PYTHONDONTWRITEBYTECODE="1")
            daemon=sp.Popen([sys.executable,"-IBu",str(Path(__file__).resolve()),str(exe),key],
                            stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.DEVNULL,
                            start_new_session=True,env=env,cwd=root)
            # close the read end once the daemon has started listening
            with daemon.stdout:
                if not select.select([daemon.stdout],[],[],10)[0] or daemon.stdout.readline()!=b"ready\n":
                    daemon.kill()
                    daemon.wait()
                    raise RuntimeError("Cannot start private tela session")
            client.close()
            client=socket.socket(socket.AF_UNIX)
            client.connect(sock)
        return client
    except BaseException:
        client.close()
        raise


def run(exe,argv,stage):
    root=Path(os.environ["SG_TELA_BUILD_ROOT"])
    if exe.parents[3]!=root or argv[0]!="render":
        raise RuntimeError("Warm engine requires a cached build")
    # A different build, driver, device or helper must retire the prior engine.
    key=hashlib.sha256(Path(__file__).read_bytes()+str(exe).encode()+os.environ["SG_GPU_UUID"].encode()
                       +(exe.parent.parent.parent/"manifest.json").read_bytes()).hexdigest()
    payload=json.dumps(dict(key=key,work=str(Path.cwd()),path=os.environ["PATH"],
                            args=argv[1:]+["--preview","off"])).encode()+b"\n"
    if len(payload)>LIMIT:raise ValueError("Oversized session request")
    for attempt in range(2):
        with connect(root,exe,key) as client:
            client.sendall(payload)
            with client.makefile("rb") as src:
                first=src.readline(32)
                if first==b"replace\n" and not attempt:
                    for _ in range(100):
                        if not (root/"warm.sock").exists():break
                        time.sleep(.1)
                    continue
                if first not in (b"cold\n",b"warm\n"):raise RuntimeError("Invalid session")
                stage("tela engine "+first.decode().strip())
                for line in src:
                    if line==b"done\n":return
                    if re.fullmatch(rb"step \d{1,4}/\d{1,4}\n",line):stage(line.decode().strip())
                raise RuntimeError("Warm render interrupted")


if __name__=="__main__":
    serve(sys.argv[1],sys.argv[2])
