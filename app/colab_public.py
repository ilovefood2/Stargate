"""Opt-in Colab v1beta. One reviewed runtime, one create, no tunnel fallback.

Only the cloud environment authenticates. Its helpers never return Jupyter
credentials, URLs, operation names or Google response bodies to the UI.
"""
import contextlib
import json
import logging
import os
from pathlib import Path
import re
import sys
import time
from types import SimpleNamespace
from urllib.parse import urlsplit
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parent))
import colab_account as account

BASE="https://colaboratory.googleapis.com/v1beta/"
MESSAGES={
    "SERVICE_DISABLED":"请在指定项目启用 Colab API，再验证项目",
    "USER_PROJECT_DENIED":"当前 Google 账号不能使用该配额项目，请核对项目 ID 和服务使用权限",
    "CONSUMER_INVALID":"请核对 Google Cloud 项目 ID 和服务使用权限",
    "ACCESS_TOKEN_SCOPE_INSUFFICIENT":"当前授权缺少 Colab 权限，请重新登录并允许访问 Colab",
    "PERMISSION_DENIED":"请检查 Colab API 是否已启用、项目权限和账号授权",
    "UNAUTHENTICATED":"请先在计算资源中登录 Google Colab",
    "TOO_MANY_ACTIVE_RUNTIMES":"已有活动会话，请先在 Colab 管理会话中核对",
    "DENYLISTED":"Colab 拒绝该账号的申请，请联系 Google 支持",
    "QUOTA_EXCEEDED_USAGE_TIME":"Colab 使用时间额度已用尽",
    "RESOURCE_EXHAUSTED":"Colab 资源或配额不足，请检查额度后再试",
    "RATE_LIMIT_EXCEEDED":"Colab API 达到请求频率限制，请稍后再试",
    "NO_RUNTIMES":"当前没有符合要求的 Colab 运行时，可稍后重试或改选其他显卡",
    "FAILED_PRECONDITION":"Colab 未满足创建运行时的前提条件，请核对账号和活动会话",
    "ALREADY_EXISTS":"运行时名称已占用，未接管或释放已有环境",
    "INVALID_ARGUMENT":"Colab 拒绝了申请参数，请核对可选规格",
    "NOT_FOUND":"Colab 未找到对应资源",
    "UNAVAILABLE":"Colab 公共 API 暂不可用，请检查网络和活动会话",
    "DEADLINE_EXCEEDED":"Colab 异步分配超时，请检查活动会话",
    "INELIGIBLE":"所选 GPU 或内存规格当前不可申请，A100 需要 High-RAM",
    "MISMATCH":"运行时身份或显卡规格不符，已停止操作",
    "PENDING":"云端申请仍未结束，请稍后手动释放并核对 Colab 管理会话",
    "UNVERIFIED":"无法确认运行时状态，请核对 Colab 管理会话",
    "TRANSFER":"无法使用已分配的 Colab 环境，请检查任务日志",
}


class Error(Exception):
    def __init__(self,reason,code=None):
        self.reason=reason if isinstance(reason,str) and reason in MESSAGES else "UNVERIFIED"
        self.code=code
        super().__init__(self.reason+" · "+MESSAGES[self.reason])


def failure(error,code=None):
    default={400:"INVALID_ARGUMENT",401:"UNAUTHENTICATED",403:"PERMISSION_DENIED",
             404:"NOT_FOUND",409:"ALREADY_EXISTS",429:"RESOURCE_EXHAUSTED",
             502:"UNAVAILABLE",503:"UNAVAILABLE",504:"DEADLINE_EXCEEDED"}.get(code,"UNVERIFIED")
    if isinstance(error,dict):
        for detail in error.get("details") or []:
            if isinstance(detail,dict) and detail.get("@type")=="type.googleapis.com/google.rpc.ErrorInfo":
                reason=detail.get("reason")
                if isinstance(reason,str) and reason in MESSAGES:return Error(reason,code)
        status=error.get("status")
        if isinstance(status,str) and status in MESSAGES:return Error(status,code)
        default={6:"ALREADY_EXISTS",8:"RESOURCE_EXHAUSTED",9:"FAILED_PRECONDITION"}.get(error.get("code"),default)
    return Error(default,code)


def project_id(value):
    return isinstance(value,str) and bool(re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]",value))


def operation_id(value):
    return (isinstance(value,str) and bool(re.fullmatch(r"operations/[A-Za-z0-9_-][A-Za-z0-9._~-]{0,383}",value)))


