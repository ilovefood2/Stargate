"""Network-free tests against the installed Google CLI's request builder and parser."""
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock,patch
from urllib.parse import parse_qs,urlsplit
import uuid

import colab_allocate as alloc

try:
    from colab_cli.client import Client,Prod
    from colab_cli.state import StateStore
    import requests
except ImportError:
    Client=None


@unittest.skipUnless(Client,"Run under cloud-env for the Google CLI adapter")
class Allocation(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store=StateStore(str(Path(tmp.name)/"sessions.json"))
        self.name="sg"+"1"*12
        self.nbh=str(uuid.uuid4())
        self.calls=[]
        self.assign_requests=[]
        self.fail=None
        self.late=False
        self.extra=False
        self.before=[]
        self.after=[]
        self.retry_after=None
        self.posted=False
        self.post_result={"endpoint":"ours","runtimeProxyInfo":{"url":"https://example.invalid/",
            "token":"fake-private","tokenExpiresInSeconds":3600},"variant":1,"accelerator":"A100"}
        self.state=NS(client=Client(Prod(),self),store=self.store)
        sleep=patch.object(alloc.time,"sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def request(self,method,url,**kw):
        parts=urlsplit(url)
        params=parse_qs(parts.query)
        self.calls.append((method,parts.path,params))
        status=200
        if parts.path.endswith("/assignments"):
            result={"assignments":list(self.after if self.posted else self.before)}
            if self.posted and self.extra:
                result["assignments"].append(dict(self.post_result,endpoint="other",machineShape=1))
        elif parts.path.endswith("/assign"):
            # Record what the installed CLI sends to the authentication layer.
            # Never create an authorized session, read tokens or contact Colab.
            req=requests.Request(method,url,headers=kw.get("headers"),params=kw.get("params"),
                                 data=kw.get("data"),json=kw.get("json")).prepare()
            self.assign_requests.append((req.method,req.url,dict(req.headers),req.body,kw.get("timeout")))
            if method=="GET":
                if self.late and self.posted:
                    result=self.post_result
                else:
                    result=dict(acc=params['accelerator'][0].lower(),variant="GPU",nbh=params["nbh"][0],token="fake-ticket")
            else:
                self.assertEqual(kw["headers"]["X-Goog-Colab-Token"],"fake-ticket")
                self.posted=True
                status=self.fail or 200
                result=self.post_result if status==200 else {"error":"redacted"}
        else:raise AssertionError("Unexpected request")
        resp=requests.Response()
        if status==503 and self.retry_after is not None:
            resp.headers["Retry-After"]=self.retry_after
        resp._content=(")]}'\n"+json.dumps(result)).encode()
        resp.status_code=status
        resp.request=requests.Request(method,url).prepare()
        return resp

    def run_card(self,card="A100",previous=False):
        return alloc.provision(self.state,self.name,card,self.nbh,previous)

    def official_new(self,card):
        from colab_cli import cli,common
        from typer.testing import CliRunner
        state=NS(client=self.state.client,store=Mock(),history=Mock())
        args=["new","-s",self.name,"--gpu",card]
        if card=="A100":args.append("--high-mem")
        with patch.object(cli,"state",state),patch.object(common,"state",state), \
             patch.object(cli.auto_update,"run_background_check"),patch.object(cli,"setup_logging"), \
             patch.object(common,"get_credentials",side_effect=AssertionError("unexpected login")), \
             patch("socket.socket.connect",side_effect=AssertionError("unexpected network")), \
             patch.object(uuid,"uuid4",return_value=uuid.UUID(self.nbh)):
            return CliRunner().invoke(cli.app,args)

    @patch.dict(os.environ,COLAB_CLI_REQUEST_TIMEOUT="45")
    def test_request_parity_with_installed_colab_new(self):
        for card in ("A100","G4","L4","H100"):
            with self.subTest(card=card):
                self.post_result["accelerator"]=card
                self.assign_requests.clear()
                result=self.official_new(card)
                self.assertEqual(result.exit_code,0,result.exception)
                official=self.assign_requests[:]
                self.assertEqual([req[0] for req in official],["GET","POST"])
                self.assign_requests.clear()
                self.assertEqual(self.run_card(card)["status"],"created")
                self.assertEqual(self.assign_requests,official)
                self.store.remove(self.name)

    @patch.dict(os.environ,COLAB_CLI_REQUEST_TIMEOUT="45",COLAB_CLI_ASSIGN_RETRIES="3")
    def test_503_same_first_request_different_retry_policy(self):
        self.fail=503
        result=self.official_new("A100")
        self.assertEqual(result.exit_code,1)
        self.assertIn("HTTP 503",result.output)
        official=self.assign_requests[:]
        self.assertEqual(sum(req[0]=="POST" for req in official),4)
        self.assign_requests.clear()
        self.assertEqual(self.run_card()["status"],"unavailable")
        self.assertEqual(self.assign_requests[:2],official[:2])
        self.assertEqual([req[0] for req in self.assign_requests],["GET","POST","GET","GET"])

    def test_public_project_uses_a_scoped_copy_and_never_replays_401(self):
        import colab_public
        from colab_cli import common
        from google.auth.transport.requests import AuthorizedSession
        from google.oauth2.credentials import Credentials
        credentials=Credentials(token="dummy",quota_project_id="initial-project")
        session=AuthorizedSession(credentials)
        captured=[]
        def respond(req,**kwargs):
            captured.append((req.method,req.headers.get("x-goog-user-project")))
            resp=requests.Response()
            resp.status_code=401
            resp._content=b"{}"
            resp.request=req
            return resp
        with patch.object(common,"state",NS(client=NS(session=session))), \
             patch.object(common,"get_credentials",side_effect=AssertionError("unexpected login")), \
             patch("socket.socket.connect",side_effect=AssertionError("unexpected network")):
            api=colab_public.Service("test-project")
            with patch.object(api.session,"send",side_effect=respond),self.assertRaisesRegex(
                    colab_public.Error,"UNAUTHENTICATED"):
                api.request("POST","runtimes",body={})
        self.assertEqual(captured,[("POST","test-project")])
        self.assertEqual(credentials.quota_project_id,"initial-project")

    def test_server_status_never_forwards_response_or_arbitrary_strings(self):
        for text,expected in [
            (")]}'\n"+json.dumps({"error":{"status":"DEADLINE_EXCEEDED","message":"private"}}),"DEADLINE_EXCEEDED"),
            ('{"error":{"status":"private"}}',None),("private gateway failure",None),
            ('{"error":null}',None)]:
            exc=NS(response=NS(status_code=503,text=text))
            result=alloc.failure(exc,"allocate")
            self.assertEqual(result.get("api_status"),expected)
            self.assertNotIn("private",str(result))

    def test_three_503s_do_not_create_a_session_or_downgrade(self):
        self.fail=503
        for i,gpu in enumerate(("A100","G4","L4")):
            result=self.run_card(gpu,previous=bool(i))
            self.assertEqual(result["status"],"unavailable")
            self.assertEqual(result["phase"],"allocate")
            self.assertEqual(result["http"],503)
        self.assertIsNone(self.store.get(self.name))
        posts=[p for m,_,p in self.calls if m=="POST"]
        self.assertEqual([p["accelerator"][0] for p in posts],["A100","G4","L4"])
        self.assertEqual([p.get("shape") for p in posts],[["hm"],None,None])
        self.assertEqual(len({p["nbh"][0] for p in posts}),1)

    def test_503_reconciles_before_one_l4_attempt(self):
        self.fail=503
        self.assertEqual(self.run_card()["status"],"unavailable")
        self.assertIsNone(self.store.get(self.name))
        self.fail=None
        self.post_result["accelerator"]="L4"
        result=self.run_card("L4",True)
        self.assertEqual(result["status"],"created")
        self.assertNotIn("fake-private",str(result))
        self.assertEqual(self.store.get(self.name).accelerator,"L4")
        posts=[p for m,_,p in self.calls if m=="POST"]
        self.assertEqual([p.get("shape") for p in posts],[["hm"],None])
        self.assertEqual(posts[0]["nbh"],posts[1]["nbh"])
        self.assertEqual([p["accelerator"][0] for p in posts],["A100","L4"])

    def test_late_assignment_recovered_without_another_post(self):
        self.fail=503
        self.late=True
        self.after=[dict(self.post_result,machineShape=1)]
        result=self.run_card()
        self.assertTrue(result["recovered"])
        self.assertEqual(result["gpu"],"A100")
        self.assertEqual(result["http"],503)
        self.assertEqual(self.store.get(self.name).endpoint,"ours")
        self.assertEqual(sum(m=="POST" for m,_,_ in self.calls),1)

    def test_late_primary_seen_during_fallback_uses_original_gpu_and_shape(self):
        self.fail=503
        self.assertEqual(self.run_card()["status"],"unavailable")
        # A100 only becomes visible after reconciliation. The G4 GET returns
        # the endpoint of that same notebook, with no accelerator metadata.
        self.late=True
        self.after=[dict(self.post_result,endpoint="other",accelerator="G4",machineShape=0),
                    dict(self.post_result,machineShape=1)]
        result=self.run_card("G4",previous=True)
        self.assertEqual(result["status"],"created")
        self.assertTrue(result["recovered"])
        self.assertEqual(result["gpu"],"A100")
        self.assertNotIn("post_seconds",result)
        self.assertNotIn("fake-private",str(result))
        session=self.store.get(self.name)
        self.assertEqual((session.endpoint,session.accelerator,session.machine_shape),("ours","A100","HIGH_RAM"))
        self.assertEqual(sum(m=="POST" for m,_,_ in self.calls),1)
        self.assertEqual(len({p["nbh"][0] for _,path,p in self.calls if path.endswith("/assign")}),1)

    def test_recovery_never_takes_over_preexisting_endpoint(self):
        self.fail=503
        self.late=True
        self.before=self.after=[dict(self.post_result,machineShape=1)]
        result=self.run_card()
        self.assertEqual((result["status"],result["phase"]),("rejected","collision"))
        self.assertIsNone(self.store.get(self.name))

    def test_recovery_requires_one_matching_endpoint(self):
        self.fail=503
        self.late=True
        item=dict(self.post_result,machineShape=1)
        for rows in ([],[dict(item,endpoint="other")],[item,item]):
            with self.subTest(count=len(rows)):
                self.posted=False
                self.after=rows
                result=self.run_card()
                self.assertEqual((result["status"],result["phase"]),("unknown","inventory"))
                self.assertIsNone(self.store.get(self.name))

    def test_fresh_post_reports_observed_card(self):
        self.post_result["accelerator"]="L4"
        result=self.run_card("G4")
        self.assertEqual(result["gpu"],"L4")
        self.assertFalse(result["recovered"])
        self.assertEqual(self.store.get(self.name).accelerator,"L4")

    def test_post_elapsed_excludes_reconciliation_and_sanitizes_retry_after(self):
        self.fail=503
        self.retry_after=" 30 "
        with patch.object(alloc,"time",monotonic=Mock(side_effect=[1,31.125])):
            result=self.run_card()
        self.assertEqual(result["post_seconds"],30.125)
        self.assertEqual(result["retry_after"],30)
        for invalid in ("12.5","-1","secret","9"*99,"Sun, 06 Nov 1994 08:49:37 GMT"):
            exc=NS(response=NS(status_code=503,headers={"Retry-After":invalid}))
            self.assertNotIn("retry_after",alloc.failure(exc,"allocate"))

    def test_concurrent_session_never_adopted(self):
        self.fail=503
        self.extra=True
        self.assertEqual(self.run_card()["status"],"unknown")
        self.assertIsNone(self.store.get(self.name))
        self.assertEqual(sum(m=="POST" for m,_,_ in self.calls),1)

    def test_t4_rejected_before_api_calls(self):
        self.assertEqual(self.run_card("T4")["status"],"rejected")
        self.assertEqual(self.calls,[])

    def test_412_does_not_retry(self):
        self.fail=412
        self.assertEqual(self.run_card()["status"],"rejected")
        self.assertIsNone(self.store.get(self.name))
        self.assertEqual(sum(m=="POST" for m,_,_ in self.calls),1)
