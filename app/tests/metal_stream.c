/* Exercise the production stream allocator, slot bindings, cache lifetime,
 * read-ahead and policy without a Metal device or any model files. */
#include "metal_policy.h"
#include "h3_dit_private.h"
#include "h3_memory.h"
#include <assert.h>

struct h3_gpu_tensor { size_t elements; unsigned tag; };
static int room, live, fail_after;
static unsigned copies, quantized;
static const size_t sizes[] = {3ull*7168*5376, 5376ull*7168, 28672ull*5376, 5376ull*14336};

int h3_memory_cache_room(uint64_t bytes) { (void)bytes; return room; }
const char *h3_gpu_error(const h3_gpu *g) { (void)g; return "test"; }
h3_gpu_tensor *h3_gpu_tensor_new_bf16(h3_gpu *gpu, size_t n) {
    (void)gpu;
    if (fail_after == 0) return NULL;
    if (fail_after > 0) fail_after--;
    h3_gpu_tensor *t = calloc(1, sizeof(*t));
    assert(t); t->elements = n; live++; return t;
}
h3_gpu_tensor *h3_gpu_tensor_new_f32(h3_gpu *g, size_t n) {return h3_gpu_tensor_new_bf16(g,n);}
h3_gpu_tensor *h3_gpu_tensor_new_i8(h3_gpu *g, size_t n) {return h3_gpu_tensor_new_bf16(g,n);}
void h3_gpu_tensor_free(h3_gpu_tensor *t) {if (t) {live--; free(t);}}
int h3_gpu_copy_bf16(h3_gpu *g, h3_gpu_tensor *dst, size_t d, const h3_gpu_tensor *src,
                     size_t s, size_t n) {
    (void)g;
    assert(!d && !s && dst != src && n == src->elements && n == dst->elements);
    dst->tag = src->tag; copies++; return 1;
}
int h3_gpu_quantize_weight_int8(h3_gpu *g, h3_gpu_tensor *dst, h3_gpu_tensor *scale,
                                const h3_gpu_tensor *src, uint32_t rows, uint32_t cols) {
    (void)g;
    assert(src->elements == (size_t)rows*cols && dst->elements == src->elements);
    assert(scale->elements == rows && scale != dst);
    dst->tag = scale->tag = src->tag; quantized++; return 1;
}

static void policy(void) {
    h3_device_info gpu = {.physical_memory=48ull<<30,.recommended_working_set=36ull<<30,
                          .unified_memory=1,.metal4=1,.apple_gpu_family=10};
    h3_plan plan = {.dit_bytes=2282ull*(1ull<<30)/100,.dit_tokens=83471,.verdict=H3_PLAN_OK};
    h3_stream_config q = metal_policy("quality",&gpu,&plan,0);
    h3_stream_config fast = metal_policy("int8",&gpu,&plan,0);
    assert(q.cache_blocks == 18 && !q.int8 && q.head_major);
    assert(fast.int8 && fast.cache_blocks == 35);
    assert(!metal_policy("original",&gpu,&plan,0).head_major);
    assert(!h3_stream_storage(metal_policy(NULL,&gpu,&plan,0)));
    assert(!h3_stream_storage(metal_policy("quality",&gpu,&plan,1)));
    assert(!h3_stream_storage(metal_policy("invalid",&gpu,&plan,0)));
    assert(!h3_stream_storage(metal_policy("int8",&gpu,&plan,1)));
    for (unsigned i=1;i<128;i++) {
        plan.dit_bytes = (uint64_t)i << 29;
        h3_stream_config profile = metal_policy("int8",&gpu,&plan,0);
        assert(profile.cache_blocks < H3_DIT_BLOCKS);
        if (profile.int8) assert(plan.dit_bytes+h3_stream_storage(profile)<=36ull<<30);
        else assert(!profile.cache_blocks);
    }
    plan.dit_bytes = 16ull<<30;
    gpu.apple_gpu_family = 9;
    assert(!h3_stream_storage(metal_policy("int8",&gpu,&plan,0)));
    gpu.apple_gpu_family = 10; plan.verdict = H3_PLAN_TIGHT;
    assert(!h3_stream_storage(metal_policy("int8",&gpu,&plan,0)));
    plan.verdict = H3_PLAN_TOO_LARGE;
    assert(!h3_stream_storage(metal_policy("quality",&gpu,&plan,0)));
}

