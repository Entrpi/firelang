#ifndef FIRE_SYS_METAL_INTERNAL_H
#define FIRE_SYS_METAL_INTERNAL_H

#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include "sys_services.h"

#if !defined(__MAC_26_0)
#error "Fire Metal 4 service runtime requires macOS 26.0+ SDK"
#endif

enum {
    FIRE_METAL_MAX_CTXS = 4,
    FIRE_METAL_MAX_LIBS = 32,
    FIRE_METAL_MAX_PSOS = 512,
    FIRE_METAL_MAX_BUFS = 8192,
    FIRE_METAL_MAX_TEXS = 256,
    FIRE_METAL_MAX_ACCELS = 512,
    FIRE_METAL_RING_SLOTS = 4,
    FIRE_METAL_TIMESTAMPS = 64,
    FIRE_METAL_BUF_SLOTS = 11,
    FIRE_METAL_TEX_SLOTS = 8,
    FIRE_METAL_PARAM_SLOT = 11,
    FIRE_METAL_PARAM_U32S = 64,
    FIRE_METAL_PARAM_STRIDE = 256,
    FIRE_METAL_PARAM_BYTES = 4u * 1024u * 1024u
};

typedef struct API_AVAILABLE(macos(26.0)) {
    id<MTL4CommandAllocator> allocator;
    id<MTL4CommandBuffer> cb;
    id<MTLBuffer> params_buf;
    uint8_t *params_ptr;
    uint64_t params_gpu;
    size_t params_off;
    uint64_t pending_sig;
} FireRingSlot;

typedef struct API_AVAILABLE(macos(26.0)) {
    int used;
    id<MTLDevice> device;
    id<MTL4CommandQueue> queue;
    id<MTLCommandQueue> rt_queue;
    id<MTL4ArgumentTable> arg_table;
    id<MTLResidencySet> residency;
    int residency_dirty;
    id<MTLSharedEvent> event;
    uint64_t seq;

    FireRingSlot slots[FIRE_METAL_RING_SLOTS];
    size_t next_slot;
    int active_slot;
    id<MTL4ComputeCommandEncoder> encoder;

    id<MTLLibrary> libs[FIRE_METAL_MAX_LIBS];
    int lib_is_m4[FIRE_METAL_MAX_LIBS];

    id<MTLComputePipelineState> psos[FIRE_METAL_MAX_PSOS];
    int pso_is_m4[FIRE_METAL_MAX_PSOS];

    id<MTLBuffer> bufs[FIRE_METAL_MAX_BUFS];
    size_t buf_lens[FIRE_METAL_MAX_BUFS];
    uint64_t buf_addrs[FIRE_METAL_MAX_BUFS];
    uint8_t buf_private[FIRE_METAL_MAX_BUFS];

    id<MTLTexture> texs[FIRE_METAL_MAX_TEXS];
    size_t tex_w[FIRE_METAL_MAX_TEXS];
    size_t tex_h[FIRE_METAL_MAX_TEXS];

    id<MTLAccelerationStructure> accels[FIRE_METAL_MAX_ACCELS];

    uint32_t pending_u[FIRE_METAL_PARAM_U32S];
    uint64_t bound_addrs[FIRE_METAL_BUF_SLOTS];
    uint8_t bound_is_accel[FIRE_METAL_BUF_SLOTS];
    uint64_t bound_tex_ids[FIRE_METAL_TEX_SLOTS];
    id<MTLComputePipelineState> last_pso;
    uint8_t arg_table_bound;
    uint8_t has_blit;

    uint64_t m3_dispatches;
    uint64_t m4_dispatches;
    uint64_t indirect_dispatches;
    uint64_t barriers;
    uint64_t commits;
    uint64_t total_vram_bytes;

    // Lazily allocated. Only Metal.sync publishes a completed set of samples.
    id<MTL4CounterHeap> timestamps;
    uint64_t timestamp_hz;
    uint64_t pending_timestamps;
    uint64_t completed_timestamps;

    // Lazily allocated public CoreML/IOSurface ANE state (owned by sys_metal_ane.m).
    void *ane_state;
    void (*ane_cleanup)(void *ane_state, uint64_t buf_h);
} FireMetalCtx;

void fire_metal_set_err(const char *msg);
void fire_metal_set_errf(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
FireMetalCtx *fire_metal_get_ctx(uint64_t h) API_AVAILABLE(macos(26.0));
FireMetalCtx *fire_metal_get_buf_ctx(uint64_t ctx, uint64_t buf_h, uint64_t off, uint64_t need) API_AVAILABLE(macos(26.0));
void fire_metal_wait_sig(FireMetalCtx *c, uint64_t sig) API_AVAILABLE(macos(26.0));
int fire_metal_ensure_encoder(FireMetalCtx *c) API_AVAILABLE(macos(26.0));
int fire_metal_rollover_encoder(FireMetalCtx *c, uint64_t ctx, int need_param_slot) API_AVAILABLE(macos(26.0));
void fire_metal_stage_dispatch(FireMetalCtx *c, uint64_t pso_h, const void *params, size_t params_len) API_AVAILABLE(macos(26.0));
uint64_t fire_metal_mark_timestamp(FireMetalCtx *c, unsigned index) API_AVAILABLE(macos(26.0));
uint64_t fire_metal_commit(uint64_t ctx);
id<MTLCommandQueue> fire_metal_ensure_rt_queue(FireMetalCtx *c) API_AVAILABLE(macos(26.0));
uint64_t fire_metal_register_buffer(FireMetalCtx *c, id<MTLBuffer> buf, size_t logical_len) API_AVAILABLE(macos(26.0));

#endif
