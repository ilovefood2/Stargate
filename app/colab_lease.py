"""One private, project-local Colab runtime pointer. Never store CLI credentials here."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile

import colab_account
import pipeline as g


def path():
    return g.RUNTIME/"colab-runtime.json"


@contextlib.contextmanager
def exclusive():
    # One owner across the server, bridge subprocesses and other Stargate windows.
    g.RUNTIME.mkdir(parents=True,exist_ok=True)
    with os.fdopen(os.open(path().with_suffix(".lock"),os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600),"r+") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Colab 环境正在使用或释放，请等待完成") from None
        yield


def valid(item):
    if isinstance(item,dict) and "public_project" in item:
        import colab_public
        return colab_public.valid_lease(item)
    return (type(item) is dict and set(item)=={"name","identity","gpu","cache","state"}
            and type(item["name"]) is str and re.fullmatch(r"sg[0-9a-f]{12}",item["name"])
            and type(item["identity"]) is str and re.fullmatch(r"[0-9a-f]{64}",item["identity"])
            and item["gpu"] in colab_account.KNOWN and type(item["cache"]) is bool
            and item["state"] in ("busy","ready","check"))


def read():
    p=path()
    try:
        if p.is_symlink() or p.stat().st_size>1024:raise ValueError()
        item=json.loads(p.read_text())
        if not valid(item):raise ValueError()
        return item
    except FileNotFoundError:
        return None
    except (OSError,ValueError):
        raise ValueError("Colab 环境记录损坏，请先在 Colab 检查活动会话") from None


def public():
    try:item=read()
    except ValueError as exc:return dict(error=str(exc))
    if item:
        result={key:item[key] for key in ("name","gpu","cache","state")}
        if "public_project" in item:result["public_api"]=True
        return result


def save(item,state):
    record=dict(item,state=state)
    if not valid(record):raise ValueError("无法安全保存 Colab 会话标识")
    with tempfile.NamedTemporaryFile(dir=g.RUNTIME,mode="w",delete=False) as f:
        json.dump(record,f)
    try:os.replace(f.name,path())
    finally:Path(f.name).unlink(missing_ok=True)


def clear(item):
    current=read()
    if current and (current["name"],current["identity"])==(item["name"],item["identity"]):
        path().unlink()


def match(cfg,*,starting=False):
    """Called before review, then again under the exclusive lock before transfer."""
    item=read()
    if item and "public_project" in item:
        raise ValueError("公共 API 创建的环境尚未确认释放，请先在计算资源中核对")
    if cfg.get("web") and item:
        raise ValueError("请先释放 Stargate 保留的环境，再连接网页环境")
    if cfg.get("reuse") and (not item or item["name"]!=cfg["reuse"]):
        raise ValueError("已确认的 Colab 环境已改变，请重新提交，未申请新 GPU")
    if item:
        if item["state"]=="check" or (starting and item["state"]=="busy"):
            raise ValueError("上次 Colab 任务未正常结束，请在计算资源中核对并手动释放")
        if item["gpu"] not in colab_account.SUPPORTED:
            raise ValueError("保留的显卡低于 L4，请先手动释放")
        approved=cfg["gpu"]=="auto" or item["gpu"]==cfg["gpu"] or item["gpu"] in cfg.get("backups",[])
        if not cfg.get("keep") or not approved or cfg["cache"]!=item["cache"]:
            raise ValueError("已有 Colab 环境，请沿用保留选项、显卡和云盘设置，或先手动释放")
    return item