static void simulate(int fast, unsigned capacity, int trim_at, int fail, int skip) {
    h3_dit dit = {.ssd_streaming=1,.stream={.int8=fast,.cache_blocks=capacity}};
    copies = quantized = 0;
    room = 1; fail_after = -1;
    if (fast) assert(h3_dit_allocate_attention_slot(&dit,&dit.attention_slots[0],NULL,0));
    unsigned reads = 0, hits = 0, blocks = 0;
    h3_gpu_tensor norm = {.tag=99};
    for (unsigned i=0;i<50;i++) {
        dit.block_active[i] = !skip || i%7 != 0;
        blocks += dit.block_active[i];
        dit.blocks[i].norm1 = &norm;
    }
    unsigned ready = h3_dit_first_active_block(&dit);
    fail_after = fail;
    for (int step=0;step<6;step++) {
        if (step == trim_at) room = 0;
        for (unsigned i=0;i<50;i++) {
            if (!dit.block_active[i]) continue;
            if (trim_at == -2 && step == 1 && i == 42) room=0;
            if (trim_at == -3 && step == 0 && i == 42) room=0;
            dit.stream_ready_layer = ready;
            h3_dit_stream_trim(&dit,i);
            if (trim_at == -2 && step == 1 && i == 42) assert(dit.cached_blocks == 8);
            if (trim_at == -3 && step == 0 && i == 42) assert(!dit.cached_blocks);
            h3_dit_block w = dit.blocks[i];
            assert(w.norm1 == &norm);
            h3_gpu_tensor raw[4];
            if (h3_dit_stream_cached(&dit,i)) hits++;
            else {
                assert(ready == i);
                reads++;
                for (unsigned k=0;k<4;k++) {
                    raw[k] = (h3_gpu_tensor){sizes[k], i*10+k+1};
                    *h3_dit_stream_slot_field(&w,k) = &raw[k];
                }
                assert(h3_dit_stream_prepare(&dit,i,&w,NULL,0));
                ready = h3_dit_stream_next(&dit,i);
            }
            h3_gpu_tensor *values[] = {w.qkv_int8,w.out_int8,w.fc1_int8,w.fc2_int8};
            h3_gpu_tensor *scales[] = {w.qkv_scales,w.out_scales,w.fc1_scales,w.fc2_scales};
            for (unsigned k=0;k<4;k++) {
                h3_gpu_tensor *bf = *h3_dit_stream_slot_field(&w,k);
                unsigned tag = i*10+k+1;
                if (fast) assert(!bf && values[k]->tag==tag && scales[k]->tag==tag);
                else assert(bf->tag==tag && !values[k]);
            }
        }
        dit.core_forward_count++;
    }
    assert(hits+reads == 6*blocks);
    if (trim_at == -2) assert(hits == capacity);
    else if (trim_at == -3) assert(!hits);
    else if (!skip && fail<0) {
        assert(hits == capacity*(trim_at<0 ? 5 : (unsigned)trim_at-1));
        assert(copies == (fast?0:capacity*4));
    }
    assert(quantized == (fast?reads*4:0));
    room = 0;
    h3_dit_stream_trim(&dit,H3_DIT_BLOCKS);
    h3_dit_free_attention_slot(&dit.attention_slots[0]);
    assert(!live);
}

int main(void) {
    policy();
    for (int mode=0;mode<2;mode++) {
        for (unsigned n=0;n<50;n++) {
            simulate(mode,n,-1,-1,0);
            simulate(mode,n,3,-1,0);
            simulate(mode,n,2,-1,1);
        }
        simulate(mode,20,-2,-1,0);
        simulate(mode,20,-3,-1,0);
        for (int fail=0;fail<24;fail++) simulate(mode,20,-1,fail,0);
    }
    puts("Metal stream policy + 352 cache simulations passed");
}
