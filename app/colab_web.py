"""Use an explicitly selected, already-running Colab VM. No create, mount or unassign."""
import contextlib
import json
import logging
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parent))
import colab_account as account


class Unavailable(Exception):
    pass


def helper(python,*args):
    return [str(python),"-IBu",str(Path(__file__).resolve()),*args]


def manual_ram(gpu,shape):
    # Web fallback can show High-RAM checked for an A100 yet report shape=0.
    # This exception is only for a user-selected existing A100, never CLI new.
    return gpu=="A100" and shape=="STANDARD"


def matches(cfg,info):
    if not cfg.get("web") or info["ref"]!=cfg["web"] or info["gpu"]!=cfg["gpu"]:
        return False
    if manual_ram(info["gpu"],info["shape"]):
        return cfg.get("web_ram_confirmed") is True
    return account.valid_shape(info["gpu"],info["shape"])


def candidates(state):
    # Server inventory includes CLI-created sessions too. Only show untracked
    # GPUs. Do not fetch notebook names, file contents or proxy URLs into the UI.
    local={s.endpoint for s in state.store.list().values()}
    for entry in state.client.list_assignments():
        gpu=entry.accelerator.value
        if not entry.endpoint or entry.endpoint in local or gpu not in account.KNOWN:
            continue
        shape=entry.machine_shape.name
        ref=account.identity(entry.endpoint)
        confirm=manual_ram(gpu,shape)
        yield dict(ref=ref,gpu=gpu,shape=shape,confirm_ram=confirm,below_minimum=gpu not in account.SUPPORTED,
                   compatible=confirm or account.valid_shape(gpu,shape)),entry


def target(state,ref,gpu):
    matches=[(info,entry) for info,entry in candidates(state) if info["ref"]==ref]
    if len(matches)!=1:raise Unavailable("expired")
    info,entry=matches[0]
    if not info["compatible"] or info["gpu"]!=gpu:raise Unavailable("changed")
    p=entry.runtime_proxy_info
    if urlsplit(p.url).scheme!="https" or not p.token:raise Unavailable("proxy")
    return info,p


def idle_kernel(proxy):
    from jupyter_kernel_client.manager import KernelHttpManager
    manager=KernelHttpManager(server_url=proxy.url,token=proxy.token,headers={
        "X-Colab-Runtime-Proxy-Token":proxy.token,"X-Colab-Client-Agent":"colab-cli"})
    try:
        kernels=manager.list_kernels(timeout=12)
    except OSError as exc:
        raise Unavailable("initializing") from exc
    if len(kernels)!=1:raise Unavailable("kernel")
    kernel=kernels[0]
    if kernel.get("execution_state")!="idle":raise Unavailable("busy")
    if not kernel.get("name","").lower().startswith("python") or not re.fullmatch(
            r"[\w.-]{1,128}",kernel.get("id",""),re.ASCII):
        raise Unavailable("kernel")
    return kernel["id"]


def dispatch(state,args):
    if args==["list"]:
        return dict(connected=True,runtimes=[info for info,_ in candidates(state)])
    action,ref,gpu,*params=args
    info,proxy=target(state,ref,gpu)
    if action=="probe":
        idle_kernel(proxy)
        return dict(connected=True,runtime=info)
    return transfer_action(proxy,action,params)


def transfer_action(proxy,action,params,*,managed=False):
    if action=="exec":
        from colab_cli.runtime import ColabRuntime
        if params not in (["--timeout","0"],["--timeout","120"]):raise Unavailable("invalid")
        # A new, owned public runtime can start a private kernel. A web
        # runtime must use the existing idle kernel and leave it running.
        kernel=None if managed else idle_kernel(proxy)
        runtime=ColabRuntime(proxy.url,proxy.token,kernel_id=kernel)
        def stream(msg):
            if msg.get("output_type")=="stream":
                print(msg["text"],end="",file=sys.__stdout__,flush=True)
        try:
            output=runtime.execute_code(sys.stdin.read(),output_hook=stream,timeout=int(params[1]))
            if any(o.get("output_type")=="error" for o in output):raise Unavailable("worker")
        finally:
            runtime.stop(shutdown_kernel=managed)
        return
    from colab_cli.contents import ContentsClient
    from colab_cli.state import SessionState
    # Keep proxy credentials in this child process only, never in sessions.json.
    files=ContentsClient(SessionState(name="web",url=proxy.url,token=proxy.token,endpoint=""))
    if action=="upload" and len(params)==2 and params[0]=="transfer.bin" and re.fullmatch(
            r"sg-[0-9a-f]{16}-in-\d+\.bin",params[1]):
        files.upload(*params)
    elif action=="download" and len(params)==2 and params[1]=="transfer.bin" and re.fullmatch(
            r"sg-[0-9a-f]{16}-out-\d+\.bin",params[0]):
        files.download(*params)
    else:raise Unavailable("invalid")


ERRORS={"login":"请在计算资源中登录与 Colab 网页相同的 Google 账号",
        "connection":"无法访问 Colab，请检查网络并刷新",
        "expired":"网页会话已断开或账号已变化，请重新扫描",
        "changed":"实际 GPU 或内存规格已改变，请重新选择网页环境",
        "proxy":"无法访问该网页环境，请确认已连接",
        "kernel":"请在 Colab 网页连接一个独立的 Python 3 GPU 环境，等待初始化完成",
        "busy":"网页内核仍在运行，请等它空闲后再试",
        "initializing":"已发现显卡，但内核还未响应。请等网页连接完成后刷新",
        "worker":"网页环境执行失败，请检查 Colab 运行状态"}


def main():
    logging.disable(logging.CRITICAL)
    os.environ.setdefault("COLAB_CLI_REQUEST_TIMEOUT","12")
    with open(os.devnull,"w") as quiet,contextlib.redirect_stdout(quiet),contextlib.redirect_stderr(quiet):
        try:
            from colab_cli.common import state
            result=dispatch(state,sys.argv[1:])
        except Unavailable as exc:
            result=dict(connected=False,reason=str(exc))
        except (EOFError,SystemExit):
            result=dict(connected=False,reason="login")
        except Exception as exc:
            status=getattr(getattr(exc,"response",None),"status_code",None)
            result=dict(connected=False,reason="login" if status in (401,403) else "connection")
    if result is not None:
        print(json.dumps(result))
        if not result["connected"]:sys.exit(1)


if __name__=="__main__":main()
