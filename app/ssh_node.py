"""Local profiles for already-rented SSH nodes. No cloud API or provisioning."""
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import stat
import secrets

import pipeline as g
from pipeline import require

PROFILE=g.RUNTIME/"deepinfra-ssh.json"
IDENTITY=Path.home()/".ssh/id_ed25519_deepinfra"
HYPERSTACK_PROFILE=g.RUNTIME/"hyperstack-ssh.json"
HYPERSTACK_IDENTITY=g.RUNTIME/"ssh/id_ed25519_hyperstack"
PROVIDERS=("deepinfra_ssh","hyperstack")
LABELS={"deepinfra_ssh":"DeepInfra SSH","hyperstack":"Hyperstack SSH"}
# Public starting prices for the ENTIRE eight-GPU SSH node, not model deployments.
# https://deepinfra.com/gpu-instances. Always allow a quote override.
RATES={"H200":27.92,"B200":39.12,"B300":47.12}
FAMILIES=(*RATES,"A100","H100","L4","L40","L40S","A4000","RTX PRO 6000","3090","4090","5090","A6000")
FP_PATTERN=r"SHA256:[A-Za-z0-9+/]{43}"


def identity(provider):
    require(provider in PROVIDERS,"未知 SSH 平台")
    return HYPERSTACK_IDENTITY if provider=="hyperstack" else IDENTITY


def profile_parts(provider):
    require(provider in PROVIDERS,"未知 SSH 平台")
    if provider=="hyperstack":return HYPERSTACK_PROFILE,"STARGATE_HYPERSTACK_SESSION","hyperstack-sessions"
    return PROFILE,"STARGATE_DEEPINFRA_SESSION","deepinfra-sessions"


def profile_path(provider):
    base,env,folder=profile_parts(provider)
    session=os.environ.get(env,"")
    if not session:return base
    require(re.fullmatch(r"[a-f0-9]{32}",session),"无效的 SSH 会话编号")
    directory=base.parent/folder
    require(directory.is_dir() and not directory.is_symlink() and directory.stat().st_uid==os.getuid()
            and not directory.stat().st_mode&0o077,"SSH 会话目录必须是本机用户的私有目录")
    path=directory/(session+".json")
    require(not path.is_symlink() and (not path.exists() or path.is_file() and path.stat().st_uid==os.getuid()
            and not path.stat().st_mode&0o077),"SSH 会话配置必须是本机用户的私有普通文件")
    return path


def session_profiles():
    """Isolate this server's verified targets, without changing defaults.

    The initial choice still starts on Mac. A prior verified default may
    seed the private editor configuration, but a new probe changes only
    this window's profile. Explicitly supplied sessions are not overwritten.
    """
    owned=[]
    for provider in PROVIDERS:
        base,env,folder=profile_parts(provider)
        if os.environ.get(env):
            profile_path(provider);g.CLEAN[env]=os.environ[env];continue
        prior=None
        try:
            st=base.lstat()
            if stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode&0o077 and st.st_size<32768:
                prior=normalize(json.loads(base.read_text()),provider)
        except (OSError,ValueError,TypeError,KeyError):pass
        directory=base.parent/folder
        directory.mkdir(mode=0o700,exist_ok=True)
        require(directory.is_dir() and not directory.is_symlink() and directory.stat().st_uid==os.getuid()
                and not directory.stat().st_mode&0o077,"SSH 会话目录必须为私有目录")
        session=secrets.token_hex(16)
        path=directory/(session+".json")
        if prior is not None:
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,"w") as f:json.dump(prior,f)
        os.environ[env]=session;g.CLEAN[env]=session
        owned.append((env,session,path))
    return owned


def close_session_profiles(owned):
    for env,session,path in owned:
        if os.environ.get(env)==session:
            try:
                st=path.lstat()
                if stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode&0o077:path.unlink()
            except OSError:pass
            os.environ.pop(env,None);g.CLEAN.pop(env,None)


def key_ready(provider="deepinfra_ssh"):
    key=identity(provider)
    try:
        st=key.stat()
        return (key.is_file() and not key.is_symlink() and st.st_uid==os.getuid()
                and not st.st_mode & 0o077)
    except OSError:return False


def hyperstack_public_key():
    # Only expose an Ed25519 public key, never arbitrary contents of a sidecar file.
    pub=HYPERSTACK_IDENTITY.with_suffix(".pub")
    try:
        if pub.is_file() and not pub.is_symlink() and pub.stat().st_size<1024:
            parts=pub.read_text().strip().split()
            if len(parts)>=2 and parts[0]=="ssh-ed25519" and re.fullmatch(r"AAAAC3NzaC1lZDI1NTE5AAAAI[A-Za-z0-9+/]{43}",parts[1]):
                return "ssh-ed25519 "+parts[1]+" stargate-hyperstack"
    except (OSError,UnicodeError):pass
    return ""


