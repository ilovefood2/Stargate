"""No credentials or sockets. Exercise v1beta with a scripted in-memory transport."""
import asyncio
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock,patch
import uuid

import cloud
import cloud_bridge as bridge
import colab_lease as lease
import colab_public as public
import pipeline
import studio_server as server

PROJECT="test-project"
A100=dict(variant="VARIANT_GPU",accelerator="A100",shape="SHAPE_HIGHMEM")
L4=dict(variant="VARIANT_GPU",accelerator="L4",shape="SHAPE_STANDARD")
OP="operations/fake-1"
SPEC=dict(runtimeSpecs=[dict(key=k,eligible=True) for k in [A100,L4,dict(L4,accelerator="T4")]])


def reason(name):
    return dict(code=9,message="private",details=[{"@type":"type.googleapis.com/google.rpc.ErrorInfo","reason":name}])


class Transport:
    def __init__(self):
        self.calls=[]
        self.queue=[]

    def request(self,method,url,**kwargs):
        assert url.startswith(public.BASE)
        assert kwargs["allow_redirects"] is False
        assert kwargs["headers"]["x-goog-user-project"]==PROJECT
        path=url[len(public.BASE):]
        self.calls.append((method,path,kwargs["params"],kwargs["json"]))
        code,data=self.queue.pop(0)
        return NS(status_code=code,json=lambda:data)

    def add(self,*items):
        self.queue.extend(i if isinstance(i,tuple) else (200,i) for i in items)

    def paths(self):
        return [method+" "+path for method,path,_,_ in self.calls]


class Protocol(unittest.TestCase):
    def setUp(self):
        self.http=Transport()
        self.api=public.Service(PROJECT,self.http)
        self.item=public.receipt(PROJECT,"A100")
        self.name="runtimes/"+self.item["name"]
        self.ready=dict(name=OP,done=True,response={"name":self.name})
        self.machine=dict(name=self.name,runtimeSpec=A100,connectionInfo=dict(url="https://example.invalid/",token="dummy"))

    def start(self):
        stop=Mock()
        stop.is_set.return_value=False
        return self.api.start(self.item,A100,Mock(),Mock(),stop)

    def test_eligibility_check_only_gets_specs_and_inventory(self):
        self.http.add(SPEC,dict(runtimes=[self.machine]))
        info,cards=self.api.check()
        self.assertEqual(info,dict(connected=True,eligible=["A100","L4"],active=["A100"],assignments=1))
        self.assertEqual(cards,{"A100":A100,"L4":L4})
        self.assertNotIn("dummy",str(info))
        self.assertEqual(self.http.paths(),["GET runtimespecs","GET runtimes"])
        self.http.add(SPEC,dict(runtimes=[self.machine]))
        with self.assertRaisesRegex(public.Error,"TOO_MANY_ACTIVE"):self.api.selected("A100")

    def test_standard_a100_and_unentitled_cards_not_eligible(self):
        self.http.add(dict(runtimeSpecs=[dict(key=dict(A100,shape="SHAPE_STANDARD"),eligible=True),
                                        dict(key=L4,eligible=False)]),{})
        with self.assertRaisesRegex(public.Error,"INELIGIBLE"):self.api.selected("A100")

    def test_bad_project_and_disabled_api_do_not_request_a_runtime(self):
        for project in ("a","-my-project","abcde-",PROJECT+"\r\nX: value",None):
            with self.assertRaises(public.Error):public.Service(project,self.http)
        self.http.add((403,dict(error=reason("SERVICE_DISABLED"))))
        with self.assertRaisesRegex(public.Error,"SERVICE_DISABLED") as failure:self.api.check()
        self.assertNotIn("private",str(failure.exception))
        self.assertEqual(self.http.paths(),["GET runtimespecs"])

    def test_wait_past_first_poll_without_another_create(self):
        self.http.add(dict(name=OP),dict(name=OP,done=False),self.ready,self.machine,{})
        self.assertEqual(self.start(),"HIGH_RAM")
        self.assertTrue(self.api.release(self.item)["released"])
        self.assertEqual(self.http.paths(),["POST runtimes","GET "+OP+":wait","GET "+OP+":wait",
                                            "GET "+self.name,"DELETE "+self.name])
        _,_,params,body=self.http.calls[0]
        self.assertEqual(uuid.UUID(params["requestId"]).version,4)
        self.assertEqual(params["runtimeId"],self.item["name"])
        self.assertEqual(body,{"runtimeSpec":A100})
        self.assertEqual(self.http.calls[1][2],{"timeout":"30s"})

    def test_transient_wait_failure_never_reposts(self):
        self.http.add(dict(name=OP),(503,{}),self.ready,self.machine)
        self.assertEqual(self.start(),"HIGH_RAM")
        self.assertEqual(self.http.paths().count("POST runtimes"),1)

    def test_operation_failure_does_not_become_a_generic_503(self):
        self.http.add(dict(name=OP),dict(name=OP,done=True,error=reason("NO_RUNTIMES")))
        with self.assertRaisesRegex(public.Error,"NO_RUNTIMES"):self.start()
        self.assertEqual(self.item["operation"],"rejected")
        self.assertEqual(self.http.paths(),["POST runtimes","GET "+OP+":wait"])

    def test_never_follows_foreign_operations_or_runtimes(self):
        self.http.add(dict(name="https://example.invalid"),dict(name=OP,done=True,response=dict(name="runtimes/other")))
        for _ in range(2):
            with self.assertRaises(public.Error):self.start()
        self.assertEqual(self.http.paths(),["POST runtimes"]*2)

    def test_pending_release_must_not_claim_an_empty_inventory_is_final(self):
        self.http.add((404,{}))
        with self.assertRaisesRegex(public.Error,"PENDING"):self.api.release(self.item)
        self.item["operation"]=OP
        self.http.add(dict(name=OP))
        with self.assertRaisesRegex(public.Error,"PENDING"):self.api.release(self.item)
        self.http.add(self.ready,{})
        self.assertTrue(self.api.release(self.item,manual=True)["released"])
        self.assertEqual(self.http.calls[-1],("DELETE",self.name,dict(allowMissing="false"),None))

    def test_cancel_while_saving_skips_post(self):
        stop=threading.Event()
        self.api.start(self.item,A100,lambda *_:stop.set(),Mock(),stop)
        self.assertFalse(self.http.calls)

    def test_proxy_requires_exact_card_name_and_https(self):
        for machine in (dict(self.machine,runtimeSpec=L4),dict(self.machine,name="runtimes/other"),
                        dict(self.machine,connectionInfo=dict(url="http://example.invalid",token="dummy"))):
            self.http.add(machine)
            with self.assertRaises(public.Error):self.api.proxy(self.item["name"],"A100")


