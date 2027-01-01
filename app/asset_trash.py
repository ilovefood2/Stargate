"""Reference-aware, recoverable removal of project-owned media copies only."""
from collections import Counter
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import threading

import materials
from pipeline import CLEAN, require

JOB_DIR=re.compile(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{8}")
ID_IN_TEXT=re.compile(r"(?<![a-f0-9])[a-f0-9]{32}\.[a-z0-9]{2,6}(?![a-z0-9])")
LOCK_ERROR="正在使用或保存素材，请稍后再试。"
REF_ERROR="无法完整检查素材引用，已阻止移除。请检查项目记录。"
PATH_ERROR="素材路径或文件状态异常，已阻止移除。"


def ids(value):
    """Find opaque media IDs without exposing or returning prompt text."""
    found=set()
    todo=[value]
    while todo:
        item=todo.pop()
        if isinstance(item,str):
            for match in ID_IN_TEXT.finditer(item):
                name=match.group()
                if name.rsplit(".",1)[1] in materials.MIME:found.add(name)
        elif isinstance(item,dict):todo.extend(item.values());todo.extend(item.keys())
        elif isinstance(item,(list,tuple)):todo.extend(item)
    return found


def protected_ids(body):
    require(isinstance(body,dict) and set(body)=={"current","saved"},"素材草稿引用检查无效，请刷新。")
    result=[]
    for key in ("current","saved"):
        paths=body[key]
        require(isinstance(paths,list) and len(paths)<=4000,"素材草稿引用检查无效，请刷新。")
        for name in paths:materials.content_type(name)
        result.append(("draft",set(paths)))
    return result


def _lock_fd(path):
    require(path.parent.is_dir() and not path.parent.is_symlink(),PATH_ERROR)
    try:fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_CLOEXEC|os.O_NOFOLLOW,0o600)
    except OSError as exc:raise ValueError(PATH_ERROR) from exc
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd);raise ValueError(PATH_ERROR)
    return fd


@contextmanager
def access(runtime,exclusive=False):
    """Updates/admission share; Trash takes exclusive project media access."""
    fd=_lock_fd(Path(runtime)/".media-access.lock")
    try:
        try:fcntl.flock(fd,(fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)|fcntl.LOCK_NB)
        except BlockingIOError as exc:raise ValueError(LOCK_ERROR) from exc
        yield
    finally:os.close(fd)


class SessionLease:
    """Prevent new-version windows starting during an exclusive Trash review."""
    def __init__(self,runtime):
        self.fd=_lock_fd(Path(runtime)/".media-sessions.lock")
        self.guard=threading.Lock()
        try:fcntl.flock(self.fd,fcntl.LOCK_SH|fcntl.LOCK_NB)
        except OSError as exc:
            os.close(self.fd);raise ValueError(LOCK_ERROR) from exc

    @contextmanager
    def exclusive(self):
        with self.guard:
            try:
                try:fcntl.flock(self.fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError as exc:raise ValueError("请先关闭此项目的其他 Stargate 窗口，再移除素材。") from exc
                yield
            finally:
                # A failed BSD lock upgrade may drop the original shared lock.
                fcntl.flock(self.fd,fcntl.LOCK_SH)

    def close(self):os.close(self.fd)


def other_sessions(project,history):
    """Older versions cannot take the new lease: fail closed if they are open."""
    if sys.platform!="darwin":return True
    try:
        result=subprocess.run(["/bin/ps","-ww","-axo","pid=,command="],capture_output=True,text=True,timeout=4)
        if result.returncode:return True
        root=Path(project).resolve();history=Path(history).resolve()
        for line in result.stdout.splitlines():
            fields=line.strip().split(None,1)
            if len(fields)!=2 or fields[0]==str(os.getpid()):continue
            command=fields[1]
            for marker,folder in (("/studio_server.py ",root),("/jobs.py ",history)):
                prefix,sep,arg=command.rpartition(marker)
                if not sep or not re.search(r"(?i)python",prefix):continue
                candidate=Path(arg)
                if not candidate.is_absolute():return True
                if (candidate if marker.startswith("/studio_server") else candidate.parent).resolve()==folder:return True
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):return True
    return False


