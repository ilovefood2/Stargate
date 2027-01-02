"""One pinned SSH connection per job, using a fixed local key per SSH provider."""
import asyncio
import contextlib
import hashlib
import json
from pathlib import Path
import re
import shlex
import socket
import sys
import threading

sys.path.insert(0,str(Path(__file__).resolve().parent))
import ssh_node
import cuda_diagnostics as diagnostic

BLOCK=1<<20
LIMIT=16<<30
ERRORS={
    "magi_setup":"MAGI-2 云端环境安装失败，请检查日志中最后一条安装阶段。",
    "magi_setup_paths":"MAGI-2 运行或权重目录不可用，需为当前 SSH 用户的私有目录。",
    "magi_setup_venv":"MAGI-2 独立 Python 环境不可用。请检查 venv、pip 和临时盘。",
    "magi_setup_code":"MAGI-2 固定版本的 ComfyUI / EasyMAGI2 获取或校验失败。检查节点 GitHub 连通性或缓存目录，不覆盖已有代码。",
    "magi_setup_torch":"MAGI-2 CUDA 12.8 PyTorch wheel 安装或版本检查失败。请检查节点网络、Python 及 NVIDIA 驱动。",
    "magi_setup_requirements":"MAGI-2 headless Python 依赖安装或完整性检查失败。检查 PyPI 连通性和空间。",
    "magi_setup_verify":"MAGI-2 环境最终校验失败。检查 PyTorch CUDA wheel、驱动、依赖及配置；不会标为已安装。",
    "ephemeral_mount":"临时盘 /ephemeral 未挂载。请在 Hyperstack 核对指定临时卷并挂载；不会使用系统盘、自动挂载或格式化。",
    "ephemeral_no_device":"节点只检测到系统盘，没有独立临时盘。请在 Hyperstack 控制台核对实例所配临时卷，或配置独立数据卷并由管理员挂载至 /ephemeral。不会向系统盘下载权重，也不会自动创建、挂载或格式化卷。",
    "ephemeral_volume":"无法验证 /ephemeral 为独立安全块设备挂载，或挂载目录权限不安全。请在 Hyperstack 核对临时卷及挂载；不会自动改盘。",
    "ephemeral_dir":"临时盘上的 /ephemeral/data 已存在，但不是当前 SSH 用户的私有可写普通目录。请核对所有权、权限、链接及挂载；不会更改已有文件。",
    "ephemeral_setup":"临时盘已就绪，但缺少当前 SSH 用户的私有 /ephemeral/data，且不能无交互安全建立。请管理员先核对独立挂载，再仅创建缺失目录（当前 SSH 用户、0700）；不会修改已有数据。",
    "magi_disk":"MAGI-2 需挂载 /ephemeral，且当前用户能写入专用目录 /ephemeral/data。",
    "magi_space":"MAGI-2 云端临时盘空间不足，请查看日志中的下载量和剩余空间，另留至少 3 GiB。可换更大磁盘或选择较小的精度档。",
    "magi_fetch":"MAGI-2 权重下载或校验失败。请检查节点网络和临时盘空间，开启缓存可断点续传。",
    "sm90":"H100 / H200 源码编译需要 SM90、CUDA Toolkit 12.8+、G++ 13/14、CMake ≥3.28、Ninja 或 Make 和 10 GiB 空间。未上传素材。",
    "sm80":"A100 需要 CUDA 12.8+、G++ 13/14、CMake ≥3.28 和 10 GiB 编译空间。未上传素材。",
    "python":"远端需要支持安全解压的 Python 3.10+，建议 Python 3.12",
    "venv":"远端无法创建 Python 环境，请检查用户目录权限和剩余空间",
    "uv_download":"远端下载或校验 uv 失败，请检查 files.pythonhosted.org 连通性，或在虚拟机安装 python3-venv",
    "uv_venv":"远端 uv 建立独立环境失败，请检查 PyPI 连接、目录权限和磁盘空间，或安装 python3-venv",
    "isolated_pip":"远端独立环境的 pip 未就绪，已停止安装以保护系统 Python",
    "linux":"需要 x86-64 Linux GPU 节点",
    "driver":"请检查节点的 NVIDIA 驱动及 nvidia-smi",
    "gpu":"节点没有可用的兼容 NVIDIA GPU",
    "changed":"远端 GPU 编号、型号或设备标识已变化，请重新验证",
    "busy":"同一远端账号已有 Stargate 任务，请稍后重试",
    "disk":"远端磁盘空间不足，请检查模型缓存和工作目录",
    "workspace_space":"独立临时盘剩余空间不足，未开始生成。查看日志中的实际需要和剩余 GiB；请选择更大临时盘或较小模型。",
    "weight_storage":"模型缓存剩余空间不足。查看日志中的实际需要和剩余 GiB；保留已下载文件。",
    "weight_access":"模型来源拒绝匿名访问或需要许可。请核对官方模型许可与公开访问状态；不会绕过访问限制。",
    "ltx25_missing":"LTX 2.5 官方许可权重尚未预置于独立临时盘：/ephemeral/data/stargate-ssh-v1/models/69ecadd4932572caf956135d41cbcdbd697aa442/。请由持有官方授权的用户下载指定五份文件；不会自动下载或上传受限权重。未提交任务。",
    "ltx25_gpu":"LTX 2.5 需要 48GB 级 GPU、570+ 驱动，且实际空闲显存至少 40 GiB；未上传素材。",
    "ltx25_ram":"当前可用系统内存不足。磁盘 offload 需至少 24 GiB，CPU offload 需至少 64 GiB；请改为磁盘 offload 或具备更多 RAM 的已授权节点。",
    "licensed_missing":"已授权的 Ideogram 三份固定版本权重尚未在该 SSH 节点私有缓存中完整预置。请按官方许可自行取得并放入 ~/.cache/stargate-ssh-v1/models/tela/ 对应版本及文件路径；不会自动上传本机权重或下载受限文件。未提交任务。",
    "weight_source":"固定版本模型文件不存在或来源已变更。请核对公开来源，不会自动改用其他模型。",
    "weight_network":"模型来源连接失败、超时或网络中断；已下载的缓存保留，可在网络恢复后重试。",
    "bf16_disk":"BF16 高清需要可写的 /ephemeral/data 目录，首次请预留至少 105 GB，另需运行环境空间。",
    "xet":"超过 50 GB 的模型文件需要 Xet。请检查节点的 hf-xet 和 Hugging Face Hub 下载设置。",
    "weight_download":"模型下载失败，请检查上一条权重名称、节点网络和缓存盘空间。已校验的缓存可继续使用。",
    "weight_verify":"下载的模型未通过 SHA-256 校验，已停止加载。请检查缓存盘和网络后重试。",
    "directory":"请检查节点用户目录下 Stargate 缓存的权限",
    "checksum":"远端上传校验失败",
    "torch":"远端 PyTorch 安装失败，请检查网络、磁盘和 Python 版本",
    "inference":"远端推理失败，请检查上一个阶段和可用显存",
    "timeout":"远端任务超时或会话中断",
    "output":"远端输出文件无效",
    "disconnect":"渲染控制连接中断",
}


