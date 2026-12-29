"""Colab account checks and targeted release. No OAuth material or endpoint URLs cross the helper boundary."""
import contextlib
import hashlib
import time
import json
import logging
import math
import os
from pathlib import Path
import sys
from urllib.parse import urljoin

DEFAULT = "A100"
SUPPORTED = (DEFAULT, "H100", "G4", "L4")
KNOWN = SUPPORTED + ("T4",)  # Existing lower-tier sessions can still be identified and released.
# Only these GPU variants accept shape=hm. CLI 0.8.1 still sends it
# for G4/H100 if asked, which can trigger HTTP 400 on fixed-shape GPUs.
HIGH_RAM = (DEFAULT,)


def devices(values):
    return [name for name in SUPPORTED if name in values] if isinstance(values,list) else None


def query(client):
    # colab-cli 0.8.1's public usage formatter drops the eligibility lists.
    # Use its authenticated GET and XSSI parser with the complete response schema.
    from colab_cli.client import TUN_ENDPOINT
    url=urljoin(client.colab_domain,TUN_ENDPOINT+"/ccu-info")
    info=client._issue_request(url,method="GET",schema=dict,timeout=12)
    balance=float(info["currentBalance"])
    hourly=float(info["consumptionRateHourly"])
    count=int(info["assignmentsCount"])
    if not math.isfinite(balance) or not math.isfinite(hourly) or count<0:
        raise ValueError("bad account data")
    eligible=devices(info.get("eligibleGpus"))
    denied=devices(info.get("ineligibleGpus")) or []
    choices=None if eligible is None else [k for k in SUPPORTED if k in eligible and k not in denied]
    active=[]
    if count:
        try:
            active=[a.accelerator.value for a in client.list_assignments() if a.accelerator.value in KNOWN]
        except Exception:
            pass  # CU info remains authoritative even if the optional inventory fails.
    return dict(connected=True,balance=round(balance,2),hourly=round(hourly,2),
                assignments=count,active=active,eligible=choices,denied=denied)


def valid_shape(gpu,shape):
    if gpu in HIGH_RAM:return shape=="HIGH_RAM"
    return gpu in SUPPORTED and shape in ("STANDARD","HIGH_RAM")


def allowed_gpus(info):
    choices=info.get("eligible")
    return [g for g in SUPPORTED if (choices is None or g in choices) and g not in info.get("denied",[])]


def choose(requested,info):
    """Resolve Auto only before review. Explicit choices must remain unchanged."""
    if not info.get("connected"):
        raise ValueError("请先登录 Colab，再验证连接")
    choices=info.get("eligible")
    allowed=allowed_gpus(info)
    if not allowed:
        raise ValueError("当前没有可申请的 L4 或更高规格显卡，未启动 GPU")
    if requested=="auto":
        if choices is None:
            raise ValueError("Colab 未返回可用显卡清单，请手动选择 GPU 后确认")
        return allowed[0]
    if requested not in allowed:
        raise ValueError(f"当前 Colab 账号不能申请 {requested}，请在计算资源中选 {' / '.join(allowed)} 或自动")
    return requested


def identity(endpoint):
    return hashlib.sha256(endpoint.encode()).hexdigest()


def runtime(state,name):
    # SessionState.machine_shape records what the CLI *requested*.
    # Only the assignment returned by Colab tells us what was allocated.
    session=state.store.get(name)
    if session and session.endpoint:
        for item in state.client.list_assignments():
            if item.endpoint==session.endpoint:
                return dict(connected=True,gpu=item.accelerator.value,shape=item.machine_shape.name,
                            identity=identity(item.endpoint))
    return dict(connected=True,gpu=None,shape=None)


def release(state,name,expected):
    # Never unassign by GPU model, list position or a possibly recycled CLI name.
    # The endpoint digest was saved only after checking the server assignment.
    def current():
        return next((a for a in state.client.list_assignments() if identity(a.endpoint)==expected),None)
    session=state.store.get(name)
    if session and identity(session.endpoint)!=expected:
        return dict(connected=True,released=False,mismatch=True)
    assignment=current()
    if assignment is not None:
        state.client.unassign(assignment.endpoint)
        for delay in (0,1,2,3):
            if delay:time.sleep(delay)
            if current() is None:break
        else:return dict(connected=True,released=False)
    # Leave unrelated local sessions alone, including one renamed during release.
    session=state.store.get(name)
    if session and identity(session.endpoint)==expected:
        state.store.remove(name)
    return dict(connected=True,released=True,absent=assignment is None)


def helper(python,action="usage",*args):
    return [str(python),"-IB",str(Path(__file__).resolve()),action,*args]


def parse(rc,out):
    try:
        data=json.loads(out)
        if not rc and isinstance(data,dict) and data.get("connected") is True:
            return data
        if isinstance(data,dict) and data.get("login") is True:
            return dict(connected=False,login=True)
    except (ValueError,TypeError):
        pass
    raise ValueError("无法查询 Colab 账号，请检查网络并重新验证连接")


def main():
    # Do not start interactive OAuth here. The existing sign-in button owns it.
    logging.disable(logging.CRITICAL)
    os.environ.setdefault("COLAB_CLI_REQUEST_TIMEOUT","10")
    with open(os.devnull,"w") as sink,contextlib.redirect_stdout(sink),contextlib.redirect_stderr(sink):
        try:
            from colab_cli.common import state
            if sys.argv[1:]==["usage"]:data=query(state.client)
            elif len(sys.argv)==3 and sys.argv[1]=="shape":data=runtime(state,sys.argv[2])
            elif len(sys.argv)==4 and sys.argv[1]=="release":data=release(state,sys.argv[2],sys.argv[3])
            else:data=dict(connected=False)
        except (EOFError,KeyboardInterrupt):
            data=dict(connected=False,login=True)
        except Exception as exc:
            status=getattr(getattr(exc,"response",None),"status_code",None)
            data=dict(connected=False,login=status in (401,403))
    print(json.dumps(data))


if __name__=="__main__":
    main()