def valid_lease(item):
    return (set(item)=={"name","identity","gpu","state","cache","operation","public_project"}
            and isinstance(item["name"],str) and bool(re.fullmatch(r"sg[0-9a-f]{32}",item["name"]))
            and item["identity"]==account.identity("runtimes/"+item["name"])
            and project_id(item["public_project"]) and item["gpu"] in account.SUPPORTED
            and item["cache"] is False and item["state"] in ("busy","check")
            and (item["operation"] in ("pending","done") or operation_id(item["operation"])))


def receipt(project,gpu):
    name="sg"+uuid.uuid4().hex
    return dict(name=name,identity=account.identity("runtimes/"+name),public_project=project,
                gpu=gpu,operation="pending",state="busy",cache=False)


def shape(key):
    if not isinstance(key,dict) or key.get("variant")!="VARIANT_GPU":return None
    gpu=key.get("accelerator")
    value={"SHAPE_HIGHMEM":"HIGH_RAM","SHAPE_STANDARD":"STANDARD"}.get(key.get("shape"))
    return value if account.valid_shape(gpu,value) else None


class Service:
    def __init__(self,project,session=None):
        if not project_id(project):raise Error("CONSUMER_INVALID")
        if session is None:
            # This is the same CLI user OAuth session as the workbench. Never
            # change the system-wide project, settings, clients or login.
            from colab_cli.common import state
            try:
                session=state.client.session
                credentials=getattr(session,"credentials",None)
                if credentials is not None:
                    # google-auth may override a header from the credentials.
                    # Pin the project on an isolated copy for this API only.
                    from google.auth.transport.requests import AuthorizedSession
                    session=AuthorizedSession(credentials.with_quota_project(project),max_refresh_attempts=0)
            except (Exception,SystemExit):raise Error("UNAUTHENTICATED") from None
        self.project=project
        self.session=session

    def request(self,method,path,*,params=None,body=None,timeout=14):
        try:
            res=self.session.request(method,BASE+path,params=params,json=body,
                    headers={"x-goog-user-project":self.project,"Accept":"application/json"},
                    timeout=(6,timeout),allow_redirects=False)
        except Exception:
            raise Error("UNAVAILABLE") from None
        try:data=res.json()
        except ValueError:data={} if res.status_code==204 else None
        if not 200<=res.status_code<300:
            raise failure(data.get("error") if isinstance(data,dict) else None,res.status_code)
        if not isinstance(data,dict):raise Error("UNVERIFIED")
        return data

    def check(self):
        specs=self.request("GET","runtimespecs").get("runtimeSpecs",[])
        machines=self.request("GET","runtimes").get("runtimes",[])
        if not isinstance(specs,list) or not isinstance(machines,list):raise Error("UNVERIFIED")
        choices={}
        for row in specs:
            key=row.get("key")
            if row.get("eligible") is True and shape(key):
                gpu=key["accelerator"]
                if gpu not in choices or key["shape"]=="SHAPE_HIGHMEM":
                    choices[gpu]={k:key[k] for k in ("variant","accelerator","shape")}
        active=[r.get("runtimeSpec",{}).get("accelerator") for r in machines]
        return dict(connected=True,eligible=[g for g in account.SUPPORTED if g in choices],
                    assignments=len(machines),active=[g for g in active if g in account.KNOWN]),choices

    def selected(self,gpu):
        info,choices=self.check()
        if info["assignments"]:raise Error("TOO_MANY_ACTIVE_RUNTIMES")
        if gpu not in choices:raise Error("INELIGIBLE")
        return choices[gpu]

    def runtime(self,name,gpu):
        if not re.fullmatch(r"sg[0-9a-f]{32}",name):raise Error("MISMATCH")
        path="runtimes/"+name
        runtime=self.request("GET",path)
        key=runtime.get("runtimeSpec")
        if runtime.get("name")!=path or not shape(key) or key["accelerator"]!=gpu:
            raise Error("MISMATCH")
        return runtime

    def proxy(self,name,gpu):
        connection=self.runtime(name,gpu).get("connectionInfo") or {}
        url=connection.get("url","")
        parsed=urlsplit(url)
        if parsed.scheme!="https" or not parsed.hostname or parsed.username or not connection.get("token"):
            raise Error("UNVERIFIED")
        return SimpleNamespace(url=url,token=connection["token"])

    def start(self,item,key,save,stage,stop):
        """Never resend a create. Preserve a local recovery pointer during waits."""
        if not valid_lease(item) or item["public_project"]!=self.project or not shape(key) or key["accelerator"]!=item["gpu"]:
            raise Error("MISMATCH")
        if stop.is_set():
            item["operation"]="rejected"
            return
        try:save(item,"busy")
        except (OSError,ValueError):
            item["operation"]="rejected"
            raise Error("UNVERIFIED") from None
        if stop.is_set():
            item["operation"]="rejected"
            return
        try:
            op=self.request("POST","runtimes",params=dict(runtimeId=item["name"],requestId=str(uuid.uuid4())),
                            body={"runtimeSpec":key},timeout=35)
        except Error as exc:
            if exc.code in (400,401,403,404,409,412,429):item["operation"]="rejected"
            raise
        start=time.monotonic()
        while not op.get("done"):
            name=op.get("name")
            if not operation_id(name) or item["operation"] not in ("pending",name):raise Error("UNVERIFIED")
            if item["operation"]=="pending":
                item["operation"]=name
                save(item,"busy")
            if stop.is_set():return
            elapsed=time.monotonic()-start
            if elapsed>=200:raise Error("DEADLINE_EXCEEDED")
            stage(f"Colab · 公共 API 等待同一申请 · {elapsed:.0f} s")
            since=time.monotonic()
            try:
                op=self.request("GET",name+":wait",params={"timeout":"30s"},timeout=38)
            except Error as exc:
                if exc.reason not in ("UNAVAILABLE","DEADLINE_EXCEEDED"):raise
                # A lost wait response does not imply failure of the creation.
                op={"name":name}
            if op.get("name",name)!=name:raise Error("MISMATCH")
            op.setdefault("name",name)
            if not op.get("done"):stop.wait(max(0,2-(time.monotonic()-since)))
        if "error" in op:
            item["operation"]="rejected"
            raise failure(op["error"])
        if (op.get("response") or {}).get("name")!="runtimes/"+item["name"]:raise Error("MISMATCH")
        item["operation"]="done"
        save(item,"busy")
        runtime=self.runtime(item["name"],item["gpu"])
        if runtime["runtimeSpec"].get("shape")!=key["shape"]:raise Error("MISMATCH")
        return shape(key)

    def release(self,item,*,manual=False):
        """Delete only the unique runtime we created. A pending 404 is not success."""
        if not valid_lease(item) or item["public_project"]!=self.project:raise Error("MISMATCH")
        path="runtimes/"+item["name"]
        op=item["operation"]
        if operation_id(op):
            result=self.request("GET",op+":wait",params={"timeout":"5s" if manual else "30s"},timeout=10 if manual else 38)
            if result.get("name",op)!=op:raise Error("MISMATCH")
            if not result.get("done"):raise Error("PENDING")
            if "error" in result:return dict(released=True,absent=True)
            if (result.get("response") or {}).get("name")!=path:raise Error("MISMATCH")
        if op=="pending":
            # No operation receipt (e.g. lost HTTP response). Do not regard
            # an empty inventory as proof that provisioning has terminated.
            try:current=self.request("GET",path)
            except Error as exc:
                if exc.code==404:raise Error("PENDING") from None
                raise
            if current.get("name")!=path:raise Error("MISMATCH")
        # A manual retry might run after a CLI account switch. A 404 then
        # does not establish that the original account stopped being billed.
        self.request("DELETE",path,params={"allowMissing":"false" if manual else "true"})
        return dict(released=True,absent=False)


def helper(python,*args):
    return [str(python),"-IBu",str(Path(__file__).resolve()),*args]


def main():
    logging.disable(logging.CRITICAL)
    action,project,*args=sys.argv[1:]
    with open(os.devnull,"w") as sink, contextlib.redirect_stdout(sink),contextlib.redirect_stderr(sink):
        try:
            # Do not let a missing login consume notebook code as an OAuth code.
            source=sys.stdin
            with open(os.devnull) as null:
                sys.stdin=null
                api=Service(project)
            sys.stdin=source
            if action=="check" and not args:result=api.check()[0]
            elif action=="release" and not args:result=api.release(json.load(source),manual=True)
            else:
                import colab_web
                name,gpu,*params=args
                proxy=api.proxy(name,gpu)
                colab_web.transfer_action(proxy,action,params,managed=True)
                return
        except Error as exc:result=dict(reason=exc.reason)
        except (Exception,SystemExit):result=dict(reason="TRANSFER")
    print(json.dumps(result))
    if "reason" in result:sys.exit(1)


if __name__=="__main__":main()