class Error(Exception):
    """User-visible messages never contain remote stderr, commands or credentials."""


def command(operation):
    if operation not in ("probe","storage","render"):raise Error("SSH 操作无效")
    # All source is part of the signed app. Endpoint, prompt and job data
    # are never interpolated into the remote shell command.
    code=Path(__file__).with_name("ssh_runner.py").read_text()
    if operation=="render":
        tool=Path(__file__).with_name("tela_sm80.py").read_text()
        helper=Path(__file__).with_name("cuda_diagnostics.py").read_text()
        prefix=("import sys,types\n_sg_diagnostic=types.ModuleType('cuda_diagnostics')\n"
                "exec("+repr(helper)+",_sg_diagnostic.__dict__)\nsys.modules['cuda_diagnostics']=_sg_diagnostic\n")
        code=prefix+tool.split("def patch_source(")[0].replace("def preflight(","def native_preflight(")+"\n"+code
    return "python3 -IBu -c "+shlex.quote(code)+" "+operation


def message(line):
    if line.startswith(b"SG_ERROR "):
        reason=line.split(b" ",1)[1].decode("ascii","ignore").strip()
        raise Error(ERRORS.get(reason,"远端任务失败，请检查节点环境与磁盘空间"))
    if not line or not line.endswith(b"\n"):raise Error("SSH 中断或远端 Python 未启动，请检查节点和任务日志")
    return line.strip()