def _json_refs(path):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size>16*1024*1024:raise ValueError()
        return ids(json.loads(path.read_text("utf8")))
    except (OSError,ValueError,UnicodeError,RecursionError) as exc:raise ValueError(REF_ERROR) from exc


def references(db,history,runtime,protected):
    """Only app metadata, including failed/queued jobs and saved shot presets."""
    docs=protected_ids(protected)
    history=Path(history);runtime=Path(runtime)
    require(history.is_dir() and not history.is_symlink() and runtime.is_dir() and not runtime.is_symlink(),REF_ERROR)
    try:
        for folder in sorted(history.iterdir()):
            if not JOB_DIR.fullmatch(folder.name):continue
            require(folder.is_dir() and not folder.is_symlink(),REF_ERROR)
            record=folder/"job.json"
            work_ids=set()
            if record.exists() or record.is_symlink():work_ids.update(_json_refs(record))
            elif any((folder/name).exists() or (folder/name).is_symlink() for name in ("image.png","video.mp4")):
                raise ValueError(REF_ERROR)
            takes=folder/"takes"
            if takes.exists() or takes.is_symlink():
                require(takes.is_dir() and not takes.is_symlink(),REF_ERROR)
                index=takes/"index.json"
                if index.exists() or index.is_symlink():work_ids.update(_json_refs(index))
            if work_ids:docs.append(("works",work_ids))
        ui=runtime/"ui"
        require(not ui.is_symlink() and (not ui.exists() or ui.is_dir()),REF_ERROR)
        for filename,kind in ((ui/"inspiration.json","inspiration"),(ui/"prompt-library.json","inspiration"),(runtime/"prompt-templates.json","presets")):
            if filename.exists() or filename.is_symlink():docs.append((kind,_json_refs(filename)))
        import storyboard_resources as sr
        from types import SimpleNamespace
        for batch in [runtime/"storyboard-batch.json",*sr.record_paths(SimpleNamespace(RT=runtime))]:
            if batch.exists() or batch.is_symlink():
                require(batch.is_file() and not batch.is_symlink() and batch.stat().st_size<=4*1024*1024,REF_ERROR)
                record=json.loads(batch.read_text("utf8"))
                require(isinstance(record,dict) and record.get("schema")==1,REF_ERROR)
                if batch.parent!=runtime:
                    require(sr.valid(record.get("resource")) and record["resource"]["key"]==batch.stem,REF_ERROR)
                if record.get("status") in ("queued","running","stopping"):
                    docs.append(("presets",ids(record.get("plans",[]))))
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='shot_presets'").fetchone():
            for (raw,) in db.execute("SELECT data FROM shot_presets"):
                require(isinstance(raw,str) and len(raw)<=1024*1024,REF_ERROR)
                docs.append(("presets",ids(json.loads(raw))))
    except (OSError,ValueError,TypeError,UnicodeError,RecursionError) as exc:raise ValueError(REF_ERROR) from exc
    return docs


def _signature(path):
    st=path.lstat()
    require(stat.S_ISREG(st.st_mode) and not path.is_symlink(),PATH_ERROR)
    return [st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_nlink]


