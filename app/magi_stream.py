"""Apple-only disk staging for the pinned MAGI INT8 and W4A8 layouts.

Keep the original layer loader for dense weights and codebooks. Route first,
then pack only live experts from one head while MPS computes the last one.
No network, output conversion or model selection in this module.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import ctypes
import os

GIB = 1 << 30


def read_into(reader, file, offset, address, size):
    # EasyMAGI2's Reader owns one file descriptor per file per worker.
    fd = reader._handle(file)
    view = memoryview((ctypes.c_ubyte * size).from_address(address)).cast('B')
    if hasattr(os, 'preadv'):
        return os.preadv(fd, [view], offset)
    os.lseek(fd, offset, os.SEEK_SET)
    return os.readv(fd, [view])


def partition(group, names, disk, count):
    """Remove expert banks from both dense staging slots, not their books."""
    rows = {}
    for name in names:
        packed = group.packed.get(name)
        if not packed:
            continue
        if packed.kind not in ('int8_tensorwise', 'asym_w4a8_int8'):
            raise ValueError('MAGI expert format mismatch: ' + packed.kind)
        for part in packed.parts.values():
            keys = group.tensors[part.key]
            if len(keys) != 1 or part.columns is not None:
                raise ValueError('Expected contiguous expert tensors')
            entry = group.entries[keys[0]]
            if not entry.shape or entry.shape[0] != count or entry.size % count:
                raise ValueError('Invalid MAGI expert dimension')
            rows[part.key] = entry
    if rows and not all(name in group.packed for name in names):
        raise ValueError('Incomplete MAGI expert pair')
    if rows:
        excluded = {group.tensors[k][0] for k in rows}
        dense = {k:v for k,v in group.entries.items() if k not in excluded}
        group.spans, group.places, group.size = disk.layout(dense)
    return rows


def runs(indices, limit):
    """Consecutive source rows become one disk extent per tensor."""
    start = last = -1
    for i in indices:
        if not last < i < limit:
            raise ValueError('Invalid expert row')
        if i != last+1 or start < 0:
            if start >= 0:
                yield start, last+1
            start = i
        last = i
    if start >= 0:
        yield start, last+1


def read_head(reader, disk, tensors, indices, torch):
    out = {}
    if not indices:
        raise ValueError('No active experts')
    for key, entry in tensors.items():
        stride = entry.size // entry.shape[0]
        data = torch.empty(len(indices)*stride, dtype=torch.uint8)
        spans = []
        at = 0
        for lo, hi in runs(indices, entry.shape[0]):
            size = (hi-lo)*stride
            spans.append(disk.Span(entry.file, entry.offset+lo*stride, size, at))
            at += size
        if entry.offset+entry.size > os.stat(entry.file).st_size:
            raise OSError('Truncated MAGI expert tensor')
        reader.load(spans, data.data_ptr())
        out[key] = data
    return out


def install(nodes, store, model, torch, interrupt):
    tier = nodes.tiering
    names = store.checkpoint.EXPERTS
    shape = model.Shape()
    count = shape.moe_heads * shape.experts
    store.disk.Reader._read = read_into

    def plan_for(source, options, tokens, hardware=None):
        # Use actual post-partition sizes. Never reserve 2 x a 13 GB shard.
        layers, _ = store.checkpoint.read(source, tier.LAYERS)
        dense = []
        peak = 0
        for layer in layers:
            group = store._Group(layer)
            banks = partition(group, names, store.disk, count)
            peak = max(peak, sum(e.size for e in banks.values()) // shape.moe_heads)
            dense.append(group.size)
        if not peak:
            raise ValueError('No MAGI expert weights found')
        layout = replace(tier.read_layout(source), layers=dense)
        hw = hardware or nodes.read_hardware()
        # Count two packed heads in addition to both dense slots. MPS and
        # CPU share the same physical pool. Keep original system protections.
        staging = 2*(max(dense)+peak)
        available = max(0, min(hw.vram_free, hw.ram_free-staging-6*GIB))
        adjusted = replace(hw, vram_free=available)
        plan = tier.make_plan(layout, adjusted, tokens, mode=tier.MODE_STREAM,
                              vram_reserve_gb=options['vram_reserve_gb'],
                              ram_reserve_gb=options['ram_reserve_gb'])
        plan.staging = staging
        plan.disk_per_step = layout.total-layout.shared
        if hw.ram_free < staging+6*GIB:
            plan.refused = 'MAGI-2 预读缓冲空间不足，请先释放统一内存'
        print(f'SG_STAGE MAGI-2 dense={max(dense)/GIB:.2f} GiB head={peak/GIB:.2f} GiB buffers={staging/GIB:.2f} GiB', flush=True)
        return plan

    class StreamingStore(store.Store):
        def __init__(self, source, tiers, device, **kw):
            if any(t != 'disk' for t in tiers):
                raise ValueError('MAGI streaming requires disk tiers')
            super().__init__(source, tiers, device, **kw)
            self.banks = [partition(g, names, store.disk, count) for g in self.groups]
            self.prefetch = ThreadPoolExecutor(1, thread_name_prefix='magi-head')

        def close(self):
            self.prefetch.shutdown(wait=True, cancel_futures=True)
            super().close()

    def moe(x, following, layer, owner, w, shape, budget):
        heads = x.view(x.shape[0], shape.moe_heads, -1)
        ids, probs = model._route(heads, w['router'], w['bias'], shape)
        host_ids = ids.cpu()
        banks = owner.banks[layer._index]

        @torch.inference_mode()
        def prepare(h):
            chosen, index = torch.unique(host_ids[:,h:h+1], sorted=True, return_inverse=True)
            indices = (chosen+h*shape.experts).tolist()
            data = read_head(owner._reader, store.disk, banks, indices, torch)
            return index, data, len(indices)

        pending = owner.prefetch.submit(prepare, 0)
        try:
            for h in range(shape.moe_heads):
                interrupt()
                index, data, size = pending.result()
                pending = None
                if h+1 < shape.moe_heads:
                    pending = owner.prefetch.submit(prepare, h+1)
                loaded = {k:owner.upload([buf], store._DTYPES[banks[k].dtype],
                          (size, *banks[k].shape[1:])) for k,buf in data.items()}
                weights = tuple(layer.weight(name, loaded=loaded) for name in names)
                del data, loaded
                mine = heads[:,h:h+1]
                mine.copy_(model._run_experts(mine, index.to(x.device), probs[:,h:h+1],
                                               weights, replace(shape, experts=size), budget))
                del weights
        finally:
            if pending is not None and not pending.cancel():
                pending.exception()
        return x

    nodes.plan_for = plan_for
    store.Store = StreamingStore
    # The stock eager fetch happens before routing. Defer until IDs exist.
    model._fetch_experts = lambda *args: None
    model._moe = moe


# A single Metal dispatch expands each packed matrix directly into BF16.
# No full-size int32 indices or fp32 values on the unified memory heap.
_SHADER = r"""
#include <metal_stdlib>
using namespace metal;
kernel void sg_int8(device bfloat *dst, device const char *src,
                    device const float *scale, constant int &cols,
                    uint i [[thread_position_in_grid]]) {
    dst[i] = bfloat(float(src[i]) * scale[i / uint(cols)]);
}
kernel void sg_w4(device bfloat *dst, device const uchar *src,
                  device const float *scale, device const half *rel,
                  device const float *book, constant int &cols,
                  constant int &group, uint i [[thread_position_in_grid]]) {
    uint code = (src[i >> 1] >> ((i & 1u)*4u)) & 15u;
    float q = rint(book[code] * float(rel[i / uint(group)]));
    dst[i] = bfloat(clamp(q, -127.f, 127.f) * scale[i / uint(cols)]);
}
"""


def metal_decode(codec, torch):
    if not hasattr(torch.mps, 'compile_shader'):
        return False
    try:
        lib = torch.mps.compile_shader(_SHADER)
        kernels = (lib.sg_int8, lib.sg_w4)
    except RuntimeError:
        return False

    def wrap(original, w4):
        def decode(p, book, info):
            data = p['weight']
            scale = p.get('weight_s_channel' if w4 else 'weight_scale')
            if (data.device.type != 'mps' or data.dtype != torch.int8 or data.ndim < 2 or
                    scale is None or scale.dtype != torch.float32 or
                    scale.numel() != data.numel() // data.shape[-1] or
                    any(t.storage_offset() or not t.is_contiguous() for t in p.values())):
                return original(p, book, info)
            cols = data.shape[-1] * (2 if w4 else 1)
            args = [scale]
            if w4:
                rel = p['weight_s_rel']
                if (rel.dtype != torch.float16 or rel.shape[:-1] != data.shape[:-1] or
                        not rel.shape[-1] or cols % rel.shape[-1] or book is None or
                        book.dtype != torch.float32 or book.numel()!=16 or not book.is_contiguous() or book.storage_offset()):
                    return original(p, book, info)
                args.extend([rel,book,cols,cols//rel.shape[-1]])
            else:
                args.append(cols)
            out = torch.empty((*data.shape[:-1],cols),device=data.device,dtype=torch.bfloat16)
            kernels[int(w4)](out,data,*args,threads=out.numel())
            return out
        return decode
    for kind, w4 in [('int8_tensorwise',False),('asym_w4a8_int8',True)]:
        fmt = codec.FORMATS[kind]
        codec.FORMATS[kind] = replace(fmt,decode=wrap(fmt.decode,w4))
    return True