def digest(path):
    sha=hashlib.sha256()
    with path.open("rb") as f:
        while data:=f.read(BLOCK):sha.update(data)
    return sha.hexdigest()


class Connection:
    def __init__(self,provider="deepinfra_ssh"):
        if provider not in ssh_node.PROVIDERS:raise Error("未知 SSH 平台")
        self.provider=provider
        self.label=ssh_node.LABELS[provider]
        self.transport=None
        self.channel=None
        self.cancel=threading.Event()
        self.stop_requested=False
        self.cleaned=False
        self.failure_diagnostic=None

    def request_stop(self):
        # Stop publishing input/heartbeat bytes but preserve the return path
        # for a bounded cleanup acknowledgement from this job's own runner.
        self.stop_requested=True
        self.cancel.set()
        if self.channel:
            with contextlib.suppress(Exception):self.channel.shutdown_write()

    def close(self):
        self.cancel.set()
        if self.channel:
            with contextlib.suppress(Exception):self.channel.shutdown_write()
            with contextlib.suppress(Exception):self.channel.close()
        if self.transport:
            with contextlib.suppress(Exception):self.transport.close()

    @contextlib.contextmanager
    def connect(self,endpoint):
        try:
            import paramiko
        except ImportError:
            raise Error("缺少 Paramiko，请运行 setup_cloud.sh 更新客户端") from None
        user,host=endpoint["address"].split("@",1)
        try:
            with contextlib.ExitStack() as resources:
                sock=resources.enter_context(socket.create_connection((host.strip("[]"),endpoint["port"]),timeout=10))
                conn=self.transport=paramiko.Transport(sock,default_window_size=8<<20)
                resources.callback(self.close)
                conn.auth_timeout=12
                conn.banner_timeout=10
                conn.start_client(timeout=12)
                fingerprint=conn.get_remote_server_key().fingerprint
                if not endpoint["fingerprint"]:
                    yield fingerprint
                    return
                if fingerprint!=endpoint["fingerprint"]:
                    raise Error("SSH 主机指纹不匹配。已停止连接，请通过可信渠道核对服务器身份")
                if self.cancel.is_set():raise Error("SSH 已取消")
                if not ssh_node.key_ready(self.provider):raise Error(self.label+" 密钥不可用或权限过宽")
                key=paramiko.Ed25519Key.from_private_key_file(str(ssh_node.identity(self.provider)))
                conn.auth_publickey(user,key)
                if not conn.is_authenticated():raise Error("节点未接受公钥，请检查 SSH 用户名")
                conn.set_keepalive(15)
                self.channel=conn.open_session(timeout=12)
                self.channel.settimeout(90)
                yield None
        except paramiko.AuthenticationException:
            raise Error("SSH 公钥认证失败，请核对节点用户名和已添加的公钥") from None
        except (OSError,EOFError,paramiko.SSHException):
            raise Error("SSH 连接失败或超时，请检查主机、端口和节点状态") from None
        finally:self.close()

    def probe(self,endpoint):
        with self.connect(endpoint) as challenge:
            if challenge:return {"fingerprint":challenge}
            self.channel.exec_command(command("probe"))
            with self.channel.makefile("rb") as stream:
                line=message(stream.readline(32768))
                if not line.startswith(b"SG_INFO "):raise Error("无法读取节点信息")
                info=json.loads(line[8:])
                return ssh_node.normalize(dict(info,target=endpoint),self.provider)

    def storage(self,endpoint,plan=None):
        with self.connect(endpoint) as challenge:
            if challenge:raise Error("缺少已确认的服务器指纹")
            self.channel.exec_command(command("storage"))
            self.channel.sendall(json.dumps(plan or {},separators=(",",":")).encode()+b"\n")
            with self.channel.makefile("rb") as stream:
                line=message(stream.readline(4096))
                if not line.startswith(b"SG_STORAGE "):raise Error("无法验证节点临时盘")
                info=json.loads(line[11:])
                if (plan or {}).get("kind")=="ltx25_access":
                    if type(info) is not dict or set(info)!={"access","preloaded"} or info["access"] not in ("verified","unverified","no_session","gated","unavailable","cli_missing","storage_unavailable") or type(info["preloaded"]) is not bool:
                        raise Error("授权状态无法验证")
                    return info
                fields={"ready","free","required","reusable","total","reserve"} if (plan or {}).get("kind") in ("workspace","magi_capacity") else {"ready","free"}
                if (type(info) is not dict or set(info)!=fields or type(info["ready"]) is not bool
                        or any(type(info[k]) is not int or info[k]<0 for k in fields-{"ready"})):
                    raise Error("节点临时盘状态无效")
                return info

    def transfer(self,cfg,stage,event,report):
        link=cfg["link"]
        if not link["target"]["fingerprint"]:raise Error("缺少已确认的服务器指纹")
        src=Path("input.zip")
        size=src.stat().st_size
        if not 0<size<=LIMIT:raise Error("SSH 传输包须在 16 GiB 以内")
        req=dict(size=size,digest=digest(src),cache=cfg["cache"],seconds=cfg["minutes"]*60,
                 index=cfg["index"],uuid=link["uuid"],gpu=cfg["gpu"],storage=cfg.get("storage",""))
        if cfg.get("storage")=="workspace":req["capacity"]=cfg["capacity"]
        if cfg.get("licensed"):req["licensed"]=cfg["licensed"]
        if cfg.get("licensed_offload"):req["licensed_offload"]=cfg["licensed_offload"]
        if cfg.get("tela"):
            req["tela"]=True
            if cfg["tela"].get("warm")=="90":req["warm"]=True
        if self.cancel.is_set():raise Error("已取消")
        with self.connect(link["target"]):
            stage(f"{self.label} · 检查 {cfg['gpu']} #{cfg['index']}")
            self.channel.exec_command(command("render"))
            self.channel.sendall(json.dumps(req).encode()+b"\n")
            with self.channel.makefile("rb") as stream:
                first=message(stream.readline(256))
                while first.startswith(b"SG_STAGE "):
                    event(first,self.label)
                    first=message(stream.readline(256))
                if first==b"SG_CLEANED":
                    self.cleaned=True
                    report["remote_cleanup"]="confirmed"
                    message(stream.readline(256))
                    raise Error("远端临时盘未就绪")
                if first!=b"SG_READY":raise Error("远端工作目录未就绪")
                try:
                    self.exchange(stream,src,size,stage,event)
                finally:
                    if self.cleaned:report["remote_cleanup"]="confirmed"

    def exchange(self,stream,src,size,stage,event):
        step=-1
        with src.open("rb") as f:
            while buf:=f.read(BLOCK):
                if self.cancel.is_set():break
                try:self.channel.sendall(buf)
                except (OSError,EOFError):
                    if self.cancel.is_set():break
                    raise
                pct=int(100*f.tell()/size)
                if pct//10!=step:
                    stage(f"{self.label} · 上传 {pct}%")
                    step=pct//10
        while True:
            line=message(stream.readline(65552))
            if line==b"SG_CLEANED":
                self.cleaned=True
                if self.cancel.is_set():raise Error("远端任务已停止并清理")
                # The runner sends the original failure after the cleanup receipt.
                stage(self.label+" · 已确认本次远端任务清理完成")
                message(stream.readline(256))
                raise Error("远端任务结束，未收到有效结果")
            if line==b"SG_PING":
                if not self.cancel.is_set():self.channel.sendall(b"+")
            elif line.startswith(b"SG_DIAG "):
                row=diagnostic.parse(line)
                if row and self.failure_diagnostic is None and not self.cancel.is_set():
                    self.failure_diagnostic=row
                    event(diagnostic.wire(row),self.label)
            elif line.startswith((b"SG_STAGE ",b"SG_PREVIEW ")):event(line,self.label)
            else:break
        match=re.fullmatch(rb"SG_RESULT ([0-9]{1,11}) ([0-9a-f]{64})",line)
        if not match or not 0<int(match[1])<=LIMIT:raise Error("SSH 返回的文件清单无效")
        size=left=int(match[1])
        sha=hashlib.sha256()
        step=-1
        temp=Path("result.part")
        with temp.open("xb") as f:
            while left:
                buf=stream.read(min(BLOCK,left))
                if not buf:raise Error("SSH 下载中断")
                f.write(buf)
                sha.update(buf)
                left-=len(buf)
                pct=int(100*(size-left)/size)
                if pct//10!=step:
                    stage(f"{self.label} · 下载 {pct}%")
                    step=pct//10
        if sha.hexdigest()!=match[2].decode("ascii"):raise Error("SSH 返回文件校验失败")
        if message(stream.readline(256))!=b"SG_DONE":raise Error("未收到远端清理确认")
        self.cleaned=True
        temp.replace("result.zip")