def _rows(library,db,paths,docs):
    require(isinstance(paths,list) and 0<len(paths)<=500,"请选择 1 到 500 个素材")
    for path in paths:materials.content_type(path)
    require(len(set(paths))==len(paths),"素材选择无效，请刷新。")
    rows=[];seen=set()
    for path in paths:
        materials.content_type(path)
        item=db.execute("SELECT f.digest,i.title FROM files f JOIN items i ON i.digest=f.digest WHERE f.path=?",(path,)).fetchone()
        require(item,"素材已变更，请刷新")
        digest,title=item
        if digest in seen:continue
        seen.add(digest)
        aliases=[];shared=False
        for name,size,stamp in db.execute("SELECT path,bytes,stamp FROM files WHERE digest=? ORDER BY path",(digest,)):
            materials.content_type(name);p=library.folder/name
            require(p.parent.resolve()==library.folder.resolve(),PATH_ERROR)
            try:sig=_signature(p)
            except OSError as exc:raise ValueError(PATH_ERROR) from exc
            require(sig[2:4]==[size,stamp],"素材已变更，请刷新")
            if sig[4]!=1:shared=True
            aliases.append((name,sig))
        names={n for n,_ in aliases}
        count=Counter(kind for kind,refs in docs if names.intersection(refs))
        rows.append(dict(path=path,name=title or path,aliases=aliases,refs=dict(count),shared=shared,
                         copies=len(aliases),bytes=sum(sig[2] for _,sig in aliases),blocked=bool(count or shared)))
    return rows


def _plan(library,db,history,runtime,paths,protected):
    require(library.folder.resolve()==(Path(runtime)/"uploads").resolve() and not library.folder.is_symlink(),PATH_ERROR)
    db.execute("BEGIN IMMEDIATE")
    library.sync(db)
    docs=references(db,history,runtime,protected)
    rows=_rows(library,db,paths,docs)
    token=hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    return rows,token


def preview(library,history,runtime,paths,protected):
    with library.connect() as db:
        rows,token=_plan(library,db,history,runtime,paths,protected)
        allowed=[r for r in rows if not r["blocked"]]
        return dict(token=token,items=[{k:v for k,v in r.items() if k!="aliases"} for r in rows],
                    eligible_items=len(allowed),eligible_files=sum(r["copies"] for r in allowed),
                    eligible_bytes=sum(r["bytes"] for r in allowed),protected_items=len(rows)-len(allowed))


def move_native(folder,name,sig,helper):
    """Call Finder's recoverable Trash operation; never unlink media."""
    require(helper.is_file() and not helper.is_symlink(),"找不到废纸篓组件，请重新构建应用。")
    result=subprocess.run([str(helper),"--asset",name,*map(str,sig[:4])],cwd=folder,
                          stdin=subprocess.DEVNULL,capture_output=True,text=True,env=CLEAN,timeout=45)
    require(result.returncode==0,"无法将素材移到废纸篓，请检查磁盘或权限。")
    require(not (folder/name).exists() and not (folder/name).is_symlink(),"素材移除结果无法确认，请刷新。")


def execute(library,history,runtime,paths,protected,token,move):
    require(isinstance(token,str) and re.fullmatch(r"[a-f0-9]{64}",token),"请先检查素材引用并确认移到废纸篓。")
    with library.connect() as db:
        rows,current=_plan(library,db,history,runtime,paths,protected)
        require(current==token,"素材或引用已变化，请重新检查后确认。")
        allowed=[r for r in rows if not r["blocked"]]
        require(allowed,"所选素材仍有引用或共享文件，已保留。")
        moved_items=moved_files=0;errors=[]
        for row in allowed:
            failed=False
            for name,sig in row["aliases"]:
                try:
                    require(_signature(library.folder/name)==sig,"素材已变更，请刷新")
                    move(name,sig)
                    require(not (library.folder/name).exists() and not (library.folder/name).is_symlink(),"素材移除结果无法确认，请刷新。")
                except (OSError,ValueError,subprocess.SubprocessError):
                    failed=True
                    continue
                db.execute("DELETE FROM files WHERE path=?",(name,))
                moved_files+=1
            if failed:errors.append(dict(path=row["path"],name=row["name"]))
            else:moved_items+=1
        # Keep item titles and grouping by digest: Finder Put Back + refresh
        # restores the same IDs and metadata without an irreversible purge.
        return dict(moved_items=moved_items,moved_files=moved_files,protected_items=len(rows)-len(allowed),failed_items=len(errors),errors=errors)