class Lifecycle(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.http=Transport()
        self.api=public.Service(PROJECT,self.http)
        self.item=public.receipt(PROJECT,"A100")
        self.name="runtimes/"+self.item["name"]
        self.ready=dict(name=OP,done=True,response=dict(name=self.name))
        self.machine=dict(name=self.name,runtimeSpec=A100)
        self.cfg=dict(provider="colab",profile="workbench",gpu="A100",public_project=PROJECT,
                      minutes=120,high_ram=True,keep=False,cache=False)
        for p in [patch.object(pipeline,"RUNTIME",Path(tmp.name)),patch.object(bridge,"REPORT",{}),
                  patch.object(bridge,"stage"),patch.object(public,"Service",return_value=self.api),
                  patch.object(public,"receipt",return_value=self.item),patch.object(bridge,"account",side_effect=AssertionError),
                  patch.object(bridge,"command",return_value=(0,"SG_GPU NVIDIA A100-SXM4-40GB\nSG_MEMORY 40960 85000"))]:
            p.start()
            self.addCleanup(p.stop)

    async def test_transfer_and_release_before_local_export(self):
        self.http.add(SPEC,{},self.ready,self.machine,{})
        with patch("colab_transfer.transfer") as transfer:
            await bridge.colab(self.cfg)
            transfer.assert_awaited_once()
        self.assertEqual(self.http.paths()[-1],"DELETE "+self.name)
        self.assertIsNone(lease.read())
        self.assertTrue(bridge.REPORT["released"])
        self.assertTrue(bridge.REPORT["high_ram_verified"])
        self.assertNotIn(PROJECT,json.dumps(bridge.REPORT))

    async def test_wrong_gpu_stops_before_upload(self):
        self.http.add(SPEC,{},self.ready,self.machine,{})
        bridge.command.return_value=(0,"SG_GPU NVIDIA T4")
        with patch("colab_transfer.transfer") as transfer,self.assertRaises(bridge.Failure):
            await bridge.colab(self.cfg)
        transfer.assert_not_called()
        self.assertTrue(bridge.REPORT["released"])

    async def test_unconfirmed_delete_preserves_record_for_manual_release(self):
        self.http.add(SPEC,{},self.ready,self.machine,(503,{}))
        with patch("colab_transfer.transfer"):await bridge.colab(self.cfg)
        self.assertEqual(lease.public()["state"],"check")
        self.assertTrue(lease.public()["public_api"])
        self.assertNotIn(PROJECT,str(lease.public()))
        with self.assertRaises(ValueError):lease.match(self.cfg)
        with patch.object(cloud,"public_query",return_value=dict(released=True)) as retry:
            cloud.release_colab(self.item["name"])
            self.assertEqual(retry.call_args.args[0],"release")
        self.assertIsNone(lease.read())

    async def test_cancel_after_post_still_finishes_cleanup(self):
        started=threading.Event()
        proceed=threading.Event()
        original=self.api.request
        def delayed(method,path,**kw):
            if method=="POST":
                started.set()
                proceed.wait(timeout=4)
            return original(method,path,**kw)
        self.http.add(SPEC,{},dict(name=OP),self.ready,{})
        with patch.object(self.api,"request",side_effect=delayed),patch("colab_transfer.transfer") as transfer:
            task=asyncio.create_task(bridge.colab(self.cfg))
            self.assertTrue(await asyncio.to_thread(started.wait,2))
            task.cancel()
            await asyncio.sleep(0)
            proceed.set()
            with self.assertRaises(asyncio.CancelledError):await task
            transfer.assert_not_called()
        self.assertEqual(self.http.paths()[-1],"DELETE "+self.name)
        self.assertTrue(bridge.REPORT["released"])
        self.assertIsNone(lease.read())

    async def test_full_disk_after_post_does_not_prevent_deletion(self):
        self.http.add(SPEC,{},self.ready,{})
        with patch.object(lease,"save",side_effect=[None,OSError(),OSError()]),self.assertRaises(OSError):
            await bridge.colab(self.cfg)
        self.assertEqual(self.http.paths()[-1],"DELETE "+self.name)
        self.assertTrue(bridge.REPORT["released"])

    async def test_server_allows_only_explicit_forget_of_failed_public_record(self):
        body=dict(name=self.item["name"],confirmed=True)
        lease.save(self.item,"busy")
        with self.assertRaises(ValueError):server.forget_public(body)
        lease.save(self.item,"check")
        with self.assertRaises(ValueError):server.forget_public(dict(body,confirmed=False))
        with self.assertRaises(ValueError):server.forget_public(dict(body,name="different"))
        with patch.object(cloud,"public_query") as helper:
            self.assertTrue(server.forget_public(body)["ok"])
            helper.assert_not_called()
        self.assertIsNone(lease.read())
