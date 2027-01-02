"""Disk and device checks without downloads, full weights or media generation."""
import ctypes
from pathlib import Path
import os
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

import magi_stream as stream

class Streaming(unittest.TestCase):
    def test_exact_ranges(self):
        self.assertEqual(list(stream.runs([0,1,4,8,9],10)),[(0,2),(4,5),(8,10)])
        for bad in [[1,1],[2,0],[-1],[10]]:
            with self.assertRaises(ValueError):list(stream.runs(bad,10))

    def test_only_active_rows_are_read(self):
        calls=[]
        class Buffer:
            def __init__(self,size,dtype):self.data=ctypes.create_string_buffer(size)
            def data_ptr(self):return ctypes.addressof(self.data)
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/"bank"
            file.write_bytes(b"headerAABBCCDDEEFF")
            def load(spans,address):
                with file.open('rb') as f:
                    reader=NS(_handle=lambda path:f.fileno())
                    for path,start,size,at in spans:
                        calls.append((start,size))
                        self.assertEqual(stream.read_into(reader,path,start,address+at,size),size)
            item=NS(file=file,shape=(6,2),size=12,offset=6)
            torch=NS(empty=Buffer,uint8=1)
            result=stream.read_head(NS(load=load),NS(Span=lambda *x:x),{'w':item},[1,2,5],torch)
            self.assertEqual(calls,[(8,4),(16,2)])
            self.assertEqual(result['w'].data.raw,b'BBCCFF')
            file.write_bytes(b'bad')
            with self.assertRaises(OSError):
                stream.read_head(NS(load=load),NS(Span=lambda *x:x),{'w':item},[0],torch)

    def test_slots_exclude_banks_but_retain_codebooks_and_router(self):
        for kind in ['int8_tensorwise','asym_w4a8_int8']:
            keys=['in','out']
            e={k:NS(shape=(4096,2),size=8192) for k in [*keys,'router','book']}
            packed={k:NS(kind=kind,parts={'weight':NS(key=k,columns=None)}) for k in keys}
            g=NS(entries=e,packed=packed,tensors={k:(k,) for k in e})
            bank=stream.partition(g,keys,NS(layout=lambda d:([],d,len(d))),4096)
            self.assertEqual(set(bank),set(keys))
            self.assertEqual(set(g.places),{'router','book'})
            with self.assertRaises(ValueError):stream.partition(g,keys,None,2048)

    def test_metal_matches_reference(self):
        try:import torch
        except ImportError:self.skipTest('Use the MAGI runtime to check Metal')
        if not torch.backends.mps.is_available():self.skipTest('No Metal')
        from dataclasses import dataclass
        @dataclass
        class Format:
            decode:object
        codec=NS(FORMATS={k:Format(None) for k in ('int8_tensorwise','asym_w4a8_int8')})
        self.assertTrue(stream.metal_decode(codec,torch))
        data=torch.arange(256,dtype=torch.uint8).view(torch.int8).view(2,4,32)
        scale=torch.linspace(.01,.2,8).reshape(2,4)
        rel=torch.tensor([0.5,1,2,4],dtype=torch.float16).repeat(2,4,1)
        book=torch.arange(-8,8,dtype=torch.float32)
        indices=torch.stack([data.int()&15,(data.int()>>4)&15],-1).flatten(-2)
        w4=(book[indices]*rel.repeat_interleave(16,-1)).round().clamp(-127,127)*scale[...,None]
        for key,p,want in [('int8_tensorwise',dict(weight=data,weight_scale=scale[...,None]),data.float()*scale[...,None]),
                           ('asym_w4a8_int8',dict(weight=data,weight_s_channel=scale,weight_s_rel=rel),w4)]:
            got=codec.FORMATS[key].decode({k:v.to('mps') for k,v in p.items()},book.to('mps'),{})
            torch.testing.assert_close(got.cpu(),want.bfloat16(),rtol=0,atol=0)
