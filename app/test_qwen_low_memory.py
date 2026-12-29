"""The low-RAM adapter must preserve runtime quantization and both prompt passes."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import qwen_low_memory as runner


class QwenMemoryTests(unittest.TestCase):
    def test_release_is_after_evaluation(self):
        layer = Mock(return_value=("embedding", "cache"))
        wrapped = runner.LastUse(layer, lambda x: self.assertIs(wrapped.layer, layer))
        self.assertEqual(wrapped(17), ("embedding", "cache"))
        self.assertIsNone(wrapped.layer)
        with self.assertRaises(RuntimeError):
            wrapped(17)

    def test_stream_preserves_requested_bits_and_cached_weights(self):
        raw = SimpleNamespace(dtype="bfloat16")
        module = SimpleNamespace(attn=SimpleNamespace(to_out=[SimpleNamespace(group_size=64,bits=8,mode="affine")]))
        names={"attn.to_out.0."+suffix for suffix in ("weight","scales","biases")}
        key="attn.to_out.0.weight"
        block=SimpleNamespace(prefix="block.", shard_keys={"shard":["block."+key]}, names=names,
                              module=module, installable=lambda name,x:(name,x))
        mx=Mock(uint32="uint32")
        mx.load.return_value={"block."+key:raw}
        mx.quantize.return_value=("packed","scale","bias")
        packed=dict(runner.load_block(block,mx))
        self.assertEqual(set(packed),names)
        self.assertEqual(packed[key],"packed")
        mx.quantize.assert_called_once_with(raw,group_size=64,bits=8,mode="affine")
        mx.quantize.reset_mock()
        block.shard_keys={"shard":["block."+n for n in names]}
        mx.load.return_value={"block."+n:SimpleNamespace(dtype="uint32") for n in names}
        self.assertEqual(set(dict(runner.load_block(block,mx))),names)
        mx.quantize.assert_not_called()
        block.shard_keys={"shard":["block."+key]}
        with self.assertRaises(RuntimeError):
            runner.load_block(block,mx)

    def test_guidance_keeps_encoder_until_negative_prompt(self):
        class Base:
            def generate_image(self,**kwargs):
                self._encode_prompt()
                self.between=self.text_encoder
                return self._encode_prompt()

            def _encode_prompt(self):
                return (self.text_encoder.layers[0](),)

        mx=Mock()
        model=runner.low_memory_model(Base,mx)()
        model.transformer=Mock()
        model.text_encoder=SimpleNamespace(layers=[Mock(return_value="ok")])
        with patch.object(runner,"stream_transformer") as stream, patch("sys.argv",["test","--model","/test"]):
            self.assertEqual(model.generate_image(guidance=2),("ok",))
            self.assertIsNotNone(model.between)
            self.assertIsNone(model.text_encoder)
            stream.assert_called_once()

    def test_plain_launch_unchanged_and_low_memory_uses_requested_options(self):
        from image_models import launch_command, command
        for engine in ("edit","generate"):
            opts=dict(image_engine=engine,model="/test",seed=42,width=1024,height=1024,
                      steps=40,low_ram=False,guidance=1,bits=None,quantize=8,
                      compute_precision="default",negative_prompt="",use_kv_cache=True,
                      use_step_cache=False,step_cache_ratio=0,sources=[])
            self.assertEqual(launch_command(opts,"prompt","out"),command(opts,"prompt","out"))
            opts["low_ram"]=True
            cmd=launch_command(opts,"prompt","out")
            self.assertEqual(cmd[2].name,"qwen_low_memory.py")
            self.assertEqual(cmd[cmd.index("--quantize")+1],"8")
            self.assertIn("--low-ram",cmd)
