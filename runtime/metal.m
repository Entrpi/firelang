#import "metal.h"
#include "plan.h"

// Only `firec tune` links the profile reader and binary archive support.
#ifdef FIRE_TUNED
extern const char *fire_preferred(void);
extern id<MTLComputePipelineState> fire_archived(id<MTLFunction>);
#endif

const char *fire_backend(void) {
    const char *mode = getenv("FIRE_BACKEND");
#ifdef FIRE_TUNED
    const char *preferred = fire_preferred();
    if (preferred && (!mode || !strcmp(mode, "auto"))) return preferred;
#endif
    return mode ?: "auto";
}

// The checked runtime waits for each command before issuing another. Keep one
// device/queue and a bounded set of pipelines, not one queue per expression.
static id<MTLCommandQueue> queue;
static struct {
    NSString *source, *entry;
    id<MTLComputePipelineState> state;
} pipelines[8];
static size_t next;

id<MTLCommandQueue> fire_queue(void) {
    return queue;
}

id<MTLComputePipelineState> fire_pipeline(const char *source, NSString *entry) {
    NSString *text = [NSString stringWithUTF8String:source];
    if (!text) return nil;
    const size_t capacity = sizeof(pipelines) / sizeof(pipelines[0]);
    for (size_t i = 0; i < capacity; i++) {
        if ([entry isEqualToString:pipelines[i].entry] && [text isEqualToString:pipelines[i].source])
            return pipelines[i].state;
    }
    if (!queue) {
        queue = [MTLCreateSystemDefaultDevice() newCommandQueue];
        if (!queue) return nil;
        if (getenv("FIRE_TRACE")) fprintf(stderr, "Metal device: %s\n", queue.device.name.UTF8String);
    }
    NSError *error = nil;
    id<MTLLibrary> lib = [queue.device newLibraryWithSource:text options:nil error:&error];
    id<MTLFunction> fn = [lib newFunctionWithName:entry];
    id<MTLComputePipelineState> state = nil;
#ifdef FIRE_TUNED
    if (fn) state = fire_archived(fn);
#endif
    if (fn && !state) state = [queue.device newComputePipelineStateWithFunction:fn error:&error];
    if (!state) {
        fprintf(stderr, "Fire Metal: %s\n", error.localizedDescription.UTF8String ?: "missing kernel");
        return nil;
    }
    if (getenv("FIRE_TRACE")) fprintf(stderr, "Metal pipeline: %s slot=%zu\n", entry.UTF8String, next);
    pipelines[next].entry = entry;
    pipelines[next].source = text;
    pipelines[next].state = state;
    next = (next + 1) % capacity;
    return state;
}

bool fire_reserve(id<MTLBuffer> __strong *buffer, size_t bytes) {
    if ((*buffer).length >= bytes) return true;
    id<MTLBuffer> larger = [queue.device newBufferWithLength:bytes options:MTLResourceStorageModeShared];
    if (!larger) return false;
    *buffer = larger;
    if (getenv("FIRE_TRACE")) fprintf(stderr, "Metal buffer: %zu bytes\n", bytes);
    return true;
}