async def render(cfg,stage,event,report,failure):
    client=Connection(cfg["provider"])
    report.update(remote_cleanup="unknown",gpu_index=cfg["index"],rental_managed=False)
    work=asyncio.create_task(asyncio.to_thread(client.transfer,cfg,stage,event,report))
    try:
        await asyncio.shield(work)
    except asyncio.CancelledError:
        stage(client.label+" · 正在停止并等待远端清理确认")
        client.request_stop()
        with contextlib.suppress(Exception):
            await asyncio.wait_for(asyncio.shield(work),18)
        if client.cleaned:
            report["remote_cleanup"]="confirmed"
            stage(client.label+" · 已确认本次远端任务清理完成")
        raise
    except Error as exc:
        if client.failure_diagnostic and not client.stop_requested:
            detail=diagnostic.summary(client.failure_diagnostic)
            if str(exc)==ERRORS["inference"]:
                label="远端推理失败 · "+detail
            else:label=str(exc)+" · 原始诊断："+detail
            if not client.cleaned:label+=" · 未确认远端清理"
            raise failure(label) from None
        raise failure(str(exc)) from None
    finally:
        client.close()


if __name__=="__main__":
    try:
        if len(sys.argv) not in (2,3) or sys.argv[1] not in ("probe","storage"):raise Error("SSH 操作无效")
        client=Connection(sys.argv[2] if len(sys.argv)==3 else "deepinfra_ssh")
        raw=json.load(sys.stdin)
        if sys.argv[1]=="storage" and "target" in raw:
            data=client.storage(ssh_node.endpoint(raw["target"]),raw.get("plan"))
        else:
            target=ssh_node.endpoint(raw)
            data=client.storage(target) if sys.argv[1]=="storage" else client.probe(target)
        print(json.dumps(data))
    except Error as exc:print(json.dumps(dict(error=str(exc))))
    except Exception:print(json.dumps(dict(error="验证失败，请检查云端客户端和 SSH 节点配置")))
