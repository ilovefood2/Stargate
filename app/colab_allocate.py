"""One reviewed allocation attempt using Google Colab CLI 0.8.1.

The parent supplies the same random notebook UUID throughout its bounded
plan. Keep the CLI client's authenticated request and response handling, but
control its private GET/POST pair here so a 503 cannot trigger blind retries.
"""
import contextlib
import json
import logging
import os
from pathlib import Path
import re
import sys
import time
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parent))
import colab_account


def helper(python,name,gpu,notebook,previous=False):
    return [str(python),"-IB",str(Path(__file__).resolve()),"new",name,gpu,notebook,
            "next" if previous else "first"]


# Only known machine-readable statuses may leave this process. Response
# bodies, exception messages and headers may contain user or proxy details.
API_STATUS=("DEADLINE_EXCEEDED","RESOURCE_EXHAUSTED","UNAVAILABLE","INTERNAL",
            "PERMISSION_DENIED","UNAUTHENTICATED","INVALID_ARGUMENT","FAILED_PRECONDITION")


def failure(exc,phase):
    response=getattr(exc,"response",None)
    code=getattr(response,"status_code",None)
    if code not in (400,401,403,409,412,429,500,502,503,504):code=None
    result=dict(status="unknown",phase=phase,http=code,timeout="timeout" in type(exc).__name__.lower())
    if code:
        delay=getattr(response,"headers",{}).get("Retry-After")
        if isinstance(delay,str) and re.fullmatch(r"[0-9]{1,9}",delay.strip()):
            result["retry_after"]=int(delay)
        with contextlib.suppress(ValueError,AttributeError):
            text=response.text
            if text.startswith(")]}'"):text=text[4:]
            status=json.loads(text).get("error",{}).get("status")
            if status in API_STATUS:result["api_status"]=status
    return result


def provision(state,name,gpu,notebook,previous):
    from colab_cli.commands.session import resolve_runtime_options
    from colab_cli.client import Assignment,GetAssignmentResponse
    from colab_cli.state import SessionState
    if not re.fullmatch(r"sg[0-9a-f]{12}",name) or gpu not in colab_account.SUPPORTED:
        return dict(status="rejected",phase="input")
    if state.store.get(name) is not None:
        return dict(status="rejected",phase="name")
    key=uuid.UUID(notebook)
    if key.version!=4:raise ValueError("Invalid notebook")
    client=state.client
    params=resolve_runtime_options(gpu,None,high_mem=gpu in colab_account.HIGH_RAM)
    def inventory():
        return {a.endpoint for a in client.list_assignments()}
    def lookup():
        return client._get_assignment(key,*params)
    try:
        before=inventory()
        ticket=lookup()
    except Exception as exc:
        return dict(failure(exc,"preflight"),status="rejected" if not previous else "unknown")

    recovered=False
    diagnostics={}
    if isinstance(ticket,Assignment):
        # Only this job knows the random notebook ID. Never bind to an
        # unexpected pre-existing VM on the first request.
        if not previous:return dict(status="rejected",phase="collision")
        res=ticket
        recovered=True
    else:
        if previous and before:return dict(status="unknown",phase="inventory")
        if not isinstance(ticket,GetAssignmentResponse) or ticket.acc.upper()!=gpu or ticket.variant!=params[0]:
            return dict(status="rejected",phase="mismatch")
        started=time.monotonic()
        try:
            res=client._post_assignment(key,ticket.token,*params)
        except Exception as exc:
            elapsed=round(time.monotonic()-started,3)
            error=dict(failure(exc,"allocate"),post_seconds=elapsed)
            if error["http"] in (400,401,403,409,412,429):
                return dict(error,status="rejected")
            # The backend can finish after the gateway times out. Re-read
            # this exact notebook and the full account before another POST.
            try:
                for delay in (0,2):
                    if delay:time.sleep(delay)
                    res=lookup()
                    if isinstance(res,Assignment):
                        recovered=True
                        diagnostics=error
                        break
                    if not isinstance(res,GetAssignmentResponse) or inventory()!=before:
                        return dict(error,phase="inventory")
                else:
                    if error["http"]==503 and not before:
                        return dict(error,status="unavailable")
                    return error
            except Exception:
                return dict(error,phase="reconcile")
        else:
            diagnostics["post_seconds"]=round(time.monotonic()-started,3)
        # Even a response found by a post-timeout GET must never take over a
        # VM that already existed before this job submitted its request.
        if res.endpoint in before:
            return dict(diagnostics,status="rejected",phase="collision")
    if not res.endpoint:
        return dict(diagnostics,status="unknown",phase="inventory")
    shape=params[2].name
    if recovered:
        # The lookup was scoped to this exact notebook UUID. It only returns
        # an endpoint and proxy; the current fallback card may never have
        # been requested. Resolve the *original* hardware by endpoint alone.
        try:
            matches=[a for a in client.list_assignments() if a.endpoint==res.endpoint]
            if len(matches)!=1:
                return dict(diagnostics,status="unknown",phase="inventory")
            gpu=matches[0].accelerator.value
            shape=matches[0].machine_shape.name
        except Exception:
            return dict(diagnostics,status="unknown",phase="inventory")
    else:
        gpu=getattr(getattr(res,"accelerator",None),"value",gpu)
    # The CLI owns credential storage. Never print the endpoint or proxy token.
    proxy=res.runtime_proxy_info
    record=SessionState(name=name,token=proxy.token,url=proxy.url,endpoint=res.endpoint,
                        token_expires_at=proxy.expires_at(),variant=params[0].value,
                        accelerator=gpu,machine_shape=shape)
    try:
        state.store.add(record)
    except Exception:
        with contextlib.suppress(Exception):client.unassign(res.endpoint)
        return dict(diagnostics,status="unknown",phase="storage")
    return dict(diagnostics,status="created",gpu=gpu,recovered=recovered,identity=colab_account.identity(res.endpoint))


def main():
    logging.disable(logging.CRITICAL)
    os.environ["COLAB_CLI_REQUEST_TIMEOUT"]="45"
    with open(os.devnull,"w") as quiet,contextlib.redirect_stdout(quiet),contextlib.redirect_stderr(quiet):
        try:
            from colab_cli.common import state
            result=provision(state,*sys.argv[2:5],previous=sys.argv[5]=="next")
        except (Exception,SystemExit):
            result=dict(status="unknown",phase="client")
    print(json.dumps(result))


if __name__=="__main__":main()
