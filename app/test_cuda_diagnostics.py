"""No GPU, private media or network. Exercise the real worker and receiver."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch
import cuda_diagnostics as diag
import cloud_bridge
import deepinfra_ssh as ssh
import pipeline

PRIVATE="fixture prompt /Users/example/private.png hf_fixture_secret 192.0.2.91"

def failure(text,cls=RuntimeError):
    try:raise cls(text)
    except Exception as exc:return diag.record(exc)


class Diagnostic(unittest.TestCase):
    def setUp(self):
        diag.mark("h3_sampling")
        self.addCleanup(diag.mark,"startup")
    def test_classification_and_safe_details(self):
        for message,kind,detail in (
            ("CUDA out of memory. Tried to allocate 1.25 GiB. "+PRIVATE,"oom",{"requested_mib":1280}),
            ("Expected scalar type Float but found BFloat16 "+PRIVATE,"dtype",{"dtypes":["float32","bfloat16"]}),
            ("mat1 and mat2 shapes cannot be multiplied (12x64 and 32x16) "+PRIVATE,"shape",{"dimensions":[12,64,32,16]}),
            ("CUDA error: an illegal memory access was encountered "+PRIVATE,"illegal_access",{}),
            ("CUDA error: device-side assert triggered "+PRIVATE,"device_assert",{}),
            ("CUDA error: CUDA driver version is insufficient for CUDA runtime version "+PRIVATE,"cuda_driver",{}),
            ("CUDA unavailable "+PRIVATE,"cuda_device",{}),
            ("CUBLAS_STATUS_ALLOC_FAILED "+PRIVATE,"cuda_alloc",{"status":"CUBLAS_STATUS_ALLOC_FAILED"}),
            ("No available kernel. Aborting execution. "+PRIVATE,"sdpa",{}),
            ("CUDA error: no kernel image is available for execution "+PRIVATE,"kernel_image",{}),
            ("opaque runtime error "+PRIVATE,"runtime",{}),
        ):
            with self.subTest(kind=kind):
                r=failure(message);self.assertEqual(r["kind"],kind);self.assertEqual(r["detail"],detail)
                self.assertEqual(diag.parse(diag.wire(r)),r)
                exposed=diag.wire(r).decode()+" ".join(diag.lines(r))
                for secret in PRIVATE.split():self.assertNotIn(secret,exposed)
        OOM=type("OutOfMemoryError",(RuntimeError,),{})
        self.assertEqual(failure(PRIVATE,OOM)["kind"],"oom")
        self.assertEqual(failure(PRIVATE,MemoryError)["kind"],"ram")
    def test_public_stack_only_no_source_path_or_locals(self):
        context={"__name__":"cuda_media"}
        exec(compile("def still():\n    hidden = 'private source string'\n    raise RuntimeError(hidden)\n","/Users/example/private.py","exec"),context)
        try:context["still"]()
        except RuntimeError as e:r=diag.record(e)
        self.assertIn(["cuda_media","still",3],r["frames"])
        self.assertNotIn("private",diag.wire(r).decode())
    def test_transport_rejects_every_untrusted_string(self):
        base=failure("runtime")
        for key,value in (("phase",PRIVATE),("kind",PRIVATE),("type",PRIVATE),("detail",{"message":PRIVATE}),
                          ("detail",{"dtypes":[PRIVATE,"float32"]}),("detail",{"status":PRIVATE}),
                          ("frames",[["comfy."+PRIVATE,"execute",1]]),("frames",[["comfy.ops",PRIVATE,1]]),
                          ("memory",{"free_mib":PRIVATE}),("frames",[["cuda_media","still",1]]*11)):
            bad=dict(base,**{key:value})
            self.assertIsNone(diag.wire(bad))
            raw=diag.PREFIX+json.dumps(bad).encode()
            self.assertIsNone(diag.parse(raw))
        self.assertIsNone(diag.parse(b"SG_DIAG "+b"x"*5000))
        self.assertIsNone(diag.parse(b"prefix SG_DIAG "+b"{}"))
        self.assertIsNone(diag.parse(b"SG_DIAG "+b"["*1000+b"]"*1000))
    def test_actual_worker_failures_do_not_print_raw_trace(self):
        src=Path(diag.__file__).parent
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);bin=root/"bin";bin.mkdir()
            (bin/"nvidia-smi").write_text("#!/bin/sh\nprintf 'NVIDIA L40\\n'\n")
            (bin/"nvidia-smi").chmod(0o700)
            shutil.copy2(src/"cuda_worker.py",root/"worker.py")
            shutil.copy2(src/"cuda_diagnostics.py",root/"cuda_diagnostics.py")
            (root/"job.json").write_text(json.dumps(dict(gpu="L40",schema=2,weights={},parts=[])))
            for msg,kind in (("opaque RuntimeError "+PRIVATE,"runtime"),("CUDA out of memory "+PRIVATE,"oom")):
                (root/"cuda_workbench.py").write_text("import cuda_diagnostics as d\ndef run(job):\n d.mark('h3_sampling')\n raise RuntimeError("+repr(msg)+")\n")
                p=subprocess.run([sys.executable,"-IBu","worker.py"],cwd=root,capture_output=True,
                    env=dict(os.environ,PATH=str(bin)+":"+os.environ["PATH"]),timeout=10)
                self.assertNotEqual(p.returncode,0)
                records=[diag.parse(line) for line in p.stdout.splitlines() if line.startswith(diag.PREFIX)]
                self.assertEqual(len(records),1)
                self.assertEqual(records[0]["kind"],kind)
                self.assertEqual(records[0]["phase"],"h3_sampling")
                self.assertTrue(any(f[:2]==["cuda_workbench","run"] for f in records[0]["frames"]))
                self.assertIn(b"SG_STAGE failed RuntimeError",p.stdout)
                self.assertEqual(p.stderr,b"")
                for secret in PRIVATE.split():self.assertNotIn(secret.encode(),p.stdout)
    def test_ssh_receipt_and_local_render_log(self):
        row=failure("Expected scalar type Float but found BFloat16 "+PRIVATE)
        bad=diag.PREFIX+json.dumps(dict(row,detail={"message":PRIVATE})).encode()
        with tempfile.TemporaryDirectory() as t:
            src=Path(t)/"empty";src.touch()
            conn=ssh.Connection("hyperstack")
            conn.channel=Mock()
            wire=io.BytesIO(bad+b"\n"+diag.wire(row)+b"\n"+diag.wire(row)+b"\nSG_CLEANED\nSG_ERROR inference\n")
            with patch.dict(cloud_bridge.REPORT,{},clear=True),patch.object(cloud_bridge,"stage") as log:
                with self.assertRaisesRegex(ssh.Error,"远端推理失败"):conn.exchange(wire,src,0,log,cloud_bridge.worker_event)
                self.assertTrue(conn.cleaned)
                self.assertEqual(conn.failure_diagnostic,row)
                self.assertEqual(cloud_bridge.REPORT["diagnostics"],[row])
                lines="\n".join(c.args[0] for c in log.call_args_list)
                self.assertIn("H3 sampling",lines);self.assertIn("float32 → bfloat16",lines)
                self.assertIn("已确认本次远端任务清理完成",lines)
                self.assertNotIn(PRIVATE,lines)
            conn=ssh.Connection("hyperstack");conn.channel=Mock();conn.request_stop()
            with self.assertRaises(ssh.Error):conn.exchange(io.BytesIO(diag.wire(row)+b"\nSG_CLEANED\nSG_ERROR disconnect\n"),src,0,lambda *_:None,Mock())
            self.assertTrue(conn.cleaned);self.assertIsNone(conn.failure_diagnostic)
    def test_nested_exception_and_abrupt_exit_are_distinct(self):
        try:
            try:raise ValueError(PRIVATE)
            except ValueError as cause:raise RuntimeError("opaque failure") from cause
        except RuntimeError as exc:row=diag.record(exc)
        self.assertEqual(row["kind"],"runtime")
        self.assertNotIn(PRIVATE,diag.wire(row).decode())
        for rc,key in ((-9,"signal"),(137,"exit_code"),(1,"exit_code"),(0,"exit_code")):
            exitrow=diag.exit_record(rc,"h3_sampling")
            self.assertEqual(exitrow["kind"],"worker_exit")
            self.assertEqual(exitrow["detail"],{key:abs(rc)})
            self.assertNotIn("显存不足",diag.summary(exitrow))
            self.assertEqual(diag.parse(diag.wire(exitrow)),exitrow)
        self.assertEqual(diag.safe_phase(b"SG_STAGE H3 image VAE decode","image"),"h3_vae_decode")
        self.assertEqual(diag.safe_phase(("SG_STAGE "+PRIVATE).encode(),"image"),"image")

    def test_diagnostic_survives_cleanup_transport_failure_and_report_write(self):
        import asyncio
        row=failure("CUDA out of memory "+PRIVATE)
        conn=ssh.Connection("hyperstack")
        calls=[]
        def transfer(*_):
            calls.append(1)
            conn.failure_diagnostic=row
            conn.close()  # normal connection teardown also sets cancel
            raise ssh.Error("SSH 中断或远端 Python 未启动，请检查节点和任务日志")
        async def run():
            report={}
            with patch.object(ssh,"Connection",return_value=conn),patch.object(conn,"transfer",side_effect=transfer):
                with self.assertRaisesRegex(cloud_bridge.Failure,"原始诊断.*CUDA out of memory.*未确认远端清理"):
                    await ssh.render(dict(provider="hyperstack",index=0),lambda *_:None,lambda *_:None,report,cloud_bridge.Failure)
            self.assertEqual(report["remote_cleanup"],"unknown")
        asyncio.run(run())
        self.assertEqual(calls,[1])
        with patch.dict(cloud_bridge.REPORT,{"diagnostics":[row]},clear=True),patch("tempfile.NamedTemporaryFile",side_effect=OSError("fixture private path")),patch.object(cloud_bridge,"stage") as log:
            cloud_bridge.persist_report()
            self.assertNotIn("fixture private path",str(log.call_args_list))
        # Best-effort telemetry must not replace the actual exception.
        fake=Mock();fake.cuda.is_initialized.return_value=True
        fake.cuda.mem_get_info.side_effect=RuntimeError(PRIVATE)
        fake.cuda.memory_allocated.return_value=3*1048576
        fake.cuda.memory_reserved.side_effect=RuntimeError(PRIVATE)
        fake.cuda.max_memory_allocated.return_value=4*1048576
        with patch.dict(sys.modules,{"torch":fake}):
            r=failure("Expected scalar type Float but found BFloat16")
        self.assertEqual(r["kind"],"dtype")
        self.assertEqual(r["memory"],{"allocated_mib":3,"peak_mib":4})
        self.assertNotIn(PRIVATE,diag.wire(r).decode())

    def test_actual_pipeline_durable_log_report_and_task_note(self):
        import studio_server
        row=failure("Expected scalar type Float but found BFloat16 "+PRIVATE)
        with tempfile.TemporaryDirectory() as t:
            job=Path(t);packet=job/"packet";packet.mkdir()
            src=str(Path(diag.__file__).parent)
            code=("import sys,os;sys.path.insert(0,"+repr(src)+");os.chdir("+repr(str(packet))+");"
                  "import cuda_diagnostics as d,cloud_bridge as b;"
                  "b.worker_event(d.wire("+repr(row)+"),'Hyperstack SSH');"
                  "b.REPORT['remote_cleanup']='confirmed';b.persist_report();"
                  "print('远端推理失败 · '+d.summary("+repr(row)+"),flush=True);sys.exit(1)")
            log=job/"render.log"
            with log.open("w",encoding="utf8") as stream,patch.object(pipeline,"log",stream):
                with self.assertRaisesRegex(ValueError,"H3 sampling.*Tensor dtype mismatch"):
                    pipeline.run([sys.executable,"-IBu","-c",code])
            written=log.read_text()
            self.assertIn("错误诊断 · H3 sampling",written)
            self.assertIn("float32 → bfloat16",written)
            self.assertNotIn(PRIVATE,written)
            report=json.loads((job/"cloud-usage.json").read_text())
            self.assertEqual(report["diagnostics"],[row]);self.assertEqual(report["remote_cleanup"],"confirmed")
            self.assertFalse((job/"packet"/"cloud-usage.json").exists())
            for line in written.splitlines():
                if line.startswith("STAGE ") and "错误诊断" in line:
                    task={"image":True}
                    studio_server.stage(task,studio_server.image_progress(line))
                    self.assertIn("错误诊断",task["note"])
                    break
            else:self.fail("Diagnostic not in the actual task log")

    def test_hosted_result_validates_record(self):
        row=failure("CUDA out of memory "+PRIVATE)
        with patch.dict(cloud_bridge.REPORT,{},clear=True),patch.object(cloud_bridge,"stage") as stage:
            with self.assertRaisesRegex(cloud_bridge.Failure,"CUDA out of memory"):cloud_bridge.save(dict(failed="runtime",diagnostic=row))
            self.assertEqual(cloud_bridge.REPORT["diagnostics"],[row])
            self.assertNotIn(PRIVATE,str(stage.call_args_list))
        with patch.dict(cloud_bridge.REPORT,{},clear=True),patch.object(cloud_bridge,"stage") as stage:
            with self.assertRaisesRegex(cloud_bridge.Failure,"CUDA 生成失败"):cloud_bridge.save(dict(failed="runtime",diagnostic=dict(row,detail={"message":PRIVATE})))
            stage.assert_not_called()
