"""Network-free tests against the installed Google CLI's request builder and parser."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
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
        self.fail=None
        self.late=False
        self.extra=False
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
            result={"assignments":[]}
            if self.posted and self.extra:
                result["assignments"].append(dict(self.post_result,endpoint="other",machineShape=1))
        elif parts.path.endswith("/assign"):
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
        resp._content=(")]}'\n"+json.dumps(result)).encode()
        resp.status_code=status
        resp.request=requests.Request(method,url).prepare()
        return resp

    def run_card(self,card="A100",previous=False):
        return alloc.provision(self.state,self.name,card,self.nbh,previous)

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
        self.assertTrue(self.run_card()["recovered"])
        self.assertEqual(self.store.get(self.name).endpoint,"ours")
        self.assertEqual(sum(m=="POST" for m,_,_ in self.calls),1)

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