def endpoint(body,provider="deepinfra_ssh"):
    require(type(body) is dict and set(body)<={"address","port","fingerprint"},"请只填写 SSH 地址、端口和主机指纹")
    value=body.get("address","")
    require(isinstance(value,str) and len(value)<=350 and not re.search(r"[\r\n\x00]",value),"SSH 登录地址无效")
    if provider=="hyperstack" and "@" not in value:
        try:
            host=ipaddress.ip_address(value.strip())
        except ValueError:
            raise ValueError("请填虚拟机公网 IP 或 user@host") from None
        value="ubuntu@"+(f"[{host}]" if host.version==6 else str(host))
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


def normalize(info,provider="deepinfra_ssh"):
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
    # Preserve identifiers for existing DeepInfra profiles.
    fields=[target,devices]
    if provider!="deepinfra_ssh":fields.insert(0,provider)
    identity=json.dumps(fields,sort_keys=True).encode()
    node=dict(id=hashlib.sha256(identity).hexdigest(),target=target,cards=cards,
              python=info["python"],disk=info["disk"])
    if type(info.get("venv")) is bool:node["venv"]=info["venv"]
    return node


def saved(provider="deepinfra_ssh"):
    try:
        path=profile_path(provider)
        if path.is_file() and not path.is_symlink() and path.stat().st_size<32768:
            return normalize(json.loads(path.read_text()),provider)
    except (OSError,TypeError,ValueError,KeyError,AttributeError):pass
    return None


def status(provider="deepinfra_ssh"):
    ready=key_ready(provider)
    info=dict(key=ready,node=saved(provider),rates=RATES if provider=="deepinfra_ssh" else {})
    if provider=="hyperstack":info["public_key"]=hyperstack_public_key() if ready else ""
    return info


def probe(body):
    import cloud
    require(type(body) is dict,"SSH 参数无效")
    body=body.copy()
    provider=body.pop("provider","deepinfra_ssh")
    path=profile_path(provider)
    target=endpoint(body,provider)
    require(key_ready(provider),"请检查 "+LABELS[provider]+" 专用密钥及文件权限")
    try:
        p=subprocess.run([cloud.BIN/"python","-IB",Path(__file__).with_name("deepinfra_ssh.py"),"probe",provider],
                         input=json.dumps(target),text=True,env=g.CLEAN,capture_output=True,timeout=45)
        data=json.loads(p.stdout)
    except (OSError,subprocess.TimeoutExpired,ValueError):
        raise ValueError("SSH 检查未完成，请检查地址、端口和 cloud-env 客户端") from None
    if data.get("error"):raise ValueError(data["error"])
    if not target["fingerprint"]:
        require(re.fullmatch(FP_PATTERN,data["fingerprint"]),"节点未返回有效主机指纹")
        return dict(challenge=dict(target,fingerprint=data["fingerprint"]))
    node=normalize(dict(data,target=target),provider)
    # Only a successful key login and inventory can replace the last saved target.
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile("w",dir=path.parent,delete=False) as f:
        json.dump(node,f)
    os.replace(f.name,path)
    return dict(node=node)


def ltx25_access(body):
    import cloud
    require(type(body) is dict and body.get("provider","hyperstack") in PROVIDERS and
            set(body)-{"provider"}=={"node_id","index","gpu"} and
            type(body["node_id"]) is str and type(body["index"]) is int and type(body["gpu"]) is str,
            "请选择已确认的 SSH 节点")
    provider=body.get("provider","hyperstack")
    target=lookup(dict(body,provider=provider))["target"]
    try:
        p=subprocess.run([cloud.BIN/"python","-IB",Path(__file__).with_name("deepinfra_ssh.py"),
                          "storage",provider],input=json.dumps(dict(target=target,plan={"kind":"ltx25_access"})),
                         text=True,env=g.CLEAN,capture_output=True,timeout=45)
        data=json.loads(p.stdout)
    except (OSError,subprocess.TimeoutExpired,ValueError):raise ValueError("无法核对官方权重访问权限") from None
    require(type(data) is dict,"授权状态无效")
    if data.get("error"):raise ValueError(data["error"])
    require(set(data)=={"access","preloaded"} and data["access"] in
            ("verified","unverified","no_session","gated","unavailable","cli_missing","storage_unavailable")
            and type(data["preloaded"]) is bool,"授权状态无效")
    return data

def licensed_preflight(cfg,spec):
    import cloud,ssh_runner
    target=lookup(cfg)["target"]
    rows=ssh_runner.licensed_manifest(spec["weights"])
    native=spec.get("family")=="ltx25_distilled_22b"
    require(rows and cfg["cache"],"授权模型需要预置权重及模型缓存")
    payload=dict(target=target,plan=dict(kind="licensed_ltx25" if native else "licensed_tela",weights=rows))
    if native:payload["plan"]["offload"]=spec["ltx25_offload"]
    try:
        p=subprocess.run([cloud.BIN/"python","-IB",Path(__file__).with_name("deepinfra_ssh.py"),
                          "storage",cfg["provider"]],input=json.dumps(payload),text=True,env=g.CLEAN,
                         capture_output=True,timeout=45)
        data=json.loads(p.stdout)
    except (OSError,subprocess.TimeoutExpired,ValueError):
        raise ValueError("无法核对节点上的授权模型权重；未提交任务") from None
    require(isinstance(data,dict),"远端许可权重状态无效")
    if data.get("error"):raise ValueError(data["error"])
    require(data.get("ready") is True and type(data.get("free")) is int and data["free"]>=0,"远端许可权重状态无效")
    return data

