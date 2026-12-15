// Synchronous Metal bridge shared by the benchmark and checked pair maps.
#import "../runtime/metal.h"

// Every dispatch repacks the active words and jobs, even on buffer reuse.
static id<MTLComputePipelineState> pipeline;
static id<MTLBuffer> input, jobs, results;

typedef struct { const uint8_t *data; uint64_t length; } Word;
typedef struct { uint16_t length; uint8_t bytes[750]; } PackedWord;
typedef struct { uint16_t i, j; } Pair;

int fire_metal_init(const char *shader) {
    @autoreleasepool {
        pipeline = fire_pipeline(shader, @"distances");
        if (!pipeline) return 0;
        if (pipeline.threadExecutionWidth != 32 || pipeline.maxTotalThreadsPerThreadgroup < 32) {
            pipeline = nil;
            fprintf(stderr, "Metal kernel requires a 32-lane SIMD group\n");
            return 0;
        }
        return 1;
    }
}

uint64_t fire_metal_run(const Word *words, uint64_t count, uint64_t *out, uint64_t total) {
    @autoreleasepool {
        if (!pipeline || !words || !out || count < 2 || count > 88 ||
            !total || total > count * (count - 1)) return 0;
        if (!fire_reserve(&input, count * sizeof(PackedWord)) ||
            !fire_reserve(&jobs, total * sizeof(Pair)) ||
            !fire_reserve(&results, total * sizeof(uint16_t))) return 0;
        PackedWord *packed = input.contents;
        for (size_t i = 0; i < count; i++) {
            if (words[i].length > sizeof(packed[i].bytes) || !words[i].data) return 0;
            packed[i].length = words[i].length;
            memcpy(packed[i].bytes, words[i].data, words[i].length);
        }
        Pair *pairs = jobs.contents;
        for (size_t k = 0; k < total; k++) {
            if (out[k] >= count * count) return 0;
            pairs[k] = (Pair){out[k] / count, out[k] % count};
        }
        id<MTLCommandBuffer> cmd = [fire_queue() commandBuffer];
        id<MTLComputeCommandEncoder> enc = [cmd computeCommandEncoder];
        if (!enc) return 0;
        [enc setComputePipelineState:pipeline];
        [enc setBuffer:input offset:0 atIndex:0];
        [enc setBuffer:jobs offset:0 atIndex:1];
        [enc setBuffer:results offset:0 atIndex:2];
        [enc dispatchThreadgroups:MTLSizeMake(total, 1, 1) threadsPerThreadgroup:MTLSizeMake(32, 1, 1)];
        [enc endEncoding];
        [cmd commit];
        [cmd waitUntilCompleted];
        if (cmd.status != MTLCommandBufferStatusCompleted) {
            fprintf(stderr, "Metal dispatch: %s\n", cmd.error.localizedDescription.UTF8String ?: "failed");
            return 0;
        }
        const uint16_t *values = results.contents;
        for (size_t k = 0; k < total; k++) out[k] = values[k];
        return 1;
    }
}
