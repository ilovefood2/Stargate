"""Manage the six bundled, text-only workflows. No downloads or user-supplied paths."""
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import threading
import time
import zipfile

ROOT = Path(__file__).with_name("skills")
CATALOG = {s["id"]: s for s in json.loads((ROOT / "catalog.json").read_text("utf8"))}
LOCK = threading.Lock()
CLIENTS = {
    "codex": ("Codex", ".codex"), "opencode": ("OpenCode", ".config/opencode"),
    "claude": ("Claude Code", ".claude"), "cursor": ("Cursor", ".cursor"),
    "agents": ("Agents", ".agents"), "hermes": ("Hermes", ".hermes"),
    "dsh": ("DeepSeek Harness", ".dsh"), "hgs": ("Harness HGS", ".dsh-hgs"),
    "workbuddy": ("WorkBuddy", ".workbuddy"), "qoder": ("Qoder", ".qoder"),
    "zcode": ("ZCode", ".zcode"), "doubao": ("Doubao", "Doubao"),
    "doubaowork": ("DoubaoWork", "DoubaoWork")
}

def folder(client):
    base = Path.home() / CLIENTS[client][1]
    env = {"codex":"CODEX_HOME", "hermes":"HERMES_HOME"}.get(client)
    if env and os.getenv(env) and Path(os.environ[env]).is_absolute():
        base = Path(os.environ[env])
    if client == "opencode" and os.getenv("XDG_CONFIG_HOME","").startswith("/"):
        base = Path(os.environ["XDG_CONFIG_HOME"]) / "opencode"
    if client=="qoder" and (Path.home()/".qoder-cn").is_dir():
        base=Path.home()/".qoder-cn"
    return base / "skills"

def require(ok):
    if not ok:
        raise ValueError("Invalid skill, action or destination")

def bundle(key):
    require(key in CATALOG)
    return {"SKILL.md": (ROOT/key/"SKILL.md").read_bytes(),
            "example.md": (ROOT/key/"example.md").read_bytes(),
            "VERSION": (CATALOG[key]["version"]+"\n").encode()}

def installed(path, key):
    if path.is_symlink():
        return "conflict", ""
    if not path.exists():
        return "missing", ""
    doc = path / "SKILL.md"
    if not path.is_dir() or doc.is_symlink() or not doc.is_file() or doc.stat().st_size>1024*1024:
        return "conflict", ""
    if not re.search(r"(?m)^name: "+re.escape(key)+r"\s*$",doc.read_text("utf8",errors="replace")):
        return "conflict", ""
    files=bundle(key)
    if any(x.name not in files or x.is_symlink() or not x.is_file() or x.stat().st_size>1024*1024 for x in path.iterdir()):
        return "conflict", ""
    version=(path/"VERSION").read_text("utf8",errors="replace").strip()[:32] if (path/"VERSION").exists() else ""
    same=all((path/k).is_file() and (path/k).read_bytes()==v for k,v in files.items())
    return ("current" if same else "changed"), version

def snapshots(base,key):
    require(not base.is_symlink())
    if not base.is_dir():
        return []
    return sorted((d for d in base.iterdir() if re.fullmatch(r"[0-9]+-[0-9a-f]{8}",d.name)
                   and installed(d,key)[0] in ("current","changed")),reverse=True)

def change(runtime,client,key,op):
    root=folder(client)
    path=root/key
    state,_=installed(path,key)
    require(not root.is_symlink() and state!="conflict")
    if op=="install" and state=="current":
        return
    if op=="remove":
        require(state!="missing")
    base=runtime/"skill-backups"/client/key
    require(all(not p.is_symlink() for p in (base,base.parent,base.parent.parent)))
    files=bundle(key)
    if op=="restore":
        copies=snapshots(base,key)
        require(copies)
        files={f.name:f.read_bytes() for f in copies[0].iterdir()}
    root.mkdir(parents=True,exist_ok=True)
    # Keep staging out of the client's scan path. Backup first, including edits.
    with tempfile.TemporaryDirectory(dir=root.parent,prefix=".stargate-") as tmp:
        temp=Path(tmp)/key
        temp.mkdir()
        for file,data in files.items():
            (temp/file).write_bytes(data)
        old=None
        if state!="missing":
            base.mkdir(parents=True,exist_ok=True)
            old=base/(str(time.time_ns())+"-"+secrets.token_hex(4))
            # Cross-volume directories cannot be renamed atomically. Refuse without touching the target.
            path.rename(old)
        try:
            if op!="remove":
                temp.rename(path)
        except Exception:
            if old:old.rename(path)
            raise

def handle(body,runtime):
    with LOCK:
        op=body.get("action","list")
        client=body.get("client","codex")
        key=body.get("id")
        require(client in CLIENTS)
        if op=="read":
            files=bundle(key)
            return dict(text=files["SKILL.md"].decode(),example=files["example.md"].decode())
        if op=="export":
            require(key in CATALOG or key=="all")
            exports=runtime/"skill-exports"
            require(not exports.is_symlink())
            exports.mkdir(parents=True,exist_ok=True)
            archive=exports/(key+"-"+secrets.token_hex(4)+".zip")
            with zipfile.ZipFile(archive,"x",zipfile.ZIP_DEFLATED) as zipout:
                for name in (CATALOG if key=="all" else [key]):
                    for file,data in bundle(name).items():
                        zipout.writestr(name+"/"+file,data)
            return dict(file=archive.name,path=str(archive))
        if op!="list":
            require(op in ("install","remove","restore") and key in CATALOG)
            change(runtime,client,key,op)
        root=folder(client)
        items=[]
        for name,info in CATALOG.items():
            state,version=installed(root/name,name)
            backup=runtime/"skill-backups"/client/name
            items.append(dict(info,state=state,installed=version,backups=len(snapshots(backup,name))))
        clients=[dict(id=k,label=v[0],detected=folder(k).parent.is_dir()) for k,v in CLIENTS.items()]
        return dict(items=items,path=str(root),clients=clients)