def storage_preflight(cfg,spec=None):
    """Read-only check of the already verified node before creating a ticket."""
    import cloud
    target=lookup(cfg)["target"]
    plan=None
    if spec is not None and spec.get("magi"):
        # A size-only inventory never includes local asset names or a prompt.
        from magi_fetch import location,manifest
        root=Path("MAGI-2")
        rows=[dict(path=str(location(root,row["file"])),size=row["size"]) for row in manifest(spec["model"])]
        plan=dict(kind="magi_capacity",weights=rows,cache=cfg["cache"],
                  private_cache=storage_kind(spec)=="magi_cache")
    elif spec is not None and storage_kind(spec)=="workspace":
        import ssh_runner
        import colab_workbench
        # Estimate media staging without sending paths or media. Actual packet
        # size is checked again on the node before any upload.
        stamp=colab_workbench.stamp(spec)
        media=sum(int(v[2]) for name,v in stamp["files"].items() if name not in spec.get("local_files",{}))
        packet=min(16<<30,(64<<20)+2*media)
        try:rows=ssh_runner.capacity_manifest(spec["weights"])
        except (ssh_runner.Stop,KeyError,TypeError,ValueError):
            raise ValueError("云端模型容量清单无效") from None
        plan=dict(kind="workspace",cache=cfg["cache"],weights=rows,packet_bytes=packet)
    payload=dict(target=target,plan=plan) if plan is not None else target
    if plan is None and cfg["provider"]=="deepinfra_ssh":
        payload=dict(target=target,plan={"kind":"private_cache"})
    try:
        p=subprocess.run([cloud.BIN/"python","-IB",Path(__file__).with_name("deepinfra_ssh.py"),
                          "storage",cfg["provider"]],input=json.dumps(payload),text=True,env=g.CLEAN,
                         capture_output=True,timeout=45)
        data=json.loads(p.stdout)
    except (OSError,subprocess.TimeoutExpired,ValueError):
        raise ValueError("无法核对节点临时盘，请检查 SSH 连接。未上传素材或执行生成。") from None
    require(type(data) is dict,"节点临时盘状态无效")
    if data.get("error"):raise ValueError(data["error"])
    require(type(data.get("ready")) is bool and type(data.get("free")) is int and data["free"]>=0,
            "节点临时盘状态无效")
    if plan is not None:
        require(all(type(data.get(k)) is int and data[k]>=0 for k in ("required","total","reusable","reserve")),
                "节点临时盘容量估算无效")
        require(data["free"]>=data["required"],
                f"所选存储剩余 {data['free']/2**30:.1f} GiB，当前任务预计需要 {data['required']/2**30:.1f} GiB（含模型、运行环境和临时空间）。未提交任务。")
    return data

def storage_kind(spec):
    if spec.get("family")=="ltx25_distilled_22b":return "workspace"
    if spec.get("magi") or spec.get("magi_refine"):return "magi_cache" if spec.get("cloud",{}).get("provider")=="deepinfra_ssh" else "magi"
    if spec.get("weights",{}).get("base",{}).get("file")=="diffusion_models/minimax_h3_ref2va_pruned_bf16.safetensors":
        return "bf16"
    # Standard CUDA on Hyperstack needs the verified scratch volume for
    # all common models. DeepInfra SSH and legacy native tela nodes retain
    # their established storage workflow.
    if spec.get("cloud",{}).get("provider")=="hyperstack" and not spec.get("tela"):return "workspace"
    return ""


def lookup(cfg):
    node=saved(cfg["provider"])
    require(node and node["id"]==cfg.get("node_id"),"SSH 节点未验证或已更换，请重新验证连接")
    card=next((i for i in node["cards"] if i["index"]==cfg.get("index") and i["gpu"]==cfg.get("gpu")),None)
    require(card and type(cfg.get("index")) is int,"所选 GPU 与已验证的节点不匹配")
    return dict(target=node["target"],uuid=card["uuid"])


def options(raw):
    provider=raw.get("provider")
    require(provider in PROVIDERS and set(raw)<={"provider","gpu","profile","minutes","rate","cache","index","node_id"}
            and raw.get("profile","workbench")=="workbench","SSH 参数无效")
    require(key_ready(provider),"请检查 "+LABELS[provider]+" 专用密钥权限")
    lookup(raw)
    timeout=raw.get("minutes",45)
    price=raw.get("rate",RATES.get(raw["gpu"],0) if provider=="deepinfra_ssh" else 0)
    require(type(timeout) is int and 5<=timeout<=120 and type(raw.get("cache",False)) is bool
            and type(price) in (float,int) and 0<=price<=10000,"请检查 SSH 时限或整机时价")
    return dict(provider=provider,profile="workbench",node_id=raw["node_id"],gpu=raw["gpu"],
                index=raw["index"],minutes=timeout,rate=price,cache=raw.get("cache",False))
