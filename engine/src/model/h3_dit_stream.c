/* Job-local cache of dense projections, populated on the first pass from
 * the exact same GPU expansion and LoRA commands used for streaming. */
#include "h3_dit_private.h"
#include "h3_memory.h"

static const struct {
    unsigned rows, columns;
} shapes[STREAM_MATRICES] = {
    [STREAM_QKV] = {INNER * 3, HIDDEN}, [STREAM_OUT] = {HIDDEN, INNER},
    [STREAM_FC1] = {FFN * 2, HIDDEN}, [STREAM_FC2] = {HIDDEN, FFN}
};

int h3_dit_stream_cached(const h3_dit *dit, unsigned block) {
    return dit->cached_blocks &&
        (dit->blocks[block].qkv != NULL || dit->blocks[block].qkv_int8 != NULL);
}

/* The first active block always streams. Even when the cache shrinks,
 * the pending read at the step boundary is therefore still correct. */
unsigned h3_dit_stream_next(const h3_dit *dit, unsigned block) {
    do {
        block = h3_dit_next_active_block(dit, block);
        if (block == H3_DIT_BLOCKS) return h3_dit_first_active_block(dit);
    } while (h3_dit_stream_cached(dit, block));
    return block;
}

static void drop_projections(h3_dit_block *b) {
    /* Norms belong to the persistent block, including after eviction. */
    h3_dit_block keep = {.norm1=b->norm1, .norm2=b->norm2,
                         .q_norm=b->q_norm, .k_norm=b->k_norm};
    b->norm1 = b->norm2 = b->q_norm = b->k_norm = NULL;
    h3_dit_free_block(b);
    *b = keep;
}

/* Check between blocks, not just between steps (a step can take minutes).
 * On a miss the current layer is already prefetched and all cached layers
 * can be dropped. On a hit the read-ahead cursor skipped this cached run:
 * retain its unconsumed tail only until those GPU submissions complete. */
void h3_dit_stream_trim(h3_dit *dit, unsigned block) {
    if (!dit->cached_blocks || h3_memory_cache_room(0)) return;
    unsigned end = block == H3_DIT_BLOCKS || dit->stream_ready_layer == block
                   ? H3_DIT_BLOCKS : block;
    unsigned prior = dit->cached_blocks;
    for (unsigned i = 0; i < end; i++) {
        if (!h3_dit_stream_cached(dit, i)) continue;
        drop_projections(&dit->blocks[i]);
        dit->cached_blocks--;
    }
    if (dit->stream.cache_blocks || !dit->cached_blocks)
        fprintf(stderr, "METAL cache pressure · %u -> %u blocks\n",
                prior, dit->cached_blocks);
    dit->stream.cache_blocks = 0;
}

static int cache_bf16(h3_dit *dit, h3_dit_block *dst, h3_dit_block *src,
                      char *error, size_t size) {
    /* Allocate everything before encoding any copies. An allocation miss
     * can then fall back to the ordinary streaming slot without a retry. */
    for (unsigned i = 0; i < STREAM_MATRICES; i++) {
        h3_gpu_tensor **field = h3_dit_stream_slot_field(dst, i);
        size_t n = (size_t)shapes[i].rows * shapes[i].columns;
        *field = h3_gpu_tensor_new_bf16(dit->gpu, n);
        if (!*field) {
            drop_projections(dst);
            dit->stream.cache_blocks = 0;
            return 1;
        }
    }
    for (unsigned i = 0; i < STREAM_MATRICES; i++) {
        size_t n = (size_t)shapes[i].rows * shapes[i].columns;
        if (!h3_dit_gpu_op(dit, h3_gpu_copy_bf16(dit->gpu,
                *h3_dit_stream_slot_field(dst, i), 0,
                *h3_dit_stream_slot_field(src, i), 0, n),
                error, size, "cache BF16 projection")) return 0;
    }
    dit->cached_blocks++;
    return 1;
}

static void bind_slot(h3_dit_block *b, const h3_dit_attention_slot *slot) {
    b->qkv_int8 = slot->qkv_int8; b->qkv_scales = slot->qkv_scales;
    b->out_int8 = slot->out_int8; b->out_scales = slot->out_scales;
    b->fc1_int8 = slot->fc1_int8; b->fc1_scales = slot->fc1_scales;
    b->fc2_int8 = slot->fc2_int8; b->fc2_scales = slot->fc2_scales;
}

/* Called only on cache misses, after ConvRot expansion and all adapters.
 * The source is a shallow stack copy. Only dit->blocks owns cached tensors.
 * GPU submission between streamed blocks protects the single scratch slot. */
int h3_dit_stream_prepare(h3_dit *dit, unsigned block, h3_dit_block *src,
                          char *error, size_t size) {
    h3_dit_block *dst = &dit->blocks[block];
    int cache = dit->stream.cache_blocks && !dit->core_forward_count &&
        block >= H3_DIT_BLOCKS - dit->stream.cache_blocks &&
        block != h3_dit_first_active_block(dit);
    if (cache && !h3_memory_cache_room(dit->stream.int8 ? 368ull << 20 : 736ull << 20)) {
        dit->stream.cache_blocks = 0;
        fprintf(stderr, "METAL cache growth paused at %u blocks (memory reserve)\n",
                dit->cached_blocks);
        cache = 0;
    }
    if (!dit->stream.int8)
        return !cache || cache_bf16(dit, dst, src, error, size);

    h3_dit_attention_slot fresh = {0}, *slot = &dit->attention_slots[0];
    if (cache) {
        if (h3_dit_allocate_attention_slot(dit, &fresh, NULL, 0)) {
            slot = &fresh;
            bind_slot(dst, slot);
            dit->cached_blocks++;
        } else {
            h3_dit_free_attention_slot(&fresh);
            dit->stream.cache_blocks = 0;
        }
    }
    bind_slot(src, slot);
    h3_gpu_tensor *values[] = {slot->qkv_int8, slot->out_int8, slot->fc1_int8, slot->fc2_int8};
    h3_gpu_tensor *scales[] = {slot->qkv_scales, slot->out_scales, slot->fc1_scales, slot->fc2_scales};
    for (unsigned i = 0; i < STREAM_MATRICES; i++) {
        h3_gpu_tensor **field = h3_dit_stream_slot_field(src, i);
        if (!h3_dit_gpu_op(dit, h3_gpu_quantize_weight_int8(dit->gpu,
                values[i], scales[i], *field, shapes[i].rows, shapes[i].columns),
                error, size, "quantize streamed DiT projection")) return 0;
        *field = NULL;
    }
    return 1;
}
