#ifndef STARGATE_METAL_POLICY_H
#define STARGATE_METAL_POLICY_H
#include "h3.h"
#include <string.h>

/* First gate: never spend spare memory that a later stage needs. The
 * decoder and text encoder don't overlap the projection cache. Budget
 * against the original BF16 activation estimate even for INT8. Allocation
 * is lazy, only after the first full forward has started touching buffers.
 * The engine applies a second, live pressure gate for each cached block. */
static inline h3_stream_config metal_policy(const char *request, const h3_device_info *gpu,
                                            const h3_plan *plan, int low_disk) {
    h3_stream_config config = {0};
    if (!request || !gpu || !gpu->unified_memory || !gpu->physical_memory ||
        !gpu->recommended_working_set || low_disk || plan->verdict != H3_PLAN_OK ||
        !plan->dit_bytes || !plan->dit_tokens) return config;
    if (!strcmp(request, "int8")) {
        if (!gpu->metal4 || gpu->apple_gpu_family < 10 || plan->dit_tokens < 128)
            return config;
        config.int8 = 1;
    } else if (!strcmp(request, "quality")) {
        config.head_major = gpu->metal4 && gpu->apple_gpu_family >= 10 &&
                            plan->dit_tokens > 2048;
    } else return config;
    uint64_t limit = gpu->physical_memory / 4 * 3;
    if (limit > gpu->recommended_working_set) limit = gpu->recommended_working_set;
    if (limit <= plan->dit_bytes) return (h3_stream_config){0};
    uint64_t room = limit - plan->dit_bytes;
    if (room < h3_stream_storage(config)) return (h3_stream_config){0};
    for (unsigned n = 1; n < H3_DEFAULT_DIT_LAYERS; n++) {
        h3_stream_config next = config;
        next.cache_blocks = n;
        if (h3_stream_storage(next) > room) break;
        config = next;
    }
    return config;
}
#endif
