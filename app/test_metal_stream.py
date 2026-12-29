"""No model or Metal device needed. Exercise the code built into the app."""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import jobs


ROOT = Path(__file__).resolve().parents[1]
GPU = ROOT / "engine/src/gpu"


def run_c(arguments, code=None):
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "test"
        command = ["clang", "-std=c11", "-O1", "-D_DARWIN_C_SOURCE", *arguments,
                   "-o", str(target)]
        subprocess.run(command, cwd=ROOT, input=code, text=True, check=True)
        return subprocess.check_output([target], text=True, stderr=subprocess.PIPE)


class MetalModes(unittest.TestCase):
    def test_same_job_inputs(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(jobs.g, "model_view",
                return_value="model"), patch.object(jobs.g, "run") as run, patch.object(jobs, "say"):
            spec = dict(mode="ref2v", prompt="demo", width=736, height=1312, steps=6,
                        frames=141, seed=42, lora="pika", strength=1., pika="euler",
                        extra_loras=[("swap", 1.)], images=["photo"], videos=[("source", None)],
                        sounds=[], swap=True, full_ref=True)
            expected = None
            for mode in (None, "original", "quality", "int8"):
                job = dict(spec, metal_mode=mode) if mode else spec.copy()
                jobs.metal(job, Path(tmp), Path(tmp))
                args, env = run.call_args.args
                env = env.copy()
                self.assertEqual(env.pop("STARGATE_RENDER_METAL_MODE", None),
                                 mode if mode in ("quality", "int8") else None)
                self.assertEqual(env["STARGATE_RENDER_EXTRA_LORA0"], "swap")
                self.assertEqual(env["STARGATE_RENDER_VIDEO0"], "source")
                if expected is None:
                    expected = args, env
                self.assertEqual((args, env), expected)

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("clang"), "needs macOS clang")
    def test_native_stream(self):
        include = ["-Iengine/src/" + d for d in ("core", "model", "io", "gpu", "upscale")]
        files = ["engine/src/model/h3_dit" + d + ".c" for d in ("", "_weights", "_setup", "_stream")]
        result = run_c(["-Iapp", "-Iengine/include", *include, "app/tests/metal_stream.c",
                        *files, "-Wl,-dead_strip"])
        self.assertIn("352 cache simulations passed", result)

    @unittest.skipUnless(shutil.which("clang"), "needs clang")
    def test_qkv_store_indices(self):
        # Compile the actual index expression and compare against a reference
        # transpose. Include the 83,471-token workload and cross the 16-bit boundary.
        core = (GPU / "h3_shaders_core.metal").read_text()
        shader = (GPU / "h3_shaders_blocks.metal").read_text()
        metal = re.search(r"struct qkv_args \{[^}]+\};", core).group()
        cpu = re.search(r"typedef struct \{[^}]+\} qkv_args;", (GPU / "h3_gpu_private.h").read_text()).group()
        kernel = shader.split("kernel void h3_qkv_rope_bf16_coop(", 1)[1].split("\n}", 1)[0]
        index = re.search(r"uint position = [^;]+;\s*uint output_index = [^;]+;", kernel).group()
        for name in ("query", "key", "value"):
            self.assertIn(name + "[output_index] =", kernel)
        code = r"""
#include <stdint.h>
#include <assert.h>
#include <stddef.h>
typedef unsigned uint;
""" + metal + cpu + r"""
_Static_assert(sizeof(struct qkv_args) == sizeof(qkv_args), "size mismatch");
_Static_assert(offsetof(struct qkv_args, head_major) == offsetof(qkv_args, head_major), "offset");
int main(void) {
    const uint lengths[] = {17, 2049, 83471};
    for (uint i = 0; i < 3; i++) for (uint mode = 0; mode <= 1; mode++) {
        struct qkv_args args = {lengths[i], 56, 128, 48, 1, 1e-5f, mode};
        for (uint row = 0; row < args.sequence; row++)
            for (uint head = 0; head < args.heads; head++)
                for (uint dimension = 0; dimension < 128; dimension += i == 2 ? 127 : 1) {
                    """ + index + r"""
                    size_t a = mode ? row : head, b = mode ? head : row;
                    size_t stride = mode ? lengths[i] : 56;
                    assert(output_index == 128 * (a + stride * b) + dimension);
                }
    }
}
"""
        run_c(["-x", "c", "-"], code)


if __name__ == "__main__":
    unittest.main()
