"""No network, model, account, or billable device needed."""
import asyncio
from pathlib import Path
import sys
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import cloud_bridge
import jobs
import pipeline as g


class MetalContinuity(unittest.TestCase):
    @unittest.skipUnless(shutil.which("clang"),"requires clang")
    def test_euler_restart(self):
        include=Path(__file__).resolve().parents[1]/"engine/src/model"
        src=r'''
#include "h3_step_state.h"
#include <assert.h>
int main(void) {
    const char *p="checkpoint";
    float v[]={1,2,-3}, a[]={4,5}, out[3], sound[2];
    assert(sg_load_step(p,1,8,out,3,sound,2)==0);
    assert(sg_save_step(p,1,8,3,v,3,a,2));
    assert(sg_load_step(p,1,8,out,3,sound,2)==3);
    assert(!memcmp(v,out,sizeof v) && !memcmp(a,sound,sizeof a));
    assert(sg_load_step(p,0,8,out,3,sound,2)<0);
    assert(sg_load_step(p,1,9,out,3,sound,2)<0);
    assert(sg_load_step(p,1,8,out,2,sound,2)<0);
    assert(!truncate(p,55));
    assert(sg_load_step(p,1,8,out,3,sound,2)<0);
    assert(sg_save_step(p,0,8,6,v,3,a,2));
    assert(sg_load_step(p,0,8,out,3,sound,2)==6);
    v[1]=NAN;
    assert(sg_save_step(p,0,8,7,v,3,a,2));
    assert(sg_load_step(p,0,8,out,3,sound,2)<0);
    return 0;
}'''
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["clang","-std=gnu11","-I",include,"-x","c","-","-o","test","-lm"],
                           input=src,text=True,cwd=d,check=True)
            subprocess.run(["./test"],cwd=d,check=True)

    @unittest.skipUnless(shutil.which("clang") and sys.platform=="darwin","Apple host sampler")
    def test_pika_resume_matches_uninterrupted(self):
        src=r"""
#include "h3_step_state.h"
#include "h3_host.h"
#include <assert.h>
int main(void) {
    const float knots[]={1.f,.972973f,.923077f,.8f,.571429f,.333333f,0.f};
    const float velocity[]={.5f,-.2f,.1f,.35f};
    float baseline[2][4]={{0}}, trial[2][4]={{0}}, halfway[2][4]={{0}};
    for(int run=0;run<2;run++) {
        float (*state)[4]=run?trial:baseline;
        for(int step=0;step<6;step++) {
            if (run && step==3) {
                assert(sg_save_step("pika",0,6,step,state[0],4,state[1],4));
                memset(trial,0,sizeof trial);
                assert(sg_load_step("pika",0,6,state[0],4,state[1],4)==step);
                assert(!memcmp(state,halfway,sizeof trial));
            }
            for(int stream=0;stream<2;stream++){
                uint32_t keys[2];
                h3_renoise_keys(42,step,stream,keys);
                assert(h3_renoise_velocity_step(state[stream],velocity,4,knots[step],knots[step+1],keys));
            }
            if (!run && step==2) memcpy(halfway,baseline,sizeof halfway);
        }
    }
    assert(memcmp(baseline[0],baseline[1],sizeof baseline[0]));
    assert(!memcmp(trial,baseline,sizeof trial));
    return 0;
}"""
        engine=Path(__file__).resolve().parents[1]/"engine/src"
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["clang","-std=gnu11","-I",engine/"model","-I",engine/"core",
                            engine/"core/h3_host.c","-x","c","-","-framework","Accelerate",
                            "-Wl,-dead_strip","-o","test"],input=src,text=True,cwd=d,check=True)
            subprocess.run(["./test"],cwd=d,check=True)

    def test_same_renderer_two_windows(self):
        with tempfile.TemporaryDirectory() as d:
            fake=Path(d)/"renderer"
            fake.write_text('''#!/usr/bin/env python3
import struct,sys
read=sys.stdin.buffer.read
assert sys.argv[1:]==["batch","model"]
for i in range(2):
    count,argc=struct.unpack("<II",read(8))
    assert count==3 and argc==2
    values=[read(struct.unpack("<I",read(4))[0]).decode() for j in range(count)]
    assert values==["output","风"+str(i),"STARGATE_RENDER_SEED="+str(i)]
    print("SG_DONE 0",flush=True)
assert not read(1)
''')
            fake.chmod(0o700)
            with patch.object(g,"BIN",fake),patch.object(g,"model_view",return_value="model"):
                with jobs.MetalSession(dict(mode="ref2v"),Path(d)) as session:
                    for i in range(2):
                        session.run(["output","风"+str(i)],{"STARGATE_RENDER_SEED":i})
                self.assertEqual(session.proc.returncode,0)
                self.assertIsNone(g.child)

    def test_sm80_preflight(self):
        cfg=dict(gpu="A100",cache=False,tela={"model":"workbench","sm80":"build"})
        async def call(*args,code,**kwargs):
            if "compute_cap" in code:return "SG_CUDA 8.0, 580.01"
            if "SG_SM80_READY" in code:
                compile(code,"<preflight>","exec")
                return marker
            return "SG_GPU NVIDIA A100-SXM4-40GB\nSG_NO_DRIVE"
        marker="SG_SM80_FAILED"
        with self.assertRaisesRegex(cloud_bridge.Failure,"未上传素材"):
            asyncio.run(cloud_bridge.check_gpu(call,cfg))
        marker="SG_SM80_READY"
        asyncio.run(cloud_bridge.check_gpu(call,cfg))

    def test_before_colab_upload(self):
        cfg=dict(gpu="L4",cache=False,tela={"model":"workbench"})
        async def call(*args,code,**kwargs):
            if "compute_cap" in code:return "SG_CUDA 8.9, "+driver
            return "SG_GPU NVIDIA L4\nSG_NO_DRIVE"
        driver="560.90"
        with self.assertRaisesRegex(cloud_bridge.Failure,"未上传素材"):
            asyncio.run(cloud_bridge.check_gpu(call,cfg))
        driver="580.01"
        asyncio.run(cloud_bridge.check_gpu(call,cfg))
        cfg["tela"]["model"]="nvfp4"
        with self.assertRaisesRegex(cloud_bridge.Failure,"NVFP4"):
            asyncio.run(cloud_bridge.check_gpu(call,cfg))
