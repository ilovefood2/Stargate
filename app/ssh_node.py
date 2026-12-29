"""Local profile for an already-rented DeepInfra node. No cloud API or provisioning."""
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import pipeline as g
from pipeline import require

PROFILE=g.RUNTIME/"deepinfra-ssh.json"
IDENTITY=Path.home()/".ssh/id_ed25519_deepinfra"
# Public starting prices for the ENTIRE eight-GPU SSH node, not model deployments.
# https://deepinfra.com/gpu-instances. Always allow a quote override.
RATES={"H200":27.92,"B200":39.12,"B300":47.12}
FAMILIES=(*RATES,"A100","H100")
FP_PATTERN=r"SHA256:[A-Za-z0-9+/]{43}"


def key_ready():
    try:
        st=IDENTITY.stat()
        return (IDENTITY.is_file() and not IDENTITY.is_symlink() and st.st_uid==os.getuid()
                and not st.st_mode & 0o077)
    except OSError:return False


def endpoint(body):
    require(type(body) is dict and set(body)<={"address","port","fingerprint"},"请只填写 SSH 地址、端口和主机指纹")
    value=body.get("address","")
    require(isinstance(value,str) and len(value)<=350 and not re.search(r"[\r\n\x00]",value),"SSH 登录地址无效")
    # Parse data only. Never hand the pasted login command to a shell.
    m=re.fullmatch(r"(?:ssh +(?:-p *([0-9]{1,5}) +)?)?([A-Za-z_][A-Za-z0-9_.-]{0,63})@"
                   r"(\[[A-Fa-f0-9:]+\]|[A-Za-z0-9.-]+)(?: +-p *([0-9]{1,5}))?",value.strip())
    require(m and not (m[1] and m[4]),"请填 user@host 或 ssh -p 端口 user@host，勿粘贴密钥或其他命令")
    host=m[3].lower()
    if host.startswith("["):
        try:host="["+str(ipaddress.IPv6Address(host[1:-1]))+"]"
        except ValueError:raise ValueError("IPv6 地址无效") from None
    else:
        require(len(host)<=253 and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",x)
                                     for x in host.split(".")),"SSH 主机名无效")
    port=int(m[1] or m[4]) if (m[1] or m[4]) else body.get("port",22)
    require(type(port) is int and 1<=port<=65535,"SSH 端口范围为 1–65535")
    fp=body.get("fingerprint","")
    require(isinstance(fp,str) and (not fp or re.fullmatch(FP_PATTERN,fp)),"请输入服务器的 SHA256 主机指纹")
    return dict(address=m[2]+"@"+host,port=port,fingerprint=fp)


def normalize(info):
    target=endpoint(info["target"])
    cards=info["cards"]
    require(target["fingerprint"] and type(cards) is list and 1<=len(cards)<=64,"未检测到可用 GPU")
    devices=[]
    for item in cards:
        require(set(item)=={"index","gpu","uuid","total","free","driver"}
                and item["gpu"] in FAMILIES and re.fullmatch(r"GPU-[a-fA-F0-9-]{36}",item["uuid"])
                and all(type(item[k]) is int for k in ("index","free","total","driver"))
                and 0<=item["index"]<128 and 0<=item["free"]<=item["total"]<=1024*1024
                and item["driver"]>=525,"请检查 GPU 与 NVIDIA 驱动")
        devices.append({k:item[k] for k in ("index","gpu","uuid")})
    require(len(set(v["index"] for v in devices))==len(cards),"GPU 编号重复")
    require(type(info["disk"]) is int and info["disk"]>=0 and re.fullmatch(r"\d+\.\d+\.\d+",info["python"]),
            "节点 Python 或磁盘信息无效")
    identity=json.dumps([target,devices],sort_keys=True).encode()
    return dict(id=hashlib.sha256(identity).hexdigest(),target=target,cards=cards,
                python=info["python"],disk=info["disk"])


def saved():
    try:
        if PROFILE.is_file() and not PROFILE.is_symlink() and PROFILE.stat().st_size<32768:
            return normalize(json.loads(PROFILE.read_text()))
    except (OSError,TypeError,ValueError,KeyError,AttributeError):pass
    return None


def status():
    return dict(key=key_ready(),node=saved(),rates=RATES)


def probe(body):
    import cloud
    target=endpoint(body)
    require(key_ready(),"请检查 ~/.ssh/id_ed25519_deepinfra 及文件权限")
    try:
        p=subprocess.run([cloud.BIN/"python","-IB",Path(__file__).with_name("deepinfra_ssh.py"),"probe"],
                         input=json.dumps(target),text=True,env=g.CLEAN,capture_output=True,timeout=45)
        data=json.loads(p.stdout)
    except (OSError,subprocess.TimeoutExpired,ValueError):
        raise ValueError("SSH 检查未完成，请检查地址、端口和 cloud-env 客户端") from None
    if data.get("error"):raise ValueError(data["error"])
    if not target["fingerprint"]:
        require(re.fullmatch(FP_PATTERN,data["fingerprint"]),"节点未返回有效主机指纹")
        return dict(challenge=dict(target,fingerprint=data["fingerprint"]))
    node=normalize(dict(data,target=target))
    # Only a successful key login and inventory can replace the last saved target.
    PROFILE.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile("w",dir=PROFILE.parent,delete=False) as f:
        json.dump(node,f)
    os.replace(f.name,PROFILE)
    return dict(node=node)


def lookup(cfg):
    node=saved()
    require(node and node["id"]==cfg.get("node_id"),"SSH 节点未验证或已更换，请重新验证连接")
    card=next((i for i in node["cards"] if i["index"]==cfg.get("index") and i["gpu"]==cfg.get("gpu")),None)
    require(card and type(cfg.get("index")) is int,"所选 GPU 与已验证的节点不匹配")
    return dict(target=node["target"],uuid=card["uuid"])


def options(raw):
    require(set(raw)<={"provider","gpu","profile","minutes","rate","cache","index","node_id"}
            and raw.get("profile","workbench")=="workbench","DeepInfra SSH 参数无效")
    require(key_ready(),"请检查 DeepInfra 专用 SSH 密钥权限")
    lookup(raw)
    timeout=raw.get("minutes",45)
    price=raw.get("rate",RATES.get(raw["gpu"],0))
    require(type(timeout) is int and 5<=timeout<=120 and type(raw.get("cache",False)) is bool
            and type(price) in (float,int) and 0<=price<=10000,"请检查 SSH 时限或整机时价")
    return dict(provider="deepinfra_ssh",profile="workbench",node_id=raw["node_id"],gpu=raw["gpu"],
                index=raw["index"],minutes=timeout,rate=price,cache=raw.get("cache",False))
